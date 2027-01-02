package com.shop.adapters;

import com.shop.core.Db;
import com.shop.core.Json;
import com.shop.core.U;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

@Component
public class PlatformApi {
    private final Db db;

    public PlatformApi(Db db) {
        this.db = db;
    }

    private static final Object[][] TERM_BASE = {
            {"衬衫", 8800, 0.021, 0.62}, {"棉麻衬衫", 3200, 0.035, 0.31}, {"宽松衬衫", 2100, 0.028, 0.22},
            {"白衬衫", 9100, 0.018, 0.75}, {"无袖上衣", 1500, 0.040, 0.18}, {"亚麻背心", 420, 0.052, 0.08},
            {"真丝衬衫", 1800, 0.031, 0.33}, {"翻领衬衫", 900, 0.036, 0.20}, {"针织开衫", 2600, 0.024, 0.45},
            {"短袖T恤", 12000, 0.015, 0.85}, {"棉质T恤", 1100, 0.033, 0.19}, {"夏季", 7000, 0.012, 0.70},
            {"春夏", 6800, 0.014, 0.66}, {"通勤", 3000, 0.027, 0.40}, {"文艺", 1200, 0.038, 0.15},
            {"显瘦", 4500, 0.016, 0.58}, {"百搭", 3900, 0.020, 0.50}, {"小个子", 2800, 0.029, 0.30},
            {"复古", 1700, 0.034, 0.24}, {"气质", 2400, 0.026, 0.36}, {"纯棉", 3300, 0.022, 0.41},
            {"冰丝", 5300, 0.017, 0.61}, {"遮肉", 1300, 0.030, 0.17}, {"清仓", 6000, 0.008, 0.90},
            {"外贸尾单", 900, 0.010, 0.12},
    };

    private Map<String, Object> catalog(String shop) {
        return Json.readMap(db.state("platform.catalog." + shop, "{}"));
    }

    public Map<String, Object> createProduct(String platform, String shop, Map<String, Object> payload) {
        Map<String, Object> cat = catalog(shop);
        int seq = cat.size() + 1;
        int shopNo = Integer.parseInt(U.md5(shop).substring(0, 2), 16) % 100;
        String prefix = platform.substring(0, Math.min(2, platform.length())).toUpperCase();
        String itemCode = String.format("%s-%02d%03d", prefix, shopNo, seq);
        cat.put(itemCode, U.map("platform", platform, "shop", shop, "payload", payload,
                "status", "created", "on_sale", false));
        db.setState("platform.catalog." + shop, cat);
        return U.map("platform_item_code", itemCode, "status", "created", "on_sale", false);
    }

    public Map<String, Object> getProduct(String platform, String shop, String itemCode) {
        Object v = catalog(shop).get(itemCode);
        return v == null ? null : Json.readMap(v);
    }

    public Map<String, Object> putOnSale(String platform, String shop, String itemCode) {
        Map<String, Object> cat = catalog(shop);
        if (!cat.containsKey(itemCode)) throw new AdapterException("平台上找不到商品 " + itemCode, true);
        Map<String, Object> item = Json.readMap(cat.get(itemCode));
        item.put("status", "on_sale");
        item.put("on_sale", true);
        cat.put(itemCode, item);
        db.setState("platform.catalog." + shop, cat);
        return U.map("platform_item_code", itemCode, "status", "on_sale");
    }

    public List<Map<String, Object>> fetchSearchTerms(String week) {
        List<Map<String, Object>> rows = new ArrayList<>();
        for (Object[] t : TERM_BASE) {
            String term = (String) t[0];
            double factor = 0.9 + U.rnd(week + term, 0, 0.2);
            rows.add(U.map("term", term,
                    "popularity", (int) (U.intOf(t[1]) * factor),
                    "conversion", Math.round(U.dbl(t[2]) * (0.9 + U.rnd(week + term + "c", 0, 0.2)) * 10000.0) / 10000.0,
                    "competition", Math.round(Math.min(1.0, U.dbl(t[3]) * (0.95 + U.rnd(week + term + "k", 0, 0.1))) * 1000.0) / 1000.0,
                    "week", week));
        }
        return rows;
    }

