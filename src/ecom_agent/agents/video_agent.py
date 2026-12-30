from ecom_agent.agents.agent_factory import AgentFactory
from ecom_agent.utils.trace_wrapper import trace_wrapper


class VideoAgentFactory(AgentFactory):
    """视频生成子 Agent：按用户给的文本和照片直接调用 happywan 生成视频。"""

    @property
    def name(self) -> str:
        return "video_agent"


video_agent_factory = VideoAgentFactory()

factory = video_agent_factory.factory

factory_with_trace = trace_wrapper(factory)
