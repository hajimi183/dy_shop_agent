package com.shop.services;

import com.shop.adapters.PlatformApi;
import com.shop.core.*;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;

import java.util.*;

@Component
public class SeedService implements ApplicationRunner {
    private final Db db;
    private final Rules rules;
    private final PlatformApi platformApi;
    private final TitleService titleService;

    public SeedService(Db db, Rules rules, PlatformApi platformApi, TitleService titleService) {
        this.db = db;
        this.rules = rules;
        this.platformApi = platformApi;
        this.titleService = titleService;
    }

    @Override
    public void run(ApplicationArguments args) {
        rules.ensureDefaults();
        if (U.lng(db.scalar("SELECT COUNT(*) FROM products")) > 0) return;
        seedVocab();
        seedSuppliers();
        seedModels();
        seedProducts();
        seedInventoryAndOrders();
        seedMappingTables();
        seedSales();
        seedTerms();
        seedMemoryAndStaff();
        seedSchedules();
        seedGenerations();
    }

    private void seedVocab() {
        Object[][] rows = {
                {"面料", List.of("棉", "麻", "棉麻", "亚麻", "桑蚕丝", "聚酯纤维", "醋酸", "冰丝")},
                {"版型", List.of("紧身", "修身", "宽松")},
                {"衣长", List.of("短款", "及腰", "常规", "中长款", "长款")},
                {"领型", List.of("圆领", "V领", "翻领", "立领", "方领")},
                {"袖长", List.of("无袖", "短袖", "长袖")},
                {"姿势", List.of("站着", "坐着", "行走", "侧身")},
                {"场景", List.of("书房", "街拍", "咖啡馆", "纯色背景", "户外")},
                {"身材", List.of("高挑", "匀称", "微胖", "娇小")},
        };
        for (Object[] r : rows) {
            db.insert("INSERT INTO vocab(dimension, words) VALUES(?,?)", r[0], Json.write(r[1]));
        }
    }

    private void seedSuppliers() {
        Object[][] suppliers = {
                {"杭州棉语服饰", "源头工厂", 4.8, 0.42, 6, "SP-A101"},
                {"广州优衣供应链", "贸易商", 4.5, 0.28, 3, "SP-B202"},
                {"义乌小商品厂", "源头工厂", 4.1, 0.11, 2, "SP-C303"},
                {"苏州丝绸坊", "源头工厂", 4.9, 0.51, 9, "SP-D404"},
                {"东莞潮流制衣", "贸易商", 3.9, 0.18, 1, "SP-E505"},
        };
        for (Object[] s : suppliers) {
            db.insert("INSERT INTO suppliers(name, factory_tag, star, repurchase_rate, years, platform_code, created_at) VALUES(?,?,?,?,?,?,?)",
                    s[0], s[1], s[2], s[3], s[4], s[5], U.now());
        }
        Object[][] sp = {
                {1, "棉麻宽松衬衫女", 68, "SP-A101"}, {1, "亚麻衬衫女长袖", 66, "SP-A102"},
                {2, "无袖亚麻背心", 39, "SP-B201"}, {2, "针织开衫女宽松", 52, "SP-B202"},
                {3, "棉质短袖T恤", 25, "SP-C301"}, {3, "宽松衬衫女", 33, "SP-C302"},
                {4, "真丝翻领衬衫", 128, "SP-D401"}, {4, "桑蚕丝上衣", 158, "SP-D402"},
                {5, "针织开衫女", 46, "SP-E501"}, {5, "短袖T恤女", 27, "SP-E502"},
        };
        for (Object[] r : sp) {
            db.insert("INSERT INTO supplier_products(supplier_id, name, cost, platform_code, raw, created_at) VALUES(?,?,?,?,?,?)",
                    r[0], r[1], r[2], r[3], "{}", U.now());
        }
    }

