package com.aishop.platform.core;

import com.aishop.platform.entity.MpTask;

import java.math.BigDecimal;
import java.util.Map;

public final class TaskDecisions {
    private TaskDecisions() {
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> get(MpTask task) {
        if (task == null || task.getPayload() == null) {
            return null;
        }
        Object v = task.getPayload().get("_humanDecision");
        return v instanceof Map<?, ?> ? (Map<String, Object>) v : null;
    }

    public static String str(Map<String, Object> map, String key) {
        if (map == null) {
            return null;
        }
        Object v = map.get(key);
        return v == null ? null : String.valueOf(v);
    }

    public static BigDecimal decimal(Map<String, Object> map, String key, BigDecimal def) {
        if (map == null) {
            return def;
        }
        Object v = map.get(key);
        if (v == null) {
            return def;
        }
        try {
            return new BigDecimal(String.valueOf(v));
        } catch (Exception e) {
            return def;
        }
    }

    public static long longVal(Map<String, Object> map, String key, long def) {
        if (map == null) {
            return def;
        }
        Object v = map.get(key);
        if (v instanceof Number n) {
            return n.longValue();
        }
        if (v == null) {
            return def;
        }
        try {
            return Long.parseLong(String.valueOf(v));
        } catch (Exception e) {
            return def;
        }
    }

    public static Long longNullable(Map<String, Object> map, String key) {
        if (map == null || map.get(key) == null) {
            return null;
        }
        return longVal(map, key, 0L);
    }
}
