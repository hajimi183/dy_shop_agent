package com.aishop.product.handler;

import com.aishop.adapter.ModelAdapter;
import com.aishop.adapter.mock.MockModelAdapter;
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

import java.time.LocalDateTime;
import java.util.List;

/** 流程2：异步出图，主力模型失败自动切换备选模型 */
@Component
@RequiredArgsConstructor
public class ImageGenHandler implements TaskHandler, EventTaskBinding {
    private final ProdImageTaskRepository imageTaskRepo;
    private final ModelAdapter modelAdapter;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "IMAGE_GEN";
    }

    @Override
    public String description() {
        return "异步生成商品图：主力模型失败时自动切换备选模型";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("IMAGE.GEN_REQUESTED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long imageTaskId = TaskDecisions.longVal(event.getPayload(), "imageTaskId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        String shotType = TaskDecisions.str(event.getPayload(), "shotType");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("AI出图：" + (styleName == null ? "#" + imageTaskId : styleName) + " / " + shotType)
                .bizType("IMAGE_TASK")
                .bizId(String.valueOf(imageTaskId))
                .payload(Kv.of("imageTaskId", imageTaskId, "styleId", event.getPayload().get("styleId"),
                        "styleName", styleName, "shotType", shotType))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long imageTaskId = TaskDecisions.longVal(task.getPayload(), "imageTaskId", 0L);
        ProdImageTask imageTask = imageTaskRepo.findById(imageTaskId).orElseThrow(() -> new BizException("IMAGE_TASK_NOT_FOUND", "出图任务不存在：" + imageTaskId));
        imageTask.setStatus("GENERATING");
        imageTaskRepo.save(imageTask);
        String primary = imageTask.getModelPrimary() == null ? MockModelAdapter.MODEL_IMAGE_PRIMARY : imageTask.getModelPrimary();
        String used = primary;
        String url;
        audit.log(task.getId(), "MODEL_CALL", "调用主力出图模型[" + primary + "]生成：" + imageTask.getShotType(), Kv.of("model", primary));
        try {
            url = modelAdapter.generateImage(primary, imageTask.getPrompt());
        } catch (BizException e) {
            String backup = MockModelAdapter.MODEL_IMAGE_BACKUP;
            audit.log(task.getId(), "MODEL_CALL", "主力模型[" + primary + "]失败：" + e.getMessage() + "，自动切换备选模型[" + backup + "]",
                    Kv.of("primary", primary, "backup", backup, "failReason", e.getMessage()));
            used = backup;
            url = modelAdapter.generateImage(backup, imageTask.getPrompt());
        }
        imageTask.setModelUsed(used);
        imageTask.setImageUrl(url);
        imageTask.setStatus("GENERATED");
        imageTask.setFinishedAt(LocalDateTime.now());
        imageTaskRepo.save(imageTask);
        audit.log(task.getId(), "WRITE", "出图完成，实际使用模型[" + used + "]", Kv.of("imageTaskId", imageTaskId, "imageUrl", url, "modelUsed", used));
        eventService.publish("IMAGE.GENERATED", EventSources.CHAIN, "IMAGE.GENERATED:" + imageTaskId,
                null, "IMAGE_TASK", String.valueOf(imageTaskId),
                Kv.of("imageTaskId", imageTaskId, "styleId", imageTask.getStyleId(), "styleName", imageTask.getStyleName()));
        return TaskOutcome.success(Kv.of("imageTaskId", imageTaskId, "imageUrl", url, "modelUsed", used));
    }
}
