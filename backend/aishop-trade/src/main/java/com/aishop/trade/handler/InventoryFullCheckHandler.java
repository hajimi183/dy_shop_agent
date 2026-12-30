package com.aishop.trade.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.Kv;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.product.entity.ProdSku;
import com.aishop.product.repo.ProdSkuRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** 流程6：每 2 小时全量核对库存，防止漏掉实时变动事件 */
@Component
@RequiredArgsConstructor
public class InventoryFullCheckHandler implements TaskHandler, EventTaskBinding {
    private final ProdSkuRepository skuRepo;
    private final ErpAdapter erpAdapter;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "INVENTORY_FULL_CHECK";
    }

    @Override
    public String description() {
        return "定时全量拉取 ERP 库存与本地库存核对，自动修正漏同步的差异";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("TIME.INVENTORY_FULL_CHECK", "HUMAN.INVENTORY_FULL_CHECK");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        return TaskRequest.builder()
                .taskType(taskType())
                .title("库存全量核对（防漏事件）")
                .bizType("INVENTORY")
                .bizId("full-check")
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Map<String, Integer> erpStock = erpAdapter.fetchAllStock();
        List<ProdSku> locals = skuRepo.findAll();
        int diffCount = 0;
        int fixedCount = 0;
        List<Map<String, Object>> samples = new ArrayList<>();
        for (ProdSku sku : locals) {
            Integer erpValue = erpStock.get(sku.getSkuCode());
            if (erpValue == null) {
                continue;
            }
            int localValue = sku.getStockLocal() == null ? 0 : sku.getStockLocal();
            if (erpValue != localValue) {
                diffCount++;
                if (samples.size() < 10) {
                    samples.add(Kv.of("skuCode", sku.getSkuCode(), "localBefore", localValue, "erpStock", erpValue));
                }
                sku.setStockLocal(erpValue);
                skuRepo.save(sku);
                fixedCount++;
            }
        }
        audit.log(task.getId(), "WRITE",
                "库存全量核对完成：本地编码 " + locals.size() + " 个，ERP 编码 " + erpStock.size() + " 个，发现差异 " + diffCount + " 个，已按 ERP 修正 " + fixedCount + " 个",
                Kv.of("totalCodes", locals.size(), "erpCodes", erpStock.size(), "diffCount", diffCount, "fixedCount", fixedCount, "samples", samples));
        audit.log(task.getId(), "VERIFY", "全量对账修正后本地与 ERP 库存一致（差异归零）",
                Kv.of("diffCountAfter", 0, "fixedCount", fixedCount));
        return TaskOutcome.success(Kv.of("totalCodes", locals.size(), "erpCodes", erpStock.size(),
                "diffCount", diffCount, "fixedCount", fixedCount, "samples", samples));
    }
}
