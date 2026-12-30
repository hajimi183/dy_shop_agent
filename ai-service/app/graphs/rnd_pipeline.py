"""研发 AI 流水线：需求受理 → 主AI方案 → 执行AI写代码测试 → 全量测试 → 人工审批 → 上线发布。"""

from datetime import datetime
from typing import Any, Dict, List, TypedDict

from langgraph.graph import END, StateGraph

from .. import db
from ..llm import COST_PER_CALL, gateway, model_for_tier


class RndState(TypedDict, total=False):
    ticket_no: str
    title: str
    requirement: str
    source: str
    intake_text: str
    plan_text: str
    execution_log: str
    test_result: str
    status: str


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _add_step(ticket_no: str, step: str, title: str, model: str, content: str) -> None:
    db.execute(
        "INSERT INTO ai_rnd_step (ticket_no, step, title, model, content, created_at) VALUES (?,?,?,?,?,?)",
        (ticket_no, step, title, model, content, _now()),
    )


def intake_node(state: RndState) -> RndState:
    ticket_no = state["ticket_no"]
    text = gateway.complete(
        "text", "你是研发流水线的需求受理 AI，把需求听明白并写成结构化任务单。",
        f"原始需求：{state.get('requirement')}",
    )
    db.add_spend(COST_PER_CALL)
    _add_step(ticket_no, "INTAKE", "需求受理（写成任务单）", model_for_tier("text"), text)
    db.execute("UPDATE ai_rnd_ticket SET status = ?, updated_at = ? WHERE ticket_no = ?", ("INTAKE", _now(), ticket_no))
    return {"intake_text": text, "status": "INTAKE"}


def plan_node(state: RndState) -> RndState:
    ticket_no = state["ticket_no"]
    text = gateway.complete(
        "plan", "你是主 AI，只负责理解需求、设计方案、拆解任务，使用最强模型。",
        f"任务单：{state.get('title')} / {state.get('intake_text')}",
    )
    db.add_spend(COST_PER_CALL)
    _add_step(ticket_no, "PLAN", "主 AI 出方案、拆任务", model_for_tier("plan"), text)
    db.execute("UPDATE ai_rnd_ticket SET plan_text = ?, status = ?, updated_at = ? WHERE ticket_no = ?",
               (text, "PLANNED", _now(), ticket_no))
    return {"plan_text": text, "status": "PLANNED"}


def execute_node(state: RndState) -> RndState:
    ticket_no = state["ticket_no"]
    text = gateway.complete(
        "code", "你是执行 AI，按主 AI 方案写代码并跑本地测试，使用便宜一档的模型。",
        f"方案：{state.get('plan_text')}；原始需求：{state.get('requirement')}",
    )
    db.add_spend(COST_PER_CALL)
    _add_step(ticket_no, "EXECUTE", "执行 AI 写代码、跑测试", model_for_tier("code"), text)
    db.execute("UPDATE ai_rnd_ticket SET execution_log = ?, status = ?, updated_at = ? WHERE ticket_no = ?",
               (text, "EXECUTING", _now(), ticket_no))
    return {"execution_log": text, "status": "EXECUTING"}


def test_node(state: RndState) -> RndState:
    ticket_no = state["ticket_no"]
    text = "全量测试通过（Mock 云测环境）：回归用例 128/128 通过，新增用例 3 个，无失败用例；等待人工审批上线。"
    _add_step(ticket_no, "TEST", "全量测试（云上跑一遍）", "-", text)
    db.execute("UPDATE ai_rnd_ticket SET test_result = ?, status = ?, updated_at = ? WHERE ticket_no = ?",
               (text, "WAITING_APPROVAL", _now(), ticket_no))
    return {"test_result": text, "status": "WAITING_APPROVAL"}


