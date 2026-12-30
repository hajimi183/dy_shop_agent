package com.aishop.platform.core;

import lombok.Getter;

import java.util.LinkedHashMap;
import java.util.Map;

@Getter
public class TaskOutcome {
    private final boolean waitingHuman;
    private final Map<String, Object> result;
    private final HumanRequest humanRequest;

    private TaskOutcome(boolean waitingHuman, Map<String, Object> result, HumanRequest humanRequest) {
        this.waitingHuman = waitingHuman;
        this.result = result;
        this.humanRequest = humanRequest;
    }

    public static TaskOutcome success(Map<String, Object> result) {
        return new TaskOutcome(false, result == null ? new LinkedHashMap<>() : result, null);
    }

    public static TaskOutcome success() {
        return success(new LinkedHashMap<>());
    }

    public static TaskOutcome waitingHuman(HumanRequest request) {
        return new TaskOutcome(true, null, request);
    }
}
