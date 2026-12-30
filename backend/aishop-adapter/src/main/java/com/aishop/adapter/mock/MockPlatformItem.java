package com.aishop.adapter.mock;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/** Mock 平台侧的商品记录（仓库中 / 已开售） */
@Entity
@Table(name = "mock_platform_item")
@Getter
@Setter
@NoArgsConstructor
public class MockPlatformItem {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String externalId;
    private Long shopId;
    private Long styleId;
    private String title;
    private BigDecimal price;
    @Column(length = 4000)
    private String imagesJson;
    /** IN_WAREHOUSE / ON_SALE */
    private String status;
    private LocalDateTime createdAt;
}
