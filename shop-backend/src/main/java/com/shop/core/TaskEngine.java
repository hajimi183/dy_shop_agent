package com.shop.core;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.DayOfWeek;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

@Component
public class TaskEngine {
    private final Db db;
    private final Audit audit;
    private final int maxTasksPerTick;

    public TaskEngine(Db db, Audit audit,
                      @org.springframework.beans.factory.annotation.Value("${shop.max-tasks-per-tick:40}") int maxTasksPerTick) {
        this.db = db;
        this.audit = audit;
        this.maxTasksPerTick = maxTasksPerTick;
    }

    @FunctionalInterface
    public interface TaskHandler {
        Object handle(Map<String, Object> task, Map<String, Object> payload);
    }

    private final Map<String, TaskHandler> handlers = new ConcurrentHashMap<>();

    private final Map<String, String[]> eventToTask = buildMapping();

    private Map<String, String[]> buildMapping() {
        Map<String, String[]> m = new LinkedHashMap<>();
        m.put("supplier.new_style", new String[]{"source.collect", "货源"});
        m.put("source.collected", new String[]{"source.clean", "货源"});
        m.put("source.cleaned", new String[]{"source.map", "货源"});
        m.put("source.mapped", new String[]{"source.erp_create", "货源"});
        m.put("source.erp_created", new String[]{"product.archive", "商品系统"});
        m.put("product.archived", new String[]{"product.outfit", "商品系统"});
        m.put("outfit.approved", new String[]{"product.image_job", "商品系统"});
        m.put("product.images_ready", new String[]{"video.generate", "商品系统"});
        m.put("title.requested", new String[]{"title.generate", "商品系统"});
        m.put("terms.collect", new String[]{"title.collect_terms", "商品系统"});
        m.put("sales.collect", new String[]{"report.daily", "经营报表"});
        m.put("listing.requested", new String[]{"listing.prepare", "自动化系统"});
        m.put("listing.sheet_ready", new String[]{"listing.create", "自动化系统"});
        m.put("order.created", new String[]{"order.review", "自动化系统"});
        m.put("order.recheck", new String[]{"order.review", "自动化系统"});
        m.put("purchase.scan", new String[]{"purchase.replenish", "自动化系统"});
        m.put("purchase.confirmed", new String[]{"purchase.create_po", "自动化系统"});
        m.put("return.scan", new String[]{"return.scan", "自动化系统"});
        m.put("return.confirmed", new String[]{"return.process", "自动化系统"});
        m.put("finder.requested", new String[]{"finder.search", "自动化系统"});
        m.put("dev.ticket.created", new String[]{"dev.pipeline", "研发"});
        m.put("ai.shift.run", new String[]{"ai.shift", "AI员工"});
        m.put("ai.inspect.run", new String[]{"ai.inspect", "AI中台"});
        m.put("video.requested", new String[]{"video.generate", "商品系统"});
        return m;
    }

    public void register(String taskType, TaskHandler handler) {
        handlers.put(taskType, handler);
    }

    public long createTask(String taskType, Object payload, String owner, String dedupeKey, long delaySeconds, int maxRetry) {
        if (dedupeKey != null) {
            Map<String, Object> exist = db.one(
                    "SELECT id FROM tasks WHERE dedupe_key=? AND status IN ('queued','running','manual') ORDER BY id DESC LIMIT 1",
                    dedupeKey);
            if (exist != null) return U.lng(exist.get("id"));
        }
        String[] mapping = eventToTask.get(taskType);
        String finalOwner = owner != null ? owner : (mapping != null ? mapping[1] : "业务中台");
        return db.insert(
                "INSERT INTO tasks(type, owner, payload, status, retry_count, max_retry, dedupe_key, scheduled_at, created_at, updated_at) "
                        + "VALUES(?,?,?,?,?,?,?,?,?,?)",
                taskType, finalOwner, Json.write(payload == null ? U.map() : payload), "queued", 0, maxRetry,
                dedupeKey, U.plusSeconds(delaySeconds), U.now(), U.now());
    }

    public long createTask(String taskType, Object payload) {
        return createTask(taskType, payload, null, null, 0, 3);
    }

    public Long emitEvent(String source, String eventType, Object payload) {
        return emitEvent(source, eventType, payload, null, 0);
    }

    public Long emitEvent(String source, String eventType, Object payload, String dedupeKey, long delaySeconds) {
        db.insert("INSERT INTO events(source, type, payload, created_at) VALUES(?,?,?,?)",
                source, eventType, Json.write(payload == null ? U.map() : payload), U.now());
        String[] mapping = eventToTask.get(eventType);
        if (mapping == null) return null;
        return createTask(mapping[0], payload, mapping[1], dedupeKey, delaySeconds, 3);
    }

