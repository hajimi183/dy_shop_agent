package com.shop.web;

import com.shop.core.*;
import com.shop.services.DevService;
import com.shop.services.ListingService;
import com.shop.services.ProductService;
import com.shop.services.TitleService;
import org.springframework.web.bind.annotation.*;

import java.util.*;

/**
 * 给 Python AI 服务（LangGraph 图节点）回调的内部接口。
 */
@RestController
@RequestMapping("/api/internal/ai")
public class InternalAiController {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final DevService devService;
    private final ProductService productService;
    private final TitleService titleService;
    private final ListingService listingService;

    public InternalAiController(Db db, Audit audit, Human human, TaskEngine engine, Rules rules,
                                DevService devService, ProductService productService,
                                TitleService titleService, ListingService listingService) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.devService = devService;
        this.productService = productService;
        this.titleService = titleService;
        this.listingService = listingService;
    }

    // =================== AI 员工班次 ===================
    @PostMapping("/employee/start")
    public Map<String, Object> employeeStart(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        Map<String, Object> emp = null;
        if (body.get("employee_id") != null) {
            emp = db.one("SELECT * FROM employees WHERE id=?", U.lng(body.get("employee_id")));
        }
        if (emp == null) emp = db.one("SELECT * FROM employees WHERE enabled=1 ORDER BY id LIMIT 1");
        if (emp == null) throw new IllegalStateException("没有可用的 AI 员工");
        String today = U.now().substring(0, 10);
        long todayCount = U.lng(db.scalar("SELECT COUNT(*) FROM shifts WHERE employee_id=? AND started_at LIKE ?",
                emp.get("id"), today + "%"));
        int shiftNo = (int) (todayCount % 3) + 1;
        long shiftId = db.insert(
                "INSERT INTO shifts(employee_id, shift_no, status, plan, work_log, handoff_log, started_at) VALUES(?,?,?,?,?,?,?)",
                emp.get("id"), shiftNo, "running", "[]", "[]", "", U.now());
        double limit = rules.getDouble("ai_employee.spend_limit", U.dbl(emp.get("spend_limit")));
        if (limit <= 0) limit = 500;
        List<String> whitelist = rules.getList("ai_employee.whitelist_shops");
        if (whitelist.isEmpty()) whitelist = U.strList(emp.get("whitelist_shops"));
        audit.log(taskId, "employee_start",
                "AI 员工 " + emp.get("name") + " 第 " + shiftNo + " 班开工（每班全新开工，工具走白名单，花钱有熔断线）",
                U.map("employee", emp.get("name"), "shift_no", shiftNo, "spent_limit", limit));
        return U.map("shift_id", shiftId, "shift_no", shiftNo, "employee_id", emp.get("id"),
                "employee_name", emp.get("name"), "spent_limit", limit, "whitelist", whitelist);
    }

    @GetMapping("/employee/handoff")
    public Map<String, Object> employeeHandoff(@RequestParam("task_id") long taskId,
                                               @RequestParam("shift_id") long shiftId,
                                               @RequestParam("shift_no") int shiftNo) {
        Map<String, Object> prev = db.one("SELECT * FROM shifts WHERE status='done' ORDER BY id DESC LIMIT 1");
        List<String> lines = new ArrayList<>();
        if (prev != null) {
            lines.add("上一班（第 " + prev.get("shift_no") + " 班）交接：" + prev.get("handoff_log"));
            List<Object> workLog = Json.readList(prev.get("work_log"));
            for (int i = Math.max(0, workLog.size() - 3); i < workLog.size(); i++) {
                Map<String, Object> w = Json.readMap(workLog.get(i));
                lines.add("- 上一步：" + w.get("summary"));
            }
        } else {
            lines.add("上一班交接：无（首班）");
        }
        List<Map<String, Object>> memory = human.memoryBrief(6);
        if (!memory.isEmpty()) {
            List<String> ms = new ArrayList<>();
            for (int i = 0; i < Math.min(3, memory.size()); i++) {
                Map<String, Object> m = memory.get(i);
                String content = U.str(m.get("content"));
                ms.add(m.get("title") + "（" + content.substring(0, Math.min(24, content.length())) + "）");
            }
            lines.add("共用记忆口径：" + String.join("；", ms));
        }
        String handoff = String.join("\n", lines);
        db.update("UPDATE shifts SET handoff_log=? WHERE id=?", handoff, shiftId);
        audit.log(taskId, "employee_handoff", "第 " + shiftNo + " 班开工：先看交接日志和共用记忆", U.map("handoff", handoff));
        return U.map("handoff", handoff);
    }

    @GetMapping("/employee/numbers")
    public Map<String, Object> employeeNumbers(@RequestParam("task_id") long taskId) {
        List<Map<String, Object>> plans = new ArrayList<>();
        for (Map<String, Object> p : db.list("SELECT * FROM products WHERE status='archived' ORDER BY id LIMIT 3")) {
            if (db.one("SELECT id FROM outfits WHERE product_id=? LIMIT 1", p.get("id")) == null) {
                plans.add(U.map("action", "outfit", "product_id", p.get("id"), "label", "给 " + p.get("code") + " 挑搭配"));
            }
        }
        for (Map<String, Object> o : db.list(
                "SELECT o.id AS oid, p.code AS code FROM outfits o JOIN products p ON p.id=o.product_id WHERE o.status='approved' ORDER BY o.id LIMIT 3")) {
            if (db.one("SELECT id FROM generations WHERE outfit_id=? AND status='accepted' LIMIT 1", o.get("oid")) == null) {
                plans.add(U.map("action", "images", "outfit_ids", List.of(o.get("oid")), "label", "给 " + o.get("code") + " 出图并逐张复核"));
            }
        }
        for (Map<String, Object> p : db.list(
                "SELECT p.* FROM products p WHERE p.status IN ('archived','ready') "
                        + "AND NOT EXISTS (SELECT 1 FROM titles t WHERE t.product_id=p.id AND t.active=1) LIMIT 2")) {
            plans.add(U.map("action", "title", "product_id", p.get("id"), "label", "给 " + p.get("code") + " 写标题"));
        }
        if (plans.size() > 5) plans = new ArrayList<>(plans.subList(0, 5));
        audit.log(taskId, "employee_numbers", "看数定任务：本班计划 " + plans.size() + " 项", U.map("plan", plans));
        return U.map("plan", plans);
    }

    @PostMapping("/employee/tool")
    public Map<String, Object> employeeTool(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        String action = U.str(body.get("action"));
        String label = U.str(body.get("label"));
        try {
            Object res = switch (action) {
                case "outfit" -> productService.makeOutfits(taskId, U.lng(body.get("product_id")));
                case "images" -> productService.generateImages(taskId, U.ids(body.get("outfit_ids")));
                case "title" -> titleService.generateTitle(taskId, U.lng(body.get("product_id")));
                case "listing" -> listingService.prepareSheet(taskId, U.map("product_ids", body.get("product_ids")));
                default -> throw new IllegalArgumentException("白名单外工具: " + action);
            };
            Map<String, Object> rm = Json.readMap(res);
            if (U.bool(rm.get("skipped"))) {
                String summary = label + "：被规则跳过（" + rm.get("reason") + "）";
                audit.log(taskId, "employee_work", summary, res);
                return U.map("status", "skipped", "summary", summary, "result", res);
            }
            String summary = label + "：完成";
            audit.log(taskId, "employee_work", summary, res);
            return U.map("status", "done", "summary", summary, "result", res);
        } catch (Human.ManualStop stop) {
            String summary = label + "：按规则转人工（" + stop.getMessage() + "），不硬闯";
            audit.log(taskId, "employee_work", summary, U.map());
            return U.map("status", "manual", "summary", summary);
        } catch (Exception exc) {
            String summary = label + "：卡住了（" + exc.getMessage() + "），不硬闯，记下来通知该找的人";
            human.createCard(taskId, "ai.blocker", "AI 员工卡点：" + label,
                    U.map("action", action, "error", exc.getMessage()), "coordination", "运营");
            audit.log(taskId, "employee_block", summary, U.map("error", exc.getMessage()));
            return U.map("status", "blocked", "summary", summary);
        }
    }

    @PostMapping("/employee/handoff")
    public Map<String, Object> employeeHandoffFinish(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        long shiftId = U.lng(body.get("shift_id"));
        int shiftNo = U.intOf(body.get("shift_no"));
        Object employeeId = body.get("employee_id");
        List<Object> workLog = Json.readList(body.get("work_log"));
        int done = 0, blocked = 0;
        List<String> blockedSummaries = new ArrayList<>();
        for (Object o : workLog) {
            Map<String, Object> w = Json.readMap(o);
            String status = U.str(w.get("status"));
            if ("done".equals(status)) done++;
            if ("blocked".equals(status) || "manual".equals(status)) {
                blocked++;
                blockedSummaries.add(U.str(w.get("summary")));
            }
        }
        String handoff = "本班（第 " + shiftNo + " 班，" + employeeId + "）完成 " + done + " 项、转人工/卡点 " + blocked
                + " 项、花费 " + String.format("%.1f", U.dbl(body.get("spent"))) + "；"
                + (blockedSummaries.isEmpty() ? "无遗留" : "留待下一班：" + String.join("；", blockedSummaries));
        db.update("UPDATE shifts SET status='done', plan=?, work_log=?, handoff_log=?, ended_at=? WHERE id=?",
                Json.write(body.get("plan") == null ? new ArrayList<>() : body.get("plan")),
                Json.write(workLog), handoff, U.now(), shiftId);
        audit.log(taskId, "employee_handoff", handoff, U.map("work_log", workLog));
        return U.map("handoff", handoff);
    }

    // =================== 研发流水线 ===================
    @GetMapping("/dev/tickets/{id}")
    public Map<String, Object> devTicket(@PathVariable("id") long id) {
        Map<String, Object> t = db.one("SELECT * FROM dev_tickets WHERE id=?", id);
        if (t == null) throw new IllegalArgumentException("任务单不存在: " + id);
        return t;
    }

    @PostMapping("/dev/intake")
    public Map<String, Object> devIntake(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        long ticketId = U.lng(body.get("ticket_id"));
        Map<String, Object> t = db.one("SELECT * FROM dev_tickets WHERE id=?", ticketId);
        Map<String, Object> intake = Json.readMap(body.get("intake"));
        String title = U.str(intake.get("title"));
        if (title.isEmpty()) title = U.str(t.get("title"));
        String description = U.str(t.get("description"));
        if (description.isEmpty()) description = U.str(intake.get("scope"));
        audit.log(taskId, "dev_intake", "受理 AI（聪明模型）把需求听明白并写成任务单：" + title,
                U.map("source", t.get("source"), "description", description));
        db.update("UPDATE dev_tickets SET title=?, description=?, status='designed', updated_at=? WHERE id=?",
                title, description, U.now(), ticketId);
        return U.map("title", title, "description", description);
    }

    @PostMapping("/dev/design")
    public Map<String, Object> devDesign(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        long ticketId = U.lng(body.get("ticket_id"));
        String plan = U.str(body.get("plan"));
        db.update("UPDATE dev_tickets SET plan=?, status='executing', updated_at=? WHERE id=?", plan, U.now(), ticketId);
        audit.log(taskId, "dev_design", "主 AI（最聪明的模型）负责想方案、拆任务", U.map("plan", plan));
        return U.map("ok", true);
    }

    @PostMapping("/dev/execute")
    public Map<String, Object> devExecute(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        long ticketId = U.lng(body.get("ticket_id"));
        String diff = U.str(body.get("diff"));
        boolean small = U.bool(body.get("small_change"));
        db.update("UPDATE dev_tickets SET diff=?, small_change=?, status='testing', updated_at=? WHERE id=?",
                diff, small ? 1 : 0, U.now(), ticketId);
        audit.log(taskId, "dev_execute", "执行 AI（便宜一档的模型）写代码、跑测试；改动" + (small ? "小" : "大"),
                U.map("diff", diff, "small_change", small));
        return U.map("ok", true);
    }

    @PostMapping("/dev/test")
    public Map<String, Object> devTest(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        long ticketId = U.lng(body.get("ticket_id"));
        String testResult = U.str(body.get("test_result"));
        db.update("UPDATE dev_tickets SET test_result=?, updated_at=? WHERE id=?", testResult, U.now(), ticketId);
        audit.log(taskId, "dev_test", "每次改完全量测试放到云上跑一遍：" + testResult, U.map("test_result", testResult));
        return U.map("ok", true);
    }

    @PostMapping("/dev/approval")
    public Map<String, Object> devApproval(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        long ticketId = U.lng(body.get("ticket_id"));
        Map<String, Object> t = db.one("SELECT * FROM dev_tickets WHERE id=?", ticketId);
        boolean small = U.bool(body.get("small_change"));
        if (small && rules.getBool("dev.auto_merge_small_change", true)) {
            db.update("UPDATE dev_tickets SET status='done', updated_at=? WHERE id=?", U.now(), ticketId);
            audit.log(taskId, "dev_release", t.get("ticket_no") + " 改动小，自动合并上线", U.map("auto", true));
            return U.map("released", "auto", "status", "done");
        }
        long approvalId = human.createApproval(taskId, "上线", "上线审批：" + t.get("ticket_no") + " " + t.get("title"),
                U.map("ticket_id", ticketId, "ticket_no", t.get("ticket_no"),
                        "diff", body.get("diff"), "test_result", body.get("test_result")));
        db.update("UPDATE dev_tickets SET status='awaiting_approval', updated_at=? WHERE id=?", U.now(), ticketId);
        audit.log(taskId, "dev_approval", t.get("ticket_no") + " 改动大，等人审批上线（永远是人点头）",
                U.map("approval_id", approvalId));
        return U.map("approval_id", approvalId, "released", "pending_approval", "status", "awaiting_approval");
    }

    // =================== 巡检 AI ===================
    @GetMapping("/inspect/failed")
    public Map<String, Object> inspectFailed() {
        String since = U.dt(java.time.LocalDateTime.now().minusHours(24));
        List<Map<String, Object>> rows = db.list(
                "SELECT id, type, error, created_at FROM tasks WHERE status='failed' AND created_at>=? ORDER BY id DESC", since);
        return U.map("tasks", rows, "threshold", rules.getInt("inspect.same_error_threshold", 2));
    }

    @PostMapping("/inspect/act")
    public Map<String, Object> inspectAct(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        List<Map<String, Object>> results = new ArrayList<>();
        for (Object ao : Json.readList(body.get("actions"))) {
            Map<String, Object> a = Json.readMap(ao);
            String type = U.str(a.get("type"));
            String errorKey = U.str(a.get("error_key"));
            int count = U.intOf(a.get("count"));
            if ("notify_ops".equals(type)) {
                String title = "巡检发现外部原因，非程序缺陷：" + errorKey.substring(0, Math.min(24, errorKey.length()));
                boolean exists = false;
                for (Map<String, Object> c : human.pendingCards()) {
                    if ("ops.notify".equals(U.str(c.get("type"))) && title.equals(U.str(c.get("title")))) exists = true;
                }
                if (exists) {
                    audit.log(taskId, "inspect", "「" + errorKey + "」外部原因已有待处理通知，不重复开", U.map());
                    results.add(U.map("type", "notify_ops", "skipped", true));
                    continue;
                }
                human.createCard(taskId, "ops.notify", title,
                        U.map("error", a.get("error"), "task_ids", a.get("task_ids"),
                                "advice", a.get("advice"), "count", count), "coordination", "运营");
                audit.log(taskId, "inspect", "同类错「" + errorKey + "」一天出现 " + count + " 次 → 查下来是外部原因："
                        + a.get("error") + "，不写代码，直接通知运营该去处理什么", U.map("advice", a.get("advice")));
                results.add(U.map("type", "notify_ops", "error", errorKey, "count", count));
            } else {
                String title = "修复 " + errorKey;
                Map<String, Object> open = db.one("SELECT id FROM dev_tickets WHERE title=? AND status NOT IN ('done','rejected')", title);
                if (open != null) {
                    audit.log(taskId, "inspect", "「" + errorKey + "」已有未关闭修复单，不重复开", U.map("ticket_id", open.get("id")));
                    results.add(U.map("type", "ticket", "skipped", true));
                    continue;
                }
                String desc = "同一类错误 24 小时内出现 " + count + " 次（非外部原因）：" + a.get("error")
                        + "；涉及任务 " + a.get("task_ids");
                Map<String, Object> ticket = devService.createTicket(title, desc, "巡检AI");
                audit.log(taskId, "inspect", "同类错「" + errorKey + "」一天出现 " + count
                                + " 次且不是外部原因 → 自己开修复单 " + ticket.get("ticket_no") + " 走研发流水线", ticket);
                results.add(U.map("type", "ticket", "ticket_no", ticket.get("ticket_no"), "error", errorKey, "count", count));
            }
        }
        return U.map("actions", results);
    }

    @PostMapping("/inspect/done")
    public Map<String, Object> inspectDone(@RequestBody Map<String, Object> body) {
        long taskId = U.lng(body.get("task_id"));
        audit.log(taskId, "inspect_done", U.str(body.get("summary")), U.map("actions", body.get("actions")));
        return U.map("ok", true);
    }
}
