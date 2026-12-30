package com.aishop.trade.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;

@Entity
@Table(name = "trade_purchase_order")
@Getter
@Setter
@NoArgsConstructor
public class TradePurchaseOrder {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String poNo;
    private String skuCode;
    private String styleName;
    private String factoryName;
    private Integer qty;
    private Integer triggerStock;
    private Integer warningLine;
    /** WAITING_CONFIRM / CONFIRMED / ORDERED / IGNORED */
    private String status;
    private LocalDateTime createdAt;
    private LocalDateTime confirmedAt;
    private LocalDateTime orderedAt;
}
