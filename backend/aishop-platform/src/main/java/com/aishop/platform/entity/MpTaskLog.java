package com.aishop.platform.entity;

import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.Map;

/** 任务留痕：每一步动作、写前读现状、写后核对结果都记录在这里 */
@Entity
@Table(name = "mp_task_log", indexes = {
        @Index(name = "idx_task_log_task", columnList = "task_id")
})
@Getter
@Setter
@NoArgsConstructor
public class MpTaskLog {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    private Long taskId;
    private Integer seq;
    /** CREATE / EXEC_START / READ_BEFORE / WRITE / VERIFY / MODEL_CALL / AI_REVIEW / HUMAN_REQUIRED / HUMAN_DECISION / SUCCESS / EXEC_FAILED / RETRY_SCHEDULED / FAILED ... */
    private String action;
    @Column(length = 2000)
    private String message;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> detail;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> beforeSnapshot;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> afterSnapshot;

    private LocalDateTime createdAt;
}
