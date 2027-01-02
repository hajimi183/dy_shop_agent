package com.shop.services;

import com.shop.adapters.PlatformApi;
import com.shop.core.*;
import jakarta.annotation.PostConstruct;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.*;

@Service
public class ReturnsService {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final PlatformApi platform;

    public ReturnsService(Db db, Audit audit, Human human, TaskEngine engine, Rules rules, PlatformApi platform) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.platform = platform;
    }

    @PostConstruct
    public void registerResolvers() {
        human.register("return.confirm", this::resolveReturnConfirm);
        human.register("return.supplier_reject", this::resolveSupplierReject);
        human.register("return.unmatched", this::resolveUnmatched);
    }

    private Map<String, Object> findPo(String sku) {
        for (Map<String, Object> po : db.list("SELECT * FROM purchase_orders ORDER BY id DESC")) {
            for (Object io : Json.readList(po.get("items"))) {
                Map<String, Object> it = Json.readMap(io);
                if (sku.equals(U.str(it.get("sku")))) return po;
            }
        }
        return null;
    }

    private int daysSince(String dateStr) {
        if (dateStr == null || dateStr.isEmpty()) return 9999;
        try {
            LocalDate d = LocalDate.parse(dateStr.substring(0, Math.min(10, dateStr.length())));
            return (int) java.time.temporal.ChronoUnit.DAYS.between(d, LocalDate.now());
        } catch (Exception e) {
            return 9999;
        }
    }

    public Map<String, Object> scanReturns(long taskId) {
        int staleDays = rules.getInt("return.stale_days", 45);
        int tailQty = rules.getInt("return.tail_qty", 2);
        List<Object[]> candidates = new ArrayList<>();
        for (Map<String, Object> inv : db.list("SELECT * FROM inventory ORDER BY id")) {
            int qty = U.intOf(inv.get("warehouse_qty"));
            if (qty <= 0) continue;
            LinkedHashSet<String> reasons = new LinkedHashSet<>();
            if (U.intOf(inv.get("defective")) == 1) reasons.add("残次（全退）");
            int idle = daysSince(U.str(inv.get("last_sale_date")));
            if (idle >= staleDays) reasons.add("过季/一直没卖动（" + idle + " 天无动销）");
            if (qty <= tailQty && idle >= 14) reasons.add("零散尾货（仅剩 " + qty + " 件）");
            if (!reasons.isEmpty()) candidates.add(new Object[]{inv, String.join("；", reasons)});
        }
        if (candidates.isEmpty()) {
            audit.log(taskId, "return_scan", "本周仓库扫完：没有需要退回供应商的货", U.map());
            return U.map("candidates", new ArrayList<>());
        }
        long cnt = U.lng(db.scalar("SELECT COUNT(*) FROM return_batches")) + 1;
        String batchNo = "RB-" + LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE) + "-" + String.format("%03d", cnt);
        long batchId = db.insert("INSERT INTO return_batches(batch_no, status, created_at) VALUES(?,?,?)",
                batchNo, "proposed", U.now());
        List<Map<String, Object>> items = new ArrayList<>();
        for (Object[] c : candidates) {
            @SuppressWarnings("unchecked")
            Map<String, Object> inv = (Map<String, Object>) c[0];
            String reason = (String) c[1];
            Map<String, Object> po = findPo(U.str(inv.get("sku")));
            String note = po == null ? "找不到当初进货的采购单，系统不猜，交给人" : "";
            long iid = db.insert(
                    "INSERT INTO return_items(batch_id, sku, product_code, supplier_id, purchase_order_id, reason, qty, status, tracking_no, return_address, refund_status, note, created_at, updated_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    batchId, inv.get("sku"), inv.get("product_code"), inv.get("supplier_id"),
                    po == null ? null : po.get("id"), reason, U.intOf(inv.get("warehouse_qty")),
                    "proposed", "", "", "", note, U.now(), U.now());
            items.add(U.map("id", iid, "sku", inv.get("sku"), "product_code", inv.get("product_code"),
                    "qty", U.intOf(inv.get("warehouse_qty")), "reason", reason, "supplier_id", inv.get("supplier_id"),
                    "purchase_order", po == null ? null : po.get("po_no"), "note", note));
            audit.log(taskId, "return_scan", "挑出可退：" + inv.get("sku") + " × " + inv.get("warehouse_qty")
                            + "，" + reason + "，匹配原采购单 " + (po == null ? "未找到" : po.get("po_no")),
                    U.map("sku", inv.get("sku"), "po", po == null ? null : po.get("po_no")));
        }
        db.update("UPDATE return_batches SET status='pending_confirm' WHERE id=?", batchId);

        if (rules.getBool("return.auto_confirm", false)) {
            List<Long> ids = new ArrayList<>();
            for (Map<String, Object> it : items) {
                db.update("UPDATE return_items SET status='confirmed' WHERE id=?", it.get("id"));
                ids.add(U.lng(it.get("id")));
            }
            engine.emitEvent("step", "return.confirmed", U.map("item_ids", ids), "return_confirm:" + batchId, 0);
            return U.map("batch_no", batchNo, "auto", true, "items", items);
        }
        List<Long> ids = new ArrayList<>();
        for (Map<String, Object> it : items) ids.add(U.lng(it.get("id")));
        human.createCardAndStop(taskId, "return.confirm",
                "退货批次 " + batchNo + "：" + items.size() + " 条待运营勾选确认",
                U.map("batch_id", batchId, "batch_no", batchNo, "items", items, "item_ids", ids), "manual", "运营");
        return U.map();
    }

    private Object resolveReturnConfirm(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        List<Long> all = U.ids(payload.get("item_ids"));
        List<Long> selected;
        if (resolution.get("selected") == null) {
            selected = new ArrayList<>(all);
        } else {
            selected = new ArrayList<>();
            for (Long id : U.ids(resolution.get("selected"))) if (all.contains(id)) selected.add(id);
        }
        for (Long iid : all) {
            db.update("UPDATE return_items SET status=?, updated_at=? WHERE id=?",
                    selected.contains(iid) ? "confirmed" : "kept", U.now(), iid);
        }
        db.update("UPDATE return_batches SET status='confirmed' WHERE id=?", payload.get("batch_id"));
        audit.log(taskId, "return_human",
                "运营勾选确认退货 " + selected.size() + " 条，保留 " + (all.size() - selected.size()) + " 条",
                U.map("selected", selected));
        Map<String, Object> result = U.map("selected", selected);
        engine.completeManualTask(taskId, result);
        if (!selected.isEmpty()) {
            engine.emitEvent("human", "return.confirmed", U.map("item_ids", selected),
                    "return_confirm:" + payload.get("batch_id"), 0);
        }
        return U.map("ok", true, "selected", selected);
    }

    public Map<String, Object> processReturns(long taskId, List<Long> itemIds) {
        if (itemIds.isEmpty()) return U.map("processed", new ArrayList<>());
        String marks = String.join(",", Collections.nCopies(itemIds.size(), "?"));
        List<Map<String, Object>> rows = db.list("SELECT * FROM return_items WHERE id IN (" + marks + ")", itemIds.toArray());
        List<Map<String, Object>> processed = new ArrayList<>();
        for (Map<String, Object> it : rows) {
            if (!"confirmed".equals(U.str(it.get("status")))) continue;
            if (it.get("purchase_order_id") == null) {
                human.createCard(taskId, "return.unmatched", "退货无原采购单：" + it.get("sku") + " 交给人处理",
                        U.map("item_ids", List.of(it.get("id"))), "coordination", "采购");
                audit.log(taskId, "return", it.get("sku") + " 找不到原采购单，系统不猜，交给人", U.map("return_item_id", it.get("id")));
                db.update("UPDATE return_items SET status='manual', updated_at=? WHERE id=?", U.now(), it.get("id"));
                continue;
            }
            final Map<String, Object> itemRef = it;
            Map<String, Object> res = (Map<String, Object>) audit.safeWrite(taskId, "平台开放接口",
                    "提交退货申请 " + it.get("sku") + " × " + it.get("qty"),
                    () -> U.map("status", itemRef.get("status")),
                    () -> platform.applyReturn(U.lng(itemRef.get("supplier_id")), itemRef),
                    w -> w != null);
            if (!U.bool(res.get("approved"))) {
                String reason = U.str(res.getOrDefault("reason", "供应商不同意"));
                db.update("UPDATE return_items SET status='supplier_rejected', note=?, updated_at=? WHERE id=?",
                        reason, U.now(), it.get("id"));
                audit.log(taskId, "return", it.get("sku") + " 供应商不同意退货：" + reason + "，交回给人",
                        U.map("return_item_id", it.get("id")));
                human.createCard(taskId, "return.supplier_reject",
                        "供应商不同意退货：" + it.get("sku") + "（" + reason + "）",
                        U.map("return_item_id", it.get("id"), "sku", it.get("sku"), "reason", reason, "qty", it.get("qty")),
                        "coordination", "采购");
                processed.add(U.map("sku", it.get("sku"), "status", "supplier_rejected"));
                continue;
            }
            String applyNo = U.str(res.get("apply_no"));
            audit.log(taskId, "return", it.get("sku") + " 退货申请已通过 " + applyNo, U.map("apply_no", applyNo));
            Map<String, Object> addr = platform.getReturnAddress(applyNo);
            db.update("UPDATE return_items SET return_address=?, status='address_got', updated_at=? WHERE id=?",
                    addr.get("address"), U.now(), it.get("id"));
            audit.log(taskId, "return", "拿到供应商退货地址：" + addr.get("address"), addr);
            long trackingNum = Long.parseLong(U.md5(applyNo).substring(0, 10), 16) % 10000000000L;
            String trackingNo = "SF" + trackingNum;
            platform.submitTracking(applyNo, trackingNo);
            db.update("UPDATE return_items SET tracking_no=?, status='tracking_submitted', updated_at=? WHERE id=?",
                    trackingNo, U.now(), it.get("id"));
            audit.log(taskId, "return", "已回填快递单号 " + trackingNo + "，平台消息实时推过来", U.map("tracking_no", trackingNo));
            Map<String, Object> refund = platform.queryRefund(applyNo);
            if ("refunded".equals(U.str(refund.get("refund_status")))) {
                db.update("UPDATE return_items SET refund_status='refunded', status='refunded', updated_at=? WHERE id=?",
                        U.now(), it.get("id"));
                String msg = "退货已退款到账：" + it.get("sku") + " × " + it.get("qty");
                platform.notify(msg);
                audit.log(taskId, "return", msg + "，已发消息通知到人", U.map("notify", msg));
                Map<String, Object> inv = db.one("SELECT warehouse_qty FROM inventory WHERE sku=?", it.get("sku"));
                int newQty = Math.max(0, (inv == null ? 0 : U.intOf(inv.get("warehouse_qty"))) - U.intOf(it.get("qty")));
                db.update("UPDATE inventory SET warehouse_qty=?, updated_at=? WHERE sku=?", newQty, U.now(), it.get("sku"));
            }
            processed.add(U.map("sku", it.get("sku"), "status", "refunded"));
        }
        Map<String, Object> result = U.map("processed", processed);
        audit.log(taskId, "return_done", "退货处理完成 " + processed.size() + " 条", result);
        return result;
    }

    private Object resolveSupplierReject(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        String decision = resolution.get("decision") == null ? "keep" : U.str(resolution.get("decision"));
        Map<String, String> noteMap = Map.of("keep", "留在仓库继续清货", "resend", "换一家供应商重提申请", "scrap", "走报废/残次处理");
        String note = noteMap.getOrDefault(decision, decision);
        db.update("UPDATE return_items SET status='closed', note=?, updated_at=? WHERE id=?",
                note, U.now(), payload.get("return_item_id"));
        audit.log(taskId, "return_human", "供应商拒退 " + payload.get("sku") + "：人工决定 " + note, U.map("decision", decision));
        if (U.bool(resolution.get("remember"))) {
            human.addMemory("退货口径：" + payload.get("sku") + " 供应商拒退 → " + decision,
                    U.str(resolution.get("note")), List.of("退货"), "采购");
        }
        return U.map("ok", true);
    }

    private Object resolveUnmatched(Map<String, Object> card, Map<String, Object> resolution) {
        long taskId = U.lng(card.get("task_id"));
        Map<String, Object> payload = Json.readMap(card.get("payload"));
        for (Long iid : U.ids(payload.get("item_ids"))) {
            db.update("UPDATE return_items SET status='closed', note=?, updated_at=? WHERE id=?",
                    U.str(resolution.getOrDefault("note", "人工线下处理")), U.now(), iid);
        }
        audit.log(taskId, "return_human", "人工处理无原采购单的退货", resolution);
        return U.map("ok", true);
    }
}