    private void seedModels() {
        Object[][] models = {
                {"林晓", "站着", "纯色背景", "高挑", List.of("宽松", "棉麻", "日常")},
                {"阿May", "坐着", "书房", "匀称", List.of("宽松", "棉麻", "文艺")},
                {"苏苏", "站着", "街拍", "高挑", List.of("修身", "通勤", "春夏")},
                {"可可", "行走", "咖啡馆", "娇小", List.of("文艺", "日常")},
                {"小北", "侧身", "纯色背景", "微胖", List.of("百搭", "遮肉")},
                {"安娜", "坐着", "咖啡馆", "匀称", List.of("气质", "春夏")},
        };
        int i = 1;
        for (Object[] m : models) {
            db.insert("INSERT INTO models(name, pose, scene, body, tags, image_url, active) VALUES(?,?,?,?,?,?,?)",
                    m[0], m[1], m[2], m[3], Json.write(m[4]), "https://mock-cdn.local/models/m" + i + ".jpg", 1);
            i++;
        }
    }

    private long insertProduct(String code, String name, long supplierId, double cost, double price,
                               String description, String promptNotes, Map<String, Object> tags, String status) {
        long pid = db.insert(
                "INSERT INTO products(code, name, category, supplier_id, cost, price, description, tags, prompt_notes, season, status, video_url, created_at, updated_at) "
                        + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                code, name, "女装上衣", supplierId, cost, price, description, Json.write(tags), promptNotes, "春夏", status, "", U.now(), U.now());
        db.insert("INSERT INTO product_assets(product_id, kind, url, requirement) VALUES(?,?,?,?)",
                pid, "front", "https://mock-cdn.local/base/" + code + "-front.jpg", "");
        db.insert("INSERT INTO product_assets(product_id, kind, url, requirement) VALUES(?,?,?,?)",
                pid, "back", "https://mock-cdn.local/base/" + code + "-back.jpg", "");
        if (!promptNotes.isEmpty()) {
            db.insert("INSERT INTO product_assets(product_id, kind, url, requirement) VALUES(?,?,?,?)",
                    pid, "detail", "https://mock-cdn.local/base/" + code + "-detail.jpg", promptNotes);
        }
        return pid;
    }

    private void seedProducts() {
        insertProduct("WY-2401", "棉麻宽松衬衫", 1, 68, 129,
                "上衣棉麻哑光，衣长及腰，宽松版型，圆领，单排扣5颗", "重点还原扣子的数量和间距",
                U.map("面料", "棉麻", "版型", "宽松", "衣长", "常规", "领型", "圆领", "袖长", "长袖"), "archived");
        insertProduct("WY-2402", "无袖亚麻背心", 2, 39, 79,
                "无袖亚麻背心，宽松版型，V领，常规衣长", "",
                U.map("面料", "亚麻", "版型", "宽松", "衣长", "常规", "领型", "V领", "袖长", "无袖"), "archived");
        insertProduct("WY-2403", "真丝翻领衬衫", 4, 128, 259,
                "真丝面料，翻领设计，常规衣长，宽松版型", "",
                U.map("面料", "桑蚕丝", "版型", "宽松", "衣长", "常规", "领型", "翻领", "袖长", "长袖"), "archived");
        insertProduct("WY-2404", "针织开衫", 2, 55, 109,
                "聚酯纤维针织开衫，修身版型，中长款，立领", "",
                U.map("面料", "聚酯纤维", "版型", "修身", "衣长", "中长款", "领型", "立领", "袖长", "长袖"), "archived");
        insertProduct("WY-2405", "棉质短袖T恤", 1, 25, 59,
                "纯棉短袖T恤，宽松版型，圆领，短款", "",
                U.map("面料", "棉", "版型", "宽松", "衣长", "短款", "领型", "圆领", "袖长", "短袖"), "archived");
    }

    private void inv(String sku, String code, String color, String size, int qty, int defective,
                     long supplierId, int transit, String eta, String lastSale) {
        db.insert("INSERT INTO inventory(sku, product_code, color, size, warehouse_qty, defective, supplier_id, supplier_sku, in_transit, in_transit_eta, last_sale_date, updated_at) "
                        + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                sku, code, color, size, qty, defective, supplierId, supplierId + "-" + code, transit, eta, lastSale, U.now());
    }

