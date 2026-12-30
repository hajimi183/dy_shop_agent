package com.aishop.platform.core;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.Map;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class TaskRequest {
    private String taskType;
    private String title;
    private Long shopId;
    private String bizType;
    private String bizId;
    private Map<String, Object> payload;
    private Integer maxAttempts;
    private String createdBy;
}
