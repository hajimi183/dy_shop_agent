package com.aishop.adapter.mock;

import com.aishop.adapter.ModelAdapter;
import com.aishop.adapter.model.ReviewResult;
import com.aishop.common.BizException;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

@Component
@RequiredArgsConstructor
public class MockModelAdapter implements ModelAdapter {
    private final MockControlService control;

    public static final String MODEL_IMAGE_PRIMARY = "seedream-3.0";
    public static final String MODEL_IMAGE_BACKUP = "flux-pro";
    public static final String MODEL_VIDEO_PRIMARY = "kling-v2";
    public static final String MODEL_VIDEO_BACKUP = "wanx-v2";

    @Override
    public String generateImage(String model, String prompt) {
        int seq = control.increment("model.imageSeq");
        boolean primary = MODEL_IMAGE_PRIMARY.equals(model);
        if (primary && (control.getBool("fault.modelPrimaryFail") || seq % 4 == 0)) {
            throw new BizException("MODEL_FAILED", "主力模型[" + model + "]生成失败（模拟超时/风控），需要切换备选模型");
        }
        if (!primary && control.getBool("fault.modelBackupFail")) {
            throw new BizException("MODEL_FAILED", "备选模型[" + model + "]生成失败（模拟）");
        }
        return "/mock/img/gen/" + seq;
    }

    @Override
    public String generateVideo(String model, String prompt) {
        int seq = control.increment("model.videoSeq");
        boolean primary = MODEL_VIDEO_PRIMARY.equals(model);
        if (primary && (control.getBool("fault.modelPrimaryFail") || seq % 5 == 0)) {
            throw new BizException("MODEL_FAILED", "主力视频模型[" + model + "]生成失败（模拟），切换备选模型");
        }
        return "/mock/img/video/" + seq;
    }

    @Override
    public ReviewResult reviewImage(String imageUrl) {
        if (control.getBool("fault.aiReviewReject")) {
            return new ReviewResult(false, 41, "AI审图未通过：主体占比与背景不符合平台规范（模拟故障注入）");
        }
        int score = 88 + Math.abs(imageUrl == null ? 0 : imageUrl.hashCode()) % 10;
        return new ReviewResult(true, score, "AI审图通过：清晰度、主体完整度、合规性检查均通过");
    }

    @Override
    public String generateCopy(String prompt) {
        return "【种草文案】" + prompt + "｜版型显瘦不挑身材，面料亲肤透气，通勤约会都能穿。姐妹们冲！";
    }
}
