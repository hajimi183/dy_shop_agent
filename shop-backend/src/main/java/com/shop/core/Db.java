package com.shop.core;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Component;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Component
public class Db {
    private final JdbcTemplate jdbc;

    public Db(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    private Map<String, Object> lower(Map<String, Object> row) {
        Map<String, Object> m = new LinkedHashMap<>();
        for (Map.Entry<String, Object> e : row.entrySet()) {
            m.put(e.getKey().toLowerCase(), e.getValue());
        }
        return m;
    }

    public List<Map<String, Object>> list(String sql, Object... args) {
        List<Map<String, Object>> rows = jdbc.queryForList(sql, args);
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> r : rows) out.add(lower(r));
        return out;
    }

    public Map<String, Object> one(String sql, Object... args) {
        List<Map<String, Object>> rows = list(sql, args);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public Object scalar(String sql, Object... args) {
        try {
            return jdbc.queryForObject(sql, Object.class, args);
        } catch (Exception e) {
            return null;
        }
    }

    public long insert(String sql, Object... args) {
        KeyHolder kh = new GeneratedKeyHolder();
        jdbc.update(con -> {
            PreparedStatement ps = con.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS);
            for (int i = 0; i < args.length; i++) ps.setObject(i + 1, args[i]);
            return ps;
        }, kh);
        java.util.Map<String, Object> keys = kh.getKeys();
        if (keys == null) return 0L;
        for (Object v : keys.values()) {
            if (v instanceof Number n) return n.longValue();
        }
        return 0L;
    }

    public int update(String sql, Object... args) {
        return jdbc.update(sql, args);
    }

    public String state(String key, String defaultJson) {
        Map<String, Object> row = one("SELECT state_value FROM adapter_state WHERE state_key=?", key);
        return row == null ? defaultJson : U.str(row.get("state_value"));
    }

    public void setState(String key, Object value) {
        update("DELETE FROM adapter_state WHERE state_key=?", key);
        insert("INSERT INTO adapter_state(state_key, state_value) VALUES(?,?)", key, Json.write(value));
    }
}
