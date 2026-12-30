package com.aishop.trade.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;

@Entity
@Table(name = "trade_return_apply", indexes = {
        @Index(name = "idx_return_batch", columnList = "batch_no"),
        @Index(name = "idx_return_status", columnList = "status")
})
@Getter
@Setter
@NoArgsConstructor
public class TradeReturnApply {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String returnNo;
    private String batchNo;
    private String orderNo;
    private String skuCode;
    private String styleName;
    private Integer qty;
    private String reason;
    /** CANDIDATE / CONFIRMED / IN_TRANSIT / COMPLETED / CANCELLED */
    private String status;
    private String waybillNo;
    private String trackingStatus;
    private LocalDateTime createdAt;
    private LocalDateTime appliedAt;
    private LocalDateTime completedAt;
}
