package com.aishop.product.entity;

import com.aishop.common.json.JsonMapConverter;
import com.aishop.common.json.StringListConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/** 上架单：填图/标题/属性/价格 → 进店铺仓库（不开售）→ 合价 → 开售 */
@Entity
@Table(name = "prod_listing_order", indexes = {
        @Index(name = "idx_listing_status", columnList = "status"),
        @Index(name = "idx_listing_shop", columnList = "shop_id")
})
@Getter
@Setter
@NoArgsConstructor
public class ProdListingOrder {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String listingNo;
    private Long shopId;
    private String shopName;
    private Long styleId;
    private String styleName;
    private String category;
    private String title;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> attributes;

    private BigDecimal price;

    @Convert(converter = StringListConverter.class)
    @Column(columnDefinition = "CLOB")
    private List<String> images;

    /** DRAFT / FILLED / IN_WAREHOUSE / READY_ON_SALE / ON_SALE / RETURNED */
    private String status;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> priceCheck;

    /** HUMAN / AI_EMPLOYEE */
    private String createdBy;
    private String externalItemId;
    private LocalDateTime createdAt;
    private LocalDateTime filledAt;
    private LocalDateTime warehouseAt;
    private LocalDateTime priceCheckedAt;
    private LocalDateTime onSaleAt;
}
