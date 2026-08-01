from types import MappingProxyType

from app.agents.contracts import AgentDescriptor, AgentId, AgentStatus


class AgentRegistry:
    """Immutable catalog of independent product entry points."""

    def __init__(self, *, startup_model: str) -> None:
        if not startup_model.strip():
            raise ValueError("startup model must not be blank")
        products = (
            AgentDescriptor(
                id=AgentId.FETCH,
                name="取数 Agent",
                status=AgentStatus.AVAILABLE,
                route="/agents/fetch",
            ),
            AgentDescriptor(
                id=AgentId.ANALYSIS,
                name="分析 Agent",
                status=AgentStatus.COMING_SOON,
            ),
            AgentDescriptor(
                id=AgentId.REPORT,
                name="报告 Agent",
                status=AgentStatus.COMING_SOON,
            ),
        )
        self._startup_model = startup_model
        self._products = products
        self._by_id = MappingProxyType({product.id: product for product in products})

    @property
    def startup_model(self) -> str:
        return self._startup_model

    def list_products(self) -> tuple[AgentDescriptor, ...]:
        return self._products

    def get(self, agent_id: AgentId) -> AgentDescriptor:
        return self._by_id[agent_id]
