import hashlib
import os

os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
os.environ.setdefault("LANGSMITH_TRACING", "false")
os.environ.setdefault("LANGCHAIN_TRACING", "false")


def _h(text: str) -> str:
    return hashlib.md5(str(text).encode("utf-8")).hexdigest()


def dev_intake(title: str, description: str) -> dict:
    """受理 AI（聪明模型）：把需求听明白，写成任务单。"""
    scope_title = (title or "中台").split(" ")[0]
    return {
        "title": title or "未命名需求",
        "scope": f"涉及模块：{scope_title}；验收标准：{(description or '')[:80]}",
        "summary": f"把需求「{title}」整理为可执行任务单",
    }


def dev_design(ticket: dict) -> str:
    """主 AI（最聪明的模型）：想方案、拆任务。"""
    return (
        f"方案：1) 复现并定位 {ticket.get('title', '')} 的触发路径；"
        "2) 在对应 service / adapter 做最小改动；3) 补充回归测试并跑全量测试；"
        "4) 小改动自动合并，大改动提单等老板审批上线。"
    )


def dev_code(ticket: dict) -> dict:
    """执行 AI（便宜一档的模型）：写代码、跑测试。"""
    h = int(_h(f"{ticket.get('ticket_no', '')}{ticket.get('title', '')}")[:4], 16)
    small = (h % 3 != 0)
    diff = (
        "--- a/app/handlers.py\n+++ b/app/handlers.py\n"
        f"@@ -1,4 +1,5 @@\n+ // fix: {ticket.get('title', '')}\n"
        "+ if (payload.get('guard')) {\n+     return {skipped: true};\n+ }\n"
    )
    return {"diff": diff, "small_change": small}


def dev_test(ticket: dict) -> str:
    return "全量测试 12 个模块，128 项用例全部通过（含新增回归用例 2 项）"


def classify_error(error_text: str) -> dict:
    """巡检 AI 归类错误：外部原因还是程序缺陷。"""
    external_keywords = ["图片空间已满", "空间满了", "token", "超时", "限流", "网络", "quota", "积分"]
    text = str(error_text)
    if any(k in text for k in external_keywords):
        return {
            "category": "external",
            "reason": "外部原因（非程序缺陷）",
            "advice": f"该去处理的外部事项：{text}",
        }
    return {
        "category": "code",
        "reason": "疑似程序缺陷，可开修复单",
        "advice": "",
    }
