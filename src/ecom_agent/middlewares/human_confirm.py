"""人工确认中间件：高风险工具执行前用 LangGraph interrupt 让用户确认/填写关键信息。

设计目标：防止大模型幻觉生成价格、库存、商品 ID、物流单号等关键参数。
命中配置的工具不会直接执行，而是先 interrupt 暂停并给出关键字段；
恢复执行（Command(resume=...)）后：
- action=confirm：确认模型拟用参数（人工看过 interrupt 中的值）；
- fields：以人工填写的字段值为准，模型拟修改但未在 fields 中给出的可编辑字段会被丢弃；
- action=cancel：不执行工具，返回取消信息给模型。
通过人工确认后自动为支持 confirm 参数的工具补 confirm=true。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ToolCallRequest
from langchain_core.messages import ToolMessage
from langgraph.types import interrupt

_CONFIRM_WORDS = {"confirm", "approve", "ok", "yes", "确认", "确定", "同意", "通过"}
_CANCEL_WORDS = {"cancel", "reject", "no", "取消", "拒绝", "不同意"}


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    type: str = "string"
    required: bool = False
    description: str | None = None


@dataclass(frozen=True)
class HumanGate:
    """一个工具的人工确认规则。"""

    title: str
    fields: tuple[FieldSpec, ...]
    require_any_of: tuple[str, ...] = ()
    confirm_arg: str | None = "confirm"

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(field.name for field in self.fields)


def _field(
    name: str,
    label: str,
    *,
    type: str = "string",
    required: bool = False,
    description: str | None = None,
) -> FieldSpec:
    return FieldSpec(
        name=name,
        label=label,
        type=type,
        required=required,
        description=description,
    )


HUMAN_GATES: dict[str, HumanGate] = {
    "listing_create": HumanGate(
        title="创建商品需要人工确认/填写关键信息",
        fields=(
            _field(
                "title",
                "商品标题",
                required=True,
                description="15-60 个字符（8-30 个汉字）",
            ),
            _field(
                "main_images",
                "商品主图（本地路径或图片 URL 列表）",
                type="array",
                required=True,
                description='至少 1 张，JSON 数组格式，如 ["C:/imgs/a.jpg"]',
            ),
            _field(
                "detail_images",
                "商品详情图（本地路径或图片 URL 列表）",
                type="array",
                required=True,
                description='至少 1 张，JSON 数组格式，如 ["C:/imgs/detail.jpg"]',
            ),
            _field(
                "price",
                "售价（元）",
                type="number",
                required=True,
                description="必须大于 0",
            ),
            _field(
                "stock",
                "现货库存",
                type="integer",
                required=True,
                description="非负整数",
            ),
            _field(
                "short_title",
                "导购短标题",
                description="最多 24 个字符（12 个汉字），可选",
            ),
            _field(
                "delivery_mode",
                "发货模式",
                description="现货 / 预售 / 现货预售混合，可选",
            ),
            _field(
                "delivery_time",
                "现货发货时间",
                description="当日发 / 次日发 / 48小时，可选",
            ),
        ),
    ),
    "listing_update": HumanGate(
        title="修改商品信息需要人工确认关键字段",
        fields=(
            _field("platform_item_id", "平台商品 ID", required=True),
            _field("title", "商品标题", description="15-60 字符（8-30 个汉字）"),
            _field(
                "short_title",
                "导购短标题",
                description="最多 24 字符；传空字符串表示清空",
            ),
            _field("price", "售价（元）", type="number"),
            _field(
                "stock",
                "现货库存（绝对值）",
                type="integer",
                description="目标库存绝对值，不是增减量",
            ),
            _field(
                "delivery_mode",
                "发货模式",
                description="现货 / 预售 / 现货预售混合",
            ),
            _field(
                "delivery_time",
                "现货发货时间",
                description="当日发 / 次日发 / 48小时",
            ),
            _field(
                "skus",
                "多规格价格与库存",
                type="array",
                description="每项含 sku_id 或 merchant_code，以及 price / stock",
            ),
        ),
        require_any_of=(
            "title",
            "short_title",
            "price",
            "stock",
            "delivery_mode",
            "delivery_time",
            "skus",
        ),
    ),
    "listing_attributes_update": HumanGate(
        title="修改商品类目属性需要人工确认商品 ID 与属性值",
        fields=(
            _field("platform_item_id", "平台商品 ID", required=True),
            _field(
                "attributes",
                "类目属性（属性名: 属性值）",
                type="object",
                required=True,
                description=(
                    'JSON 对象，例如 {"型号": "LY-001", "产地": "浙江省"}；'
                    "只填需要修改的属性，属性名需与商品编辑页一致"
                ),
            ),
        ),
    ),
    "listing_publish": HumanGate(
        title="提交商品审核需要人工确认商品 ID",
        fields=(_field("platform_item_id", "平台商品 ID", required=True),),
    ),
    "listing_off_shelf": HumanGate(
        title="批量下架商品需要人工确认商品 ID 列表",
        fields=(
            _field(
                "platform_item_ids",
                "平台商品 ID 列表",
                type="array",
                required=True,
            ),
        ),
    ),
    "listing_on_shelf": HumanGate(
        title="批量上架商品需要人工确认商品 ID 列表",
        fields=(
            _field(
                "platform_item_ids",
                "平台商品 ID 列表",
                type="array",
                required=True,
            ),
        ),
    ),
    "order_ship": HumanGate(
        title="订单发货需要人工填写/确认订单编号、物流单号与物流公司",
        fields=(
            _field("order_id", "订单编号", required=True),
            _field(
                "tracking_number",
                "物流单号",
                required=True,
                description="5-40 位数字/字母/连字符，必须是真实物流单号",
            ),
            _field(
                "logistics_company",
                "物流公司",
                required=True,
                description="如 中通快递、圆通速递、韵达快递、申通快递、极兔速递、顺丰速运、邮政EMS",
            ),
        ),
    ),
    "aftersale_approve_refund": HumanGate(
        title="同意售后退款需要人工确认售后单",
        fields=(
            _field(
                "after_sale_id",
                "售后编号",
                required=True,
                description="同意前请核对售后编号，确认后将直接退款且不可撤销",
            ),
        ),
    ),
    "im_send_message": HumanGate(
        title="向买家发送飞鸽客服消息需要人工确认买家与内容",
        fields=(
            _field(
                "buyer",
                "买家昵称",
                required=True,
                description="必须与飞鸽会话列表里的买家昵称一致",
            ),
            _field(
                "message",
                "回复内容",
                required=True,
                description="最多 800 字，发送前请核对措辞与买家对象",
            ),
        ),
    ),
    "im_product_property_add": HumanGate(
        title="向飞鸽商品知识库添加通用属性需要人工确认",
        fields=(
            _field(
                "product_id",
                "抖店商品 ID",
                required=True,
                description="纯数字商品 ID，例如 3861867836339257408",
            ),
            _field(
                "property_key",
                "属性名称",
                required=True,
                description="最多 20 个字符，例如 长度多长",
            ),
            _field(
                "property_value",
                "属性值",
                required=True,
                description="最多 500 个字符，例如 13cm",
            ),
        ),
    ),
    "im_knowledge_doc_upload": HumanGate(
        title="向飞鸽知识库上传问答文档需要人工确认",
        fields=(
            _field(
                "file_path",
                "文档本地路径",
                required=True,
                description="Worker 所在电脑上的文档绝对路径（.xlsx/.docx/.pdf 等，最大 10MB）",
            ),
            _field(
                "scope",
                "关联商品范围",
                required=True,
                description="all=不限商品；product=指定商品",
            ),
            _field(
                "product_id",
                "商品 ID（指定商品时必填）",
                description="纯数字抖店商品 ID，例如 3861867836339257408",
            ),
        ),
    ),
    "shop_logout": HumanGate(
        title="注销抖店登录态需要人工确认",
        fields=(_field("shop_id", "店铺 ID", description="省略时默认 default"),),
        confirm_arg=None,
    ),
    "douyin_video_upload": HumanGate(
        title="发布视频到抖音需要人工确认标题、视频链接与发布设置",
        fields=(
            _field("title", "作品标题", required=True, description="最多 30 个字符"),
            _field(
                "video_url",
                "视频链接",
                description="video_agent 生成的 OSS 视频链接，或可公开访问的 http/https 视频链接",
            ),
            _field(
                "file_path",
                "服务器本地视频路径（可选）",
                description="仅服务器上已有视频文件时使用，普通用户无需填写",
            ),
            _field(
                "description",
                "作品简介/正文",
                description="可选，将写入作品描述",
            ),
            _field(
                "tags",
                "话题标签",
                type="array",
                description='JSON 数组，如 ["AI短剧","好物推荐"]，不需要带 #',
            ),
            _field(
                "publish_strategy",
                "发布策略",
                description="immediate=立即发布；scheduled=定时发布",
            ),
            _field(
                "publish_time",
                "定时发布时间",
                description="格式 YYYY-MM-DD HH:MM，仅定时发布需要",
            ),
            _field(
                "declaration",
                "自主声明",
                description="默认「内容由AI生成」；传空字符串表示不设置声明",
            ),
        ),
    ),
}


class HumanKeyInfoMiddleware(AgentMiddleware):
    """在执行敏感工具前中断，等待人工确认/填写关键字段后再放行。"""

    def __init__(self, gates: dict[str, HumanGate] | None = None) -> None:
        super().__init__()
        self.gates = gates if gates is not None else HUMAN_GATES

    def wrap_tool_call(self, request: ToolCallRequest, handler):
        resolved = self._resolve(request)
        if isinstance(resolved, ToolMessage):
            return resolved
        return handler(resolved)

    async def awrap_tool_call(self, request: ToolCallRequest, handler):
        resolved = self._resolve(request)
        if isinstance(resolved, ToolMessage):
            return resolved
        return await handler(resolved)

    def _resolve(self, request: ToolCallRequest) -> ToolCallRequest | ToolMessage:
        tool_call = request.tool_call
        tool_name = tool_call.get("name") or ""
        gate = self.gates.get(tool_name)
        if gate is None:
            return request
        args = dict(tool_call.get("args") or {})
        payload = self._build_payload(tool_name, gate, args)
        answer = interrupt(payload)
        return self._apply_answer(request, gate, args, answer)

    def _build_payload(
        self, tool_name: str, gate: HumanGate, args: dict[str, Any]
    ) -> dict[str, Any]:
        hint = args.get("hint")
        hint_text = hint.strip() if isinstance(hint, str) and hint.strip() else None
        field_hints = args.get("field_hints")
        field_hints_map = field_hints if isinstance(field_hints, dict) else {}

        fields: list[dict[str, Any]] = []
        proposed: dict[str, Any] = {}
        for spec in gate.fields:
            item: dict[str, Any] = {
                "name": spec.name,
                "label": spec.label,
                "type": spec.type,
                "required": spec.required,
            }
            dynamic = field_hints_map.get(spec.name)
            if isinstance(dynamic, str) and dynamic.strip():
                item["description"] = dynamic.strip()
                item["dynamic_description"] = True
            elif spec.description:
                item["description"] = spec.description
            if spec.name in args and args.get(spec.name) is not None:
                item["proposed"] = args[spec.name]
                proposed[spec.name] = args[spec.name]
            fields.append(item)
        summary_parts = [
            f"{spec.label}={args[spec.name]!r}"
            for spec in gate.fields
            if spec.name in args and args.get(spec.name) is not None
        ]
        base_summary = f"{gate.title}：" + (
            "，".join(summary_parts) if summary_parts else "模型未提供关键字段"
        )
        payload: dict[str, Any] = {
            "type": "human_input_required",
            "tool": tool_name,
            "title": gate.title,
            "summary": (
                f"最新要求：{hint_text}；{base_summary}" if hint_text else base_summary
            ),
            "fields": fields,
            "proposed_args": proposed,
            "instructions": (
                "请核对或填写关键信息后恢复执行（Command(resume=...)）。"
                'resume 支持：{"action":"confirm"} 确认模型拟提交的值；'
                '{"fields":{"字段名":值,...}} 以人工填写的字段为准（未在 fields 中出现的'
                "可编辑字段不会写入，必填字段未填写时沿用模型中展示的原值）；"
                '{"action":"cancel"} 取消，不执行工具。'
                "确认后中间件会自动补 confirm=true（若该工具支持 confirm 参数）。"
            ),
        }
        if hint_text:
            payload["hint"] = hint_text
        return payload

    def _apply_answer(
        self,
        request: ToolCallRequest,
        gate: HumanGate,
        args: dict[str, Any],
        answer: Any,
    ) -> ToolCallRequest | ToolMessage:
        tool_call = request.tool_call
        tool_name = tool_call.get("name") or ""
        action, payload = self._normalize_answer(answer, gate)

        if action == "cancel":
            return self._tool_message(
                tool_call,
                f"用户取消执行 {tool_name}，未调用浏览器执行任何操作。",
            )
        if action == "error":
            return self._tool_message(
                tool_call,
                f"人工确认信息无效，未执行 {tool_name}：{payload}。"
                '请重新调用工具，恢复时传 {"action":"confirm"}、'
                '{"fields":{...}} 或 {"action":"cancel"}。',
            )

        if action == "confirm":
            new_args = dict(args)
        else:
            provided: dict[str, Any] = payload
            unknown = [key for key in provided if key not in gate.field_names]
            if unknown:
                return self._tool_message(
                    tool_call,
                    f"人工确认包含未知字段 {unknown}，未执行 {tool_name}。"
                    f"允许的字段：{list(gate.field_names)}。",
                )
            new_args = {
                key: value
                for key, value in args.items()
                if key not in gate.field_names
            }
            for spec in gate.fields:
                if spec.name in provided:
                    new_args[spec.name] = provided[spec.name]
                elif spec.required and spec.name in args and args.get(spec.name) is not None:
                    # 必填字段展示在 interrupt 中，人工只改其它字段时沿用目标值
                    new_args[spec.name] = args[spec.name]

        problem = self._validate(gate, new_args)
        if problem:
            return self._tool_message(
                tool_call,
                f"人工确认信息不完整，未执行 {tool_name}：{problem}。"
                '请通过 {"fields":{...}} 补全关键字段，或 {"action":"cancel"} 取消。',
            )

        if gate.confirm_arg:
            new_args[gate.confirm_arg] = True
        updated_call = {**tool_call, "args": new_args}
        return request.override(tool_call=updated_call)

    def _normalize_answer(
        self, answer: Any, gate: HumanGate
    ) -> tuple[str, Any]:
        if answer is True:
            return "confirm", None
        if answer is False or answer is None:
            return "cancel", None
        if isinstance(answer, str):
            lowered = answer.strip().lower()
            if lowered in _CONFIRM_WORDS:
                return "confirm", None
            if lowered in _CANCEL_WORDS:
                return "cancel", None
            return "error", f"无法识别的确认答复 {answer!r}"
        if isinstance(answer, dict):
            action = str(answer.get("action") or "").strip().lower()
            if answer.get("cancel") is True or action in _CANCEL_WORDS:
                return "cancel", None
            fields = answer.get("fields")
            if isinstance(fields, dict):
                return "fields", fields
            if fields is not None:
                return "error", "fields 必须是对象（JSON dict）"
            if (
                action in _CONFIRM_WORDS
                or answer.get("approved") is True
                or answer.get("confirm") is True
            ):
                return "confirm", None
            flat_fields = {
                key: value
                for key, value in answer.items()
                if key in gate.field_names
            }
            if flat_fields:
                return "fields", flat_fields
            if not answer:
                return "error", "恢复内容为空对象"
            return "error", f"无法识别的恢复内容 {answer!r}"
        return "error", f"无法识别的恢复内容类型 {type(answer).__name__}"

    @staticmethod
    def _validate(gate: HumanGate, args: dict[str, Any]) -> str | None:
        missing = []
        for spec in gate.fields:
            if not spec.required:
                continue
            value = args.get(spec.name)
            if value is None or value == "" or value == []:
                missing.append(spec.label)
        if missing:
            return f"缺少必填字段：{'、'.join(missing)}"
        if gate.require_any_of:
            has_any = any(
                args.get(name) not in (None, "", []) for name in gate.require_any_of
            )
            if not has_any:
                return "缺少要修改的字段（至少需要 title/short_title/price/stock/delivery_mode/delivery_time/skus 之一）"
        return None

    @staticmethod
    def _tool_message(tool_call: dict[str, Any], content: str) -> ToolMessage:
        return ToolMessage(
            content=content,
            tool_call_id=tool_call.get("id") or "",
            name=tool_call.get("name") or "",
            status="error",
        )
