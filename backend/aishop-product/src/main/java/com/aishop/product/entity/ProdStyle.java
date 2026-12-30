package com.aishop.product.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** 款式（SPU）：从厂家上新进入新款池，补成本、算售价后进入就绪状态 */
@Entity
@Table(name = "prod_style", indexes = {
        @Index(name = "idx_style_status", columnList = "status"),
        @Index(name = "idx_style_created", columnList = "created_at")
})
@Getter
@Setter
@NoArgsConstructor
public class ProdStyle {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String styleNo;
    private Long factoryId;
    private String name;
    private String category;
    private String categoryName;
    private String color;
    private String styleTag;
    private String season;
    private BigDecimal costPrice;
    private BigDecimal salePrice;
    /** NEW / COST_FILLED / READY / CONTENT_READY / ON_SALE */
    private String status;
    /** FACTORY_NEW / HISTORICAL / SEED */
    private String sourceType;
    private LocalDateTime createdAt;
    private LocalDateTime costFilledAt;
    private LocalDateTime priceCalculatedAt;
    private LocalDateTime contentReadyAt;
}
