package com.aishop.product.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.EventTaskBinding;
import com.aishop.platform.core.TaskHandler;
import com.aishop.platform.core.TaskOutcome;
import com.aishop.platform.core.TaskRequest;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdFactory;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdFactoryRepository;
import com.aishop.product.repo.ProdStyleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/** 流程1：重点厂家上新扫描 → 新款入池 → 触发补成本、算售价 */
@Component
@RequiredArgsConstructor
public class FactoryScanHandler implements TaskHandler, EventTaskBinding {
    private final ProdFactoryRepository factoryRepo;
    private final ProdStyleRepository styleRepo;
    private final ErpAdapter erpAdapter;
    private final EventService eventService;
    private final AuditService audit;
    private static final AtomicInteger SEQ = new AtomicInteger(0);

    @Override
    public String taskType() {
        return "FACTORY_SCAN";
    }

    @Override
    public String description() {
        return "扫描重点厂家新款，新款入池并触发后续补成本、算售价";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("TIME.FACTORY_SCAN", "HUMAN.FACTORY_SCAN");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        return TaskRequest.builder()
                .taskType(taskType())
                .title("重点厂家上新扫描")
                .bizType("FACTORY_SCAN")
                .bizId("batch")
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        List<ProdFactory> factories = factoryRepo.findByEnabledTrueOrderByIdAsc();
        int created = 0;
        Long lastStyleId = null;
        for (ProdFactory factory : factories) {
            List<Map<String, Object>> drafts = erpAdapter.fetchFactoryNewStyles(factory.getId(), 2);
            for (Map<String, Object> draft : drafts) {
                ProdStyle style = new ProdStyle();
                style.setStyleNo("STY" + Long.toString(System.currentTimeMillis(), 36).toUpperCase() + String.format("%02d", SEQ.incrementAndGet() % 100));
                style.setFactoryId(factory.getId());
                style.setName(String.valueOf(draft.get("name")));
                style.setCategory(String.valueOf(draft.get("category")));
                style.setCategoryName(String.valueOf(draft.get("categoryName")));
                style.setColor(String.valueOf(draft.get("color")));
                style.setStyleTag(String.valueOf(draft.get("styleTag")));
                style.setSeason(String.valueOf(draft.get("season")));
                style.setStatus("NEW");
                style.setSourceType("FACTORY_NEW");
                style.setCreatedAt(LocalDateTime.now());
                styleRepo.save(style);
                created++;
                lastStyleId = style.getId();
                audit.log(task.getId(), "STYLE_FOUND",
                        "厂家[" + factory.getName() + "]发现新款：" + style.getName() + "（品类 " + style.getCategoryName() + "/" + style.getCategory() + "）",
                        Kv.of("styleId", style.getId(), "category", style.getCategory()));
                eventService.publish("STYLE.DISCOVERED", EventSources.CHAIN, "STYLE.DISCOVERED:" + style.getId(),
                        null, "STYLE", String.valueOf(style.getId()),
                        Kv.of("styleId", style.getId(), "styleName", style.getName()));
            }
            factory.setLastScanAt(LocalDateTime.now());
            factoryRepo.save(factory);
        }
        return TaskOutcome.success(Kv.of("factoryCount", factories.size(), "newStyleCount", created, "lastStyleId", lastStyleId));
    }
}
