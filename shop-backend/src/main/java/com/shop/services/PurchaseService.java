package com.shop.services;

import com.shop.adapters.ErpApi;
import com.shop.core.*;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.*;

@Service
public class PurchaseService {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final ErpApi erp;

    public PurchaseService(Db db, Audit audit, Human human, TaskEngine engine, Rules rules, ErpApi erp) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.erp = erp;
    }

    @PostConstruct
    public void registerResolvers() {
        human.register("purchase.confirm", this::resolvePurchaseConfirm);
        human.register("purchase.unmatched", this::resolveUnmatched);
    }

    public Map<String, Object> replenish(long taskId) {
        int lookback = rules.getInt("replenish.lookback_days", 14);
        int cover = rules.getInt("replenish.days_cover", 14);
        double bufferDays = rules.getDouble("replenish.stockout_buffer", 3);
        String since = U.dateMinusDays(lookback);

        Map<String, Double> sales = new HashMap<>();
        for (Map<String, Object> r : db.list(
                "SELECT product_code, COALESCE(SUM(sales_qty),0) AS qty FROM sales_daily WHERE sale_date>=? GROUP BY product_code", since)) {
            sales.put(U.str(r.get("product_code")), U.dbl(r.get("qty")) / Math.max(lookback, 1));
        }

        List<Map<String, Object>> suggestions = new ArrayList<>();
        for (Map<String, Object> inv : db.list("SELECT * FROM inventory ORDER BY id")) {
            double avg = sales.getOrDefault(U.str(inv.get("product_code")), 0.0);
            int wh = U.intOf(inv.get("warehouse_qty"));
            int transit = U.intOf(inv.get("in_transit"));
            if (avg <= 0) continue;
            double daysLeft = wh / avg;
            String tag;
            if (wh <= 0) tag = "缺货";
            else if (daysLeft < bufferDays) tag = "备货";
            else continue;
            int target = (int) Math.ceil(avg * cover) - wh - transit;
            if (target <= 0) continue;
            String reason = String.format("日均销 %.1f 件 × 备货 %d 天 = %d，现有 %d，在途 %d，应补 %d",
                    avg, cover, (int) Math.ceil(avg * cover), wh, transit, target);
            long sid = db.insert(
                    "INSERT INTO purchase_suggestions(sku, product_code, qty, status_tag, supplier_id, reason, status, created_at) "
                            + "VALUES(?,?,?,?,?,?,?,?)",
                    inv.get("sku"), inv.get("product_code"), target, tag, inv.get("supplier_id"), reason, "proposed", U.now());
            suggestions.add(U.map("id", sid, "sku", inv.get("sku"), "product_code", inv.get("product_code"),
                    "qty", target, "status_tag", tag, "supplier_id", inv.get("supplier_id"), "reason", reason));
            audit.log(taskId, "replenish",
                    inv.get("sku") + " " + tag + "：日均 " + String.format("%.1f", avg) + " 件 → 应补 " + target
                            + " 件（现有 " + wh + "，在途 " + transit + "）",
                    U.map("sku", inv.get("sku"), "tag", tag, "qty", target));
        }

        if (suggestions.isEmpty()) {
            audit.log(taskId, "replenish", "全部款式库存充足，本轮无需补货", U.map());
            return U.map("suggestions", suggestions);
        }
        List<Long> ids = new ArrayList<>();
        for (Map<String, Object> s : suggestions) ids.add(U.lng(s.get("id")));
        human.createCardAndStop(taskId, "purchase.confirm",
                "补货单待运营勾选确认（" + suggestions.size() + " 条）",
                U.map("suggestion_ids", ids, "suggestions", suggestions), "manual", "运营");
        return U.map();
    }

    private Object resolvePurchaseConfirm(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        List<Long> all = U.ids(payload.get("suggestion_ids"));
        List<Long> selected;
        if (resolution.get("selected") == null) {
            selected = new ArrayList<>(all);
        } else {
            selected = new ArrayList<>();
            for (Long id : U.ids(resolution.get("selected"))) if (all.contains(id)) selected.add(id);
        }
        List<Long> rejected = new ArrayList<>();
        for (Long id : all) {
            if (selected.contains(id)) db.update("UPDATE purchase_suggestions SET status='confirmed' WHERE id=?", id);
            else {
                db.update("UPDATE purchase_suggestions SET status='rejected' WHERE id=?", id);
                rejected.add(id);
            }
        }
        audit.log(taskId, "purchase_human", "运营勾选补货单：确认 " + selected.size() + " 条，略过 " + rejected.size() + " 条",
                U.map("selected", selected, "rejected", rejected));
        Map<String, Object> result = U.map("selected", selected);
        engine.completeManualTask(taskId, result);
        if (!selected.isEmpty()) {
            engine.emitEvent("human", "purchase.confirmed", U.map("suggestion_ids", selected),
                    "po:" + SourceService.joinIds(selected), 0);
        }
        return U.map("ok", true, "selected", selected);
    }

    private String supplierName(Object supplierId) {
        Map<String, Object> row = db.one("SELECT name FROM suppliers WHERE id=?", supplierId);
        return row == null ? "未绑定供应商" : U.str(row.get("name"));
    }

    public Map<String, Object> createPo(long taskId, List<Long> suggestionIds) {
        if (suggestionIds.isEmpty()) return U.map("created", new ArrayList<>());
        String marks = String.join(",", Collections.nCopies(suggestionIds.size(), "?"));
        List<Map<String, Object>> rows = db.list(
                "SELECT * FROM purchase_suggestions WHERE id IN (" + marks + ")", suggestionIds.toArray());
        Map<Long, List<Map<String, Object>>> matched = new LinkedHashMap<>();
        List<Map<String, Object>> unmatched = new ArrayList<>();
        for (Map<String, Object> r : rows) {
            if (!"confirmed".equals(U.str(r.get("status")))) continue;
            Object sid = r.get("supplier_id");
            if (sid != null && U.lng(sid) > 0) {
                matched.computeIfAbsent(U.lng(sid), k -> new ArrayList<>()).add(r);
            } else {
                unmatched.add(r);
            }
        }
        List<Map<String, Object>> created = new ArrayList<>();
        for (Map.Entry<Long, List<Map<String, Object>>> en : matched.entrySet()) {
            long supplierId = en.getKey();
            List<Map<String, Object>> group = en.getValue();
            long seq = U.lng(db.scalar("SELECT COUNT(*) FROM purchase_orders")) + 1;
            String poNo = "PO-" + LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE) + "-" + String.format("%03d", seq);
            List<Map<String, Object>> items = new ArrayList<>();
            for (Map<String, Object> r : group) {
                Map<String, Object> product = db.one("SELECT cost FROM products WHERE code=?", r.get("product_code"));
                items.add(U.map("sku", r.get("sku"), "product_code", r.get("product_code"), "qty", r.get("qty"),
                        "cost", product == null ? 0.0 : U.dbl(product.get("cost")), "status_tag", r.get("status_tag")));
            }
            final List<Map<String, Object>> finalItems = items;
            final String finalPoNo = poNo;
            audit.safeWrite(taskId, "ERP", "生成采购单 " + poNo + " → " + supplierName(supplierId),
                    () -> null, () -> erp.createPurchaseOrder(supplierId, finalItems, finalPoNo), w -> w != null);
            double total = 0;
            for (Map<String, Object> i : items) total += U.intOf(i.get("qty")) * U.dbl(i.get("cost"));
            long pid = db.insert(
                    "INSERT INTO purchase_orders(po_no, supplier_id, items, total_cost, status, created_at) VALUES(?,?,?,?,?,?)",
                    poNo, supplierId, Json.write(items), Math.round(total * 100.0) / 100.0, "created", U.now());
            for (Map<String, Object> r : group) {
                db.update("UPDATE purchase_suggestions SET status='ordered' WHERE id=?", r.get("id"));
                db.update("UPDATE inventory SET in_transit=in_transit+?, in_transit_eta=?, updated_at=? WHERE sku=?",
                        U.intOf(r.get("qty")), U.datePlusDays(2), U.now(), r.get("sku"));
            }
            created.add(U.map("po_id", pid, "po_no", poNo, "supplier", supplierName(supplierId), "items", items));
            audit.log(taskId, "purchase_po",
                    supplierName(supplierId) + " 一张采购单共 " + items.size() + " 个 SKU（" + poNo + "）",
                    U.map("po_no", poNo, "items", items));
        }
        if (!unmatched.isEmpty()) {
            Map<String, Object> payload = U.map("suggestions", unmatched);
            human.createCard(taskId, "purchase.unmatched",
                    "对不上供应商的补货：" + unmatched.size() + " 条，请人工下单",
                    payload, "coordination", "采购");
            audit.log(taskId, "purchase_po", unmatched.size() + " 条补货对不上供应商，系统不猜，交给人下单", payload);
        }
        return U.map("created", created, "unmatched", unmatched.size());
    }

    private Object resolveUnmatched(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        for (Object so : Json.readList(payload.get("suggestions"))) {
            Map<String, Object> s = Json.readMap(so);
            db.update("UPDATE purchase_suggestions SET status='manual_ordered' WHERE id=?", s.get("id"));
        }
        audit.log(taskId, "purchase_human", "人工处理对不上供应商的补货", resolution);
        return U.map("ok", true);
    }
}
