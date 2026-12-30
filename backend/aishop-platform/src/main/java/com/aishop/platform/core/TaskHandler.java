package com.aishop.platform.core;

import com.aishop.platform.entity.MpTask;

public interface TaskHandler {
    String taskType();

    default String description() {
        return taskType();
    }

    default int defaultMaxAttempts() {
        return 3;
    }

    TaskOutcome execute(MpTask task) throws Exception;
}
