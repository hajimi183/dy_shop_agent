package com.shop.services;

import com.shop.adapters.Llm;
import com.shop.adapters.PlatformApi;
import com.shop.core.*;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.*;

@Service
public class ListingService {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final Llm llm;
    private final PlatformApi platformApi;
    private final TitleService titleService;

    private static final Map<String, String> PLATFORM_OF_SHOP = Map.of(
            "抖店旗舰店", "抖店", "淘宝专卖店", "淘宝", "拼多多店", "拼多多");

    public ListingService(Db db, Audit audit, Human human, TaskEngine engine, Rules rules,
                          Llm llm, PlatformApi platformApi, TitleService titleService) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.llm = llm;
        this.platformApi = platformApi;
        this.titleService = titleService;
    }

    @PostConstruct
    public void registerResolvers() {
        human.register("listing.on_sale", this::resolveOnSale);
    }

    public String platformOf(String shop) {
        if (PLATFORM_OF_SHOP.containsKey(shop)) return PLATFORM_OF_SHOP.get(shop);
        if (shop.contains("抖")) return "抖店";
        if (shop.contains("淘")) return "淘宝";
        return "拼多多";
    }

    public Map<String, Object> priceCheck(Map<String, Object> product, double price) {
        double ratio = rules.getDouble("listing.price_floor_ratio", 1.35);
        double cost = U.dbl(product.get("cost"));
        double floor = Math.round(cost * ratio * 100.0) / 100.0;
        List<String> issues = new ArrayList<>();
        if (price < floor) {
            issues.add("合价未通过：售价 " + price + " 低于底线 " + floor + "（成本 " + cost + " × " + ratio + "）");
        }
        return U.map("passed", issues.isEmpty(), "floor", floor, "price", price, "ratio", ratio, "issues", issues);
    }

    public Map<String, Object> prepareSheet(long taskId, Map<String, Object> payload) {
        List<Long> productIds = U.ids(payload.get("product_ids"));
        List<String> shops = U.strList(payload.get("shops"));
        if (shops.isEmpty()) shops = rules.getList("listing.default_shops");
        Object priceOverride = payload.get("price");
        List<Long> sheetIds = new ArrayList<>();
        for (Long pid : productIds) {
            Map<String, Object> p = db.one("SELECT * FROM products WHERE id=?", pid);
            if (p == null) continue;
            Map<String, Object> titleRow = db.one("SELECT * FROM titles WHERE product_id=? AND active=1 ORDER BY id DESC LIMIT 1", pid);
            if (titleRow == null) {
                titleService.generateTitle(taskId, pid);
                titleRow = db.one("SELECT * FROM titles WHERE product_id=? AND active=1 ORDER BY id DESC LIMIT 1", pid);
            }
            String titleText = titleRow != null ? U.str(titleRow.get("title")) : U.str(p.get("name"));
            List<Map<String, Object>> inv = db.list("SELECT DISTINCT color, size FROM inventory WHERE product_code=?", p.get("code"));
            LinkedHashSet<String> colors = new LinkedHashSet<>();
            LinkedHashSet<String> sizes = new LinkedHashSet<>();
            for (Map<String, Object> row : inv) {
                if (row.get("color") != null) colors.add(U.str(row.get("color")));
                if (row.get("size") != null) sizes.add(U.str(row.get("size")));
            }
            List<String> images = new ArrayList<>();
            for (Map<String, Object> g : db.list("SELECT url FROM generations WHERE product_id=? AND status='accepted' ORDER BY id DESC", pid)) {
                images.add(U.str(g.get("url")));
            }
            if (images.isEmpty()) {
                for (Map<String, Object> a : db.list("SELECT url FROM product_assets WHERE product_id=?", pid)) {
                    images.add(U.str(a.get("url")));
                }
            }
            double price = priceOverride != null ? U.dbl(priceOverride) : U.dbl(p.get("price"));
            long count = U.lng(db.scalar("SELECT COUNT(*) FROM listing_sheets")) + 1;
            String sheetNo = "LS-" + LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE) + "-" + String.format("%03d", count);
            long sid = db.insert(
                    "INSERT INTO listing_sheets(sheet_no, product_id, shops, price, colors, sizes, title, images, status, created_at, updated_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    sheetNo, pid, Json.write(shops), price, Json.write(new ArrayList<>(colors)),
                    Json.write(new ArrayList<>(sizes)), titleText, Json.write(images), "ready", U.now(), U.now());
            sheetIds.add(sid);
            audit.log(taskId, "sheet", "上架单已生成：" + sheetNo + " 商品 " + p.get("code") + " → 店铺 " + shops + " 价格 " + price,
                    U.map("sheet_id", sid, "colors", colors, "sizes", sizes, "images", images.size()));
        }
        for (Long sid : sheetIds) {
            engine.emitEvent("step", "listing.sheet_ready", U.map("sheet_id", sid), "sheet_ready:" + sid, 0);
        }
        return U.map("sheet_ids", sheetIds);
    }

    public Map<String, Object> createListings(long taskId, long sheetId) {
        Map<String, Object> sheet = db.one("SELECT * FROM listing_sheets WHERE id=?", sheetId);
        if (sheet == null) throw new IllegalArgumentException("上架单不存在: " + sheetId);
        Map<String, Object> product = db.one("SELECT * FROM products WHERE id=?", U.lng(sheet.get("product_id")));
        if (product == null) throw new IllegalArgumentException("上架单对应商品不存在");
        List<String> shops = U.strList(sheet.get("shops"));
        String category = rules.getString("listing.category", "女装上衣");
        Map<String, Object> tags = Json.readMap(product.get("tags"));
        List<String> colors = U.strList(sheet.get("colors"));
        List<String> sizes = U.strList(sheet.get("sizes"));
        List<String> images = U.strList(sheet.get("images"));
        List<Long> created = new ArrayList<>();

        for (String shop : shops) {
            String platformName = platformOf(shop);
            Map<String, Object> table = db.one("SELECT * FROM mapping_tables WHERE platform=? AND category=?", platformName, category);
            List<Map<String, Object>> fields = new ArrayList<>();
            if (table != null) for (Object o : Json.readList(table.get("fields"))) fields.add(Json.readMap(o));
            Map<String, Object> existing = db.one("SELECT * FROM listings WHERE sheet_id=? AND shop=?", sheetId, shop);
            if (existing != null) {
                created.add(U.lng(existing.get("id")));
                continue;
            }
            Map<String, Object> src = new LinkedHashMap<>();
            src.put("标题", sheet.get("title"));
            src.put("类目", category);
            src.put("颜色", colors.isEmpty() ? "" : colors.get(0));
            src.put("尺码", String.join(",", sizes));
            src.put("面料", tags.getOrDefault("面料", ""));
            src.put("袖长", tags.getOrDefault("袖长", ""));
            src.put("衣长", tags.getOrDefault("衣长", ""));
            src.put("主图", images.isEmpty() ? "" : images.get(0));
            Map<String, Object> mapped = llm.mapFields(platformName, category, src, fields);
            List<String> errors = SourceService.validateMapped(mapped, fields);
            if (!errors.isEmpty()) throw new IllegalArgumentException(platformName + " 字段校验未通过：" + errors);
            mapped.put("主图", images.size() > 6 ? new ArrayList<>(images.subList(0, 6)) : images);
            mapped.put("详情图", images);

            Object beforeObj = platformApi.getProduct(platformName, shop, "probe-before-create");
            final Map<String, Object> finalMapped = mapped;
            Map<String, Object> item = (Map<String, Object>) audit.safeWrite(taskId, "平台:" + shop,
                    "上架工具建商品 " + product.get("code") + "（先放仓库不开卖）",
                    () -> beforeObj, () -> platformApi.createProduct(platformName, shop, finalMapped), null);
            String itemCode = U.str(item.get("platform_item_code"));
            Map<String, Object> verify = platformApi.getProduct(platformName, shop, itemCode);
            long lid = db.insert(
                    "INSERT INTO listings(sheet_id, platform, shop, platform_item_code, status, payload, verify_data, price_check, created_at, updated_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    sheetId, platformName, shop, itemCode, "in_warehouse", Json.write(mapped),
                    Json.write(verify == null ? U.map() : verify), "{}", U.now(), U.now());
            created.add(lid);
            audit.log(taskId, "listing", shop + " 建商品成功（仓库中，未开卖）：" + itemCode,
                    U.map("platform", platformName, "item_code", itemCode, "verify", verify));
        }

        Map<String, Object> pc = priceCheck(product, U.dbl(sheet.get("price")));
        for (Long lid : created) {
            db.update("UPDATE listings SET price_check=?, updated_at=? WHERE id=?", Json.write(pc), U.now(), lid);
        }
        db.update("UPDATE listing_sheets SET status='ready_to_sale', updated_at=? WHERE id=?", U.now(), sheetId);

        Map<String, Object> payload = U.map("sheet_id", sheetId, "sheet_no", sheet.get("sheet_no"),
                "product_code", product.get("code"), "product_name", product.get("name"),
                "title", sheet.get("title"), "price", sheet.get("price"), "cost", product.get("cost"),
                "images", images, "shops", shops, "listing_ids", created, "price_check", pc);
        human.createCardAndStop(taskId, "listing.on_sale",
                "待开售确认：" + sheet.get("sheet_no") + " " + product.get("name") + "（" + created.size() + " 家店）",
                payload, "manual", "运营");
        return payload;
    }

    private Map<String, Object> applySheetEdits(Map<String, Object> sheet, Map<String, Object> resolution) {
        List<String> sets = new ArrayList<>();
        List<Object> params = new ArrayList<>();
        if (resolution.get("title") != null && !U.str(resolution.get("title")).isEmpty()) {
            sets.add("title=?");
            params.add(U.str(resolution.get("title")));
        }
        if (resolution.get("price") != null) {
            sets.add("price=?");
            params.add(U.dbl(resolution.get("price")));
        }
        if (resolution.get("images") != null && !U.strList(resolution.get("images")).isEmpty()) {
            sets.add("images=?");
            params.add(Json.write(U.strList(resolution.get("images"))));
        }
        if (sets.isEmpty()) return sheet;
        sets.add("updated_at=?");
        params.add(U.now());
        params.add(sheet.get("id"));
        db.update("UPDATE listing_sheets SET " + String.join(", ", sets) + " WHERE id=?", params.toArray());
        return db.one("SELECT * FROM listing_sheets WHERE id=?", sheet.get("id"));
    }

    private Object resolveOnSale(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        Map<String, Object> sheet = db.one("SELECT * FROM listing_sheets WHERE id=?", U.lng(payload.get("sheet_id")));
        if (sheet == null) throw new IllegalArgumentException("上架单不存在");
        Map<String, Object> product = db.one("SELECT * FROM products WHERE id=?", U.lng(sheet.get("product_id")));
        sheet = applySheetEdits(sheet, resolution);
        if (resolution.get("title") != null || resolution.get("price") != null || resolution.get("images") != null) {
            Map<String, Object> changes = new LinkedHashMap<>();
            for (String k : List.of("title", "price", "images")) if (resolution.containsKey(k)) changes.put(k, resolution.get(k));
            audit.log(taskId, "listing_human", "运营开售前修改了上架单内容", changes);
        }

        Map<String, Object> pc = priceCheck(product, U.dbl(sheet.get("price")));
        if (!U.bool(pc.get("passed"))) {
            audit.log(taskId, "price_check", "合价拦截，开售不了", pc);
            throw new IllegalArgumentException(String.join("；", U.strList(pc.get("issues"))) + "。请调整售价后重新提交开售");
        }

        List<String> shopsFilter = U.strList(resolution.get("shops"));
        List<Map<String, Object>> rows = db.list("SELECT * FROM listings WHERE sheet_id=?", sheet.get("id"));
        List<Map<String, Object>> targets = new ArrayList<>();
        for (Map<String, Object> r : rows) {
            if (shopsFilter.isEmpty() || shopsFilter.contains(U.str(r.get("shop")))) targets.add(r);
        }
        if (targets.isEmpty()) throw new IllegalArgumentException("没有可开售的平台商品");

        List<String> onSale = new ArrayList<>();
        for (Map<String, Object> r : targets) {
            String plat = U.str(r.get("platform"));
            String shop = U.str(r.get("shop"));
            String code = U.str(r.get("platform_item_code"));
            audit.safeWrite(taskId, "平台:" + shop, "开售 " + code,
                    () -> platformApi.getProduct(plat, shop, code),
                    () -> platformApi.putOnSale(plat, shop, code),
                    w -> {
                        Map<String, Object> cur = platformApi.getProduct(plat, shop, code);
                        return cur != null && U.bool(cur.get("on_sale"));
                    });
            db.update("UPDATE listings SET status='on_sale', price_check=?, updated_at=? WHERE id=?",
                    Json.write(pc), U.now(), r.get("id"));
            audit.log(taskId, "on_sale", shop + " 已开售：" + code, U.map("sheet_no", sheet.get("sheet_no")));
            onSale.add(code);
        }
        db.update("UPDATE listing_sheets SET status='on_sale', updated_at=? WHERE id=?", U.now(), sheet.get("id"));
        db.update("UPDATE products SET status='on_sale', updated_at=? WHERE id=?", U.now(), product.get("id"));
        Map<String, Object> result = U.map("on_sale", onSale, "sheet_no", sheet.get("sheet_no"));
        engine.completeManualTask(taskId, result);
        return U.map("ok", true, "on_sale", onSale, "sheet_no", sheet.get("sheet_no"));
    }
}