    public void runTask(long taskId) {
        int rc = db.update("UPDATE tasks SET status='running', updated_at=? WHERE id=? AND status='queued'", U.now(), taskId);
        if (rc != 1) return;
        Map<String, Object> task = db.one("SELECT * FROM tasks WHERE id=?", taskId);
        Map<String, Object> payload = Json.readMap(task.get("payload"));
        TaskHandler handler = handlers.get(U.str(task.get("type")));
        if (handler == null) {
            db.update("UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                    "未注册任务处理器: " + task.get("type"), U.now(), taskId);
            return;
        }
        try {
            Object result = handler.handle(task, payload);
            db.update("UPDATE tasks SET status='succeeded', result=?, error=NULL, updated_at=? WHERE id=?",
                    Json.write(result == null ? U.map() : result), U.now(), taskId);
            audit.log(taskId, "done", "任务完成", result);
        } catch (Human.ManualStop stop) {
            db.update("UPDATE tasks SET status='manual', updated_at=? WHERE id=?", U.now(), taskId);
        } catch (Exception exc) {
            int retryCount = U.intOf(task.get("retry_count")) + 1;
            int maxRetry = U.intOf(task.get("max_retry"));
            if (maxRetry <= 0) maxRetry = 3;
            String err = exc.getClass().getSimpleName() + ": " + exc.getMessage();
            if (err.length() > 1900) err = err.substring(0, 1900);
            String status;
            String scheduled;
            if (retryCount < maxRetry) {
                status = "queued";
                scheduled = U.plusSeconds(Math.min(20, (long) (0.5 * Math.pow(2, retryCount))));
            } else {
                status = "failed";
                scheduled = U.now();
            }
            db.update("UPDATE tasks SET status=?, retry_count=?, error=?, scheduled_at=?, updated_at=? WHERE id=?",
                    status, retryCount, err, scheduled, U.now(), taskId);
            audit.log(taskId, "error", err, U.map("retry_count", retryCount, "next_status", status));
        }
    }

    public int processDueTasks() {
        List<Map<String, Object>> rows = db.list(
                "SELECT id FROM tasks WHERE status='queued' AND scheduled_at<=? ORDER BY id ASC LIMIT ?",
                U.now(), maxTasksPerTick);
        for (Map<String, Object> r : rows) {
            try {
                runTask(U.lng(r.get("id")));
            } catch (Exception e) {
                audit.log(U.lng(r.get("id")), "scheduler", "调度异常: " + e.getMessage(), U.map());
            }
        }
        return rows.size();
    }

    public void completeManualTask(long taskId, Object result) {
        db.update("UPDATE tasks SET status='succeeded', result=?, error=NULL, updated_at=? WHERE id=?",
                Json.write(result == null ? U.map("manual_resolved", true) : result), U.now(), taskId);
        audit.log(taskId, "done", "人工处理完成，任务继续并结束", result);
    }

    public List<String> checkSchedules() {
        LocalDateTime now = LocalDateTime.now();
        String today = now.toLocalDate().toString();
        String hm = String.format("%02d:%02d", now.getHour(), now.getMinute());
        List<String> fired = new ArrayList<>();
        for (Map<String, Object> s : db.list("SELECT * FROM schedules WHERE enabled=1")) {
            String last = s.get("last_run") == null ? null : U.str(s.get("last_run"));
            String mode = U.str(s.get("mode"));
            boolean fire = false;
            if ("interval".equals(mode)) {
                if (last == null || last.isEmpty()) fire = true;
                else {
                    try {
                        Duration d = Duration.between(LocalDateTime.parse(last, U.FMT), now);
                        if (d.getSeconds() >= U.intOf(s.get("interval_seconds"))) fire = true;
                    } catch (Exception ignored) {
                    }
                }
            } else if ("daily".equals(mode)) {
                if (hm.compareTo(U.str(s.get("at_time"))) >= 0 && (last == null || !last.startsWith(today))) fire = true;
            } else if ("weekly".equals(mode)) {
                DayOfWeek dow = now.getDayOfWeek();
                int pyWeekday = dow.getValue() - 1;
                if (pyWeekday == U.intOf(s.get("weekday")) && hm.compareTo(U.str(s.get("at_time"))) >= 0
                        && (last == null || !last.startsWith(today))) fire = true;
            }
            if (fire) {
                db.update("UPDATE schedules SET last_run=? WHERE id=?", U.now(), s.get("id"));
                emitEvent("time", U.str(s.get("event_type")), Json.readMap(s.get("payload")));
                fired.add(U.str(s.get("name")));
            }
        }
        return fired;
    }

    @Scheduled(fixedDelayString = "${shop.tick-ms:500}")
    public void tick() {
        try {
            processDueTasks();
        } catch (Exception e) {
            audit.log(0, "scheduler", "调度循环异常: " + e.getMessage(), U.map());
        }
        try {
            checkSchedules();
        } catch (Exception e) {
            audit.log(0, "scheduler", "定时事件异常: " + e.getMessage(), U.map());
        }
    }
}
