package com.shop.adapters;

import com.shop.core.Db;
import com.shop.core.Json;
import com.shop.core.U;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

@Component
public class FinderApi {
    private final Db db;

    public FinderApi(Db db) {
        this.db = db;
    }

    private static final Object[][] EXTRA = {
            {"SP-X901", "宁波针织一厂", "针织开衫女宽松", 61, 4.7, 0.40, 5, "源头工厂"},
            {"SP-X902", "汕头潮南制衣", "针织开衫女宽松", 49, 4.2, 0.16, 4, "贸易商"},
            {"SP-X903", "青岛棉坊", "针织开衫女宽松", 58, 4.6, 0.33, 7, "源头工厂"},
            {"SP-X904", "新起步工作室", "针织开衫女宽松", 45, 3.8, 0.09, 1, "贸易商"},
            {"SP-X905", "常熟老厂", "针织开衫女宽松", 63, 4.9, 0.52, 12, "源头工厂"},
            {"SP-X906", "义乌速卖厂", "针织开衫女宽松", 41, 4.0, 0.12, 2, "贸易商"},
    };

    private List<Map<String, Object>> candidates(String imageUrl, String taskNo) {
        List<Map<String, Object>> result = new ArrayList<>();
        Set<String> usedCodes = new HashSet<>();
        List<Map<String, Object>> rows = db.list(
                "SELECT sp.*, s.name AS supplier_name, s.star, s.repurchase_rate, s.years, s.factory_tag "
                        + "FROM supplier_products sp JOIN suppliers s ON s.id = sp.supplier_id ORDER BY sp.id");
        for (Map<String, Object> r : rows) {
            String code = U.str(r.get("platform_code"));
            usedCodes.add(code);
            result.add(U.map("platform_code", code, "supplier_id", r.get("supplier_id"),
                    "supplier_name", r.get("supplier_name"), "product_name", r.get("name"),
                    "price", r.get("cost"), "star", r.get("star"),
                    "repurchase_rate", r.get("repurchase_rate"), "years", r.get("years"),
                    "factory_tag", r.get("factory_tag"), "in_library", true));
        }
        for (Object[] e : EXTRA) {
            String code = (String) e[0];
            if (usedCodes.contains(code)) continue;
            result.add(U.map("platform_code", code, "supplier_id", null, "supplier_name", e[1],
                    "product_name", e[2], "price", e[3], "star", e[4], "repurchase_rate", e[5],
                    "years", e[6], "factory_tag", e[7], "in_library", false));
        }
        return result;
    }

    public Map<String, Object> ensureFeishuPaired(String agent) {
        Map<String, Object> paired = Json.readMap(db.state("feishu.paired", "{}"));
        if (!U.bool(paired.get(agent))) {
            paired.put(agent, true);
            db.setState("feishu.paired", paired);
            return U.map("paired_now", true,
                    "message", "飞书配对完成：桌面端待审核已点通过，消息渠道里多了智能体 " + agent);
        }
        return U.map("paired_now", false, "message", "飞书已配对");
    }

    public Map<String, Object> sendTaskMessage(String agent, String taskNo, String imageUrl, String extraPrompt) {
        String msgId = "msg-" + U.md5(agent + taskNo).substring(0, 8);
        Map<String, Object> messages = Json.readMap(db.state("feishu.messages", "{}"));
        messages.put(msgId, U.map("agent", agent, "task_no", taskNo, "image_url", imageUrl,
                "text", "按图找同款 " + imageUrl + "；" + extraPrompt + "；任务编号 " + taskNo,
                "typing_emoji", true, "replied", false));
        db.setState("feishu.messages", messages);
        return U.map("msg_id", msgId);
    }

    public Map<String, Object> agentWork(String msgId, String taskNo) {
        Map<String, Object> messages = Json.readMap(db.state("feishu.messages", "{}"));
        Map<String, Object> msg = Json.readMap(messages.get(msgId));
        if (msg.isEmpty()) return U.map("ok", false, "error", "消息不存在");
        List<Map<String, Object>> result = candidates(U.str(msg.get("image_url")), taskNo);
        msg.put("typing_emoji", false);
        msg.put("replied", true);
        msg.put("reply", U.map("task_no", msg.get("task_no"), "result", result));
        messages.put(msgId, msg);
        db.setState("feishu.messages", messages);
        return U.map("ok", true, "reply", msg.get("reply"));
    }

    public Map<String, Object> searchDirect(String imageUrl, String taskNo) {
        return U.map("task_no", taskNo, "result", candidates(imageUrl, taskNo));
    }
}
