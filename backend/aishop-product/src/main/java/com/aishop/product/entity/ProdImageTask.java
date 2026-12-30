package com.aishop.product.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.Map;

/** 出图任务：每张图一条记录，主力模型失败可切换备选模型，之后 AI 审图 + 裁各平台尺寸 */
@Entity
@Table(name = "prod_image_task", indexes = {
        @Index(name = "idx_image_style", columnList = "style_id"),
        @Index(name = "idx_image_media", columnList = "media_type")
})
@Getter
@Setter
@NoArgsConstructor
public class ProdImageTask {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private Long styleId;
    private String styleName;
    private Long outfitId;
    /** MODEL_MAIN / DETAIL / SCENE / MAIN_VIDEO */
    private String shotType;
    /** IMAGE / VIDEO */
    private String mediaType;
    private String prompt;
    private String modelPrimary;
    private String modelUsed;
    /** QUEUED / GENERATING / GENERATED / SUCCESS */
    private String status;
    private String imageUrl;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> croppedUrls;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> reviewResult;

    private LocalDateTime createdAt;
    private LocalDateTime finishedAt;
}
