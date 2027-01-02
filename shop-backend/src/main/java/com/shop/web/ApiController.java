package com.shop.web;

import com.shop.core.*;
import com.shop.services.DevService;
import com.shop.services.FinderService;
import org.springframework.web.bind.annotation.*;

import java.util.*;

@RestController
@RequestMapping("/api")
public class ApiController {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;
    private final Rules rules;
    private final DevService devService;
    private final FinderService finderService;

    public ApiController(Db db, Audit audit, Human human, TaskEngine engine, Rules rules,
                         DevService devService, FinderService finderService) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
        this.rules = rules;
        this.devService = devService;
        this.finderService = finderService;
    }

    // =================== 总览 / 看板 ===================
    @GetMapping("/dashboard")
    public Map<String, Object> dashboard() {
        String today = U.today();
        Map<String, Object> taskStats = new LinkedHashMap<>();
        for (String s : List.of("queued", "running", "succeeded", "failed", "manual")) {
            taskStats.put(s, U.lng(db.scalar("SELECT COUNT(*) FROM tasks WHERE status=?", s)));
        }
        long total30d = U.lng(db.scalar("SELECT COUNT(*) FROM tasks"));
        long ok30d = U.lng(db.scalar("SELECT COUNT(*) FROM tasks WHERE status='succeeded'"));
        long bad30d = U.lng(db.scalar("SELECT COUNT(*) FROM tasks WHERE status='failed'"));
        long totalToday = U.lng(db.scalar("SELECT COUNT(*) FROM tasks WHERE created_at LIKE ?", today + "%"));
        long images = U.lng(db.scalar("SELECT COUNT(*) FROM generations WHERE status='accepted'"));
        long videos = U.lng(db.scalar("SELECT COUNT(*) FROM videos WHERE status='attached'"));
        long titles = U.lng(db.scalar("SELECT COUNT(*) FROM titles WHERE active=1"));
        long onSale = U.lng(db.scalar("SELECT COUNT(*) FROM listings WHERE status='on_sale'"));
        long cards = U.lng(db.scalar("SELECT COUNT(*) FROM cards WHERE status='pending'"));
        long approvals = U.lng(db.scalar("SELECT COUNT(*) FROM approvals WHERE status='pending'"));
        return U.map(
                "task_stats", taskStats,
                "tasks_today", totalToday,
                "tasks_total", total30d,
                "success_rate", total30d == 0 ? 0 : Math.round(ok30d * 1000.0 / total30d) / 10.0,
                "failed_rate", total30d == 0 ? 0 : Math.round(bad30d * 1000.0 / total30d) / 10.0,
                "images", images, "videos", videos, "titles", titles, "on_sale", onSale,
                "pending_cards", cards, "pending_approvals", approvals,
                "products", U.lng(db.scalar("SELECT COUNT(*) FROM products")),
                "orders", U.lng(db.scalar("SELECT COUNT(*) FROM orders")),
                "recent_events", db.list("SELECT * FROM events ORDER BY id DESC LIMIT 8"));
    }

    @GetMapping("/tasks")
    public List<Map<String, Object>> tasks(@RequestParam(required = false) String status,
                                           @RequestParam(required = false) String type,
                                           @RequestParam(defaultValue = "120") int limit) {
        StringBuilder sql = new StringBuilder("SELECT * FROM tasks WHERE 1=1");
        List<Object> args = new ArrayList<>();
        if (status != null && !status.isEmpty()) {
            sql.append(" AND status=?");
            args.add(status);
        }
        if (type != null && !type.isEmpty()) {
            sql.append(" AND type=?");
            args.add(type);
        }
        sql.append(" ORDER BY id DESC LIMIT ?");
        args.add(Math.min(limit, 500));
        List<Map<String, Object>> rows = db.list(sql.toString(), args.toArray());
        for (Map<String, Object> r : rows) {
            r.put("payload", Json.readMap(r.get("payload")));
            Object res = r.get("result");
            r.put("result", res == null ? null : Json.parse(U.str(res)));
        }
        return rows;
    }

    @GetMapping("/tasks/{id}")
    public Map<String, Object> taskDetail(@PathVariable("id") long id) {
        Map<String, Object> task = db.one("SELECT * FROM tasks WHERE id=?", id);
        if (task == null) throw new IllegalArgumentException("任务不存在");
        task.put("payload", Json.readMap(task.get("payload")));
        Object res = task.get("result");
        task.put("result", res == null ? null : Json.parse(U.str(res)));
        List<Map<String, Object>> logs = db.list("SELECT * FROM task_logs WHERE task_id=? ORDER BY id ASC", id);
        for (Map<String, Object> l : logs) l.put("data", Json.readMap(l.get("data")));
        List<Map<String, Object>> audits = db.list("SELECT * FROM external_audit WHERE task_id=? ORDER BY id ASC", id);
        for (Map<String, Object> a : audits) {
            a.put("before_data", Json.readMap(a.get("before_data")));
            a.put("after_data", Json.readMap(a.get("after_data")));
        }
        return U.map("task", task, "logs", logs, "audit", audits);
    }

    @GetMapping("/events")
    public List<Map<String, Object>> events(@RequestParam(defaultValue = "60") int limit) {
        List<Map<String, Object>> rows = db.list("SELECT * FROM events ORDER BY id DESC LIMIT ?", Math.min(limit, 300));
        for (Map<String, Object> r : rows) r.put("payload", Json.readMap(r.get("payload")));
        return rows;
    }

    @PostMapping("/scheduler/tick")
    public Map<String, Object> tick() {
        int n = engine.processDueTasks();
        List<String> fired = engine.checkSchedules();
        return U.map("processed", n, "schedules_fired", fired);
    }

    // =================== 规则设置 ===================
    @GetMapping("/rules")
    public Map<String, Object> rules() {
        return rules.payload();
    }

    @PutMapping("/rules/{key}")
    public Map<String, Object> updateRule(@PathVariable("key") String key, @RequestBody Map<String, Object> body) {
        Object value = body.containsKey("value") ? body.get("value") : body;
        rules.set(key, value, "human");
        return U.map("ok", true, "key", key, "value", rules.get(key));
    }

    // =================== 人机协作：卡片 / 审批 / 记忆 ===================
    @GetMapping("/cards")
    public Map<String, Object> cards() {
        List<Map<String, Object>> all = db.list("SELECT * FROM cards ORDER BY id DESC LIMIT 200");
        for (Map<String, Object> c : all) {
            c.put("payload", Json.readMap(c.get("payload")));
            c.put("resolution", Json.readMap(c.get("resolution")));
        }
        List<Map<String, Object>> pending = new ArrayList<>();
        List<Map<String, Object>> done = new ArrayList<>();
        for (Map<String, Object> c : all) {
            if ("pending".equals(U.str(c.get("status")))) pending.add(c);
            else done.add(c);
        }
        return U.map("pending", pending, "done", done);
    }

    @org.springframework.web.bind.annotation.ExceptionHandler(IllegalArgumentException.class)
    public org.springframework.http.ResponseEntity<Map<String, Object>> onBadRequest(IllegalArgumentException e) {
        return org.springframework.http.ResponseEntity.badRequest()
                .body(U.map("error", e.getMessage(), "message", e.getMessage()));
    }

    @PostMapping("/cards/{id}/resolve")
    public Map<String, Object> resolveCard(@PathVariable("id") long id, @RequestBody Map<String, Object> body) {
        Map<String, Object> resolution;
        if (body.get("resolution") != null) resolution = Json.readMap(body.get("resolution"));
        else {
            resolution = new LinkedHashMap<>(body);
            resolution.remove("by");
        }
        String by = U.str(body.getOrDefault("by", "运营"));
        Object result = human.resolveCard(id, resolution, by);
        return U.map("ok", true, "result", result);
    }

    @GetMapping("/approvals")
    public List<Map<String, Object>> approvals() {
        List<Map<String, Object>> rows = db.list("SELECT * FROM approvals ORDER BY id DESC LIMIT 100");
        for (Map<String, Object> r : rows) r.put("payload", Json.readMap(r.get("payload")));
        return rows;
    }

    @PostMapping("/approvals/{id}/decide")
    public Map<String, Object> decideApproval(@PathVariable("id") long id, @RequestBody Map<String, Object> body) {
        boolean approved = U.bool(body.get("approved"));
        String approver = U.str(body.getOrDefault("approver", "老板"));
        return devService.decideRelease(id, approved, approver);
    }

    @GetMapping("/memory")
    public List<Map<String, Object>> memory() {
        return human.listMemory(100);
    }

    // =================== 经营报表 ===================
    @GetMapping("/reports")
    public Map<String, Object> reports(@RequestParam(required = false) String date) {
        if (date == null || date.isEmpty()) {
            Map<String, Object> last = db.one("SELECT MAX(sale_date) AS d FROM report_daily");
            date = last == null || last.get("d") == null ? U.today() : U.str(last.get("d"));
        }
        List<Map<String, Object>> rows = db.list(
                "SELECT r.*, p.name AS product_name FROM report_daily r LEFT JOIN products p ON p.code=r.product_code "
                        + "WHERE r.sale_date=? ORDER BY r.gross_profit DESC", date);
        for (Map<String, Object> r : rows) r.put("shops", Json.readList(r.get("shops")));
        List<Map<String, Object>> byShop = db.list(
                "SELECT shop, operator, SUM(sales_qty) AS sales_qty, SUM(sales_amount) AS sales_amount, "
                        + "SUM(return_qty) AS return_qty, SUM(refund_amount) AS refund_amount, SUM(ad_spend) AS ad_spend, "
                        + "SUM(cost) AS cost FROM sales_daily WHERE sale_date=? GROUP BY shop, operator ORDER BY sales_amount DESC", date);
        for (Map<String, Object> r : byShop) {
            int qty = U.intOf(r.get("sales_qty"));
            r.put("return_rate", qty == 0 ? 0 : Math.round(U.intOf(r.get("return_qty")) * 1000.0 / qty) / 1000.0);
            r.put("gross_profit", Math.round((U.dbl(r.get("sales_amount")) - U.dbl(r.get("refund_amount"))
                    - U.dbl(r.get("cost")) - U.dbl(r.get("ad_spend"))) * 100.0) / 100.0);
        }
        List<Map<String, Object>> byOperator = db.list(
                "SELECT operator, SUM(sales_qty) AS sales_qty, SUM(sales_amount) AS sales_amount, "
                        + "SUM(return_qty) AS return_qty, SUM(ad_spend) AS ad_spend, SUM(cost) AS cost "
                        + "FROM sales_daily WHERE sale_date=? GROUP BY operator ORDER BY sales_amount DESC", date);
        List<String> dates = new ArrayList<>();
        for (Map<String, Object> d : db.list("SELECT DISTINCT sale_date FROM report_daily ORDER BY sale_date DESC LIMIT 14")) {
            dates.add(U.str(d.get("sale_date")));
        }
        return U.map("date", date, "dates", dates, "rows", rows, "by_shop", byShop, "by_operator", byOperator);
    }

    // =================== 业务数据 ===================
    @GetMapping("/products")
    public List<Map<String, Object>> products() {
        List<Map<String, Object>> rows = db.list("SELECT * FROM products ORDER BY id");
        for (Map<String, Object> r : rows) r.put("tags", Json.readMap(r.get("tags")));
        return rows;
    }

    @GetMapping("/products/{id}")
    public Map<String, Object> productDetail(@PathVariable("id") long id) {
        Map<String, Object> p = db.one("SELECT * FROM products WHERE id=?", id);
        if (p == null) throw new IllegalArgumentException("商品不存在");
        p.put("tags", Json.readMap(p.get("tags")));
        return U.map("product", p,
                "assets", db.list("SELECT * FROM product_assets WHERE product_id=?", id),
                "outfits", db.list("SELECT o.*, m.name AS model_name, m.pose, m.scene, m.body FROM outfits o LEFT JOIN models m ON m.id=o.model_id WHERE o.product_id=? ORDER BY o.id DESC", id),
                "generations", db.list("SELECT * FROM generations WHERE product_id=? ORDER BY id DESC", id),
                "titles", db.list("SELECT * FROM titles WHERE product_id=? ORDER BY id DESC", id),
                "videos", db.list("SELECT * FROM videos WHERE product_id=? ORDER BY id DESC", id));
    }

    @GetMapping("/titles")
    public List<Map<String, Object>> titles() {
        List<Map<String, Object>> rows = db.list(
                "SELECT t.*, p.name AS product_name, p.code AS product_code FROM titles t LEFT JOIN products p ON p.id=t.product_id ORDER BY t.id DESC LIMIT 50");
        for (Map<String, Object> r : rows) {
            r.put("main_terms", Json.readList(r.get("main_terms")));
            r.put("explain", Json.readList(r.get("explain")));
        }
        return rows;
    }

    @GetMapping("/sheets")
    public List<Map<String, Object>> sheets() {
        List<Map<String, Object>> rows = db.list(
                "SELECT s.*, p.name AS product_name, p.code AS product_code FROM listing_sheets s LEFT JOIN products p ON p.id=s.product_id ORDER BY s.id DESC LIMIT 50");
        for (Map<String, Object> r : rows) {
            r.put("shops", Json.readList(r.get("shops")));
            r.put("colors", Json.readList(r.get("colors")));
            r.put("sizes", Json.readList(r.get("sizes")));
            r.put("images", Json.readList(r.get("images")));
            r.put("listings", db.list("SELECT * FROM listings WHERE sheet_id=?", r.get("id")));
        }
        return rows;
    }

    @GetMapping("/orders")
    public List<Map<String, Object>> orders() {
        List<Map<String, Object>> rows = db.list("SELECT * FROM orders ORDER BY id DESC");
        for (Map<String, Object> r : rows) {
            r.put("items", Json.readList(r.get("items")));
            r.put("detail", Json.readMap(r.get("detail")));
        }
        return rows;
    }

    @PostMapping("/orders/{id}/touch")
    public Map<String, Object> touchOrder(@PathVariable("id") long id) {
        db.update("UPDATE orders SET human_touched=1, updated_at=? WHERE id=?", U.now(), id);
        return U.map("ok", true, "note", "已模拟运营在 ERP 动过此单，系统判单时会以人为准不碰它");
    }

    @GetMapping("/purchase-suggestions")
    public List<Map<String, Object>> purchaseSuggestions() {
        return db.list("SELECT s.*, sp.name AS supplier_name FROM purchase_suggestions s LEFT JOIN suppliers sp ON sp.id=s.supplier_id ORDER BY s.id DESC LIMIT 100");
    }

    @GetMapping("/purchase-orders")
    public List<Map<String, Object>> purchaseOrders() {
        List<Map<String, Object>> rows = db.list(
                "SELECT po.*, s.name AS supplier_name FROM purchase_orders po LEFT JOIN suppliers s ON s.id=po.supplier_id ORDER BY po.id DESC LIMIT 50");
        for (Map<String, Object> r : rows) r.put("items", Json.readList(r.get("items")));
        return rows;
    }

    @GetMapping("/returns")
    public Map<String, Object> returns() {
        List<Map<String, Object>> rows = db.list(
                "SELECT ri.*, s.name AS supplier_name, po.po_no FROM return_items ri LEFT JOIN suppliers s ON s.id=ri.supplier_id "
                        + "LEFT JOIN purchase_orders po ON po.id=ri.purchase_order_id ORDER BY ri.id DESC LIMIT 100");
        return U.map("items", rows, "batches", db.list("SELECT * FROM return_batches ORDER BY id DESC LIMIT 20"));
    }

    @GetMapping("/finder/jobs")
    public List<Map<String, Object>> finderJobs() {
        List<Map<String, Object>> rows = db.list("SELECT * FROM find_jobs ORDER BY id DESC LIMIT 30");
        for (Map<String, Object> r : rows) r.put("response", Json.readMap(r.get("response")));
        return rows;
    }

    @PostMapping("/finder/collect")
    public Map<String, Object> finderCollect(@RequestBody Map<String, Object> body) {
        Map<String, Object> res = finderService.collectToLibrary(U.str(body.get("supplier_name")),
                U.str(body.get("platform_code")), U.str(body.getOrDefault("factory_tag", "贸易商")),
                U.dbl(body.getOrDefault("star", 4.5)), U.dbl(body.getOrDefault("repurchase_rate", 0.3)),
                U.intOf(body.getOrDefault("years", 2)));
        return res;
    }

    @GetMapping("/videos")
    public List<Map<String, Object>> videos() {
        List<Map<String, Object>> rows = db.list("SELECT v.*, p.name AS product_name, p.code AS product_code FROM videos v LEFT JOIN products p ON p.id=v.product_id ORDER BY v.id DESC LIMIT 50");
        for (Map<String, Object> r : rows) r.put("images", Json.readList(r.get("images")));
        return rows;
    }

    @GetMapping("/dev/tickets")
    public List<Map<String, Object>> devTickets() {
        return db.list("SELECT * FROM dev_tickets ORDER BY id DESC LIMIT 100");
    }

    @PostMapping("/dev/tickets")
    public Map<String, Object> createDevTicket(@RequestBody Map<String, Object> body) {
        return devService.createTicket(U.str(body.getOrDefault("title", "未命名需求")),
                U.str(body.getOrDefault("description", "")), "需求");
    }

    @GetMapping("/shifts")
    public List<Map<String, Object>> shifts() {
        List<Map<String, Object>> rows = db.list("SELECT * FROM shifts ORDER BY id DESC LIMIT 30");
        for (Map<String, Object> r : rows) {
            r.put("plan", Json.readList(r.get("plan")));
            r.put("work_log", Json.readList(r.get("work_log")));
        }
        return rows;
    }

    @GetMapping("/schedules")
    public List<Map<String, Object>> schedules() {
        return db.list("SELECT * FROM schedules ORDER BY id");
    }

    // =================== 演示触发入口（各期业务事件） ===================
    @PostMapping("/trigger/source")
    public Map<String, Object> triggerSource() {
        Long taskId = engine.emitEvent("time", "supplier.new_style", U.map("scheduled", true));
        return U.map("ok", true, "task_id", taskId, "msg", "厂家上新事件已发出，采集→清洗→映射→ERP→建档→搭配→出图 自动流转");
    }

    @PostMapping("/trigger/terms")
    public Map<String, Object> triggerTerms() {
        Long taskId = engine.emitEvent("time", "terms.collect", U.map());
        return U.map("ok", true, "task_id", taskId, "msg", "每周搜索词采集任务已入队");
    }

    @PostMapping("/trigger/report")
    public Map<String, Object> triggerReport(@RequestBody(required = false) Map<String, Object> body) {
        String date = body == null || body.get("date") == null ? U.today() : U.str(body.get("date"));
        Long taskId = engine.emitEvent("time", "sales.collect", U.map("date", date));
        return U.map("ok", true, "task_id", taskId, "msg", "经营数据采集与合表任务已入队");
    }

    @PostMapping("/trigger/title")
    public Map<String, Object> triggerTitle(@RequestBody Map<String, Object> body) {
        Long taskId = engine.emitEvent("human", "title.requested", U.map("product_id", U.lng(body.get("product_id"))));
        return U.map("ok", true, "task_id", taskId, "msg", "标题生成任务已入队");
    }

    @PostMapping("/trigger/outfit")
    public Map<String, Object> triggerOutfit(@RequestBody Map<String, Object> body) {
        Long taskId = engine.emitEvent("human", "product.archived", U.map("product_id", U.lng(body.get("product_id"))));
        return U.map("ok", true, "task_id", taskId, "msg", "搭配任务已入队（AI 按标签挑，随后转运营终审）");
    }

    @PostMapping("/trigger/video")
    public Map<String, Object> triggerVideo(@RequestBody Map<String, Object> body) {
        Long taskId = engine.emitEvent("human", "video.requested", body);
        return U.map("ok", true, "task_id", taskId, "msg", "主图视频生成任务已入队");
    }

    @PostMapping("/trigger/listing")
    public Map<String, Object> triggerListing(@RequestBody Map<String, Object> body) {
        Long taskId = engine.emitEvent("human", "listing.requested", body);
        return U.map("ok", true, "task_id", taskId, "msg", "上架单已提交，先建商品放仓库，随后转人工开售确认");
    }

    @PostMapping("/trigger/order")
    public Map<String, Object> triggerOrder(@RequestBody(required = false) Map<String, Object> body) {
        List<Long> ids = body == null ? new ArrayList<>() : U.ids(body.get("order_ids"));
        if (ids.isEmpty()) {
            for (Map<String, Object> o : db.list("SELECT id FROM orders WHERE status='new' ORDER BY id")) ids.add(U.lng(o.get("id")));
        }
        List<Long> taskIds = new ArrayList<>();
        for (Long oid : ids) {
            Long tid = engine.emitEvent("external", "order.created", U.map("order_id", oid), "order:" + oid, 0);
            taskIds.add(tid);
        }
        return U.map("ok", true, "task_ids", taskIds, "msg", "订单推送事件已发出，按规则自动审单");
    }

    @PostMapping("/trigger/purchase")
    public Map<String, Object> triggerPurchase() {
        Long taskId = engine.emitEvent("time", "purchase.scan", U.map());
        return U.map("ok", true, "task_id", taskId, "msg", "补货扫描任务已入队，按算术算出补货单待勾选");
    }

    @PostMapping("/trigger/return")
    public Map<String, Object> triggerReturn() {
        Long taskId = engine.emitEvent("time", "return.scan", U.map());
        return U.map("ok", true, "task_id", taskId, "msg", "退货扫描任务已入队");
    }

    @PostMapping("/trigger/finder")
    public Map<String, Object> triggerFinder(@RequestBody(required = false) Map<String, Object> body) {
        Map<String, Object> payload = body == null ? U.map() : body;
        Long taskId = engine.emitEvent("human", "finder.requested", payload);
        return U.map("ok", true, "task_id", taskId, "msg", "找货任务已入队");
    }

    @PostMapping("/trigger/shift")
    public Map<String, Object> triggerShift() {
        Long taskId = engine.emitEvent("time", "ai.shift.run", U.map());
        return U.map("ok", true, "task_id", taskId, "msg", "AI 员工开班任务已入队（由 Python AI 服务执行）");
    }

    @PostMapping("/trigger/inspect")
    public Map<String, Object> triggerInspect() {
        Long taskId = engine.emitEvent("time", "ai.inspect.run", U.map());
        return U.map("ok", true, "task_id", taskId, "msg", "巡检任务已入队（由 Python AI 服务执行）");
    }

    @PostMapping("/trigger/fake-failures")
    public Map<String, Object> triggerFakeFailures() {
        List<Long> ids = new ArrayList<>();
        for (int i = 0; i < 2; i++) {
            ids.add(db.insert("INSERT INTO tasks(type, owner, payload, status, retry_count, max_retry, error, result, scheduled_at, created_at, updated_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    "listing.create", "自动化系统", "{}", "failed", 3, 3, "AdapterError: 图片空间已满，无法上传主图",
                    "{}", U.now(), U.now(), U.now()));
        }
        for (int i = 0; i < 2; i++) {
            ids.add(db.insert("INSERT INTO tasks(type, owner, payload, status, retry_count, max_retry, error, result, scheduled_at, created_at, updated_at) "
                            + "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    "order.review", "自动化系统", "{}", "failed", 3, 3, "ValueError: 订单拆单行校验失败",
                    "{}", U.now(), U.now(), U.now()));
        }
        return U.map("ok", true, "task_ids", ids, "msg", "已模拟 4 个失败任务（2 个外部原因 + 2 个程序原因），可点巡检 AI");
    }
}
