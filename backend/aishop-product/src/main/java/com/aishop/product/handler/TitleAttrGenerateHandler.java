package com.aishop.product.handler;

import com.aishop.common.BizException;
import com.aishop.common.Kv;
import com.aishop.platform.core.*;
import com.aishop.platform.entity.MpEvent;
import com.aishop.platform.entity.MpTask;
import com.aishop.platform.service.AuditService;
import com.aishop.product.entity.ProdPlatformContent;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdPlatformContentRepository;
import com.aishop.product.repo.ProdStyleRepository;
import com.aishop.product.service.TitleAttributeService;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

/** 流程3：标题从词库+标签生成，属性经平台映射表翻译成各平台叫法 */
@Component
@RequiredArgsConstructor
public class TitleAttrGenerateHandler implements TaskHandler, EventTaskBinding {
    private final ProdStyleRepository styleRepo;
    private final ProdPlatformContentRepository contentRepo;
    private final TitleAttributeService titleAttributeService;
    private final AuditService audit;

    private static final List<String> PLATFORMS = List.of("TAOBAO", "PDD", "DOUYIN", "KUAISHOU");

    @Override
    public String taskType() {
        return "TITLE_ATTR_GENERATE";
    }

    @Override
    public String description() {
        return "按平台生成标题（词库+标签）与类目属性（映射表翻译）";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("STYLE.IMAGES_READY");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long styleId = TaskDecisions.longVal(event.getPayload(), "styleId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("生成标题与属性：" + (styleName == null ? "#" + styleId : styleName))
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
        List<String> titles = new ArrayList<>();
        for (String platform : PLATFORMS) {
            TitleAttributeService.GeneratedContent gc = titleAttributeService.generate(style, platform);
            ProdPlatformContent content = contentRepo.findByStyleIdAndPlatform(styleId, platform).orElseGet(() -> {
                ProdPlatformContent c = new ProdPlatformContent();
                c.setStyleId(styleId);
                c.setPlatform(platform);
                return c;
            });
            content.setTitle(gc.title());
            content.setAttributes(gc.attributes());
            content.setCreatedAt(LocalDateTime.now());
            contentRepo.save(content);
            titles.add(platform + "：" + gc.title());
        }
        style.setStatus("CONTENT_READY");
        style.setContentReadyAt(LocalDateTime.now());
        styleRepo.save(style);
        audit.log(task.getId(), "WRITE", "生成 " + PLATFORMS.size() + " 个平台的标题与属性，款式内容就绪", Kv.of("styleId", styleId, "titles", titles));
        return TaskOutcome.success(Kv.of("styleId", styleId, "platforms", PLATFORMS, "titles", titles));
    }
}
