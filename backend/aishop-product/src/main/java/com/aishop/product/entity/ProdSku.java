package com.aishop.product.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;

@Entity
@Table(name = "prod_sku", indexes = {
        @Index(name = "idx_sku_style", columnList = "style_id")
})
@Getter
@Setter
@NoArgsConstructor
public class ProdSku {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String skuCode;
    private Long styleId;
    private String styleName;
    private String color;
    private String sizeName;
    private Integer stockLocal = 0;
    private Integer warningLine = 5;
    private LocalDateTime createdAt;
}
