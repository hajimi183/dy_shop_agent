package com.aishop.product.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.Map;

@Entity
@Table(name = "prod_outfit", indexes = {
        @Index(name = "idx_outfit_style", columnList = "style_id")
})
@Getter
@Setter
@NoArgsConstructor
public class ProdOutfit {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String outfitNo;
    private Long styleId;
    private String styleName;
    private Long modelImageId;
    private String modelImageUrl;
    private Integer matchScore;
    private String matchDetail;
    /** MATCHED / GENERATING / IMAGES_READY */
    private String status;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> matchInfo;

    private LocalDateTime createdAt;
}
