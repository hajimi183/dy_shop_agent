from ecom_agent.agents.agent_factory import AgentFactory
from ecom_agent.middlewares.human_confirm import HumanKeyInfoMiddleware
from ecom_agent.utils.trace_wrapper import trace_wrapper


class DouyinShopAgentFactory(AgentFactory):
    """抖音商城子 Agent：只负责店铺状态读取与上下架动作的语义调度。

    页面操作、登录态和频控都在浏览器 Worker 内，模型只调用 tools/shop.py 的语义工具。
    """

    @property
    def name(self) -> str:
        return "douyin_shop_agent"

    def get_middlewares(self):
        # 高风险工具执行前 interrupt，人工确认/填写商品 ID、价格、库存、物流单号等关键信息
        return [HumanKeyInfoMiddleware()]


douyin_shop_agent_factory = DouyinShopAgentFactory()

factory = douyin_shop_agent_factory.factory

factory_with_trace = trace_wrapper(factory)
