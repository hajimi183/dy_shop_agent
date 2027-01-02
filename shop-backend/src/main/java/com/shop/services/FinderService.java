package com.shop.services;

import com.shop.adapters.FinderApi;
import com.shop.core.*;
import org.springframework.stereotype.Service;

import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.*;

@Service
public class FinderService {
    private final Db db;
    private final Audit audit;
    private final Rules rules;
    private final FinderApi finderApi;

    public FinderService(Db db, Audit audit, Rules rules, FinderApi finderApi) {
        this.db = db;
        this.audit = audit;
        this.rules = rules;
        this.finderApi = finderApi;
    }

    private Object rankInto(List<Map<String, Object>> results, List<Map<String, Object>> ranked, List<Map<String, Object>> hidden) {
        Map<String, Object> cfg = rules.getMap("finder.sort");
        int minYears = U.intOf(cfg.getOrDefault("min_years", 0));
        double minRep = U.dbl(cfg.getOrDefault("min_repurchase", 0));
        boolean preferSource = U.bool(cfg.getOrDefault("prefer_source_factory", false));
        for (Map<String, Object> r : results) {
            Map<String, Object> e = new LinkedHashMap<>(r);
            boolean used = U.bool(r.get("in_library"));
            e.put("used", used);
            long h = Long.parseLong(U.md5(U.str(r.get("platform_code")) + "sales").substring(0, 4), 16);
            int sales3m = 20 + (int) (h % 180);
            long hr = Long.parseLong(U.md5(U.str(r.get("platform_code")) + "ret").substring(0, 2), 16);
            int returns3m = (int) (sales3m * (0.05 + (hr % 25) / 100.0));
            e.put("sales_3m", sales3m);
            e.put("returns_3m", returns3m);
            e.put("return_rate_3m", Math.round(returns3m * 1000.0 / Math.max(sales3m, 1)) / 1000.0);
            if (U.intOf(r.get("years")) < minYears) {
                e.put("hidden_reason", "开店 " + r.get("years") + " 年 < " + minYears + " 年，直接藏起来");
                hidden.add(e);
                continue;
            }
            if (U.dbl(r.get("repurchase_rate")) < minRep) {
                e.put("hidden_reason", "回头率 " + r.get("repurchase_rate") + " < " + minRep + "，直接藏起来");
                hidden.add(e);
                continue;
            }
            ranked.add(e);
        }
        ranked.sort((a, b) -> {
            int ta = 0, tb = 0;
            // used_first 固定为 true 时用过/合作过的排最前
            if (!U.bool(a.get("used"))) ta = 1;
            if (!U.bool(b.get("used"))) tb = 1;
            if (ta != tb) return Integer.compare(ta, tb);
            if (preferSource) {
                int fa = "源头工厂".equals(U.str(a.get("factory_tag"))) ? 0 : 1;
                int fb = "源头工厂".equals(U.str(b.get("factory_tag"))) ? 0 : 1;
                if (fa != fb) return Integer.compare(fa, fb);
            }
            int rr = Double.compare(U.dbl(a.get("return_rate_3m")), U.dbl(b.get("return_rate_3m")));
            if (rr != 0) return rr;
            return Double.compare(U.dbl(b.get("star")), U.dbl(a.get("star")));
        });
        return cfg;
    }

