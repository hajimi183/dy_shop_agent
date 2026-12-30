package com.aishop.platform.core;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;
import java.util.Map;

@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class HumanRequest {
    private String title;
    private String description;
    /** BOSS / OPERATOR / PURCHASER */
    private String assigneeRole;
    /** OPTIONS / CHECKBOX / ORDER_AUDIT / NOTICE */
    private String cardType;
    private Map<String, Object> context;
    private List<Map<String, Object>> options;
}
