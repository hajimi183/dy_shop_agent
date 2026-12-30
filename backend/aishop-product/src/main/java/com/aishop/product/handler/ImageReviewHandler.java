package com.aishop.product.handler;

import com.aishop.adapter.ModelAdapter;
import com.aishop.adapter.model.ReviewResult;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.constant.EventSources;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.platform.service.EventService;
import com.aishop.product.entity.ProdImageTask;
import com.aishop.product.repo.ProdImageTaskRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.util.List;

/** 流程2：图出来后先过一遍 AI 审图，通过才继续裁图 */
@Component
@RequiredArgsConstructor
public class ImageReviewHandler implements TaskHandler, EventTaskBinding {
    private final ProdImageTaskRepository imageTaskRepo;
    private final ModelAdapter modelAdapter;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "IMAGE_REVIEW";
    }

    @Override
    public String description() {
        return "AI 审图：对生成图片做清晰度、主体完整度、合规性检查";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("IMAGE.GENERATED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long imageTaskId = TaskDecisions.longVal(event.getPayload(), "imageTaskId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("AI审图：" + (styleName == null ? "#" + imageTaskId : styleName) + " / #" + imageTaskId)
                .bizType("IMAGE_TASK")
                .bizId(String.valueOf(imageTaskId))
                .payload(Kv.of("imageTaskId", imageTaskId, "styleId", event.getPayload().get("styleId"), "styleName", styleName))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long imageTaskId = TaskDecisions.longVal(task.getPayload(), "imageTaskId", 0L);
        ProdImageTask imageTask = imageTaskRepo.findById(imageTaskId).orElseThrow(() -> new BizException("IMAGE_TASK_NOT_FOUND", "出图任务不存在：" + imageTaskId));
        if (imageTask.getImageUrl() == null) {
            throw new BizException("IMAGE_MISSING", "出图任务尚无图片地址，无法审图：" + imageTaskId);
        }
        ReviewResult result = modelAdapter.reviewImage(imageTask.getImageUrl());
        audit.log(task.getId(), "AI_REVIEW", result.comment(),
                Kv.of("imageTaskId", imageTaskId, "passed", result.passed(), "score", result.score()));
        if (!result.passed()) {
            throw new BizException("AI_REVIEW_REJECTED", result.comment());
        }
        imageTask.setReviewResult(Kv.of("passed", true, "score", result.score(), "comment", result.comment()));
        imageTaskRepo.save(imageTask);
        eventService.publish("IMAGE.REVIEWED", EventSources.CHAIN, "IMAGE.REVIEWED:" + imageTaskId,
                null, "IMAGE_TASK", String.valueOf(imageTaskId),
                Kv.of("imageTaskId", imageTaskId, "styleId", imageTask.getStyleId(), "styleName", imageTask.getStyleName()));
        return TaskOutcome.success(Kv.of("imageTaskId", imageTaskId, "score", result.score()));
    }
}
