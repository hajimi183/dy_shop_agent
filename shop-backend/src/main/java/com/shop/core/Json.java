package com.shop.core;

import com.fasterxml.jackson.databind.ObjectMapper;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public final class Json {
    private static final ObjectMapper M = new ObjectMapper();

    private Json() {
    }

    public static String write(Object o) {
        try {
            return M.writeValueAsString(o == null ? new LinkedHashMap<>() : o);
        } catch (Exception e) {
            return "{}";
        }
    }

    @SuppressWarnings("unchecked")
    public static Map<String, Object> readMap(Object o) {
        if (o == null) return new LinkedHashMap<>();
        if (o instanceof Map<?, ?> m) return (Map<String, Object>) m;
        String s = String.valueOf(o).trim();
        if (s.isEmpty()) return new LinkedHashMap<>();
        try {
            Map<String, Object> r = M.readValue(s, LinkedHashMap.class);
            return r == null ? new LinkedHashMap<>() : r;
        } catch (Exception e) {
            return new LinkedHashMap<>();
        }
    }

    @SuppressWarnings("unchecked")
    public static List<Object> readList(Object o) {
        if (o == null) return new ArrayList<>();
        if (o instanceof List<?> l) return (List<Object>) l;
        String s = String.valueOf(o).trim();
        if (s.isEmpty()) return new ArrayList<>();
        try {
            List<Object> r = M.readValue(s, ArrayList.class);
            return r == null ? new ArrayList<>() : r;
        } catch (Exception e) {
            return new ArrayList<>();
        }
    }

    public static Object parse(String s) {
        try {
            return M.readValue(s, Object.class);
        } catch (Exception e) {
            return null;
        }
    }
}
