package com.aishop.product.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.Map;

/** 种草图文 / 搜推素材内容单：运营选好内容，系统生成并发布 */
@Entity
@Table(name = "prod_content_order")
@Getter
@Setter
@NoArgsConstructor
public class ProdContentOrder {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String contentNo;
    private Long shopId;
    private String shopName;
    private Long styleId;
    private String styleName;
    /** SEEDING / SEARCH_PUSH */
    private String contentType;
    @Column(length = 1000)
    private String brief;
    private String title;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> body;

    /** DRAFT / PUBLISHED */
    private String status;
    private String externalId;
    private String createdBy;
    private LocalDateTime createdAt;
    private LocalDateTime publishedAt;
}
