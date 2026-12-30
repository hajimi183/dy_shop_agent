package com.aishop.trade.handler;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdSku;
import com.aishop.product.repo.ProdSkuRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.util.List;

/** 流程6：ERP 库存变动实时同步到本地库存，低于预警线触发采购预警 */
@Component
@RequiredArgsConstructor
public class InventorySyncHandler implements TaskHandler, EventTaskBinding {
    private final ProdSkuRepository skuRepo;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "INVENTORY_SYNC";
    }

    @Override
    public String description() {
        return "库存变动实时同步；低于预警线时触发采购预警";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("INVENTORY.CHANGED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        String skuCode = TaskDecisions.str(event.getPayload(), "skuCode");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("库存实时同步：" + skuCode)
                .bizType("SKU")
                .bizId(skuCode)
                .payload(Kv.of("skuCode", skuCode, "newStock", event.getPayload().get("newStock")))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        String skuCode = TaskDecisions.str(task.getPayload(), "skuCode");
        ProdSku sku = skuRepo.findBySkuCode(skuCode).orElseThrow(() -> new BizException("SKU_NOT_FOUND", "商品编码不存在：" + skuCode));
        int newStock = (int) TaskDecisions.longVal(task.getPayload(), "newStock", 0L);
        if (newStock < 0) {
            newStock = 0;
        }
        int before = sku.getStockLocal() == null ? 0 : sku.getStockLocal();
        sku.setStockLocal(newStock);
        skuRepo.save(sku);
        audit.logSnapshot(task.getId(), "WRITE", "实时同步 ERP 库存变动：" + skuCode + " " + before + " → " + newStock,
                Kv.of("skuCode", skuCode, "stockLocal", before),
                Kv.of("skuCode", skuCode, "stockLocal", newStock), null);
        Integer readBack = skuRepo.findBySkuCode(skuCode).map(ProdSku::getStockLocal).orElse(null);
        if (readBack == null || readBack != newStock) {
            throw new BizException("VERIFY_FAILED", "库存写后核对失败：回读 " + readBack + "，期望 " + newStock);
        }
        audit.log(task.getId(), "VERIFY", "库存写后核对通过：回读 " + readBack + " 与 ERP 推送一致", Kv.of("skuCode", skuCode, "stockLocal", readBack));
        int warningLine = sku.getWarningLine() == null ? 5 : sku.getWarningLine();
        boolean low = newStock < warningLine;
        if (low) {
            audit.log(task.getId(), "CHAIN_TRIGGER", "库存 " + newStock + " 低于预警线 " + warningLine + "，触发采购预警", Kv.of("skuCode", skuCode));
            eventService.publish("INVENTORY.LOW_STOCK", EventSources.CHAIN,
                    "INVENTORY.LOW_STOCK:" + skuCode + ":" + newStock + ":" + LocalDate.now(),
                    null, "SKU", skuCode, Kv.of("skuCode", skuCode, "stock", newStock, "warningLine", warningLine));
        }
        return TaskOutcome.success(Kv.of("skuCode", skuCode, "before", before, "newStock", newStock, "lowWarning", low));
    }
}
