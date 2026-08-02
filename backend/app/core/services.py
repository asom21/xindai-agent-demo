from dataclasses import dataclass

from app.agents.fetch.router import FetchRouteTable
from app.agents.fetch.runner import FetchAgentRunner
from app.agents.registry import AgentRegistry
from app.core.config import Settings
from app.observability.tracing import TraceManager
from app.runtime.model import ModelRuntime
from app.runtime.pydantic_runtime import PydanticFetchRuntime
from app.runtime.skills import SkillRegistry
from app.runtime.test_cases import TestCaseRegistry
from app.stores.memory import ConversationStore, RunStore


@dataclass(slots=True)
class AppServices:
    settings: Settings
    registry: AgentRegistry
    skill_registry: SkillRegistry
    test_case_registry: TestCaseRegistry
    route_table: FetchRouteTable
    conversation_store: ConversationStore
    run_store: RunStore
    trace_manager: TraceManager
    model_runtime: ModelRuntime | None = None
    pydantic_runtime: PydanticFetchRuntime | None = None
    fetch_runner: FetchAgentRunner | None = None
