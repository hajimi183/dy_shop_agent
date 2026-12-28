from ecom_agent.agents.agent_factory import AgentFactory
from ecom_agent.utils.trace_wrapper import trace_wrapper


class MarketAnalysisAgentFactory(AgentFactory):
    """市场分析子 Agent：基于蝉妈妈榜单与抖音商品详情做选品与经营分析。"""

    @property
    def name(self) -> str:
        return "market_analysis_agent"


market_analysis_agent_factory = MarketAnalysisAgentFactory()

factory = market_analysis_agent_factory.factory

factory_with_trace = trace_wrapper(factory)
