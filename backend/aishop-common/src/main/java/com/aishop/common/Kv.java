package com.aishop.common;

import java.util.LinkedHashMap;
import java.util.Map;

/** 简易有序 Map 构造工具，避免 Map.of 对 null 的限制 */
public final class Kv {
    private Kv() {
    }

    public static Map<String, Object> of(Object... pairs) {
        Map<String, Object> map = new LinkedHashMap<>();
        for (int i = 0; i + 1 < pairs.length; i += 2) {
            map.put(String.valueOf(pairs[i]), pairs[i + 1]);
        }
        return map;
    }
}
