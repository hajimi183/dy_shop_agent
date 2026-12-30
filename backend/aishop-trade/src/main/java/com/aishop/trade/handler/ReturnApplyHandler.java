package com.aishop.trade.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.trade.entity.TradeReturnApply;
import com.aishop.trade.repo.TradeReturnApplyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;

/** 流程7：确认后的退货申请取运单号并回读物流状态 */
@Component
@RequiredArgsConstructor
public class ReturnApplyHandler implements TaskHandler, EventTaskBinding {
    private final TradeReturnApplyRepository returnRepo;
    private final ErpAdapter erpAdapter;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "RETURN_APPLY";
    }

    @Override
    public String description() {
        return "退货申请取运单号并核对物流状态";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("RETURN.CONFIRMED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long returnApplyId = TaskDecisions.longVal(event.getPayload(), "returnApplyId", 0L);
        String returnNo = TaskDecisions.str(event.getPayload(), "returnNo");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("申请取运单号：" + returnNo)
                .bizType("RETURN")
                .bizId(returnNo)
                .payload(Kv.of("returnApplyId", returnApplyId))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long returnApplyId = TaskDecisions.longVal(task.getPayload(), "returnApplyId", 0L);
        TradeReturnApply r = returnRepo.findById(returnApplyId).orElseThrow(() -> new BizException("RETURN_NOT_FOUND", "退货申请不存在：" + returnApplyId));
        if (r.getWaybillNo() != null && "IN_TRANSIT".equals(r.getStatus())) {
            return TaskOutcome.success(Kv.of("returnNo", r.getReturnNo(), "waybillNo", r.getWaybillNo(), "status", r.getStatus()));
        }
        String waybillNo = erpAdapter.applyWaybill(Kv.of("returnNo", r.getReturnNo(), "skuCode", r.getSkuCode(), "qty", r.getQty()));
        String tracking = erpAdapter.fetchReturnTracking(waybillNo);
        r.setWaybillNo(waybillNo);
        r.setTrackingStatus(tracking);
        r.setStatus("IN_TRANSIT");
        r.setAppliedAt(LocalDateTime.now());
        returnRepo.save(r);
        audit.log(task.getId(), "WRITE", "已申请取运单号：" + waybillNo + "，物流状态 " + tracking,
                Kv.of("returnNo", r.getReturnNo(), "waybillNo", waybillNo, "trackingStatus", tracking));
        eventService.publish("RETURN.FOLLOW_REQUESTED", EventSources.CHAIN, "RETURN.FOLLOW:" + r.getReturnNo(),
                null, "RETURN", r.getReturnNo(), Kv.of("returnApplyId", r.getId(), "returnNo", r.getReturnNo()));
        return TaskOutcome.success(Kv.of("returnNo", r.getReturnNo(), "waybillNo", waybillNo, "status", "IN_TRANSIT"));
    }
}