    private void seedInventoryAndOrders() {
        String today = U.today();
        String longAgo = U.dateMinusDays(60);
        // WY-2401
        inv("WY-2401-深蓝-S", "WY-2401", "深蓝", "S", 20, 0, 1, 0, "", today);
        inv("WY-2401-深蓝-M", "WY-2401", "深蓝", "M", 15, 0, 1, 0, "", today);
        inv("WY-2401-深蓝-L", "WY-2401", "深蓝", "L", 0, 0, 1, 10, U.datePlusDays(2), today);
        inv("WY-2401-米白-M", "WY-2401", "米白", "M", 30, 0, 1, 0, "", today);
        // WY-2402
        inv("WY-2402-黑色-S", "WY-2402", "黑色", "S", 12, 0, 2, 0, "", today);
        inv("WY-2402-黑色-M", "WY-2402", "黑色", "M", 0, 0, 2, 10, U.datePlusDays(2), today);
        // WY-2403
        inv("WY-2403-米白-M", "WY-2403", "米白", "M", 0, 0, 4, 0, "", today);
        inv("WY-2403-米白-L", "WY-2403", "米白", "L", 0, 0, 4, 0, "", today);
        // WY-2404 高退货率 + 滞销/残次
        inv("WY-2404-咖色-M", "WY-2404", "咖色", "M", 1, 0, 2, 0, "", longAgo);
        inv("WY-2404-咖色-L", "WY-2404", "咖色", "L", 4, 1, 2, 0, "", longAgo);
        inv("WY-2404-咖色-XL", "WY-2404", "咖色", "XL", 10, 0, 2, 0, "", today);
        // WY-2405
        inv("WY-2405-白色-S", "WY-2405", "白色", "S", 2, 0, 1, 0, "", U.dateMinusDays(20));
        inv("WY-2405-白色-M", "WY-2405", "白色", "M", 0, 0, 1, 0, "", today);
        inv("WY-2405-黑色-M", "WY-2405", "黑色", "M", 0, 0, 1, 0, "", today);
        inv("WY-2405-黑色-S", "WY-2405", "黑色", "S", 18, 0, 1, 0, "", today);

        // 历史采购单（退货时对原始采购单用）
        db.insert("INSERT INTO purchase_orders(po_no, supplier_id, items, total_cost, status, created_at) VALUES(?,?,?,?,?,?)",
                "PO-20261220-001", 1,
                Json.write(List.of(
                        U.map("sku", "WY-2401-深蓝-S", "product_code", "WY-2401", "qty", 30, "cost", 68),
                        U.map("sku", "WY-2401-米白-M", "product_code", "WY-2401", "qty", 40, "cost", 68),
                        U.map("sku", "WY-2405-白色-S", "product_code", "WY-2405", "qty", 20, "cost", 25))),
                4760.0, "created", U.now());
        db.insert("INSERT INTO purchase_orders(po_no, supplier_id, items, total_cost, status, created_at) VALUES(?,?,?,?,?,?)",
                "PO-20261220-002", 2,
                Json.write(List.of(
                        U.map("sku", "WY-2404-咖色-M", "product_code", "WY-2404", "qty", 10, "cost", 55),
                        U.map("sku", "WY-2404-咖色-L", "product_code", "WY-2404", "qty", 10, "cost", 55),
                        U.map("sku", "WY-2402-黑色-S", "product_code", "WY-2402", "qty", 20, "cost", 39))),
                2000.0, "created", U.now());

        // 订单
        order("SO-1001", "抖店", "抖店旗舰店",
                List.of(U.map("sku", "WY-2401-深蓝-M", "product_code", "WY-2401", "color", "深蓝", "size", "M", "qty", 1)),
                "", 0, 0);
        order("SO-1002", "淘宝", "淘宝专卖店",
                List.of(U.map("sku", "WY-2403-米白-M", "product_code", "WY-2403", "color", "米白", "size", "M", "qty", 2)),
                "", 0, 0);
        order("SO-1003", "抖店", "抖店旗舰店",
                List.of(U.map("sku", "WY-2401-深蓝-M", "product_code", "WY-2401", "color", "深蓝", "size", "M", "qty", 1)),
                "请尽快发货，改地址到公司", 0, 1);
        order("SO-1004", "拼多多", "拼多多店",
                List.of(U.map("sku", "WY-2401-深蓝-M", "product_code", "WY-2401", "color", "深蓝", "size", "M", "qty", 1),
                        U.map("sku", "WY-2405-黑色-M", "product_code", "WY-2405", "color", "黑色", "size", "M", "qty", 1)),
                "", 0, 0);
        order("SO-1005", "抖店", "抖店旗舰店",
                List.of(U.map("sku", "WY-2402-黑色-M", "product_code", "WY-2402", "color", "黑色", "size", "M", "qty", 3)),
                "", 0, 0);
    }

