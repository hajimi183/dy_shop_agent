package com.aishop.trade.handler;

import com.aishop.adapter.ErpAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.trade.entity.TradeReturnApply;
import com.aishop.trade.repo.TradeReturnApplyRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;

/** 流程7：自动跟进物流，签收后自动完成退货单 */
@Component
@RequiredArgsConstructor
public class ReturnFollowHandler implements TaskHandler, EventTaskBinding {
    private final TradeReturnApplyRepository returnRepo;
    private final ErpAdapter erpAdapter;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "RETURN_FOLLOW";
    }

    @Override
    public String description() {
        return "自动跟进退货物流，签收后自动完成";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("RETURN.FOLLOW_REQUESTED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long returnApplyId = TaskDecisions.longVal(event.getPayload(), "returnApplyId", 0L);
        String returnNo = TaskDecisions.str(event.getPayload(), "returnNo");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("跟进退货物流：" + returnNo)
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
        if (r.getWaybillNo() == null) {
            throw new BizException("WAYBILL_MISSING", "退货单尚未取到运单号，无法跟进物流");
        }
        String tracking = erpAdapter.fetchReturnTracking(r.getWaybillNo());
        r.setTrackingStatus(tracking);
        audit.log(task.getId(), "TRACKING_READ", "查询物流状态：" + r.getWaybillNo() + " → " + tracking,
                Kv.of("returnNo", r.getReturnNo(), "waybillNo", r.getWaybillNo(), "trackingStatus", tracking));
        if ("SIGNED".equals(tracking)) {
            r.setStatus("COMPLETED");
            r.setCompletedAt(LocalDateTime.now());
            returnRepo.save(r);
            audit.log(task.getId(), "WRITE", "物流已签收，退货单自动完成：" + r.getReturnNo(), Kv.of("returnNo", r.getReturnNo(), "status", "COMPLETED"));
        } else {
            returnRepo.save(r);
        }
        return TaskOutcome.success(Kv.of("returnNo", r.getReturnNo(), "trackingStatus", tracking, "status", r.getStatus()));
    }
}
