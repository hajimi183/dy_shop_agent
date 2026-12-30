package com.aishop.product.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdStyleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;

@Component
@RequiredArgsConstructor
public class StyleFillCostHandler implements TaskHandler, EventTaskBinding {
    private final ProdStyleRepository styleRepo;
    private final ErpAdapter erpAdapter;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "STYLE_FILL_COST";
    }

    @Override
    public String description() {
        return "新款入池后自动补全成本价";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("STYLE.DISCOVERED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long styleId = TaskDecisions.longVal(event.getPayload(), "styleId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("补全成本价：" + (styleName == null ? "#" + styleId : styleName))
                .bizType("STYLE")
                .bizId(String.valueOf(styleId))
                .payload(Kv.of("styleId", styleId, "styleName", styleName))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long styleId = TaskDecisions.longVal(task.getPayload(), "styleId", 0L);
        ProdStyle style = styleRepo.findById(styleId).orElseThrow(() -> new BizException("STYLE_NOT_FOUND", "款式不存在：" + styleId));
        BigDecimal cost = erpAdapter.fetchCostPrice(style.getFactoryId() == null ? 0L : style.getFactoryId(), style.getName(), style.getCategory());
        style.setCostPrice(cost);
        style.setStatus("COST_FILLED");
        style.setCostFilledAt(LocalDateTime.now());
        styleRepo.save(style);
        audit.log(task.getId(), "WRITE", "补全成本价：¥" + cost,
                Kv.of("styleId", styleId, "costPrice", cost, "status", "COST_FILLED"));
        eventService.publish("STYLE.COST_FILLED", EventSources.CHAIN, "STYLE.COST_FILLED:" + styleId,
                null, "STYLE", String.valueOf(styleId), Kv.of("styleId", styleId, "styleName", style.getName()));
        return TaskOutcome.success(Kv.of("styleId", styleId, "costPrice", cost));
    }
}
