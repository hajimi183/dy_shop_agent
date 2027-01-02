package com.shop.services;

import com.shop.adapters.PlatformApi;
import com.shop.core.*;
import org.springframework.stereotype.Service;

import java.util.*;

@Service
public class ReportService {
    private final Db db;
    private final Audit audit;
    private final Rules rules;
    private final PlatformApi platform;

    public ReportService(Db db, Audit audit, Rules rules, PlatformApi platform) {
        this.db = db;
        this.audit = audit;
        this.rules = rules;
        this.platform = platform;
    }

    public Map<String, Object> collectAndMerge(long taskId, String date) {
        if (date == null || date.isEmpty()) date = U.today();
        List<String> shops = rules.getList("report.shops");
        List<Map<String, Object>> products = db.list("SELECT * FROM products");
        List<Map<String, Object>> rows = platform.fetchSales(date, shops, products);

        db.update("DELETE FROM sales_daily WHERE sale_date=?", date);
        for (Map<String, Object> r : rows) {
            db.insert("INSERT INTO sales_daily(sale_date, platform, shop, operator, product_code, sales_qty, sales_amount, return_qty, refund_amount, ad_spend, cost, conversion_rate) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    r.get("date"), r.get("platform"), r.get("shop"), r.get("operator"), r.get("product_code"),
                    r.get("sales_qty"), r.get("sales_amount"), r.get("return_qty"), r.get("refund_amount"),
                    r.get("ad_spend"), r.get("cost"), r.get("conversion_rate"));
        }
        audit.log(taskId, "collect", "采集 " + date + " 各平台经营数据：" + rows.size() + " 行（销量/退货/转化/推广花费）",
                U.map("rows", rows.size()));

        Map<String, Map<String, Object>> agg = new LinkedHashMap<>();
        for (Map<String, Object> r : rows) {
            String code = U.str(r.get("product_code"));
            Map<String, Object> a = agg.computeIfAbsent(code, k -> U.map("shops", new LinkedHashSet<String>(),
                    "sales_qty", 0, "sales_amount", 0.0, "return_qty", 0, "refund_amount", 0.0,
                    "ad_spend", 0.0, "cost", 0.0));
            @SuppressWarnings("unchecked")
            Set<String> set = (Set<String>) a.get("shops");
            set.add(U.str(r.get("shop")));
            a.put("sales_qty", U.intOf(a.get("sales_qty")) + U.intOf(r.get("sales_qty")));
            a.put("sales_amount", U.dbl(a.get("sales_amount")) + U.dbl(r.get("sales_amount")));
            a.put("return_qty", U.intOf(a.get("return_qty")) + U.intOf(r.get("return_qty")));
            a.put("refund_amount", U.dbl(a.get("refund_amount")) + U.dbl(r.get("refund_amount")));
            a.put("ad_spend", U.dbl(a.get("ad_spend")) + U.dbl(r.get("ad_spend")));
            a.put("cost", U.dbl(a.get("cost")) + U.dbl(r.get("cost")));
        }

        db.update("DELETE FROM report_daily WHERE sale_date=?", date);
        for (Map.Entry<String, Map<String, Object>> en : agg.entrySet()) {
            Map<String, Object> a = en.getValue();
            double salesAmount = U.dbl(a.get("sales_amount"));
            int salesQty = U.intOf(a.get("sales_qty"));
            double netSales = round2(salesAmount - U.dbl(a.get("refund_amount")));
            double returnRate = salesQty == 0 ? 0 : round4(U.intOf(a.get("return_qty")) / (double) salesQty);
            double adRatio = salesAmount == 0 ? 0 : round4(U.dbl(a.get("ad_spend")) / salesAmount);
            double gross = round2(netSales - U.dbl(a.get("cost")) - U.dbl(a.get("ad_spend")));
            @SuppressWarnings("unchecked")
            Set<String> shopsSet = (Set<String>) a.get("shops");
            List<String> sortedShops = new ArrayList<>(shopsSet);
            Collections.sort(sortedShops);
            db.insert("INSERT INTO report_daily(sale_date, product_code, shops, sales_qty, sales_amount, return_qty, refund_amount, ad_spend, cost, net_sales, return_rate, ad_ratio, gross_profit, created_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    date, en.getKey(), Json.write(sortedShops), salesQty, round2(salesAmount),
                    U.intOf(a.get("return_qty")), round2(U.dbl(a.get("refund_amount"))),
                    round2(U.dbl(a.get("ad_spend"))), round2(U.dbl(a.get("cost"))), netSales,
                    returnRate, adRatio, gross, U.now());
        }
        audit.log(taskId, "report", "按款号合表完成：" + agg.size() + " 个款，净销售/退货率/推广占比/毛利已算好",
                U.map("date", date));
        return U.map("date", date, "products", agg.size(), "rows", rows.size());
    }

    private double round2(double v) {
        return Math.round(v * 100.0) / 100.0;
    }

    private double round4(double v) {
        return Math.round(v * 10000.0) / 10000.0;
    }
}
