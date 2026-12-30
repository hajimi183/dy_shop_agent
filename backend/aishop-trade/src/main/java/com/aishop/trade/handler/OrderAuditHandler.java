package com.aishop.trade.handler;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.Roles;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.product.entity.ProdSku;
import com.aishop.product.repo.ProdSkuRepository;
import com.aishop.trade.entity.TradeOrder;
import com.aishop.trade.entity.TradeOrderLine;
import com.aishop.trade.repo.TradeOrderLineRepository;
import com.aishop.trade.repo.TradeOrderRepository;
import com.aishop.trade.service.OrderAuditRuleRegistry;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 流程5：订单审单——25 条规则链自动判，判不了转人工（卡片带候选编码等上下文），有货自仓发、缺货转厂家直发 */
@Component
@RequiredArgsConstructor
public class OrderAuditHandler implements TaskHandler, EventTaskBinding {
    private final TradeOrderRepository orderRepo;
    private final TradeOrderLineRepository lineRepo;
    private final ProdSkuRepository skuRepo;
    private final OrderAuditRuleRegistry ruleRegistry;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "ORDER_AUDIT";
    }

    @Override
    public String description() {
        return "订单自动审单：25 条规则链判定，缺货行转厂家直发，判不了的转人工";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("ORDER.PUSHED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        String orderNo = TaskDecisions.str(event.getPayload(), "orderNo");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("订单审单：" + orderNo)
                .shopId(event.getShopId())
                .bizType("ORDER")
                .bizId(orderNo)
                .payload(new LinkedHashMap<>(event.getPayload()))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Map<String, Object> payload = task.getPayload() == null ? Map.of() : task.getPayload();
        String orderNo = TaskDecisions.str(payload, "orderNo");
        if (orderNo == null) {
            throw new BizException("ORDER_NO_MISSING", "事件载荷缺少订单号 orderNo");
        }
        TradeOrder order = orderRepo.findByOrderNo(orderNo).orElse(null);
        if (order == null) {
            order = new TradeOrder();
            order.setOrderNo(orderNo);
            order.setShopId(TaskDecisions.longNullable(payload, "shopId"));
            order.setShopName(TaskDecisions.str(payload, "shopName"));
            order.setBuyerName(TaskDecisions.str(payload, "buyerName"));
            order.setReceiverName(TaskDecisions.str(payload, "receiverName"));
            order.setReceiverPhone(TaskDecisions.str(payload, "receiverPhone"));
            order.setProvince(TaskDecisions.str(payload, "province"));
            order.setAddress(TaskDecisions.str(payload, "address"));
            order.setBuyerNote(TaskDecisions.str(payload, "buyerNote"));
            order.setTotalAmount(TaskDecisions.decimal(payload, "totalAmount", BigDecimal.ZERO));
            order.setDiscountAmount(TaskDecisions.decimal(payload, "discountAmount", BigDecimal.ZERO));
            order.setPayAmount(TaskDecisions.decimal(payload, "payAmount", BigDecimal.ZERO));
            order.setRawStatus(TaskDecisions.str(payload, "rawStatus"));
            order.setStatus("PENDING_AUDIT");
            order.setCreatedAt(LocalDateTime.now());
            orderRepo.save(order);
            Object rawLines = payload.get("lines");
            if (rawLines instanceof List<?> list) {
                for (Object o : list) {
                    if (o instanceof Map<?, ?> lm) {
                        Map<String, Object> m = new LinkedHashMap<>();
                        lm.forEach((k, v) -> m.put(String.valueOf(k), v));
                        TradeOrderLine line = new TradeOrderLine();
                        line.setOrderId(order.getId());
                        line.setSkuCode(TaskDecisions.str(m, "skuCode"));
                        line.setStyleName(TaskDecisions.str(m, "styleName"));
                        line.setQty((int) TaskDecisions.longVal(m, "qty", 1));
                        line.setUnitPrice(TaskDecisions.decimal(m, "unitPrice", BigDecimal.ZERO));
                        line.setFulfillType("PENDING");
                        lineRepo.save(line);
                    }
                }
            }
            audit.log(task.getId(), "ORDER_SYNCED", "订单从 ERP 同步进入本地库：" + orderNo + "，实付 ¥" + order.getPayAmount(),
                    Kv.of("orderNo", orderNo, "shopName", order.getShopName(), "payAmount", order.getPayAmount()));
        }
        List<TradeOrderLine> lines = lineRepo.findByOrderIdOrderByIdAsc(order.getId());
        Map<String, Object> decision = TaskDecisions.get(task);
        boolean override = false;
        if (decision != null) {
            String action = TaskDecisions.str(decision, "action");
            if ("reject".equals(action)) {
                order.setStatus("REJECTED");
                order.setAuditSummary(Kv.of("humanRejected", true, "decision", decision));
                order.setAuditAt(LocalDateTime.now());
                orderRepo.save(order);
                audit.log(task.getId(), "HUMAN_APPLY", "人工决定拒绝该订单：" + orderNo, Kv.of("decision", decision));
                return TaskOutcome.success(Kv.of("orderNo", orderNo, "status", "REJECTED"));
            }
            String boundSku = TaskDecisions.str(decision, "skuCode");
            if (boundSku != null && !boundSku.isBlank()) {
                for (TradeOrderLine line : lines) {
                    if (line.getSkuCode() == null || skuRepo.findBySkuCode(line.getSkuCode()).isEmpty()) {
                        String old = line.getSkuCode();
                        line.setSkuCode(boundSku);
                        lineRepo.save(line);
                        audit.log(task.getId(), "HUMAN_APPLY", "人工绑定商品编码：" + old + " → " + boundSku,
                                Kv.of("lineId", line.getId(), "skuCode", boundSku));
                        break;
                    }
                }
            }
            override = true;
            audit.log(task.getId(), "HUMAN_APPLY", "人工确认放行该订单，由人工承担本次审核责任", Kv.of("decision", decision));
        }

        OrderAuditRuleRegistry.AuditContext ctx = new OrderAuditRuleRegistry.AuditContext(order, lines);
        List<Map<String, Object>> ruleResults = new ArrayList<>();
        List<Map<String, Object>> humanHits = new ArrayList<>();
        List<Map<String, Object>> candidates = new ArrayList<>();
        int passedCount = 0;
        for (OrderAuditRuleRegistry.RuleDef rule : ruleRegistry.rules()) {
            OrderAuditRuleRegistry.RuleCheck check;
            try {
                check = rule.checker().apply(ctx);
            } catch (Exception e) {
                check = OrderAuditRuleRegistry.RuleCheck.human("规则执行异常：" + e.getMessage());
            }
            Map<String, Object> rm = new LinkedHashMap<>();
            rm.put("code", rule.code());
            rm.put("name", rule.name());
            rm.put("category", rule.category());
            rm.put("passed", check.passed());
            rm.put("needHuman", check.needHuman());
            rm.put("message", check.message());
            if (!check.candidates().isEmpty()) {
                rm.put("candidates", check.candidates());
                if (candidates.isEmpty()) {
                    candidates.addAll(check.candidates());
                }
            }
            ruleResults.add(rm);
            if (check.passed()) {
                passedCount++;
            } else if (check.needHuman()) {
                humanHits.add(rm);
            }
        }
        audit.log(task.getId(), "RULE_CHECK", "25 条审单规则执行完成：通过 " + passedCount + " 条，转人工拦截 " + humanHits.size() + " 条",
                Kv.of("passed", passedCount, "humanHits", humanHits.size(), "results", ruleResults));

        if (!humanHits.isEmpty() && !override) {
            List<String> messages = humanHits.stream().map(m -> String.valueOf(m.get("message"))).toList();
            List<Map<String, Object>> lineViews = new ArrayList<>();
            for (TradeOrderLine l : lines) {
                lineViews.add(Kv.of("skuCode", l.getSkuCode(), "styleName", l.getStyleName(), "qty", l.getQty(), "unitPrice", l.getUnitPrice()));
            }
            order.setStatus("WAIT_HUMAN");
            order.setAuditSummary(Kv.of("ruleResults", ruleResults, "humanHits", humanHits));
            order.setAuditAt(LocalDateTime.now());
            orderRepo.save(order);
            HumanRequest hr = HumanRequest.builder()
                    .title("订单审单需人工确认：" + orderNo)
                    .description("订单 " + orderNo + " 命中 " + humanHits.size() + " 条需人工判断的规则：" + String.join("；", messages))
                    .assigneeRole(Roles.OPERATOR)
                    .cardType("ORDER_AUDIT")
                    .context(Kv.of(
                            "orderNo", orderNo,
                            "shopName", order.getShopName(),
                            "payAmount", order.getPayAmount(),
                            "lines", lineViews,
                            "issues", humanHits,
                            "candidates", candidates))
                    .options(List.of(
                            Kv.of("key", "approve", "label", "人工确认放行，继续发货", "desc", "跳过人工拦截项，继续按库存判定自仓/厂家直发"),
                            Kv.of("key", "reject", "label", "拒绝该订单", "desc", "不发货，订单标记为 REJECTED")))
                    .build();
            return TaskOutcome.waitingHuman(hr);
        }

        int selfCount = 0;
        int factoryCount = 0;
        List<Map<String, Object>> fulfillment = new ArrayList<>();
        for (TradeOrderLine line : lines) {
            ProdSku sku = line.getSkuCode() == null ? null : skuRepo.findBySkuCode(line.getSkuCode()).orElse(null);
            int qty = line.getQty() == null ? 0 : line.getQty();
            int stock = sku == null || sku.getStockLocal() == null ? 0 : sku.getStockLocal();
            if (sku != null && qty > 0 && stock >= qty) {
                line.setFulfillType("SELF_SHIP");
                sku.setStockLocal(stock - qty);
                skuRepo.save(sku);
                selfCount++;
                fulfillment.add(Kv.of("skuCode", sku.getSkuCode(), "styleName", line.getStyleName(), "qty", qty,
                        "fulfillType", "SELF_SHIP", "stockBefore", stock, "stockAfter", stock - qty));
            } else {
                line.setFulfillType("FACTORY_DIRECT");
                factoryCount++;
                fulfillment.add(Kv.of("skuCode", line.getSkuCode(), "styleName", line.getStyleName(), "qty", qty,
                        "fulfillType", "FACTORY_DIRECT", "stock", stock));
            }
            lineRepo.save(line);
        }
        String status = selfCount == 0 ? "WAIT_FACTORY_SHIP" : (factoryCount == 0 ? "WAIT_SELF_SHIP" : "SPLIT_SHIP");
        order.setStatus(status);
        order.setAuditSummary(Kv.of("ruleTotal", ruleResults.size(), "passed", passedCount, "humanOverride", override,
                "ruleResults", ruleResults, "fulfillment", fulfillment));
        order.setAuditAt(LocalDateTime.now());
        orderRepo.save(order);
        audit.log(task.getId(), "ORDER_AUDITED",
                "审单完成：订单 " + orderNo + " → " + status + "（自仓发货 " + selfCount + " 行，厂家直发 " + factoryCount + " 行）",
                Kv.of("orderNo", orderNo, "status", status, "selfShipLines", selfCount, "factoryDirectLines", factoryCount, "fulfillment", fulfillment));
        return TaskOutcome.success(Kv.of("orderNo", orderNo, "status", status, "selfShipLines", selfCount,
                "factoryDirectLines", factoryCount, "humanOverride", override));
    }
}
