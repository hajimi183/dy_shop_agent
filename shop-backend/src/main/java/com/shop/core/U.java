package com.shop.core;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

public final class U {
    public static final DateTimeFormatter FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    private U() {
    }

    public static Map<String, Object> map(Object... kv) {
        Map<String, Object> m = new LinkedHashMap<>();
        for (int i = 0; i + 1 < kv.length; i += 2) {
            m.put(String.valueOf(kv[i]), kv[i + 1]);
        }
        return m;
    }

    public static List<Object> list(Object... items) {
        List<Object> l = new ArrayList<>();
        for (Object o : items) l.add(o);
        return l;
    }

    public static String str(Object o) {
        if (o == null) return "";
        return String.valueOf(o);
    }

    public static double dbl(Object o) {
        if (o == null) return 0.0;
        if (o instanceof Number n) return n.doubleValue();
        try {
            return Double.parseDouble(String.valueOf(o).trim());
        } catch (Exception e) {
            return 0.0;
        }
    }

    public static int intOf(Object o) {
        if (o == null) return 0;
        if (o instanceof Number n) return n.intValue();
        try {
            return (int) Double.parseDouble(String.valueOf(o).trim());
        } catch (Exception e) {
            return 0;
        }
    }

    public static long lng(Object o) {
        if (o == null) return 0L;
        if (o instanceof Number n) return n.longValue();
        try {
            return Long.parseLong(String.valueOf(o).trim());
        } catch (Exception e) {
            return 0L;
        }
    }

    public static boolean bool(Object o) {
        if (o == null) return false;
        if (o instanceof Boolean b) return b;
        if (o instanceof Number n) return n.intValue() != 0;
        String s = String.valueOf(o).trim();
        return s.equalsIgnoreCase("true") || s.equals("1");
    }

    public static List<String> strList(Object o) {
        List<String> r = new ArrayList<>();
        if (o instanceof List<?> l) {
            for (Object x : l) if (x != null) r.add(String.valueOf(x));
        } else if (o != null) {
            for (Object x : Json.readList(o)) if (x != null) r.add(String.valueOf(x));
        }
        return r;
    }

    public static List<Long> ids(Object o) {
        List<Long> r = new ArrayList<>();
        if (o instanceof List<?> l) {
            for (Object x : l) if (x != null) r.add(lng(x));
        } else if (o != null) {
            for (Object x : Json.readList(o)) if (x != null) r.add(lng(x));
        }
        return r;
    }

    public static String md5(String text) {
        try {
            MessageDigest md = MessageDigest.getInstance("MD5");
            byte[] d = md.digest(text.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            for (byte b : d) sb.append(String.format("%02x", b));
            return sb.toString();
        } catch (Exception e) {
            return Integer.toHexString(text.hashCode());
        }
    }

    public static double rnd(String seed, double low, double high) {
        String h = md5(seed);
        long v = Long.parseLong(h.substring(0, 6), 16);
        return low + (high - low) * (v / (double) 0xFFFFFF);
    }

    public static String now() {
        return LocalDateTime.now().format(FMT);
    }

    public static String plusSeconds(long seconds) {
        return LocalDateTime.now().plusSeconds(seconds).format(FMT);
    }

    public static String dt(LocalDateTime t) {
        return t.format(FMT);
    }

    public static String today() {
        return LocalDate.now().toString();
    }

    public static String dateMinusDays(int days) {
        return LocalDate.now().minusDays(days).toString();
    }

    public static String datePlusDays(int days) {
        return LocalDate.now().plusDays(days).toString();
    }

    public static boolean truthy(Object o) {
        if (o == null) return false;
        if (o instanceof Boolean b) return b;
        if (o instanceof Number n) return n.doubleValue() != 0;
        if (o instanceof String s) return !s.isEmpty();
        if (o instanceof Map<?, ?> m) return !m.isEmpty();
        if (o instanceof List<?> l) return !l.isEmpty();
        return true;
    }
}
