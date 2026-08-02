from inspect import signature
from pathlib import Path

from app.agents.fetch.models import FetchRunRequest, MaterialType, ThinkingLevel
from app.agents.fetch.router import FetchRouteTable
from app.agents.fetch.runner import FetchAgentRunner


def test_fetch_routes_declare_output_mode_without_validator() -> None:
    route_table = FetchRouteTable.load(Path("config/fetch-routes.yml"))

    route = route_table.select(MaterialType.BALANCE_SHEET)

    assert route.output_mode == "json"
    assert "validator" not in type(route).model_fields
    assert "output_kind" not in type(route).model_fields


def test_fetch_runner_no_longer_accepts_validator_registry() -> None:
    assert "validators" not in signature(FetchAgentRunner).parameters


def test_fetch_request_defaults_to_low_thinking() -> None:
    request = FetchRunRequest(message="你好")

    assert request.thinking_level is ThinkingLevel.LOW
    assert "medium" not in {level.value for level in ThinkingLevel}