def build_graph():
    builder = StateGraph(RndState)
    builder.add_node("intake", intake_node)
    builder.add_node("plan", plan_node)
    builder.add_node("execute", execute_node)
    builder.add_node("test", test_node)
    builder.set_entry_point("intake")
    builder.add_edge("intake", "plan")
    builder.add_edge("plan", "execute")
    builder.add_edge("execute", "test")
    builder.add_edge("test", END)
    return builder.compile()


graph = build_graph()


def _next_ticket_no() -> str:
    row = db.query_one("SELECT COUNT(*) AS c FROM ai_rnd_ticket")
    seq = (row["c"] if row else 0) + 1
    return f"RND{datetime.now().strftime('%Y%m%d')}-{seq:04d}"


def start_ticket(title: str, requirement: str, source: str = "HUMAN") -> Dict[str, Any]:
    ticket_no = _next_ticket_no()
    now = _now()
    db.execute(
        "INSERT INTO ai_rnd_ticket (ticket_no, title, requirement, source, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
        (ticket_no, title or requirement[:40], requirement, source, "INTAKE", now, now),
    )
    graph.invoke({"ticket_no": ticket_no, "title": title or requirement[:40], "requirement": requirement, "source": source})
    return get_ticket(ticket_no)


def approve_ticket(ticket_no: str, approved: bool, approved_by: str = "管理员", note: str = "") -> Dict[str, Any]:
    ticket = db.query_one("SELECT * FROM ai_rnd_ticket WHERE ticket_no = ?", (ticket_no,))
    if not ticket:
        raise ValueError(f"任务单不存在：{ticket_no}")
    if ticket["status"] != "WAITING_APPROVAL":
        raise ValueError(f"当前状态不可审批：{ticket['status']}（只有 WAITING_APPROVAL 可以审批）")
    now = _now()
    if approved:
        rel = db.query_one("SELECT COUNT(*) AS c FROM ai_release")
        version = f"v1.{(rel['c'] if rel else 0) + 1}"
        summary = ticket.get("plan_text") or ticket.get("title")
        _add_step(ticket_no, "DEPLOY", "人工审批通过，上线发布", "-",
                  f"审批人：{approved_by}；审批意见：{note or '同意上线'}；发布版本：{version}。上线永远需要人点头。")
        db.execute("INSERT INTO ai_release (version, ticket_no, change_summary, approved_by, deployed_at) VALUES (?,?,?,?,?)",
                   (version, ticket_no, summary, approved_by, now))
        db.execute("UPDATE ai_rnd_ticket SET status = ?, approval_note = ?, updated_at = ? WHERE ticket_no = ?",
                   ("DEPLOYED", f"{approved_by} 审批通过：{note or '同意上线'}（版本 {version}）", now, ticket_no))
    else:
        _add_step(ticket_no, "REJECT", "人工审批驳回", "-", f"审批人：{approved_by}；驳回意见：{note or '暂不上线'}")
        db.execute("UPDATE ai_rnd_ticket SET status = ?, approval_note = ?, updated_at = ? WHERE ticket_no = ?",
                   ("REJECTED", f"{approved_by} 驳回：{note or '暂不上线'}", now, ticket_no))
    return get_ticket(ticket_no)


def list_tickets(limit: int = 50) -> List[Dict[str, Any]]:
    return db.query_all("SELECT * FROM ai_rnd_ticket ORDER BY id DESC LIMIT ?", (limit,))


def get_ticket(ticket_no: str) -> Dict[str, Any]:
    ticket = db.query_one("SELECT * FROM ai_rnd_ticket WHERE ticket_no = ?", (ticket_no,))
    if not ticket:
        raise ValueError(f"任务单不存在：{ticket_no}")
    steps = db.query_all("SELECT * FROM ai_rnd_step WHERE ticket_no = ? ORDER BY id ASC", (ticket_no,))
    ticket["steps"] = steps
    return ticket


def list_releases(limit: int = 50) -> List[Dict[str, Any]]:
    return db.query_all("SELECT * FROM ai_release ORDER BY id DESC LIMIT ?", (limit,))
