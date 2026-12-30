"""巡检 AI：白天每 2 小时扫描失败任务，按报错归类；一天出现两次以上且非外部原因 → 自动开修复单；
外部原因（如店铺图片空间满）→ 不建修复单，直接通知运营该去处理什么。"""

from datetime import datetime, timedelta
from typing import Any, Dict, List, TypedDict

from langgraph.graph import END, StateGraph

from .. import db
from ..java_client import api_get, api_post
from ..llm import COST_PER_CALL, gateway

EXTERNAL_CODES = {"PLATFORM_STORAGE_FULL", "PLATFORM_API_TIMEOUT", "EXTERNAL_TIMEOUT"}
EXTERNAL_KEYWORDS = ["图片空间已满", "空间不足"]


class InspectorState(TypedDict, total=False):
    scanned_count: int
    groups: List[Dict[str, Any]]
    decisions: List[Dict[str, Any]]
    ticket_nos: List[str]
    notices: List[str]
    summary: str
    error: str


def fetch_failed(state: InspectorState) -> InspectorState:
    try:
        page = api_get("/api/tasks", params={"status": "FAILED", "size": 100}) or {}
        tasks = page.get("items") or []
        since = datetime.now() - timedelta(hours=24)
        recent = []
        for t in tasks:
            ts = t.get("finishedAt") or t.get("startedAt") or t.get("createdAt")
            if ts:
                try:
                    if datetime.fromisoformat(ts) < since:
                        continue
                except Exception:
                    pass
            recent.append(t)
        return {"scanned_count": len(recent), "error": ""}
    except Exception as exc:
        return {"scanned_count": 0, "error": f"读取失败任务失败：{exc}"}


def classify(state: InspectorState) -> InspectorState:
    if state.get("error"):
        return {"groups": []}
    page = api_get("/api/tasks", params={"status": "FAILED", "size": 100}) or {}
    tasks = page.get("items") or []
    since = datetime.now() - timedelta(hours=24)
    groups: Dict[str, Dict[str, Any]] = {}
    for t in tasks:
        ts = t.get("finishedAt") or t.get("startedAt") or t.get("createdAt")
        if ts:
            try:
                if datetime.fromisoformat(ts) < since:
                    continue
            except Exception:
                pass
        code = t.get("errorCode") or "UNKNOWN"
        key = f"{t.get('taskType')}|{code}"
        g = groups.setdefault(key, {
            "taskType": t.get("taskType"),
            "errorCode": code,
            "count": 0,
            "taskIds": [],
            "sampleMessage": t.get("errorMessage") or "",
        })
        g["count"] += 1
        if len(g["taskIds"]) < 5:
            g["taskIds"].append(t.get("id"))
    return {"groups": list(groups.values())}


def decide(state: InspectorState) -> InspectorState:
    decisions: List[Dict[str, Any]] = []
    ticket_nos: List[str] = []
    notices: List[str] = []
    if state.get("error"):
        return {"decisions": decisions, "ticket_nos": ticket_nos, "notices": notices}
    for g in state.get("groups") or []:
        code = g.get("errorCode") or ""
        msg = g.get("sampleMessage") or ""
        external = code in EXTERNAL_CODES or any(k in msg for k in EXTERNAL_KEYWORDS)
        if external:
            notice = (
                f"外部原因（非程序缺陷）：{g['taskType']} 任务因「{code}」失败 {g['count']} 次（{msg}）。"
                "已通知运营处理：清理或扩容店铺图片空间 / 检查外部平台状态，不生成研发修复单。"
            )
            notices.append(notice)
            decisions.append({"type": "EXTERNAL_NOTICE", "group": g, "text": notice})
            try:
                api_post("/api/human-tasks/manual", {
                    "taskType": "INSPECTOR_EXTERNAL_NOTICE",
                    "title": f"巡检AI外部原因通知：{code}",
                    "description": notice,
                    "assigneeRole": "OPERATOR",
                    "cardType": "NOTICE",
                    "context": {"taskType": g["taskType"], "errorCode": code, "count": g["count"],
                                "sampleMessage": msg, "taskIds": g["taskIds"]},
                })
            except Exception as exc:
                decisions.append({"type": "NOTICE_FAILED", "error": str(exc)})
        elif g["count"] >= 2:
            decision = {"type": "CREATE_FIX_TICKET", "group": g}
            decisions.append(decision)
            try:
                from .rnd_pipeline import start_ticket
                ticket = start_ticket(
                    title=f"巡检修复：{g['taskType']} / {code}",
                    requirement=(
                        f"巡检 AI 发现同一类失败当天出现 {g['count']} 次且非外部原因：任务类型 {g['taskType']}，"
                        f"错误码 {code}，示例信息：{msg}。请定位代码并修复，补充测试用例后验证；"
                        "改动小可自动合并，改动大与上线发布均需人工审批。"
                    ),
                    source="INSPECTOR",
                )
                ticket_nos.append(ticket["ticket_no"])
                decisions[-1]["ticketNo"] = ticket["ticket_no"]
            except Exception as exc:
                decisions[-1]["error"] = f"创建研发任务单失败：{exc}"
        else:
            decisions.append({"type": "OBSERVE_ONLY", "group": g,
                              "text": f"{g['taskType']}/{code} 近 24 小时出现 {g['count']} 次，未达 2 次阈值，仅观察。"})
    return {"decisions": decisions, "ticket_nos": ticket_nos, "notices": notices}


def record(state: InspectorState) -> InspectorState:
    try:
        text = gateway.complete(
            "text", "你是巡检 AI 的记录员。",
            f"扫描失败任务 {state.get('scanned_count')} 个，错误分组 {len(state.get('groups') or [])} 组，"
            f"新建修复单 {state.get('ticket_nos')}，外部通知 {len(state.get('notices') or [])} 条。写一句巡检总结。",
        )
        db.add_spend(COST_PER_CALL)
    except Exception as exc:
        text = f"巡检完成（总结生成失败：{exc}）"
    db.execute(
        "INSERT INTO ai_inspector_run (scanned_count, group_count, ticket_nos, external_notice, summary, detail_json, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (state.get("scanned_count") or 0, len(state.get("groups") or []),
         ",".join(state.get("ticket_nos") or []), "；".join(state.get("notices") or []),
         text, str(state.get("decisions") or []), datetime.now().isoformat(timespec="seconds")),
    )
    return {"summary": text}


def build_graph():
    builder = StateGraph(InspectorState)
    builder.add_node("fetch_failed", fetch_failed)
    builder.add_node("classify", classify)
    builder.add_node("decide", decide)
    builder.add_node("record", record)
    builder.set_entry_point("fetch_failed")
    builder.add_edge("fetch_failed", "classify")
    builder.add_edge("classify", "decide")
    builder.add_edge("decide", "record")
    builder.add_edge("record", END)
    return builder.compile()


graph = build_graph()


def run_inspector() -> Dict[str, Any]:
    result = graph.invoke({})
    return {
        "scannedCount": result.get("scanned_count") or 0,
        "groups": result.get("groups") or [],
        "decisions": result.get("decisions") or [],
        "ticketNos": result.get("ticket_nos") or [],
        "notices": result.get("notices") or [],
        "summary": result.get("summary"),
    }
