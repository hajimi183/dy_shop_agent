package com.aishop.product.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** 品类定价规则：售价 = 成本 × 加价率 + 固定加价，且不低于底线价 */
@Entity
@Table(name = "prod_pricing_rule")
@Getter
@Setter
@NoArgsConstructor
public class ProdPricingRule {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String category;
    private String categoryName;
    private BigDecimal markupRate;
    private BigDecimal fixedAdd;
    private BigDecimal minPrice;
    private Boolean enabled = true;
    private String note;
    private String createdBy;
    private LocalDateTime createdAt;
}
