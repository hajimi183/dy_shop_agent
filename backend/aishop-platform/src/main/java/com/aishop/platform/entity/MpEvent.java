package com.aishop.platform.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.Map;

/** 统一事件表：四类事件来源进入中台后统一记录、幂等去重、路由成任务 */
@Entity
@Table(name = "mp_event", indexes = {
        @Index(name = "idx_event_type", columnList = "event_type"),
        @Index(name = "idx_event_created", columnList = "created_at")
})
@Getter
@Setter
@NoArgsConstructor
public class MpEvent {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private String eventType;
    /** TIME / EXTERNAL / HUMAN / CHAIN */
    private String source;
    @Column(unique = true)
    private String idempotencyKey;
    private Long shopId;
    private String bizType;
    private String bizId;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> payload;

    /** ROUTED / DONE */
    private String status;
    private LocalDateTime createdAt;
    private LocalDateTime processedAt;
}
