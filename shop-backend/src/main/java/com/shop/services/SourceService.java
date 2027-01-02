package com.shop.services;

import com.shop.adapters.ErpApi;
import com.shop.adapters.Llm;
import com.shop.adapters.SourceApi;
import com.shop.core.*;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Service;

import java.util.*;

@Service
public class SourceService {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final Llm llm;
    private final ErpApi erp;
    private final SourceApi sourceApi;

    public static final List<String> MATERIAL_CANON = List.of(
            "棉麻", "亚麻", "桑蚕丝", "聚酯纤维", "醋酸", "真丝", "冰丝", "棉", "麻");
    public static final List<String> COLOR_OPTIONS = List.of(
            "黑色", "白色", "灰色", "深蓝", "浅蓝", "红色", "粉色", "绿色", "黄色", "紫色", "咖色", "米白", "卡其");
    public static final List<String> SIZE_OPTIONS = List.of("S", "M", "L", "XL");

    public SourceService(Db db, Audit audit, Human human, TaskEngine engine, Rules rules,
                         Llm llm, ErpApi erp, SourceApi sourceApi) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.llm = llm;
        this.erp = erp;
        this.sourceApi = sourceApi;
    }

    @PostConstruct
    public void registerResolvers() {
        human.register("source.clean_manual", this::resolveCleanManual);
        human.register("source.map_manual", this::resolveMapManual);
    }

    private List<String> split(String raw) {
        if (raw == null) return new ArrayList<>();
        String s = raw.trim();
        if (s.isEmpty()) return new ArrayList<>();
        List<String> out = new ArrayList<>();
        for (String p : s.split("[/，,、\\s]+")) if (!p.trim().isEmpty()) out.add(p.trim());
        return out;
    }

    private Map<String, Object> cleanColor(String raw) {
        raw = raw == null ? "" : raw.trim();
        Map<String, Object> cr = rules.getMap("source.clean_rules");
        Map<String, Object> learned = Json.readMap(cr.get("learned"));
        if (learned.containsKey("color:" + raw)) {
            return U.map("value", learned.get("color:" + raw), "confident", true, "reason", "命中已学新规");
        }
        Map<String, Object> colors = Json.readMap(cr.get("colors"));
        for (Map.Entry<String, Object> e : colors.entrySet()) {
            if (raw.contains(e.getKey())) {
                return U.map("value", e.getValue(), "confident", true, "reason", "规则：" + e.getKey() + " → " + e.getValue());
            }
        }
        return llm.cleanValue("color", raw);
    }

    private Map<String, Object> cleanSizes(String raw) {
        raw = raw == null ? "" : raw.trim();
        Map<String, Object> cr = rules.getMap("source.clean_rules");
        Map<String, Object> learned = Json.readMap(cr.get("learned"));
        if (learned.containsKey("size:" + raw)) {
            return U.map("values", split(U.str(learned.get("size:" + raw))), "confident", true, "reason", "命中已学新规");
        }
        Map<String, Object> combo = Json.readMap(cr.get("size_combo"));
        for (Map.Entry<String, Object> e : combo.entrySet()) {
            if (raw.replace(" ", "").equals(e.getKey())) {
                return U.map("values", split(U.str(e.getValue())), "confident", true, "reason", "规则：" + e.getKey() + " → " + e.getValue());
            }
        }
        List<String> parts = split(raw);
        if (parts.isEmpty()) return U.map("values", parts, "confident", false, "reason", "尺码为空");
        Map<String, Object> single = Json.readMap(cr.get("size_single"));
        List<String> values = new ArrayList<>();
        for (String p : parts) {
            if (single.containsKey(p)) {
                values.add(U.str(single.get(p)));
            } else if (p.matches("[SMLX]+") && p.length() == 1) {
                values.add(p.toUpperCase());
            } else if (p.matches("[SMLX]+")) {
                for (char c : p.toUpperCase().toCharArray()) values.add(String.valueOf(c));
            } else {
                Map<String, Object> res = llm.cleanValue("size", raw);
                if (U.bool(res.get("confident"))) {
                    List<String> v = split(U.str(res.get("value")).replace(" ", ","));
                    return U.map("values", v, "confident", true, "reason", U.str(res.get("reason")));
                }
                return U.map("values", parts, "confident", false, "reason", U.str(res.get("reason")));
            }
        }
        return U.map("values", values, "confident", true, "reason", "规则拆分");
    }

    private Map<String, Object> cleanMaterial(String raw) {
        raw = raw == null ? "" : raw.trim();
        Map<String, Object> cr = rules.getMap("source.clean_rules");
        Map<String, Object> learned = Json.readMap(cr.get("learned"));
        if (learned.containsKey("material:" + raw)) {
            return U.map("value", learned.get("material:" + raw), "confident", true, "reason", "命中已学新规");
        }
        if (MATERIAL_CANON.contains(raw)) return U.map("value", raw, "confident", true, "reason", "标准叫法");
        return llm.cleanValue("material", raw);
    }

    public Map<String, Object> cleanItems(long taskId, List<Long> itemIds) {
        List<Map<String, Object>> pending = new ArrayList<>();
        for (Long iid : itemIds) {
            Map<String, Object> item = db.one("SELECT * FROM source_items WHERE id=?", iid);
            if (item == null) continue;
            Map<String, Object> raw = Json.readMap(item.get("raw"));
            Map<String, Object> cleaned = Json.readMap(item.get("cleaned"));
            cleaned.putIfAbsent("title", raw.getOrDefault("标题", ""));
            cleaned.putIfAbsent("cost", U.dbl(raw.get("进价")));
            cleaned.putIfAbsent("price", U.dbl(raw.get("建议售价")));
            cleaned.putIfAbsent("main_image", raw.getOrDefault("主图", ""));
            cleaned.putIfAbsent("description", raw.getOrDefault("描述", ""));
            cleaned.putIfAbsent("sleeve", raw.getOrDefault("袖长", ""));
            cleaned.putIfAbsent("length", raw.getOrDefault("衣长", ""));
            boolean itemPending = false;

            if (U.str(cleaned.get("color")).isEmpty()) {
                Map<String, Object> res = cleanColor(U.str(raw.get("颜色")));
                if (U.bool(res.get("confident"))) {
                    cleaned.put("color", res.get("value"));
                } else {
                    itemPending = true;
                    pending.add(U.map("item_id", iid, "field", "color", "learn_key", "color:" + U.str(raw.get("颜色")),
                            "raw", raw.get("颜色"), "reason", res.get("reason"), "options", COLOR_OPTIONS));
                }
            }
            List<String> existingSizes = U.strList(cleaned.get("sizes"));
            if (existingSizes.isEmpty()) {
                Map<String, Object> res = cleanSizes(U.str(raw.get("尺码")));
                if (U.bool(res.get("confident"))) {
                    cleaned.put("sizes", res.get("values"));
                } else {
                    itemPending = true;
                    pending.add(U.map("item_id", iid, "field", "sizes", "learn_key", "size:" + U.str(raw.get("尺码")),
                            "raw", raw.get("尺码"), "reason", res.get("reason"), "options", SIZE_OPTIONS));
                }
            }
            if (U.str(cleaned.get("material")).isEmpty()) {
                Map<String, Object> res = cleanMaterial(U.str(raw.get("面料")));
                if (U.bool(res.get("confident"))) {
                    cleaned.put("material", res.get("value"));
                } else {
                    itemPending = true;
                    pending.add(U.map("item_id", iid, "field", "material", "learn_key", "material:" + U.str(raw.get("面料")),
                            "raw", raw.get("面料"), "reason", res.get("reason"), "options", MATERIAL_CANON));
                }
            }
            db.update("UPDATE source_items SET cleaned=?, updated_at=? WHERE id=?", Json.write(cleaned), U.now(), iid);
            db.update("UPDATE source_items SET status=? WHERE id=?", itemPending ? "cleaning_manual" : "cleaned", iid);
        }
        if (!pending.isEmpty()) {
            audit.log(taskId, "clean_ai", "AI 拿不准，转人工", U.map("pending", pending));
            human.createCardAndStop(taskId, "source.clean_manual",
                    "清洗统一叫法：" + pending.size() + " 项拿不准，请确认",
                    U.map("pending", pending, "item_ids", itemIds), "manual", "运营");
        }
        for (Long iid : itemIds) {
            db.update("UPDATE source_items SET status='cleaned' WHERE id=? AND status IN ('collected','cleaning_manual')", iid);
        }
        audit.log(taskId, "clean", "清洗完成，统一成系统叫法", U.map("item_ids", itemIds));
        String key = "clean:" + joinIds(itemIds);
        engine.emitEvent("step", "source.cleaned", U.map("item_ids", itemIds), key, 0);
        return U.map("cleaned", itemIds);
    }

    public static String joinIds(List<Long> ids) {
        StringBuilder sb = new StringBuilder();
        for (Long id : ids) {
            if (sb.length() > 0) sb.append(",");
            sb.append(id);
        }
        return sb.toString();
    }

    public Map<String, Object> collect(long taskId, Map<String, Object> payload) {
        String mode = rules.getString("source.capture_mode", "auto");
        List<Map<String, Object>> items = sourceApi.fetchNewStyles(db, rules);
        List<Long> saved = new ArrayList<>();
        for (Map<String, Object> entry : items) {
            Map<String, Object> raw = Json.readMap(entry.get("raw"));
            long supplierId = U.lng(entry.get("supplier_id"));
            String method = "api";
            if ("rpa".equals(mode) || ("auto".equals(mode) && supplierId == 3)) method = "rpa";
            long iid = db.insert(
                    "INSERT INTO source_items(supplier_id, source_url, raw, cleaned, mapped, status, capture_method, note, created_at, updated_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    supplierId, entry.get("source_url"), Json.write(raw), "{}", "{}", "collected",
                    method, "", U.now(), U.now());
            saved.add(iid);
            String speed = "api".equals(method) ? "0.5 秒/条（开放接口）" : "十几秒/条（RPA 浏览器机器人）";
            audit.log(taskId, "collect", "采集 " + U.str(raw.get("标题")) + " 方式=" + method + " " + speed,
                    U.map("source_item_id", iid));
            final Map<String, Object> rawRef = raw;
            final String methodRef = method;
            audit.safeWrite(taskId, "货源平台", "读取厂家页面 " + entry.get("source_url"),
                    () -> U.map("exists", false), () -> U.map("raw", rawRef, "method", methodRef),
                    w -> rawRef.get("标题") != null);
        }
        if (!saved.isEmpty()) {
            engine.emitEvent("step", "source.collected", U.map("item_ids", saved),
                    "collected:" + joinIds(saved), 0);
        }
        return U.map("saved", saved, "count", saved.size());
    }

    public static List<String> validateMapped(Map<String, Object> mapped, List<Map<String, Object>> fields) {
        List<String> errors = new ArrayList<>();
        for (Map<String, Object> f : fields) {
            String name = U.str(f.get("name"));
            Object valObj = mapped.get(name);
            String val = U.str(valObj);
            if (U.bool(f.get("required")) && val.trim().isEmpty()) {
                errors.add("必填字段缺失：" + name);
                continue;
            }
            if (val.trim().isEmpty()) continue;
            List<String> options = U.strList(f.get("options"));
            if (!options.isEmpty()) {
                if (U.bool(f.get("multi"))) {
                    List<String> parts = splitStatic(val);
                    List<String> bad = new ArrayList<>();
                    for (String p : parts) if (!options.contains(p)) bad.add(p);
                    if (!bad.isEmpty()) errors.add(name + "=" + val + " 含非法选项 " + bad);
                } else if (!options.contains(val)) {
                    errors.add(name + "=" + val + " 不在可选范围 " + options);
                }
            }
        }
        return errors;
    }

    private static List<String> splitStatic(String raw) {
        List<String> out = new ArrayList<>();
        if (raw == null) return out;
        for (String p : raw.trim().split("[/，,、\\s]+")) if (!p.trim().isEmpty()) out.add(p.trim());
        return out;
    }

    public Map<String, Object> mapItems(long taskId, List<Long> itemIds) {
        String platformName = "抖店";
        String category = rules.getString("listing.category", "女装上衣");
        Map<String, Object> table = db.one("SELECT * FROM mapping_tables WHERE platform=? AND category=?", platformName, category);
        List<Map<String, Object>> fields = new ArrayList<>();
        if (table != null) for (Object o : Json.readList(table.get("fields"))) fields.add(Json.readMap(o));
        Map<String, Object> locks = rules.getMap("source.mapping_locks");
        int retries = rules.getInt("source.map_retry", 2);
        List<Map<String, Object>> pending = new ArrayList<>();

        for (Long iid : itemIds) {
            Map<String, Object> item = db.one("SELECT * FROM source_items WHERE id=?", iid);
            if (item == null) continue;
            Map<String, Object> cleaned = Json.readMap(item.get("cleaned"));
            Map<String, Object> src = new LinkedHashMap<>();
            src.put("标题", cleaned.getOrDefault("title", ""));
            src.put("类目", category);
            src.put("颜色", cleaned.getOrDefault("color", ""));
            src.put("尺码", String.join(",", U.strList(cleaned.get("sizes"))));
            src.put("面料", cleaned.getOrDefault("material", ""));
            src.put("袖长", cleaned.getOrDefault("sleeve", ""));
            src.put("衣长", cleaned.getOrDefault("length", ""));
            src.put("主图", cleaned.getOrDefault("main_image", ""));
            String srcSig = Json.write(src);
            String lockPrefix = platformName + ":" + category + ":";
            Map<String, Object> mapped = new LinkedHashMap<>();
            List<String> errors = new ArrayList<>();
            for (int attempt = 0; attempt <= retries; attempt++) {
                mapped = llm.mapFields(platformName, category, src, fields);
                for (Map<String, Object> f : fields) {
                    String lk = lockPrefix + U.str(f.get("name")) + ":" + srcSig;
                    if (locks.containsKey(lk)) mapped.put(U.str(f.get("name")), locks.get(lk));
                }
                errors = validateMapped(mapped, fields);
                audit.log(taskId, "map", "字段映射第 " + (attempt + 1) + " 次校验，错误 " + errors.size() + " 个",
                        U.map("source_item_id", iid, "mapped", mapped, "errors", errors));
                if (errors.isEmpty()) break;
            }
            if (!errors.isEmpty()) {
                db.update("UPDATE source_items SET mapped=?, status='mapping_manual', note=?, updated_at=? WHERE id=?",
                        Json.write(mapped), String.join("；", errors), U.now(), iid);
                pending.add(U.map("item_id", iid, "mapped", mapped, "errors", errors, "src", src,
                        "title", U.str(cleaned.get("title"))));
            } else {
                db.update("UPDATE source_items SET mapped=?, status='mapped', note='', updated_at=? WHERE id=?",
                        Json.write(mapped), U.now(), iid);
            }
        }
        if (!pending.isEmpty()) {
            human.createCardAndStop(taskId, "source.map_manual",
                    "字段映射校验未通过：" + pending.size() + " 个商品需人工修正",
                    U.map("pending", pending, "item_ids", itemIds, "platform", platformName, "category", category),
                    "manual", "运营");
        }
        audit.log(taskId, "map", "字段映射与校验通过", U.map("item_ids", itemIds));
        engine.emitEvent("step", "source.mapped", U.map("item_ids", itemIds),
                "mapped:" + joinIds(itemIds), 0);
        return U.map("mapped", itemIds);
    }

    public Map<String, Object> erpCreate(long taskId, List<Long> itemIds) {
        List<Long> createdProducts = new ArrayList<>();
        for (Long iid : itemIds) {
            Map<String, Object> item = db.one("SELECT * FROM source_items WHERE id=?", iid);
            if (item == null || !"mapped".equals(U.str(item.get("status")))) continue;
            Map<String, Object> mapped = Json.readMap(item.get("mapped"));
            Map<String, Object> cleaned = Json.readMap(item.get("cleaned"));
            String code = "WY-" + (2500 + iid);
            Map<String, Object> payload = U.map("code", code, "title", mapped.getOrDefault("title", ""),
                    "cost", cleaned.get("cost"), "supplier_id", item.get("supplier_id"));
            Object res = audit.safeWrite(taskId, "ERP", "建商品资料 " + code,
                    () -> erp.getProduct(code), () -> erp.createProduct(payload),
                    w -> erp.getProduct(code));
            Map<String, Object> existing = db.one("SELECT id FROM products WHERE code=?", code);
            long productId;
            if (existing != null) {
                productId = U.lng(existing.get("id"));
            } else {
                String description = U.str(cleaned.get("description"));
                String promptNotes = description.contains("扣子") ? "重点还原扣子的数量和间距" : "";
                productId = db.insert(
                        "INSERT INTO products(code, name, category, supplier_id, cost, price, description, tags, prompt_notes, season, status, video_url, created_at, updated_at) "
                                + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        code, cleaned.getOrDefault("title", mapped.get("title")), rules.getString("listing.category", "女装上衣"),
                        item.get("supplier_id"), U.dbl(cleaned.get("cost")), U.dbl(cleaned.get("price")),
                        description, "{}", promptNotes, "春夏", "draft", "", U.now(), U.now());
                String mainImage = U.str(cleaned.get("main_image"));
                db.insert("INSERT INTO product_assets(product_id, kind, url, requirement) VALUES(?,?,?,?)",
                        productId, "front", mainImage, "");
                if (!promptNotes.isEmpty()) {
                    db.insert("INSERT INTO product_assets(product_id, kind, url, requirement) VALUES(?,?,?,?)",
                            productId, "detail", mainImage + "-detail", "扣子特写：" + promptNotes);
                }
                String color = U.str(cleaned.get("color"));
                List<String> sizes = U.strList(cleaned.get("sizes"));
                if (color.isEmpty()) color = "黑色";
                if (sizes.isEmpty()) sizes = List.of("M");
                for (String size : sizes) {
                    String sku = code + "-" + color + "-" + size;
                    if (db.one("SELECT id FROM inventory WHERE sku=?", sku) == null) {
                        db.insert("INSERT INTO inventory(sku, product_code, color, size, warehouse_qty, defective, supplier_id, supplier_sku, in_transit, in_transit_eta, last_sale_date, updated_at) "
                                        + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                sku, code, color, size, 0, 0, item.get("supplier_id"),
                                item.get("supplier_id") + "-" + code, 0, "", "", U.now());
                    }
                }
            }
            db.update("UPDATE source_items SET status='erp_created', note=?, updated_at=? WHERE id=?",
                    "ERP编码 " + code, U.now(), iid);
            audit.log(taskId, "erp", "ERP 商品资料已建：" + code, U.map("erp", res, "product_id", productId));
            createdProducts.add(productId);
        }
        for (Long pid : createdProducts) {
            engine.emitEvent("step", "source.erp_created", U.map("product_id", pid), "erp_created:" + pid, 0);
        }
        return U.map("product_ids", createdProducts);
    }

    private Object resolveCleanManual(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        Map<String, Object> answers = Json.readMap(resolution.get("answers"));
        Map<String, Object> cr = rules.getMap("source.clean_rules");
        Map<String, Object> learned = Json.readMap(cr.get("learned"));
        cr.put("learned", learned);
        List<String> notes = new ArrayList<>();
        for (Object po : Json.readList(payload.get("pending"))) {
            Map<String, Object> p = Json.readMap(po);
            String key = U.str(p.get("item_id")) + ":" + U.str(p.get("field"));
            Object value = answers.get(key);
            if (value == null || U.str(value).isEmpty()) value = p.get("raw");
            learned.put(U.str(p.get("learn_key")), value);
            notes.add(U.str(p.get("learn_key")) + "→" + value);
            Map<String, Object> item = db.one("SELECT * FROM source_items WHERE id=?", U.lng(p.get("item_id")));
            Map<String, Object> cleaned = item == null ? new LinkedHashMap<>() : Json.readMap(item.get("cleaned"));
            if ("sizes".equals(U.str(p.get("field")))) {
                cleaned.put("sizes", split(U.str(value)));
            } else {
                cleaned.put(U.str(p.get("field")), value);
            }
            db.update("UPDATE source_items SET cleaned=?, updated_at=? WHERE id=?",
                    Json.write(cleaned), U.now(), U.lng(p.get("item_id")));
            audit.log(taskId, "clean_human", "人工确认 " + p.get("raw") + " → " + value + "，已沉淀为新规",
                    U.map("learn_key", p.get("learn_key"), "value", value));
        }
        rules.set("source.clean_rules", cr, "human");
        human.addMemory("清洗新规：" + String.join("，", notes),
                "人定过一次就变成新规，下次 AI 直接照规则清洗", List.of("货源清洗"), "运营");
        Object result = cleanItems(taskId, U.ids(payload.get("item_ids")));
        engine.completeManualTask(taskId, result);
        return U.map("ok", true, "result", result);
    }

    private Object resolveMapManual(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        Map<String, Object> fixes = Json.readMap(resolution.get("fixes"));
        Map<String, Object> locks = rules.getMap("source.mapping_locks");
        String platformName = U.str(payload.getOrDefault("platform", "抖店"));
        String category = U.str(payload.getOrDefault("category", "女装上衣"));
        for (Object po : Json.readList(payload.get("pending"))) {
            Map<String, Object> p = Json.readMap(po);
            String iid = U.str(p.get("item_id"));
            Object fixObj = fixes.get(iid);
            if (fixObj == null) fixObj = fixes.get(p.get("item_id"));
            Map<String, Object> fix = Json.readMap(fixObj);
            Map<String, Object> mapped = new LinkedHashMap<>(Json.readMap(p.get("mapped")));
            String srcSig = Json.write(Json.readMap(p.get("src")));
            for (Map.Entry<String, Object> e : fix.entrySet()) {
                if (e.getValue() == null) continue;
                mapped.put(e.getKey(), e.getValue());
                locks.put(platformName + ":" + category + ":" + e.getKey() + ":" + srcSig, e.getValue());
            }
            db.update("UPDATE source_items SET mapped=?, status='mapped', note='人工修正并锁定', updated_at=? WHERE id=?",
                    Json.write(mapped), U.now(), p.get("item_id"));
            audit.log(taskId, "map_human", "人工修正 " + U.str(p.get("title")) + " 的映射：" + fix + "，并锁定该值",
                    U.map("mapped", mapped));
        }
        rules.set("source.mapping_locks", locks, "human");
        human.addMemory("人工映射修正已锁定", platformName + "/" + category + " 的人工修正值已锁住，模型不带动",
                List.of("货源映射"), "运营");
        List<Long> itemIds = U.ids(payload.get("item_ids"));
        Map<String, Object> result = U.map("mapped", itemIds, "manual_fixed", true);
        engine.completeManualTask(taskId, result);
        engine.emitEvent("step", "source.mapped", U.map("item_ids", itemIds),
                "mapped:" + joinIds(itemIds), 0);
        return U.map("ok", true, "result", result);
    }
}
