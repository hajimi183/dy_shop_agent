package com.shop.services;

import com.shop.core.*;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.Map;

@Service
public class DevService {
    private final Db db;
    private final Audit audit;
    private final Human human;
    private final TaskEngine engine;

    public DevService(Db db, Audit audit, Human human, TaskEngine engine) {
        this.db = db;
        this.audit = audit;
        this.human = human;
        this.engine = engine;
    }

    public Map<String, Object> createTicket(String title, String description, String source) {
        long count = U.lng(db.scalar("SELECT COUNT(*) FROM dev_tickets")) + 1;
        String ticketNo = "DEV-" + LocalDate.now().format(DateTimeFormatter.BASIC_ISO_DATE) + "-" + String.format("%03d", count);
        long tid = db.insert(
                "INSERT INTO dev_tickets(ticket_no, source, title, description, status, plan, diff, test_result, small_change, created_at, updated_at) "
                        + "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ticketNo, source, title, description, "intake", "", "", "", 0, U.now(), U.now());
        engine.emitEvent("需求".equals(source) ? "human" : "step", "dev.ticket.created",
                U.map("ticket_id", tid), "dev:" + ticketNo, 0);
        return U.map("ticket_id", tid, "ticket_no", ticketNo);
    }

    public Map<String, Object> decideRelease(long approvalId, boolean approved, String approver) {
        Map<String, Object> approval = human.decideApproval(approvalId, approved, approver);
        Map<String, Object> payload = Json.readMap(approval.get("payload"));
        Object ticketId = payload.get("ticket_id");
        if (ticketId != null) {
            db.update("UPDATE dev_tickets SET status=?, updated_at=? WHERE id=?",
                    approved ? "done" : "rejected", U.now(), ticketId);
            audit.log(U.lng(approval.get("task_id")), "dev_decision",
                    "老板审批 " + (approved ? "通过并上线" : "驳回") + "：" + payload.get("ticket_no"),
                    U.map("approval_id", approvalId));
        }
        return U.map("approval_id", approvalId, "status", approval.get("status"), "ticket_id", ticketId);
    }
}
