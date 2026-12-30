package com.aishop.platform.core;

import com.aishop.platform.entity.MpEvent;

import java.util.List;

/** 事件到任务的绑定：哪些事件会生成哪种任务 */
public interface EventTaskBinding {
    List<String> eventTypes();

    TaskRequest toTaskRequest(MpEvent event);
}
