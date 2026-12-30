package com.aishop.trade.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.math.BigDecimal;

@Entity
@Table(name = "trade_order_line", indexes = {
        @Index(name = "idx_order_line_order", columnList = "order_id")
})
@Getter
@Setter
@NoArgsConstructor
public class TradeOrderLine {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private Long orderId;
    private String skuCode;
    private String styleName;
    private Integer qty;
    private BigDecimal unitPrice;
    /** PENDING / SELF_SHIP / FACTORY_DIRECT / REJECTED */
    private String fulfillType;
}
