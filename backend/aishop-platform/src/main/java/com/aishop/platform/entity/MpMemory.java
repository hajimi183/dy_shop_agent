package com.aishop.platform.entity;

import jakarta.persistence.*;
import lombok.Getter;
import lombok.NoArgsConstructor;
import lombok.Setter;

import java.time.LocalDateTime;

/** 共享记忆：所有 AI 共用的拍板口径 / 规则 / 知识 */
@Entity
@Table(name = "mp_memory")
@Getter
@Setter
@NoArgsConstructor
public class MpMemory {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    /** DECISION / RULE / KNOWLEDGE */
    private String memoryType;
    private String memoryKey;
    @Column(length = 4000)
    private String content;
    private Long sourceHumanTaskId;
    private LocalDateTime createdAt;
}
