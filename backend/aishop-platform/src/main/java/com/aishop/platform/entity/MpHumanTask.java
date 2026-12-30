package com.aishop.platform.entity;

import com.aishop.common.json.JsonListConverter;
import com.aishop.common.json.JsonMapConverter;
import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

/** 转人工卡片：任务走到需要人的地方时生成，人处理后任务回到中台继续流转 */
@Entity
@Table(name = "mp_human_task", indexes = {
        @Index(name = "idx_human_status", columnList = "status"),
        @Index(name = "idx_human_task", columnList = "task_id")
})
@Getter
@Setter
@NoArgsConstructor
public class MpHumanTask {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** 关联任务，协调类人工卡可为空 */
    private Long taskId;
    private String taskType;
    private String title;
    @Column(length = 2000)
    private String description;
    /** 负责角色：BOSS / OPERATOR / PURCHASER */
    private String assigneeRole;
    /** 卡片交互类型：OPTIONS / CHECKBOX / ORDER_AUDIT / NOTICE */
    private String cardType;

    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> context;

    @Convert(converter = JsonListConverter.class)
    @Column(columnDefinition = "CLOB")
    private List<Map<String, Object>> options;

    /** PENDING / RESOLVED */
    private String status;
    @Convert(converter = JsonMapConverter.class)
    @Column(columnDefinition = "CLOB")
    private Map<String, Object> decision;
    private String resolvedBy;
    private LocalDateTime createdAt;
    private LocalDateTime resolvedAt;
}
