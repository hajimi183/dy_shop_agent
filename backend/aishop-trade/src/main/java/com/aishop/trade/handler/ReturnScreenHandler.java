package com.aishop.trade.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.constant.Roles;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.trade.entity.TradeReturnApply;
import com.aishop.trade.repo.TradeReturnApplyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** 流程7：每周一批，系统先筛出退货候选人，人工勾选确认后为选中项申请取运单号 */
@Component
@RequiredArgsConstructor
public class ReturnScreenHandler implements TaskHandler, EventTaskBinding {
    private final TradeReturnApplyRepository returnRepo;
    private final ErpAdapter erpAdapter;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "RETURN_SCREEN";
    }

    @Override
    public String description() {
        return "每周退货批次：系统筛选候选人，人工勾选确认后进入取运单号流程";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("TIME.RETURN_WEEKLY", "HUMAN.RETURN_BATCH");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        return TaskRequest.builder()
                .taskType(taskType())
                .title("每周退货批次筛选")
                .bizType("RETURN")
                .bizId("weekly")
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        String batchNo = "RT" + LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE);
        Map<String, Object> decision = TaskDecisions.get(task);
        if (decision == null) {
            List<TradeReturnApply> rows = returnRepo.findByBatchNoOrderByIdAsc(batchNo);
            if (rows.isEmpty()) {
                List<Map<String, Object>> candidates = erpAdapter.fetchReturnCandidates();
                for (Map<String, Object> c : candidates) {
                    TradeReturnApply r = new TradeReturnApply();
                    r.setReturnNo(String.valueOf(c.get("returnNo")));
                    r.setBatchNo(batchNo);
                    r.setOrderNo(String.valueOf(c.get("orderNo")));
                    r.setSkuCode(String.valueOf(c.get("skuCode")));
                    r.setStyleName(String.valueOf(c.get("styleName")));
                    r.setQty(((Number) c.getOrDefault("qty", 1)).intValue());
                    r.setReason(String.valueOf(c.get("reason")));
                    r.setStatus("CANDIDATE");
                    r.setCreatedAt(LocalDateTime.now());
                    returnRepo.save(r);
                }
                rows = returnRepo.findByBatchNoOrderByIdAsc(batchNo);
                audit.log(task.getId(), "RETURN_SCREENED", "系统筛出 " + rows.size() + " 个退货候选，批次 " + batchNo,
                        Kv.of("batchNo", batchNo, "candidateCount", rows.size()));
            }
            List<Map<String, Object>> items = new ArrayList<>();
            for (TradeReturnApply r : rows) {
                if (!"CANDIDATE".equals(r.getStatus())) {
                    continue;
                }
                items.add(Kv.of("value", r.getReturnNo(),
                        "label", r.getStyleName() + " / 订单 " + r.getOrderNo(),
                        "desc", r.getReason() + " × " + r.getQty() + "（编码 " + r.getSkuCode() + "）"));
            }
            if (items.isEmpty()) {
                return TaskOutcome.success(Kv.of("batchNo", batchNo, "skipped", true, "reason", "本批次没有待确认的退货候选"));
            }
            HumanRequest hr = HumanRequest.builder()
                    .title("每周退货批次确认：" + batchNo)
                    .description("系统已筛出 " + items.size() + " 个退货候选，请勾选确认。确认后系统自动申请取运单号、跟进物流，签收后自动完成。")
                    .assigneeRole(Roles.OPERATOR)
                    .cardType("CHECKBOX")
                    .context(Kv.of("batchNo", batchNo, "items", items))
                    .build();
            return TaskOutcome.waitingHuman(hr);
        }

        List<String> selected = new ArrayList<>();
        Object selectedObj = decision.get("selected");
        if (selectedObj instanceof List<?> l) {
            for (Object o : l) {
                selected.add(String.valueOf(o));
            }
        }
        List<TradeReturnApply> rows = returnRepo.findByBatchNoOrderByIdAsc(batchNo);
        int confirmed = 0;
        int cancelled = 0;
        for (TradeReturnApply r : rows) {
            if (!"CANDIDATE".equals(r.getStatus())) {
                continue;
            }
            if (selected.contains(r.getReturnNo())) {
                r.setStatus("CONFIRMED");
                returnRepo.save(r);
                confirmed++;
                eventService.publish("RETURN.CONFIRMED", EventSources.CHAIN, "RETURN.APPLY:" + r.getReturnNo(),
                        null, "RETURN", r.getReturnNo(), Kv.of("returnApplyId", r.getId(), "returnNo", r.getReturnNo()));
            } else {
                r.setStatus("CANCELLED");
                returnRepo.save(r);
                cancelled++;
            }
        }
        audit.log(task.getId(), "HUMAN_APPLIED", "人工勾选 " + confirmed + " 个退货候选，取消 " + cancelled + " 个，已为选中项生成取运单号任务",
                Kv.of("batchNo", batchNo, "selected", selected, "confirmed", confirmed, "cancelled", cancelled));
        return TaskOutcome.success(Kv.of("batchNo", batchNo, "confirmed", confirmed, "cancelled", cancelled));
    }
}