    private void order(String no, String platform, String shop, List<Map<String, Object>> items,
                       String buyerNote, int refundFlag, int addrChanged) {
        db.insert("INSERT INTO orders(order_no, platform, shop, items, buyer_note, refund_flag, address_changed, status, decision, detail, human_touched, expected_arrival, created_at, updated_at) "
                        + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                no, platform, shop, Json.write(items), buyerNote, refundFlag, addrChanged, "new", "", "{}", 0, "", U.now(), U.now());
    }

    private void seedMappingTables() {
        List<Map<String, Object>> fields = List.of(
                U.map("name", "title", "required", true),
                U.map("name", "category", "required", true, "options", List.of("女装上衣")),
                U.map("name", "color", "required", true, "options", List.of("黑色", "白色", "灰色", "深蓝", "浅蓝", "红色", "粉色", "绿色", "黄色", "紫色", "咖色", "米白", "卡其")),
                U.map("name", "size", "required", true, "options", List.of("S", "M", "L", "XL"), "multi", true),
                U.map("name", "material", "required", true, "options", List.of("棉", "麻", "棉麻", "亚麻", "桑蚕丝", "真丝", "聚酯纤维", "醋酸", "冰丝")),
                U.map("name", "sleeve", "required", true, "options", List.of("无袖", "短袖", "长袖", "七分袖")),
                U.map("name", "length", "required", true, "options", List.of("短款", "常规", "中长款", "长款", "及腰")),
                U.map("name", "main_image", "required", true));
        for (String p : List.of("抖店", "淘宝", "拼多多")) {
            db.insert("INSERT INTO mapping_tables(platform, category, fields) VALUES(?,?,?)",
                    p, "女装上衣", Json.write(fields));
        }
    }

    private void seedSales() {
        List<String> shops = rules.getList("report.shops");
        List<Map<String, Object>> products = db.list("SELECT * FROM products");
        for (int d = 20; d >= 0; d--) {
            String date = U.dateMinusDays(d);
            for (Map<String, Object> r : platformApi.fetchSales(date, shops, products)) {
                db.insert("INSERT INTO sales_daily(sale_date, platform, shop, operator, product_code, sales_qty, sales_amount, return_qty, refund_amount, ad_spend, cost, conversion_rate) "
                                + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        r.get("date"), r.get("platform"), r.get("shop"), r.get("operator"), r.get("product_code"),
                        r.get("sales_qty"), r.get("sales_amount"), r.get("return_qty"), r.get("refund_amount"),
                        r.get("ad_spend"), r.get("cost"), r.get("conversion_rate"));
            }
        }
    }

    private void seedTerms() {
        String week = titleService.currentWeek();
        for (Map<String, Object> r : platformApi.fetchSearchTerms(week)) {
            db.insert("INSERT INTO title_terms(term, popularity, conversion, competition, week, created_at) VALUES(?,?,?,?,?,?)",
                    r.get("term"), r.get("popularity"), r.get("conversion"), r.get("competition"), week, U.now());
        }
    }

