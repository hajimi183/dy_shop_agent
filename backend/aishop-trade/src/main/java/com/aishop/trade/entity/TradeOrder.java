package com.aishop.trade.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.Map;

@Entity
@Table(name = "trade_order", indexes = {
        @Index(name = "idx_order_status", columnList = "status"),
        @Index(name = "idx_order_created", columnList = "created_at")
})
@Getter
@Setter
@NoArgsConstructor
public class TradeOrder {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String orderNo;
    private Long shopId;
    private String shopName;
    private String buyerName;
    private String receiverName;
    private String receiverPhone;
    private String province;
    private String address;
    private String buyerNote;
    private BigDecimal totalAmount;
    private BigDecimal discountAmount;
    private BigDecimal payAmount;
    /** 来源 ERP 的原始订单状态 */
    private String rawStatus;
    /** PENDING_AUDIT / WAIT_HUMAN / WAIT_SELF_SHIP / WAIT_FACTORY_SHIP / SPLIT_SHIP / REJECTED */
    private String status;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> auditSummary;

    private LocalDateTime auditAt;
    private LocalDateTime createdAt;
}
