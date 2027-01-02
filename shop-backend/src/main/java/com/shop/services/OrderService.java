package com.shop.services;

import com.shop.adapters.ErpApi;
import com.shop.core.*;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Service;

import java.util.*;

@Service
public class OrderService {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final ErpApi erp;

    public OrderService(Db db, Audit audit, Human human, TaskEngine engine, Rules rules, ErpApi erp) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.erp = erp;
    }

    @PostConstruct
    public void registerResolvers() {
        human.register("order.manual", this::resolveOrderManual);
        human.register("order.confirm", this::resolveOrderConfirm);
    }

    private List<Map<String, Object>> planLines(Map<String, Object> order) {
        List<Map<String, Object>> lines = new ArrayList<>();
        for (Object io : Json.readList(order.get("items"))) {
            Map<String, Object> it = Json.readMap(io);
            String sku = U.str(it.get("sku"));
            if (sku.isEmpty()) {
                sku = U.str(it.get("product_code")) + "-" + U.str(it.get("color")) + "-" + U.str(it.get("size"));
            }
            Map<String, Object> inv = db.one("SELECT * FROM inventory WHERE sku=?", sku);
            int qty = U.intOf(it.getOrDefault("qty", 1));
            int wh = inv == null ? 0 : U.intOf(inv.get("warehouse_qty"));
            int whPart = Math.min(wh, qty);
            int need = qty - whPart;
            Map<String, Object> line = new LinkedHashMap<>(it);
            line.put("sku", sku);
            line.put("warehouse_qty", wh);
            line.put("warehouse_part", whPart);
            line.put("need", need);
            line.put("supplier_id", inv == null ? null : inv.get("supplier_id"));
            line.put("in_transit", inv == null ? 0 : U.intOf(inv.get("in_transit")));
            line.put("eta", inv == null ? "" : U.str(inv.get("in_transit_eta")));
            lines.add(line);
        }
        return lines;
    }

    private void manual(long taskId, Map<String, Object> order, List<Map<String, Object>> lines,
                        String reason, String suggested, String cardType) {
        Map<String, Object> payload = U.map("order_id", order.get("id"), "order_no", order.get("order_no"),
                "shop", order.get("shop"), "reason", reason, "lines", lines, "suggested", suggested,
                "buyer_note", order.get("buyer_note"), "refund_flag", order.get("refund_flag"),
                "address_changed", order.get("address_changed"));
        String prefix = "order.confirm".equals(cardType) ? "审单待运营确认：" : "审单转人工：";
        human.createCardAndStop(taskId, cardType, prefix + order.get("order_no") + "（" + reason + "）",
                payload, "manual", "运营");
    }

    public Map<String, Object> reviewOrder(long taskId, Map<String, Object> payload) {
        long orderId = U.lng(payload.get("order_id"));
        Map<String, Object> order = db.one("SELECT * FROM orders WHERE id=?", orderId);
        if (order == null) throw new IllegalArgumentException("订单不存在: " + orderId);
        String status = U.str(order.get("status"));
        if (List.of("shipped", "supplier_shipped", "split_shipped", "cancelled").contains(status)) {
            return U.map("skipped", true, "reason", "订单已是 " + status);
        }
        // 每动一单之前先看一眼有没有人动过（以人为准）
        if (U.intOf(order.get("human_touched")) == 1) {
            audit.log(taskId, "order_guard", "运营已在 ERP 动过 " + order.get("order_no") + "，以人为准，系统不碰", U.map());
            db.update("UPDATE orders SET status='manual', decision='human_first', detail=?, updated_at=? WHERE id=?",
                    Json.write(U.map("note", "人动过它就不碰，以人为准")), U.now(), orderId);
            return U.map("skipped", true, "reason", "human_touched");
        }

        List<Map<String, Object>> lines = planLines(order);
        boolean isRecheck = U.bool(payload.get("recheck"));
        List<String> reasons = new ArrayList<>();
        if (U.intOf(order.get("refund_flag")) == 1) reasons.add("退款单");
        if (U.str(order.get("buyer_note")).length() > 0) reasons.add("买家留言（" + order.get("buyer_note") + "）");
        if (U.intOf(order.get("address_changed")) == 1) reasons.add("改了地址");
        if (!reasons.isEmpty()) {
            boolean allDone = true;
            for (Map<String, Object> l : lines) if (U.intOf(l.get("need")) > 0) allDone = false;
            manual(taskId, order, lines, String.join("、", reasons) + "，一单不碰直接交给人",
                    allDone ? "warehouse" : "split", "order.manual");
            return U.map();
        }

        List<Map<String, Object>> needLines = new ArrayList<>();
        for (Map<String, Object> l : lines) if (U.intOf(l.get("need")) > 0) needLines.add(l);
        String decision = "warehouse";
        Map<String, Object> detail = new LinkedHashMap<>();
        detail.put("lines", lines);

        if (!needLines.isEmpty()) {
            List<String> missing = new ArrayList<>();
            for (Map<String, Object> l : needLines) if (l.get("supplier_id") == null) missing.add(U.str(l.get("sku")));
            if (!missing.isEmpty()) {
                manual(taskId, order, lines, "缺货且未绑定供应商编码：" + missing, "split", "order.manual");
                return U.map();
            }
            int waitDays = rules.getInt("order.wait_days", 2);
            boolean canWait = !isRecheck;
            if (canWait) {
                for (Map<String, Object> l : needLines) {
                    if (U.intOf(l.get("in_transit")) <= 0 || U.intOf(l.get("in_transit")) < U.intOf(l.get("need"))) {
                        canWait = false;
                        break;
                    }
                }
            }
            if (canWait) {
                String eta = U.datePlusDays(waitDays);
                for (Map<String, Object> l : needLines) {
                    if (!U.str(l.get("eta")).isEmpty() && U.str(l.get("eta")).compareTo(eta) > 0) eta = U.str(l.get("eta"));
                }
                double holdSeconds = rules.getDouble("order.demo_wait_seconds", 6);
                Map<String, Object> holdDetail = new LinkedHashMap<>(detail);
                holdDetail.put("expected_arrival", eta);
                holdDetail.put("note", "缺货先挂着，等 " + eta + " 到货，" + (long) holdSeconds + " 秒后复检");
                db.update("UPDATE orders SET status='waiting', decision='hold', detail=?, expected_arrival=?, updated_at=? WHERE id=?",
                        Json.write(holdDetail), eta, U.now(), orderId);
                audit.log(taskId, "order_hold", order.get("order_no") + " 缺货可等到货，先挂着，" + (long) holdSeconds + "s 后复检", detail);
                engine.emitEvent("time", "order.recheck", U.map("order_id", orderId, "recheck", true),
                        "order_recheck:" + orderId, (long) holdSeconds);
                return U.map("decision", "hold");
            }
            Set<Long> needSuppliers = new HashSet<>();
            for (Map<String, Object> l : needLines) needSuppliers.add(U.lng(l.get("supplier_id")));
            int maxSplit = rules.getInt("order.max_split_suppliers", 2);
            if (needSuppliers.size() > maxSplit) {
                manual(taskId, order, lines, "需拆给 " + needSuppliers.size() + " 家厂家，超过上限 " + maxSplit, "split", "order.manual");
                return U.map();
            }
            boolean allNeed = true;
            for (Map<String, Object> l : needLines) if (U.intOf(l.get("need")) != U.intOf(l.get("qty"))) allNeed = false;
            boolean noWh = true;
            for (Map<String, Object> l : lines) if (U.intOf(l.get("warehouse_part")) > 0) noWh = false;
            if (allNeed && noWh) decision = "supplier";
            else decision = "split";
        }
        detail.put("reason", "warehouse".equals(decision) ? "仓库有货"
                : ("supplier".equals(decision) ? "仓库无货，转厂家直发" : "仓库发一部分，缺口拆给厂家直发"));

        if (!rules.getBool("order.auto_mode", true)) {
            manual(taskId, order, lines, "规则已判好，等待运营确认提交", decision, "order.confirm");
            return U.map();
        }
        return execute(taskId, order, decision, detail);
    }

    public Map<String, Object> execute(long taskId, Map<String, Object> order, String decision, Map<String, Object> detail) {
        Map<String, Object> fresh = db.one("SELECT * FROM orders WHERE id=?", order.get("id"));
        if (U.intOf(fresh.get("human_touched")) == 1) {
            audit.log(taskId, "order_guard", "执行前发现 " + order.get("order_no") + " 已被人工改动，放弃自动执行", U.map());
            db.update("UPDATE orders SET status='manual', decision='human_first', updated_at=? WHERE id=?",
                    U.now(), order.get("id"));
            return U.map("skipped", true, "reason", "human_touched");
        }
        List<Map<String, Object>> lines = new ArrayList<>();
        for (Object lo : Json.readList(detail.get("lines"))) lines.add(Json.readMap(lo));
        detail.put("lines", lines);
        Map<String, Object> erpDetail = Json.readMap(Json.write(U.map("decision", decision, "lines", lines)));
        audit.safeWrite(taskId, "ERP", "订单动作 " + order.get("order_no") + " → " + decision,
                () -> U.map("order_no", fresh.get("order_no"), "status", fresh.get("status")),
                () -> erp.submitOrderAction(U.str(order.get("order_no")), erpDetail),
                w -> w != null);

        if (!"supplier".equals(decision)) {
            for (Map<String, Object> l : lines) {
                int whPart = U.intOf(l.get("warehouse_part"));
                if (whPart <= 0) continue;
                String sku = U.str(l.get("sku"));
                db.update("UPDATE inventory SET warehouse_qty=warehouse_qty-?, updated_at=? WHERE sku=?", whPart, U.now(), sku);
                Map<String, Object> newRow = db.one("SELECT warehouse_qty FROM inventory WHERE sku=?", sku);
                int newQty = newRow == null ? 0 : U.intOf(newRow.get("warehouse_qty"));
                audit.safeWrite(taskId, "ERP", "同步库存 " + sku + " → " + newQty,
                        () -> U.map("sku", sku),
                        () -> erp.syncInventory(sku, newQty),
                        w -> w != null);
            }
        }
        String status = switch (decision) {
            case "warehouse" -> "shipped";
            case "supplier" -> "supplier_shipped";
            case "split" -> "split_shipped";
            default -> "manual";
        };
        db.update("UPDATE orders SET status=?, decision=?, detail=?, updated_at=? WHERE id=?",
                status, decision, Json.write(detail), U.now(), order.get("id"));
        audit.log(taskId, "order", "审单完成：" + order.get("order_no") + " → " + decision + "（" + detail.get("reason") + "）", detail);
        return U.map("decision", decision, "detail", detail);
    }

    private Object resolveOrderManual(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        Map<String, Object> order = db.one("SELECT * FROM orders WHERE id=?", U.lng(payload.get("order_id")));
        if (order == null) throw new IllegalArgumentException("订单不存在");
        String decision = resolution.get("decision") != null ? U.str(resolution.get("decision"))
                : U.str(payload.getOrDefault("suggested", "warehouse"));
        if ("cancel".equals(decision)) {
            db.update("UPDATE orders SET status='cancelled', decision='cancel', updated_at=? WHERE id=?", U.now(), order.get("id"));
            audit.log(taskId, "order_human", "人工决定取消 " + order.get("order_no") + "，记入协调记录", U.map());
            human.addMemory("审单口径：" + order.get("order_no") + " 人工取消",
                    U.str(resolution.getOrDefault("note", "人工取消")), List.of("审单"), "运营");
            Map<String, Object> r = U.map("decision", "cancel");
            engine.completeManualTask(taskId, r);
            return U.map("ok", true, "decision", "cancel");
        }
        Map<String, Object> detail = U.map("lines", Json.readList(payload.get("lines")),
                "reason", resolution.get("note") != null ? resolution.get("note") : "人工选择：" + decision);
        if (U.bool(resolution.get("remember"))) {
            human.addMemory("审单口径：" + order.get("order_no") + " → " + decision,
                    U.str(resolution.get("note")), List.of("审单"), "运营");
        }
        Map<String, Object> result = execute(taskId, order, decision, detail);
        engine.completeManualTask(taskId, result);
        return U.map("ok", true, "result", result);
    }

    private Object resolveOrderConfirm(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        Map<String, Object> order = db.one("SELECT * FROM orders WHERE id=?", U.lng(payload.get("order_id")));
        if (order == null) throw new IllegalArgumentException("订单不存在");
        String decision = resolution.get("decision") != null ? U.str(resolution.get("decision"))
                : U.str(payload.getOrDefault("suggested", "warehouse"));
        Map<String, Object> detail = U.map("lines", Json.readList(payload.get("lines")),
                "reason", "运营确认：" + decision);
        Map<String, Object> result = execute(taskId, order, decision, detail);
        engine.completeManualTask(taskId, result);
        return U.map("ok", true, "result", result);
    }
}
