package com.aishop.trade.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.Map;

@Entity
@Table(name = "trade_report_batch")
@Getter
@Setter
@NoArgsConstructor
public class TradeReportBatch {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private LocalDate statDate;
    private Integer totalShops;
    private Integer missingCount;
    private Integer filledCount;
    /** PASS / FAIL */
    private String checkStatus;
    @Column(length = 1000)
    private String checkMessage;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> detail;

    private LocalDateTime createdAt;
}
