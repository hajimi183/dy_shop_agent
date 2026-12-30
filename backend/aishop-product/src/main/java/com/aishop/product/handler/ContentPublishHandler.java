package com.aishop.product.handler;

import com.aishop.adapter.ModelAdapter;
import com.aishop.adapter.PlatformAdapter;
import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.common.json.JsonMapConverter;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.product.entity.ProdContentOrder;
import com.aishop.product.repo.ProdContentOrderRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/** 流程4：种草图文/搜推素材——运营选好内容，系统生成并发布 */
@Component
@RequiredArgsConstructor
public class ContentPublishHandler implements TaskHandler, EventTaskBinding {
    private final ProdContentOrderRepository contentRepo;
    private final ModelAdapter modelAdapter;
    private final PlatformAdapter platformAdapter;
    private final AuditService audit;

    @Override
    public String taskType() {
        return "CONTENT_PUBLISH";
    }

    @Override
    public String description() {
        return "生成种草图文/搜推素材内容并发布到店铺";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("CONTENT.CREATED");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long contentId = TaskDecisions.longVal(event.getPayload(), "contentId", 0L);
        return TaskRequest.builder()
                .taskType(taskType())
                .title("种草内容生成发布：#" + contentId)
                .shopId(event.getShopId())
                .bizType("CONTENT")
                .bizId(String.valueOf(contentId))
                .payload(Kv.of("contentId", contentId))
                .createdBy("EVENT:" + event.getSource())
                .build();
    }

    @Override
    public TaskOutcome execute(MpTask task) {
        Long contentId = TaskDecisions.longVal(task.getPayload(), "contentId", 0L);
        ProdContentOrder content = contentRepo.findById(contentId).orElseThrow(() -> new BizException("CONTENT_NOT_FOUND", "内容单不存在：" + contentId));
        String copy = modelAdapter.generateCopy(content.getBrief() + "，款式：" + content.getStyleName());
        Map<String, Object> body = Kv.of("copy", copy, "images", List.of("/mock/img/gen/" + (contentId % 100 + 1)), "contentType", content.getContentType());
        String externalId = platformAdapter.publishContent(content.getShopId(), content.getStyleId(), body);
        content.setTitle(("SEEDING".equals(content.getContentType()) ? "种草图文：" : "搜推素材：") + content.getStyleName());
        content.setBody(body);
        content.setExternalId(externalId);
        content.setStatus("PUBLISHED");
        content.setPublishedAt(LocalDateTime.now());
        contentRepo.save(content);
        audit.log(task.getId(), "WRITE", "内容生成并发布完成，外部内容 ID：" + externalId,
                Kv.of("contentId", contentId, "externalId", externalId, "copy", copy));
        return TaskOutcome.success(Kv.of("contentId", contentId, "externalId", externalId, "title", content.getTitle()));
    }
}
