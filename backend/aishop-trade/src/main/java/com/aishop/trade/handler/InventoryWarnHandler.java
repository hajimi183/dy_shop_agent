package com.aishop.trade.handler;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.constant.Roles;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdFactory;
import com.aishop.product.entity.ProdSku;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdFactoryRepository;
import com.aishop.product.repo.ProdSkuRepository;
import com.aishop.product.repo.ProdStyleRepository;
import com.aishop.trade.entity.TradePurchaseOrder;
import com.aishop.trade.repo.TradePurchaseOrderRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/** 流程6：库存低于预警线 → 提醒发到采购手里，采购确认后系统生成采购单 */
@Component
@RequiredArgsConstructor
public class InventoryWarnHandler implements TaskHandler, EventTaskBinding {
    private final ProdSkuRepository skuRepo;
    private final ProdStyleRepository styleRepo;
    private final ProdFactoryRepository factoryRepo;
    private final TradePurchaseOrderRepository poRepo;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "INVENTORY_WARN";
    }

    @Override
    public String description() {
        return "库存预警：生成采购提醒转给采购确认，确认后生成采购单";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("INVENTORY.LOW_STOCK");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        String skuCode = TaskDecisions.str(event.getPayload(), "skuCode");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("库存预警：" + skuCode)
                .bizType("SKU")
                .bizId(skuCode)
                .payload(Kv.of("skuCode", skuCode, "stock", event.getPayload().get("stock"), "warningLine", event.getPayload().get("warningLine")))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        String skuCode = TaskDecisions.str(task.getPayload(), "skuCode");
        ProdSku sku = skuRepo.findBySkuCode(skuCode).orElseThrow(() -> new BizException("SKU_NOT_FOUND", "商品编码不存在：" + skuCode));
        Map<String, Object> decision = TaskDecisions.get(task);
        TradePurchaseOrder po = poRepo.findBySkuCodeAndStatusIn(skuCode, List.of("WAITING_CONFIRM")).stream().findFirst().orElse(null);

        if (decision == null) {
            List<TradePurchaseOrder> open = poRepo.findBySkuCodeAndStatusIn(skuCode, List.of("CONFIRMED", "ORDERED"));
            if (!open.isEmpty()) {
                audit.log(task.getId(), "SKIP", "该编码已存在待执行/已生成的采购单：" + open.get(0).getPoNo() + "，跳过重复提醒");
                return TaskOutcome.success(Kv.of("skuCode", skuCode, "skipped", true, "poNo", open.get(0).getPoNo()));
            }
            if (po == null) {
                int stock = sku.getStockLocal() == null ? 0 : sku.getStockLocal();
                int warning = sku.getWarningLine() == null ? 5 : sku.getWarningLine();
                int qty = Math.max(warning * 3 - stock, 20);
                String factoryName = "默认合作厂家";
                if (sku.getStyleId() != null) {
                    ProdStyle style = styleRepo.findById(sku.getStyleId()).orElse(null);
                    if (style != null && style.getFactoryId() != null) {
                        factoryName = factoryRepo.findById(style.getFactoryId()).map(ProdFactory::getName).orElse(factoryName);
                    }
                }
                po = new TradePurchaseOrder();
                po.setSkuCode(skuCode);
                po.setStyleName(sku.getStyleName());
                po.setFactoryName(factoryName);
                po.setQty(qty);
                po.setTriggerStock(stock);
                po.setWarningLine(warning);
                po.setStatus("WAITING_CONFIRM");
                po.setCreatedAt(LocalDateTime.now());
                poRepo.save(po);
                audit.log(task.getId(), "PURCHASE_REMINDER", "库存 " + stock + " 低于预警线 " + warning + "，生成采购提醒：" + skuCode + " 建议采购 " + qty + " 件",
                        Kv.of("purchaseOrderId", po.getId(), "qty", qty, "stock", stock, "warningLine", warning));
            }
            HumanRequest hr = HumanRequest.builder()
                    .title("库存预警：采购确认 " + skuCode)
                    .description("商品「" + sku.getStyleName() + "」当前库存 " + sku.getStockLocal() + "，低于预警线 " + sku.getWarningLine()
                            + "，建议向[" + po.getFactoryName() + "]采购 " + po.getQty() + " 件。采购确认后系统自动生成采购单。")
                    .assigneeRole(Roles.PURCHASER)
                    .cardType("OPTIONS")
                    .context(Kv.of("purchaseOrderId", po.getId(), "skuCode", skuCode, "styleName", sku.getStyleName(),
                            "stock", sku.getStockLocal(), "warningLine", sku.getWarningLine(), "suggestedQty", po.getQty(),
                            "factoryName", po.getFactoryName()))
                    .options(List.of(
                            Kv.of("key", "confirm", "label", "确认生成采购单（" + po.getQty() + " 件）", "desc", "系统将向 [" + po.getFactoryName() + "] 生成采购单"),
                            Kv.of("key", "ignore", "label", "暂不采购", "desc", "关闭本次预警")))
                    .build();
            return TaskOutcome.waitingHuman(hr);
        }

        if (po == null) {
            throw new BizException("PURCHASE_ORDER_NOT_FOUND", "找不到待确认的采购提醒：" + skuCode);
        }
        String action = TaskDecisions.str(decision, "action");
        if ("confirm".equals(action)) {
            po.setStatus("CONFIRMED");
            po.setConfirmedAt(LocalDateTime.now());
            poRepo.save(po);
            audit.log(task.getId(), "HUMAN_APPLIED", "采购已确认，系统开始生成采购单：" + po.getQty() + " 件 " + skuCode,
                    Kv.of("purchaseOrderId", po.getId(), "qty", po.getQty()));
            eventService.publish("PURCHASE.CONFIRMED", EventSources.CHAIN, "PURCHASE.CREATE:" + po.getId(),
                    null, "PURCHASE", String.valueOf(po.getId()), Kv.of("purchaseOrderId", po.getId()));
            return TaskOutcome.success(Kv.of("skuCode", skuCode, "action", action, "purchaseOrderId", po.getId()));
        }
        po.setStatus("IGNORED");
        poRepo.save(po);
        audit.log(task.getId(), "HUMAN_APPLIED", "采购选择暂不采购，预警关闭", Kv.of("purchaseOrderId", po.getId()));
        return TaskOutcome.success(Kv.of("skuCode", skuCode, "action", action, "purchaseOrderId", po.getId()));
    }
}
