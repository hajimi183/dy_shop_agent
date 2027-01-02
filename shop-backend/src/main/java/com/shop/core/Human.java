package com.shop.core;

import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

@Component
public class Human {
    private final Db db;
    private final Audit audit;

    public Human(Db db, Audit audit) {
        this.db = db;
        this.audit = audit;
    }

    public static class ManualStop extends RuntimeException {
        public final Long cardId;

        public ManualStop(Long cardId, String message) {
            super(message);
            this.cardId = cardId;
        }
    }

    @FunctionalInterface
    public interface CardResolver {
        Object resolve(Map<String, Object> card, Map<String, Object> resolution);
    }

    private final Map<String, CardResolver> resolvers = new ConcurrentHashMap<>();

    public void register(String cardType, CardResolver resolver) {
        resolvers.put(cardType, resolver);
    }

    public long createCard(Long taskId, String cardType, String title, Object payload, String kind, String assignee) {
        return db.insert(
                "INSERT INTO cards(task_id, kind, type, title, payload, status, assignee, created_at) VALUES(?,?,?,?,?,?,?,?)",
                taskId, kind, cardType, title, Json.write(payload == null ? U.map() : payload), "pending", assignee, U.now());
    }

    public void createCardAndStop(Long taskId, String cardType, String title, Object payload, String kind, String assignee) {
        long cardId = createCard(taskId, cardType, title, payload, kind, assignee);
        audit.log(taskId, "human", "转人工：" + title, U.map("card_id", cardId, "type", cardType));
        throw new ManualStop(cardId, title);
    }

    public List<Map<String, Object>> pendingCards() {
        List<Map<String, Object>> rows = db.list("SELECT * FROM cards WHERE status='pending' ORDER BY id DESC");
        for (Map<String, Object> r : rows) r.put("payload", Json.readMap(r.get("payload")));
        return rows;
    }

    public Object resolveCard(long cardId, Map<String, Object> resolution, String resolvedBy) {
        Map<String, Object> card = db.one("SELECT * FROM cards WHERE id=?", cardId);
        if (card == null) throw new IllegalArgumentException("卡片不存在");
        if (!"pending".equals(U.str(card.get("status")))) throw new IllegalArgumentException("卡片已处理");
        card.put("payload", Json.readMap(card.get("payload")));
        CardResolver resolver = resolvers.get(U.str(card.get("type")));
        if (resolver == null) throw new IllegalArgumentException("没有对应处理逻辑: " + card.get("type"));
        Map<String, Object> safeResolution = resolution == null ? U.map() : resolution;
        Object result = resolver.resolve(card, safeResolution);
        db.update("UPDATE cards SET status='done', resolution=?, resolved_at=?, resolved_by=? WHERE id=?",
                Json.write(safeResolution), U.now(), resolvedBy, cardId);
        return result == null ? U.map("ok", true) : result;
    }

    public long createApproval(Long taskId, String category, String title, Object payload) {
        return db.insert(
                "INSERT INTO approvals(task_id, category, title, payload, status, created_at) VALUES(?,?,?,?,?,?)",
                taskId, category, title, Json.write(payload == null ? U.map() : payload), "pending", U.now());
    }

    public Map<String, Object> decideApproval(long approvalId, boolean approved, String approver) {
        Map<String, Object> row = db.one("SELECT * FROM approvals WHERE id=?", approvalId);
        if (row == null) throw new IllegalArgumentException("审批不存在");
        String status = approved ? "approved" : "rejected";
        db.update("UPDATE approvals SET status=?, approver=?, decided_at=? WHERE id=?", status, approver, U.now(), approvalId);
        row.put("status", status);
        row.put("payload", Json.readMap(row.get("payload")));
        return row;
    }

    public void addMemory(String title, String content, List<String> tags, String createdBy) {
        db.insert("INSERT INTO memory(title, content, tags, created_by, created_at) VALUES(?,?,?,?,?)",
                title, content == null ? "" : content, Json.write(tags == null ? new ArrayList<>() : tags),
                createdBy == null ? "human" : createdBy, U.now());
    }

    public List<Map<String, Object>> listMemory(int limit) {
        List<Map<String, Object>> rows = db.list("SELECT * FROM memory ORDER BY id DESC LIMIT ?", limit);
        for (Map<String, Object> r : rows) r.put("tags", Json.readList(r.get("tags")));
        return rows;
    }

    public List<Map<String, Object>> memoryBrief(int limit) {
        List<Map<String, Object>> out = new ArrayList<>();
        for (Map<String, Object> r : listMemory(limit)) {
            out.add(U.map("title", r.get("title"), "content", r.get("content")));
        }
        return out;
    }
}
