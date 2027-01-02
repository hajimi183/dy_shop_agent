package com.shop.core;

import org.springframework.stereotype.Component;

import java.util.function.Function;
import java.util.function.Supplier;

@Component
public class Audit {
    private final Db db;

    public Audit(Db db) {
        this.db = db;
    }

    public void log(long taskId, String step, String message, Object data) {
        try {
            db.insert("INSERT INTO task_logs(task_id, step, message, data, created_at) VALUES(?,?,?,?,?)",
                    taskId, step, message == null ? "" : message, Json.write(data == null ? U.map() : data), U.now());
        } catch (Exception ignored) {
        }
    }

    public void auditExternal(long taskId, String system, String action, Object before, Object after, boolean verified) {
        try {
            db.insert("INSERT INTO external_audit(task_id, system, action, before_data, after_data, verified, created_at) VALUES(?,?,?,?,?,?,?)",
                    taskId, system, action, Json.write(before), Json.write(after), verified ? 1 : 0, U.now());
        } catch (Exception ignored) {
        }
    }

    /**
     * 写外部系统三段式留痕：先读现状 → 写 → 再核对。
     */
    public Object safeWrite(long taskId, String system, String action,
                            Supplier<Object> beforeFn, Supplier<Object> writeFn,
                            Function<Object, Object> verifyFn) {
        Object before = null;
        if (beforeFn != null) {
            try {
                before = beforeFn.get();
            } catch (Exception e) {
                log(taskId, "audit", system + "." + action + " 写入前读取现状失败: " + e.getMessage(), U.map());
            }
        }
        Object written = writeFn.get();
        boolean verified = true;
        Object checked = null;
        if (verifyFn != null) {
            try {
                checked = verifyFn.apply(written);
                verified = U.truthy(checked);
            } catch (Exception e) {
                verified = false;
                checked = "verify_error: " + e.getMessage();
            }
        }
        Object after = verifyFn == null ? written : U.map("result", written, "verify", checked);
        auditExternal(taskId, system, action, before, after, verified);
        return written;
    }
}
