package com.shop.services;

import com.shop.adapters.AdapterException;
import com.shop.adapters.Llm;
import com.shop.adapters.VideoGen;
import com.shop.core.*;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Service
public class VideoService {
    private final Db db;
    private final Audit audit;
    private final Rules rules;
    private final Llm llm;
    private final VideoGen videoGen;

    public VideoService(Db db, Audit audit, Rules rules, Llm llm, VideoGen videoGen) {
        this.db = db;
        this.audit = audit;
        this.rules = rules;
        this.llm = llm;
        this.videoGen = videoGen;
    }

    private String actionType(String action) {
        for (String k : List.of("拧", "瑜伽", "普拉提")) {
            if (action.contains(k)) return "twist";
        }
        return "standing";
    }

    public Map<String, Object> generate(long taskId, Map<String, Object> payload) {
        long productId = U.lng(payload.get("product_id"));
        Map<String, Object> p = db.one("SELECT * FROM products WHERE id=?", productId);
        if (p == null) throw new IllegalArgumentException("商品不存在: " + productId);
        int maxImages = rules.getInt("video.max_images", 3);
        List<String> images = U.strList(payload.get("images"));
        if (images.isEmpty()) {
            for (Map<String, Object> g : db.list(
                    "SELECT url FROM generations WHERE product_id=? AND status='accepted' ORDER BY id DESC LIMIT ?",
                    productId, maxImages)) {
                images.add(U.str(g.get("url")));
            }
        }
        if (images.size() > maxImages) images = new ArrayList<>(images.subList(0, maxImages));
        if (images.isEmpty()) throw new IllegalArgumentException("没有可用的商品图，请先出图");

        String action = payload.get("action") == null ? "站着转身" : U.str(payload.get("action"));
        String actionType = payload.get("action_type") == null ? actionType(action) : U.str(payload.get("action_type"));
        Map<String, Object> modelMap = rules.getMap("video.model_by_action");
        String modelTier = U.str(modelMap.getOrDefault(actionType, "cheap"));
        String prompt = llm.videoPrompt(rules.getString("video.prompt_template", "{action}"), action);
        List<String> providers = rules.getList("video.providers");
        if (providers.isEmpty()) providers = List.of("jimeng", "volc");

        long vid = db.insert(
                "INSERT INTO videos(product_id, images, prompt, action, action_type, model, provider, status, url, error, created_at, updated_at) "
                        + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                productId, Json.write(images), prompt, action, actionType, modelTier, "", "generating", "", "", U.now(), U.now());
        audit.log(taskId, "video", p.get("code") + " 运营勾图 " + images.size()
                        + " 张 → 提示词按模板写好（锁住衣服和人 + 不许扭曲清单），动作「" + action + "」→ 用 " + modelTier + " 模型",
                U.map("video_id", vid, "prompt", prompt, "action_type", actionType));

        String lastError = "";
        for (String provider : providers) {
            try {
                Map<String, Object> res = videoGen.generate(provider, modelTier, prompt, images);
                db.update("UPDATE videos SET provider=?, url=?, status='attached', error='', updated_at=? WHERE id=?",
                        provider, res.get("url"), U.now(), vid);
                db.update("UPDATE products SET video_url=?, updated_at=? WHERE id=?", res.get("url"), U.now(), productId);
                audit.log(taskId, "video", provider + " 升一段成功（10 秒），拼接配乐后自动挂到商品主图视频：" + res.get("url"),
                        U.map("provider", provider, "url", res.get("url"), "duration", res.get("duration")));
                return U.map("video_id", vid, "url", res.get("url"), "provider", provider,
                        "model", modelTier, "images", images.size());
            } catch (AdapterException exc) {
                lastError = exc.getMessage();
                db.update("UPDATE videos SET error=?, updated_at=? WHERE id=?", lastError, U.now(), vid);
                audit.log(taskId, "video_fallback", provider + " 不可用：" + exc.getMessage() + "，自动换下一家接着升",
                        U.map("provider", provider));
            }
        }
        db.update("UPDATE videos SET status='failed', error=?, updated_at=? WHERE id=?", lastError, U.now(), vid);
        throw new RuntimeException("所有视频供应商都不可用：" + lastError);
    }
}
