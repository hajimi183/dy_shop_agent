package com.aishop.adapter;

import com.aishop.adapter.model.ReviewResult;

/** 出图 / 视频 / 文案模型适配器接口：第一版由本地 Mock 实现 */
public interface ModelAdapter {
    String generateImage(String model, String prompt);

    String generateVideo(String model, String prompt);

    ReviewResult reviewImage(String imageUrl);

    String generateCopy(String prompt);
}