    public List<Map<String, Object>> fetchSales(String date, List<String> shops, List<Map<String, Object>> products) {
        List<Map<String, Object>> rows = new ArrayList<>();
        Map<String, String> operators = Map.of("抖店旗舰店", "小美", "淘宝专卖店", "阿强", "拼多多店", "小美");
        Map<String, String> platforms = Map.of("抖店旗舰店", "抖店", "淘宝专卖店", "淘宝", "拼多多店", "拼多多");
        Map<String, Double> weights = Map.of("抖店旗舰店", 1.0, "淘宝专卖店", 0.8, "拼多多店", 0.6);
        Map<String, Double> retRates = Map.of("WY-2401", 0.10, "WY-2402", 0.12, "WY-2403", 0.08,
                "WY-2404", 0.34, "WY-2405", 0.15);
        for (Map<String, Object> p : products) {
            String code = U.str(p.get("code"));
            for (String shop : shops) {
                String key = date + "|" + shop + "|" + code;
                double base = 8 + U.rnd(code + "x", 0, 18);
                int qty = Math.max(1, (int) (base * weights.getOrDefault(shop, 0.7) * (0.6 + U.rnd(key, 0, 0.8))));
                double price = U.dbl(p.get("price"));
                double amount = Math.round(qty * price * 100.0) / 100.0;
                double retRate = retRates.getOrDefault(code, 0.12) * (0.7 + U.rnd(key + "r", 0, 0.6));
                int returnQty = (int) (qty * retRate);
                rows.add(U.map("date", date, "platform", platforms.getOrDefault(shop, "抖店"),
                        "shop", shop, "operator", operators.getOrDefault(shop, "小美"),
                        "product_code", code, "sales_qty", qty, "sales_amount", amount,
                        "return_qty", returnQty, "refund_amount", Math.round(returnQty * price * 100.0) / 100.0,
                        "ad_spend", Math.round(amount * (0.10 + U.rnd(key + "a", 0, 0.10)) * 100.0) / 100.0,
                        "cost", Math.round(qty * U.dbl(p.get("cost")) * 100.0) / 100.0,
                        "conversion_rate", Math.round((0.012 + U.rnd(key + "v", 0, 0.02)) * 10000.0) / 10000.0));
            }
        }
        return rows;
    }

    public Map<String, Object> competitorStats(String productCode) {
        return U.map("same_style_count", 5 + (int) U.rnd(productCode + "n", 0, 10),
                "competitor_sales_30d", (int) (120 + U.rnd(productCode + "s", 0, 500)),
                "competitor_return_rate", Math.round((0.06 + U.rnd(productCode + "r", 0, 0.15)) * 1000.0) / 1000.0);
    }

    public Map<String, Object> applyReturn(long supplierId, Map<String, Object> item) {
        String h = U.md5(supplierId + "|" + U.str(item.get("sku")) + "|" + U.str(item.get("reason")));
        if (Integer.parseInt(h.substring(0, 4), 16) % 7 == 0) {
            return U.map("approved", false, "reason", "供应商不同意退货（超过其售后窗口）");
        }
        return U.map("approved", true, "apply_no", "RT-" + h.substring(0, 6).toUpperCase());
    }

    public Map<String, Object> getReturnAddress(String applyNo) {
        return U.map("address", "浙江省杭州市余杭区退货仓 3 号门", "contact", "退货组 0571-000000");
    }

    public Map<String, Object> submitTracking(String applyNo, String trackingNo) {
        return U.map("apply_no", applyNo, "tracking_no", trackingNo, "status", "submitted");
    }

    public Map<String, Object> queryRefund(String applyNo) {
        return U.map("apply_no", applyNo, "refund_status", "refunded", "amount", null);
    }

    public Map<String, Object> notify(String message) {
        return U.map("notified", true, "message", message);
    }
}
