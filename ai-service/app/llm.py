"""模型网关：Mock 模式下返回确定性结果；AI_MOCK_MODE=false 时走 OpenAI 兼容接口，按层级路由模型。"""

from .config import settings

COST_PER_CALL = 0.02


def model_for_tier(tier: str) -> str:
    return {
        "plan": settings.model_plan,
        "code": settings.model_code,
        "ops": settings.model_ops,
        "text": settings.model_text,
    }.get(tier, settings.model_plan)


class ModelGateway:
    def complete(self, tier: str, system: str, prompt: str) -> str:
        if settings.ai_mock:
            return self._mock(tier, prompt)
        try:
            from langchain_core.messages import HumanMessage, SystemMessage
            from langchain_openai import ChatOpenAI
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("真实模型模式需要安装 langchain-openai 并配置 OPENAI_API_KEY") from exc
        llm = ChatOpenAI(
            model=model_for_tier(tier),
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url or None,
            temperature=0.2,
        )
        resp = llm.invoke([SystemMessage(content=system), HumanMessage(content=prompt)])
        content = resp.content
        return content if isinstance(content, str) else str(content)

    @staticmethod
    def _mock(tier: str, prompt: str) -> str:
        if tier == "ops":
            return (
                "本班次工作计划：1) 先看经营数据与待处理款式；2) 按白名单店铺为就绪款式创建上架单；"
                "3) 对已通过合价的商品执行开售；4) 选款创建 1 篇种草内容；5) 记录工作日志并写好交接班次日志。"
                "所有操作受白名单、花费熔断线与合价规则约束。"
            )
        if tier == "plan":
            if "巡检" in prompt or "失败" in prompt:
                return (
                    "主AI技术方案：1) 定位失败任务对应的处理器与异常分支；2) 修复错误处理逻辑并增加边界校验；"
                    "3) 补充对应回归测试用例；4) 跑全量测试并验证；5) 提交人工审批后发布新版本。"
                    "影响范围控制在单个任务处理器内，风险低。"
                )
            return (
                "主AI技术方案：1) 明确需求边界与验收标准；2) 拆分为接口改造、业务实现、回归验证三个执行任务；"
                "3) 优先复用中台已有能力，不新增独立系统；4) 全量测试通过后提交人工审批发布。"
            )
        if tier == "code":
            return (
                "执行AI交付记录（Mock）：已按方案修改目标处理器，补充参数校验与失败重试边界判断；"
                "新增 3 个用例覆盖本次修复场景，本地测试全部通过，改动 2 个文件、+46/-8 行。"
            )
        # text / summary
        return "已按输入整理：" + (prompt[:120] if prompt else "无内容")


gateway = ModelGateway()
