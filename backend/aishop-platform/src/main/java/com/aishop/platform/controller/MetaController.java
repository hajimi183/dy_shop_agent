package com.aishop.platform.controller;

import com.aishop.common.ApiResponse;
import com.aishop.common.Kv;
import com.aishop.platform.core.TaskHandlerRegistry;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/meta")
@RequiredArgsConstructor
public class MetaController {
    private final TaskHandlerRegistry registry;

    @GetMapping("/task-types")
    public ApiResponse<Object> taskTypes() {
        return ApiResponse.ok(registry.listMeta());
    }

    @GetMapping("/summary")
    public ApiResponse<Map<String, Object>> summary() {
        return ApiResponse.ok(Kv.of(
                "taskTypes", registry.listMeta().size(),
                "roles", new String[]{"BOSS", "OPERATOR", "PURCHASER"},
                "statuses", new String[]{"QUEUED", "RUNNING", "SUCCESS", "FAILED", "WAITING_HUMAN", "CANCELLED"}));
    }
}