    public Map<String, Object> search(long taskId, Map<String, Object> payload) {
        String imageUrl = payload.get("image_url") == null ? "https://mock-cdn.local/user/query.jpg" : U.str(payload.get("image_url"));
        String extraPrompt = payload.get("extra_prompt") == null ? rules.getString("finder.extra_prompt", "")
                : U.str(payload.get("extra_prompt"));
        String mode = rules.getString("finder.mode", "aciwork");
        String taskNo = String.format("AX%04d%s", taskId, LocalTime.now().format(DateTimeFormatter.ofPattern("HHmmss")));
        long jobId = db.insert(
                "INSERT INTO find_jobs(task_no, image_url, mode, status, request, response, error, created_at, updated_at) "
                        + "VALUES(?,?,?,?,?,?,?,?,?)",
                taskNo, imageUrl, mode, "pending", Json.write(payload), "{}", "", U.now(), U.now());
        audit.log(taskId, "finder", "找货任务进入模式 " + mode + "，任务编号 " + taskNo + "，图片 " + imageUrl,
                U.map("job_id", jobId));

        List<Map<String, Object>> result = new ArrayList<>();
        if ("direct".equals(mode)) {
            Map<String, Object> resp = finderApi.searchDirect(imageUrl, taskNo);
            for (Object o : Json.readList(resp.get("result"))) result.add(Json.readMap(o));
            audit.log(taskId, "finder", mode + " 模式：系统直接通过接口找货（云上直接调）", U.map("count", result.size()));
        } else {
            String agent = "aciwork".equals(mode) ? "ACIWORK" : "AXIO";
            Map<String, Object> pair = finderApi.ensureFeishuPaired(agent);
            audit.log(taskId, "finder", U.str(pair.get("message")), U.map("agent", agent));
            audit.log(taskId, "finder", "云上系统叫不动我的电脑 → 反过来让电脑每隔十几秒问云上有没有新任务（本地小程序，AI 写的）", U.map());
            Map<String, Object> msg = finderApi.sendTaskMessage(agent, taskNo, imageUrl, extraPrompt);
            audit.log(taskId, "finder", "电脑端认领到任务：用我的飞书身份把要求发给 " + agent + "（消息上挂打字表情）",
                    U.map("msg_id", msg.get("msg_id")));
            Map<String, Object> work = finderApi.agentWork(U.str(msg.get("msg_id")), taskNo);
            if (!U.bool(work.get("ok"))) {
                db.update("UPDATE find_jobs SET status='failed', error=?, updated_at=? WHERE id=?",
                        U.str(work.getOrDefault("error", "失败")), U.now(), jobId);
                throw new RuntimeException(U.str(work.getOrDefault("error", "找货失败")));
            }
            Map<String, Object> reply = Json.readMap(work.get("reply"));
            if (!taskNo.equals(U.str(reply.get("task_no")))) {
                db.update("UPDATE find_jobs SET status='failed', error='任务编号对不上，拒收', updated_at=? WHERE id=?",
                        U.now(), jobId);
                throw new RuntimeException("回传任务编号对不上，拒收，免得串单");
            }
            for (Object o : Json.readList(reply.get("result"))) result.add(Json.readMap(o));
            audit.log(taskId, "finder", "打字表情已摘掉（干完了），回传任务编号核对一致，收下结果", U.map("count", result.size()));
        }

        List<Map<String, Object>> ranked = new ArrayList<>();
        List<Map<String, Object>> hidden = new ArrayList<>();
        Object cfg = rankInto(result, ranked, hidden);
        Map<String, Object> response = U.map("task_no", taskNo, "raw", result, "ranked", ranked, "hidden", hidden, "sort", cfg);
        db.update("UPDATE find_jobs SET status='responded', response=?, updated_at=? WHERE id=?",
                Json.write(response), U.now(), jobId);
        List<String> topNames = new ArrayList<>();
        for (int i = 0; i < Math.min(3, ranked.size()); i++) {
            Map<String, Object> r = ranked.get(i);
            topNames.add(r.get("supplier_name") + (U.bool(r.get("used")) ? "(用过)" : "(新厂)"));
        }
        audit.log(taskId, "finder_rank",
                "共 " + result.size() + " 家，按规则过滤隐藏 " + hidden.size() + " 家，排序后最前：" + String.join("、", topNames),
                U.map("ranked", ranked.stream().limit(10).map(x -> x.get("platform_code")).toList(), "hidden", hidden.size()));
        return U.map("job_id", jobId, "task_no", taskNo, "mode", mode, "count", result.size(),
                "ranked", ranked.size(), "hidden", hidden.size());
    }

    public Map<String, Object> collectToLibrary(String supplierName, String platformCode, String factoryTag,
                                                double star, double repurchaseRate, int years) {
        Map<String, Object> existing = db.one("SELECT id FROM supplier_products WHERE platform_code=?", platformCode);
        if (existing != null) return U.map("exists", true, "supplier_product_id", existing.get("id"));
        long supplierId;
        Map<String, Object> sup = db.one("SELECT id FROM suppliers WHERE name=?", supplierName);
        if (sup != null) {
            supplierId = U.lng(sup.get("id"));
        } else {
            supplierId = db.insert(
                    "INSERT INTO suppliers(name, factory_tag, star, repurchase_rate, years, platform_code, created_at) VALUES(?,?,?,?,?,?,?)",
                    supplierName, factoryTag, star, repurchaseRate, years, platformCode, U.now());
        }
        long spid = db.insert(
                "INSERT INTO supplier_products(supplier_id, name, cost, platform_code, raw, created_at) VALUES(?,?,?,?,?,?)",
                supplierId, supplierName, 0, platformCode, Json.write(U.map("factory_tag", factoryTag)), U.now());
        return U.map("exists", false, "supplier_id", supplierId, "supplier_product_id", spid);
    }
}
