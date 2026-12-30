package com.aishop.platform.core;

import com.aishop.common.BizException;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Component
public class TaskHandlerRegistry {
    private final Map<String, TaskHandler> handlers = new LinkedHashMap<>();

    public TaskHandlerRegistry(List<TaskHandler> handlerList) {
        for (TaskHandler handler : handlerList) {
            handlers.put(handler.taskType(), handler);
        }
    }

    public TaskHandler get(String taskType) {
        TaskHandler handler = handlers.get(taskType);
        if (handler == null) {
            throw new BizException("UNKNOWN_TASK_TYPE", "未注册的任务类型：" + taskType);
        }
        return handler;
    }

    public List<Map<String, Object>> listMeta() {
        List<Map<String, Object>> list = new ArrayList<>();
        for (TaskHandler h : handlers.values()) {
            Map<String, Object> m = new LinkedHashMap<>();
            m.put("taskType", h.taskType());
            m.put("description", h.description());
            m.put("defaultMaxAttempts", h.defaultMaxAttempts());
            list.add(m);
        }
        return list;
    }
}
