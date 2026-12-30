package com.aishop.platform.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.Map;

@Entity
@Table(name = "mp_task", indexes = {
        @Index(name = "idx_task_status", columnList = "status"),
        @Index(name = "idx_task_type", columnList = "task_type"),
        @Index(name = "idx_task_created", columnList = "created_at"),
        @Index(name = "idx_task_biz", columnList = "biz_type,biz_id")
})
@Getter
@Setter
@NoArgsConstructor
public class MpTask {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(unique = true)
    private String taskNo;
    private String taskType;
    private String title;
    private Long shopId;
    private String bizType;
    private String bizId;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> payload;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> result;

    /** QUEUED / RUNNING / SUCCESS / FAILED / WAITING_HUMAN / CANCELLED */
    private String status;
    private Integer attempt = 0;
    private Integer maxAttempts = 3;
    private String errorCode;
    @Column(length = 2000)
    private String errorMessage;
    private Long sourceEventId;
    private String createdBy;
    private LocalDateTime createdAt;
    private LocalDateTime startedAt;
    private LocalDateTime finishedAt;
    private LocalDateTime nextRetryAt;
}
