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
import com.aishop.product.entity.ProdModelImage;
import com.aishop.product.entity.ProdOutfit;
import com.aishop.product.entity.ProdStyle;
import com.aishop.product.repo.ProdImageTaskRepository;
import com.aishop.product.repo.ProdModelImageRepository;
import com.aishop.product.repo.ProdOutfitRepository;
import com.aishop.product.repo.ProdStyleRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.*;

/** 流程2：AI 按标签和配色规则把衣服和模特配成一套，生成出图任务（每张图一条记录） */
@Component
@RequiredArgsConstructor
public class OutfitMatchHandler implements TaskHandler, EventTaskBinding {
    private final ProdStyleRepository styleRepo;
    private final ProdModelImageRepository modelImageRepo;
    private final ProdOutfitRepository outfitRepo;
    private final ProdImageTaskRepository imageTaskRepo;
    private final EventService eventService;
    private final AuditService audit;

    private static final Map<String, String> COLOR_GROUP = Map.of(
            "米白", "浅色", "白色", "浅色", "浅灰", "浅色",
            "黑色", "深色",
            "卡其", "大地色", "焦糖", "大地色",
            "雾霾蓝", "冷色", "豆绿", "冷色");

    @Override
    public String taskType() {
        return "OUTFIT_MATCH";
    }

    @Override
    public String description() {
        return "按标签与配色规则为款式匹配模特底图，生成搭配方案和出图任务";
    }

    @Override
    public List<String> eventTypes() {
        return List.of("STYLE.READY");
    }

    @Override
    public TaskRequest toTaskRequest(MpEvent event) {
        Long styleId = TaskDecisions.longVal(event.getPayload(), "styleId", 0L);
        String styleName = TaskDecisions.str(event.getPayload(), "styleName");
        return TaskRequest.builder()
                .taskType(taskType())
                .title("搭配出图：" + (styleName == null ? "#" + styleId : styleName))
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
        List<ProdModelImage> models = modelImageRepo.findByEnabledTrueOrderByIdAsc();
        if (models.isEmpty()) {
            throw new BizException("NO_MODEL_IMAGE", "没有可用的模特底图");
        }
        ProdModelImage best = null;
        int bestScore = -1;
        Map<String, Object> bestDetail = null;
        for (ProdModelImage model : models) {
            boolean seasonMatch = style.getSeason() != null && style.getSeason().equals(model.getSeason());
            boolean tagMatch = style.getStyleTag() != null && style.getStyleTag().equals(model.getStyleTag());
            String sg = COLOR_GROUP.getOrDefault(style.getColor(), "其他");
            String mg = COLOR_GROUP.getOrDefault(model.getColor(), "其他");
            int colorScore;
            if (sg.equals(mg)) {
                colorScore = 25;
            } else if (("浅色".equals(sg) && "深色".equals(mg)) || ("深色".equals(sg) && "浅色".equals(mg))
                    || ("大地色".equals(sg) && "冷色".equals(mg)) || ("冷色".equals(sg) && "大地色".equals(mg))) {
                colorScore = 15;
            } else {
                colorScore = 5;
            }
            int score = 10 + (seasonMatch ? 30 : 0) + (tagMatch ? 30 : 0) + colorScore;
            if (score > bestScore) {
                bestScore = score;
                best = model;
                bestDetail = Kv.of("seasonMatch", seasonMatch, "tagMatch", tagMatch, "colorScore", colorScore, "styleColorGroup", sg, "modelColorGroup", mg);
            }
        }

        ProdOutfit outfit = new ProdOutfit();
        outfit.setOutfitNo("OF" + Long.toString(System.currentTimeMillis(), 36).toUpperCase());
        outfit.setStyleId(styleId);
        outfit.setStyleName(style.getName());
        outfit.setModelImageId(best.getId());
        outfit.setModelImageUrl(best.getImageUrl());
        outfit.setMatchScore(bestScore);
        outfit.setMatchDetail(bestDetail == null ? null : bestDetail.toString());
        outfit.setMatchInfo(bestDetail);
        outfit.setStatus("GENERATING");
        outfit.setCreatedAt(LocalDateTime.now());
        outfitRepo.save(outfit);
        audit.log(task.getId(), "OUTFIT_MATCHED",
                "按标签+配色规则匹配模特底图[" + best.getCode() + " " + best.getName() + "]，匹配分 " + bestScore,
                Kv.of("outfitId", outfit.getId(), "modelImageId", best.getId(), "matchScore", bestScore, "matchInfo", bestDetail));

        String[][] shots = {{"MODEL_MAIN", "模特上身主图"}, {"DETAIL", "面料细节图"}, {"SCENE", "场景氛围图"}};
        int imageCount = 0;
        Long firstTaskId = null;
        for (String[] shot : shots) {
            ProdImageTask imageTask = new ProdImageTask();
            imageTask.setStyleId(styleId);
            imageTask.setStyleName(style.getName());
            imageTask.setOutfitId(outfit.getId());
            imageTask.setShotType(shot[0]);
            imageTask.setMediaType("IMAGE");
            imageTask.setPrompt(style.getSeason() + style.getStyleTag() + style.getColor() + style.getCategoryName() + "，" + shot[1] + "，电商棚拍，高清");
            imageTask.setModelPrimary("seedream-3.0");
            imageTask.setStatus("QUEUED");
            imageTask.setCreatedAt(LocalDateTime.now());
            imageTaskRepo.save(imageTask);
            imageCount++;
            if (firstTaskId == null) {
                firstTaskId = imageTask.getId();
            }
            eventService.publish("IMAGE.GEN_REQUESTED", EventSources.CHAIN, "IMAGE.GEN:" + imageTask.getId(),
                    null, "IMAGE_TASK", String.valueOf(imageTask.getId()),
                    Kv.of("imageTaskId", imageTask.getId(), "styleId", styleId, "styleName", style.getName(), "shotType", shot[0]));
        }
        int videoCount = 0;
        if (styleId % 3 == 0) {
            ProdImageTask videoTask = new ProdImageTask();
            videoTask.setStyleId(styleId);
            videoTask.setStyleName(style.getName());
            videoTask.setOutfitId(outfit.getId());
            videoTask.setShotType("MAIN_VIDEO");
            videoTask.setMediaType("VIDEO");
            videoTask.setPrompt(style.getColor() + style.getCategoryName() + "，模特走秀 5 秒主图视频");
            videoTask.setModelPrimary("kling-v2");
            videoTask.setStatus("QUEUED");
            videoTask.setCreatedAt(LocalDateTime.now());
            imageTaskRepo.save(videoTask);
            videoCount++;
            eventService.publish("VIDEO.GEN_REQUESTED", EventSources.CHAIN, "VIDEO.GEN:" + videoTask.getId(),
                    null, "IMAGE_TASK", String.valueOf(videoTask.getId()),
                    Kv.of("imageTaskId", videoTask.getId(), "styleId", styleId, "styleName", style.getName(), "shotType", "MAIN_VIDEO"));
        }
        return TaskOutcome.success(Kv.of("outfitId", outfit.getId(), "modelImageId", best.getId(),
                "matchScore", bestScore, "imageTasks", imageCount, "videoTasks", videoCount, "firstImageTaskId", firstTaskId));
    }
}