    private void seedMemoryAndStaff() {
        db.insert("INSERT INTO memory(title, content, tags, created_by, created_at) VALUES(?,?,?,?,?)",
                "开售合价底线", "售价必须 ≥ 成本 × 1.35，低于底线开售不了", Json.write(List.of("上架", "合价")), "老板", U.now());
        db.insert("INSERT INTO memory(title, content, tags, created_by, created_at) VALUES(?,?,?,?,?)",
                "审单拆单口径", "一单最多拆给 2 家厂家；退款/留言/改地址的单子一单不碰，直接转人工", Json.write(List.of("审单")), "老板", U.now());
        db.insert("INSERT INTO memory(title, content, tags, created_by, created_at) VALUES(?,?,?,?,?)",
                "找货优先口径", "用过/合作过的厂家排最前，同层优先源头工厂，开店不满 2 年不看", Json.write(List.of("找货")), "老板", U.now());
        db.insert("INSERT INTO memory(title, content, tags, created_by, created_at) VALUES(?,?,?,?,?)",
                "转人工只留两类", "要有人负责的关键决策、暂时只有人能做的协调；其余一律自动化", Json.write(List.of("总纲")), "老板", U.now());

        db.insert("INSERT INTO employees(name, role, whitelist_shops, spend_limit, enabled) VALUES(?,?,?,?,?)",
                "运营AI员工", "运营", Json.write(List.of("抖店旗舰店", "淘宝专卖店")), 500.0, 1);
    }

    private void seedSchedules() {
        String now = U.now();
        Object[][] rows = {
                {"每天早上7点看重点厂家新款", "supplier.new_style", "daily", 86400, "07:00", 0},
                {"每天9点汇总各店经营数据", "sales.collect", "daily", 86400, "09:00", 0},
                {"每周一采集相关搜索词", "terms.collect", "weekly", 604800, "08:00", 0},
                {"每周一退货扫描", "return.scan", "weekly", 604800, "09:00", 0},
                {"每天10点补货扫描", "purchase.scan", "daily", 86400, "10:00", 0},
                {"每2小时巡检", "ai.inspect.run", "interval", 7200, "09:00", 0},
                {"AI员工每天9点开班", "ai.shift.run", "daily", 86400, "09:00", 0},
        };
        for (Object[] r : rows) {
            db.insert("INSERT INTO schedules(name, event_type, payload, mode, interval_seconds, at_time, weekday, last_run, enabled) VALUES(?,?,?,?,?,?,?,?,?)",
                    r[0], r[1], "{}", r[2], r[3], r[4], r[5], now, 1);
        }
    }

    private void seedGenerations() {
        // 给 WY-2401 预置一套已通过的商品图，方便直接演示主图视频/上架
        Map<String, Object> p = db.one("SELECT * FROM products WHERE code='WY-2401'");
        if (p == null) return;
        Map<String, Object> outfit = db.one("SELECT * FROM outfits WHERE product_id=? LIMIT 1", p.get("id"));
        long outfitId = 0;
        long modelId = U.lng(db.scalar("SELECT id FROM models ORDER BY id LIMIT 1"));
        if (outfit == null) {
            outfitId = db.insert("INSERT INTO outfits(product_id, model_id, score, reason, metrics, status, created_at) VALUES(?,?,?,?,?,?,?)",
                    p.get("id"), modelId, 3, "预置搭配：宽松棉麻 + 书房场景", Json.write(U.map("sales_28d", 100, "return_rate", 0.1)), "generated", U.now());
        } else {
            outfitId = U.lng(outfit.get("id"));
        }
        int i = 1;
        for (String kind : List.of("上架图", "种草图", "主图")) {
            db.insert("INSERT INTO generations(product_id, model_id, outfit_id, image_kind, model_name, prompt, attempt, status, reject_reason, url, created_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    p.get("id"), modelId, outfitId, kind, "banana",
                    "棉麻哑光 宽松 圆领 长袖；细节要求：重点还原扣子的数量和间距；模特林晓",
                    1, "accepted", "", "https://mock-cdn.local/banana/wy2401-" + kind + ".jpg", U.now());
            i++;
        }
    }
}
