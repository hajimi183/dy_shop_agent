package com.aishop.trade.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.trade.entity.TradePurchaseOrder;
import com.aishop.trade.repo.TradePurchaseOrderRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;

/** 流程6：采购确认后系统调用 ERP 生成采购单，并回读核对 */
@Component
@RequiredArgsConstructor
public class PurchaseCreateHandler implements TaskHandler, EventTaskBinding {
    private final TradePurchaseOrderRepository poRepo;
    private final ErpAdapter erpAdapter;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "PURCHASE_CREATE";
    }

    @Override
    public String description() {
        return "采购确认后生成采购单并回读核对";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("PURCHASE.CONFIRMED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long poId = TaskDecisions.longVal(event.getPayload(), "purchaseOrderId", 0L);
        return TaskRequest.builder()
                .taskType(taskType())
                .title("生成采购单：#" + poId)
                .bizType("PURCHASE")
                .bizId(String.valueOf(poId))
                .payload(Kv.of("purchaseOrderId", poId))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long poId = TaskDecisions.longVal(task.getPayload(), "purchaseOrderId", 0L);
        TradePurchaseOrder po = poRepo.findById(poId).orElseThrow(() -> new BizException("PURCHASE_ORDER_NOT_FOUND", "采购单不存在：" + poId));
        if ("ORDERED".equals(po.getStatus()) && po.getPoNo() != null) {
            return TaskOutcome.success(Kv.of("purchaseOrderId", poId, "poNo", po.getPoNo(), "status", "ORDERED"));
        }
        String poNo = erpAdapter.createPurchaseOrder(Kv.of("skuCode", po.getSkuCode(), "styleName", po.getStyleName(),
                "qty", po.getQty(), "factoryName", po.getFactoryName()));
        po.setPoNo(poNo);
        po.setStatus("ORDERED");
        po.setOrderedAt(LocalDateTime.now());
        poRepo.save(po);
        audit.log(task.getId(), "WRITE", "ERP 侧生成采购单：" + poNo + "（" + po.getSkuCode() + " × " + po.getQty() + "）",
                Kv.of("purchaseOrderId", poId, "poNo", poNo));
        TradePurchaseOrder read = poRepo.findById(poId).orElse(null);
        if (read == null || !"ORDERED".equals(read.getStatus()) || !poNo.equals(read.getPoNo())) {
            throw new BizException("VERIFY_FAILED", "采购单写后核对失败");
        }
        audit.log(task.getId(), "VERIFY", "采购单写后核对通过：" + poNo + " / ORDERED", Kv.of("poNo", poNo, "status", "ORDERED"));
        return TaskOutcome.success(Kv.of("purchaseOrderId", poId, "poNo", poNo, "status", "ORDERED"));
    }
}
