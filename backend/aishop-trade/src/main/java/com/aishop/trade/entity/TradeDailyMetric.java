package com.aishop.trade.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

@Entity
@Table(name = "trade_daily_metric", uniqueConstraints = {
        @UniqueConstraint(name = "uk_metric_shop_date", columnNames = {"shop_id", "stat_date"})
})
@Getter
@Setter
@NoArgsConstructor
public class TradeDailyMetric {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private Long shopId;
    private String shopName;
    private LocalDate statDate;
    private BigDecimal salesAmount;
    private Integer orderCount;
    private BigDecimal refundAmount;
    private BigDecimal promotionCost;
    /** REALTIME / FILLED */
    private String dataSource;
    private LocalDateTime createdAt;
}
