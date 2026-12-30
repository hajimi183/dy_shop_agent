package com.aishop.product.handler;

import com.aishop.adapter.ModelAdapter;
import com.aishop.adapter.mock.MockModelAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.product.entity.ProdImageTask;
import com.aishop.product.repo.ProdImageTaskRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;

/** 流程2：主图视频异步生成（主力/备选模型） */
@Component
@RequiredArgsConstructor
public class VideoGenHandler implements TaskHandler, EventTaskBinding {
    private final ProdImageTaskRepository imageTaskRepo;
    private final ModelAdapter modelAdapter;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "VIDEO_GEN";
    }

    @Override
    public String description() {
        return "异步生成主图视频，主力模型失败切换备选模型";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("VIDEO.GEN_REQUESTED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long imageTaskId = TaskDecisions.longVal(event.getPayload(), "imageTaskId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("主图视频生成：" + (styleName == null ? "#" + imageTaskId : styleName))
                .bizType("IMAGE_TASK")
                .bizId(String.valueOf(imageTaskId))
                .payload(Kv.of("imageTaskId", imageTaskId, "styleId", event.getPayload().get("styleId"), "styleName", styleName))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long imageTaskId = TaskDecisions.longVal(task.getPayload(), "imageTaskId", 0L);
        ProdImageTask imageTask = imageTaskRepo.findById(imageTaskId).orElseThrow(() -> new BizException("IMAGE_TASK_NOT_FOUND", "视频任务不存在：" + imageTaskId));
        imageTask.setStatus("GENERATING");
        imageTaskRepo.save(imageTask);
        String primary = MockModelAdapter.MODEL_VIDEO_PRIMARY;
        String used = primary;
        String url;
        audit.log(task.getId(), "MODEL_CALL", "调用主力视频模型[" + primary + "]", Kv.of("model", primary));
        try {
            url = modelAdapter.generateVideo(primary, imageTask.getPrompt());
        } catch (BizException e) {
            String backup = MockModelAdapter.MODEL_VIDEO_BACKUP;
            audit.log(task.getId(), "MODEL_CALL", "主力视频模型失败：" + e.getMessage() + "，切换备选模型[" + backup + "]", Kv.of("failReason", e.getMessage()));
            used = backup;
            url = modelAdapter.generateVideo(backup, imageTask.getPrompt());
        }
        imageTask.setModelUsed(used);
        imageTask.setImageUrl(url);
        imageTask.setStatus("SUCCESS");
        imageTask.setFinishedAt(LocalDateTime.now());
        imageTaskRepo.save(imageTask);
        audit.log(task.getId(), "WRITE", "主图视频生成完成，使用模型[" + used + "]", Kv.of("imageTaskId", imageTaskId, "videoUrl", url, "modelUsed", used));
        return TaskOutcome.success(Kv.of("imageTaskId", imageTaskId, "videoUrl", url, "modelUsed", used));
    }
}
