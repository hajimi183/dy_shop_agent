package com.aishop.product.handler;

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
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** 流程2：裁成各平台需要的尺寸；该款全部图片完成后触发标题属性生成 */
@Component
@RequiredArgsConstructor
public class ImageCropHandler implements TaskHandler, EventTaskBinding {
    private final ProdImageTaskRepository imageTaskRepo;
    private final EventService eventService;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "IMAGE_CROP";
    }

    @Override
    public String description() {
        return "按各平台尺寸裁图，并在全部图片完成后触发标题属性生成";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("IMAGE.REVIEWED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long imageTaskId = TaskDecisions.longVal(event.getPayload(), "imageTaskId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("裁图：" + (styleName == null ? "#" + imageTaskId : styleName) + " / #" + imageTaskId)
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
        List<String> sizes = List.of("800x800", "750x1000", "1200x1200");
        Map<String, Object> cropped = new LinkedHashMap<>();
        for (String size : sizes) {
            cropped.put(size, "/mock/img/crop/" + imageTaskId + "/" + size);
        }
        imageTask.setCroppedUrls(cropped);
        imageTask.setStatus("SUCCESS");
        imageTask.setFinishedAt(LocalDateTime.now());
        imageTaskRepo.save(imageTask);
        audit.log(task.getId(), "WRITE", "按平台尺寸裁图完成：" + String.join(" / ", sizes),
                Kv.of("imageTaskId", imageTaskId, "croppedUrls", cropped));

        Long styleId = imageTask.getStyleId();
        boolean allDone = false;
        if (styleId != null) {
            List<ProdImageTask> all = imageTaskRepo.findByStyleIdAndMediaType(styleId, "IMAGE");
            allDone = !all.isEmpty() && all.stream().allMatch(t -> "SUCCESS".equals(t.getStatus()));
        }
        if (allDone) {
            audit.log(task.getId(), "CHAIN_TRIGGER", "该款式全部图片已完成审图与裁图，触发标题属性生成", Kv.of("styleId", styleId));
            eventService.publish("STYLE.IMAGES_READY", EventSources.CHAIN, "STYLE.IMAGES_READY:" + styleId,
                    null, "STYLE", String.valueOf(styleId),
                    Kv.of("styleId", styleId, "styleName", imageTask.getStyleName()));
        }
        return TaskOutcome.success(Kv.of("imageTaskId", imageTaskId, "styleId", styleId, "cropped", cropped, "allImagesDone", allDone));
    }
}
