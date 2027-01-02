package com.shop.services;

import com.shop.adapters.ImageGen;
import com.shop.adapters.Llm;
import com.shop.adapters.PlatformApi;
import com.shop.core.*;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Service;

import java.util.*;

@Service
public class ProductService {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final Llm llm;
    private final ImageGen imageGen;
    private final PlatformApi platform;

    public ProductService(Db db, Audit audit, Human human, TaskEngine engine, Rules rules,
                          Llm llm, ImageGen imageGen, PlatformApi platform) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.llm = llm;
        this.imageGen = imageGen;
        this.platform = platform;
    }

    @PostConstruct
    public void registerResolvers() {
        human.register("product.tag_review", this::resolveTagReview);
        human.register("outfit.review", this::resolveOutfitReview);
    }

    public Map<String, Object> productMetrics(String code, int days) {
        String since = U.dateMinusDays(days);
        Map<String, Object> row = db.one(
                "SELECT COALESCE(SUM(sales_qty),0) AS qty, COALESCE(SUM(return_qty),0) AS ret, "
                        + "COALESCE(SUM(sales_amount),0) AS amount, COALESCE(SUM(ad_spend),0) AS ad, "
                        + "COALESCE(SUM(cost),0) AS cost FROM sales_daily WHERE product_code=? AND sale_date>=?",
                code, since);
        int qty = row == null ? 0 : U.intOf(row.get("qty"));
        int ret = row == null ? 0 : U.intOf(row.get("ret"));
        double rate = qty == 0 ? 0 : Math.round(ret * 1000.0 / qty) / 1000.0;
        return U.map("qty", qty, "return_qty", ret, "return_rate", rate,
                "amount", row == null ? 0 : row.get("amount"),
                "ad_spend", row == null ? 0 : row.get("ad"),
                "cost", row == null ? 0 : row.get("cost"));
    }

    public Map<String, Object> archiveProduct(long taskId, long productId) {
        Map<String, Object> p = db.one("SELECT * FROM products WHERE id=?", productId);
        if (p == null) throw new IllegalArgumentException("商品不存在: " + productId);
        Map<String, Object> tags = llm.tagProduct(U.str(p.get("name")), U.str(p.get("description")));
        audit.log(taskId, "tag", "AI 打标：" + U.str(p.get("name")), U.map("tags", tags, "description", p.get("description")));
        if (rules.getBool("product.tag_review_required", false)) {
            db.update("UPDATE products SET tags=?, status='tagging_review', updated_at=? WHERE id=?",
                    Json.write(tags), U.now(), productId);
            human.createCardAndStop(taskId, "product.tag_review",
                    "AI 打标待校对：" + p.get("code") + " " + U.str(p.get("name")),
                    U.map("product_id", productId, "tags", tags, "name", p.get("name"), "description", p.get("description")),
                    "manual", "运营");
        }
        return finishArchive(taskId, productId, tags);
    }

    private Map<String, Object> finishArchive(long taskId, long productId, Map<String, Object> tags) {
        Map<String, Object> p = db.one("SELECT * FROM products WHERE id=?", productId);
        db.update("UPDATE products SET tags=?, status='archived', updated_at=? WHERE id=?",
                Json.write(tags), U.now(), productId);
        audit.log(taskId, "archive", "商品建档完成：" + p.get("code") + " " + p.get("name"), U.map("tags", tags));
        engine.emitEvent("step", "product.archived", U.map("product_id", productId), "archived:" + productId, 0);
        return U.map("product_id", productId, "tags", tags);
    }

    private Object resolveTagReview(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        Map<String, Object> tags = resolution.get("tags") != null ? Json.readMap(resolution.get("tags"))
                : Json.readMap(payload.get("tags"));
        audit.log(taskId, "tag_human", "运营校对标签", U.map("tags", tags));
        Map<String, Object> result = finishArchive(taskId, U.lng(payload.get("product_id")), tags);
        engine.completeManualTask(taskId, result);
        return result;
    }

    public Map<String, Object> makeOutfits(long taskId, long productId) {
        Map<String, Object> p = db.one("SELECT * FROM products WHERE id=?", productId);
        if (p == null) throw new IllegalArgumentException("商品不存在: " + productId);
        List<String> style = rules.getList("outfit.season_style");
        double minSales = rules.getDouble("outfit.min_sales_28d", 0);
        double maxRet = rules.getDouble("outfit.max_return_rate", 1);
        Map<String, Object> metrics = productMetrics(U.str(p.get("code")), 28);
        Map<String, Object> comp = platform.competitorStats(U.str(p.get("code")));
        Map<String, Object> detail = U.map("sales_28d", metrics.get("qty"),
                "return_rate", metrics.get("return_rate"), "competitor", comp);
        if (U.dbl(metrics.get("qty")) > 0
                && (U.dbl(metrics.get("qty")) < minSales || U.dbl(metrics.get("return_rate")) > maxRet)) {
            audit.log(taskId, "outfit", "数据不达标，先拿掉不推", detail);
            return U.map("skipped", true, "reason", "卖不动/退货率高", "detail", detail);
        }

        List<Map<String, Object>> models = db.list("SELECT * FROM models WHERE active=1");
        List<Object[]> scored = new ArrayList<>();
        for (Map<String, Object> m : models) {
            String text = m.get("pose") + " " + m.get("scene") + " " + m.get("body") + " "
                    + String.join(" ", U.strList(m.get("tags")));
            int sc = 0;
            for (String s : style) if (text.contains(s)) sc++;
            scored.add(new Object[]{sc, m});
        }
        scored.sort((a, b) -> Integer.compare((int) b[0], (int) a[0]));
        List<Long> outfitIds = new ArrayList<>();
        for (int i = 0; i < Math.min(2, scored.size()); i++) {
            int sc = (int) scored.get(i)[0];
            Map<String, Object> m = (Map<String, Object>) scored.get(i)[1];
            String reason = llm.outfitReason(p, m, style);
            long oid = db.insert(
                    "INSERT INTO outfits(product_id, model_id, score, reason, metrics, status, created_at) VALUES(?,?,?,?,?,?,?)",
                    productId, m.get("id"), sc, reason, Json.write(detail), "proposed", U.now());
            outfitIds.add(oid);
        }
        audit.log(taskId, "outfit", "AI 按标签挑出 " + outfitIds.size() + " 套搭配",
                U.map("outfit_ids", outfitIds, "detail", detail));

        if (rules.getBool("outfit.human_review", true)) {
            List<Map<String, Object>> outfitsPayload = new ArrayList<>();
            for (Long oid : outfitIds) {
                Map<String, Object> o = db.one(
                        "SELECT o.*, m.name AS model_name, m.pose, m.scene, m.body FROM outfits o JOIN models m ON m.id=o.model_id WHERE o.id=?",
                        oid);
                outfitsPayload.add(U.map("id", oid, "model_name", o.get("model_name"), "pose", o.get("pose"),
                        "scene", o.get("scene"), "body", o.get("body"), "score", o.get("score"),
                        "reason", o.get("reason"), "metrics", Json.readMap(o.get("metrics"))));
            }
            human.createCardAndStop(taskId, "outfit.review",
                    "搭配待运营终审：" + p.get("code") + " " + p.get("name") + "（" + outfitIds.size() + " 套）",
                    U.map("product_id", productId, "outfit_ids", outfitIds, "outfits", outfitsPayload, "detail", detail),
                    "manual", "运营");
        }
        return emitOutfitApproved(productId, outfitIds);
    }

    private Map<String, Object> emitOutfitApproved(long productId, List<Long> outfitIds) {
        String ids = SourceService.joinIds(outfitIds);
        engine.emitEvent("step", "outfit.approved", U.map("outfit_ids", outfitIds, "product_id", productId),
                "outfit_approved:" + ids, 0);
        return U.map("outfit_ids", outfitIds);
    }

    private Object resolveOutfitReview(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        List<Long> all = U.ids(payload.get("outfit_ids"));
        List<Long> rejected = U.ids(resolution.get("rejected"));
        List<Long> approved;
        if (resolution.get("approved") == null) {
            approved = new ArrayList<>();
            for (Long id : all) if (!rejected.contains(id)) approved.add(id);
        } else {
            approved = new ArrayList<>();
            for (Long id : U.ids(resolution.get("approved"))) if (!rejected.contains(id)) approved.add(id);
        }
        for (Long oid : all) {
            db.update("UPDATE outfits SET status=? WHERE id=?", approved.contains(oid) ? "approved" : "rejected", oid);
        }
        audit.log(taskId, "outfit_human",
                "运营终审：通过 " + approved.size() + " 套，换掉 " + (all.size() - approved.size()) + " 套",
                U.map("approved", approved));
        if (approved.isEmpty()) {
            Map<String, Object> r = U.map("approved", approved);
            engine.completeManualTask(taskId, r);
            return U.map("ok", true, "approved", approved);
        }
        Map<String, Object> result = emitOutfitApproved(U.lng(payload.get("product_id")), approved);
        engine.completeManualTask(taskId, result);
        return U.map("ok", true, "outfit_ids", approved);
    }

    public Map<String, Object> generateImages(long taskId, List<Long> outfitIds) {
        List<String> kinds = rules.getList("image.kinds");
        if (kinds.isEmpty()) kinds = List.of("上架图");
        Map<String, Object> modelByKind = rules.getMap("image.model_by_kind");
        String template = rules.getString("image.prompt_template", "");
        int maxAttempts = rules.getInt("image.max_attempts", 3);
        if (maxAttempts <= 0) maxAttempts = 3;
        List<Long> acceptedIds = new ArrayList<>();
        Set<Long> productIds = new LinkedHashSet<>();

        for (Long oid : outfitIds) {
            Map<String, Object> outfit = db.one("SELECT * FROM outfits WHERE id=?", oid);
            if (outfit == null) continue;
            Map<String, Object> product = db.one("SELECT * FROM products WHERE id=?", U.lng(outfit.get("product_id")));
            Map<String, Object> model = db.one("SELECT * FROM models WHERE id=?", U.lng(outfit.get("model_id")));
            if (product == null || model == null) continue;
            List<String> refs = new ArrayList<>();
            for (Map<String, Object> a : db.list("SELECT url FROM product_assets WHERE product_id=?", product.get("id"))) {
                refs.add(U.str(a.get("url")));
            }
            for (String kind : kinds) {
                String modelName = U.str(modelByKind.getOrDefault(kind, "banana"));
                String prompt = llm.imagePrompt(template, product, model, kind);
                Long accepted = null;
                for (int attempt = 1; attempt <= maxAttempts; attempt++) {
                    Map<String, Object> gen = imageGen.generate(modelName, prompt, refs);
                    Map<String, Object> review = llm.reviewImage(prompt, U.str(product.get("prompt_notes")),
                            U.str(gen.get("url")), attempt, modelName);
                    boolean pass = U.bool(review.get("pass"));
                    long gid = db.insert(
                            "INSERT INTO generations(product_id, model_id, outfit_id, image_kind, model_name, prompt, attempt, status, reject_reason, url, created_at) "
                                    + "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            product.get("id"), model.get("id"), oid, kind, modelName, prompt, attempt,
                            pass ? "accepted" : "rejected", pass ? "" : U.str(review.get("reason")),
                            U.str(gen.get("url")), U.now());
                    audit.log(taskId, "image", product.get("code") + " " + kind + " 第 " + attempt + " 次生成（" + modelName
                                    + "）→ AI 审图：" + (pass ? "通过" : "不合格：" + review.get("reason")),
                            U.map("generation_id", gid, "url", gen.get("url"), "prompt", prompt));
                    if (pass) {
                        accepted = gid;
                        break;
                    }
                    audit.log(taskId, "image_retry", "淘汰并重出：" + review.get("reason"), U.map("generation_id", gid));
                }
                if (accepted != null) {
                    acceptedIds.add(accepted);
                } else {
                    audit.log(taskId, "image", product.get("code") + " " + kind + " 重出 " + maxAttempts + " 次仍未通过，标记失败", U.map());
                }
            }
            db.update("UPDATE outfits SET status='generated' WHERE id=?", oid);
            productIds.add(U.lng(product.get("id")));
        }
        Map<String, Object> result = U.map("accepted_generation_ids", acceptedIds, "product_ids", new ArrayList<>(productIds));
        audit.log(taskId, "image", "本批出图完成：合格 " + acceptedIds.size() + " 张", result);
        if (rules.getBool("video.auto_generate", false)) {
            for (Long pid : productIds) {
                engine.emitEvent("step", "product.images_ready", U.map("product_id", pid),
                        "img_ready:" + pid + ":" + acceptedIds.size(), 0);
            }
        }
        return result;
    }
}
