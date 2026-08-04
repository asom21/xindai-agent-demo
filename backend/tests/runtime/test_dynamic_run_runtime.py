import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Literal

import httpx
import pytest
from openai import AsyncOpenAI
from pydantic_ai.messages import (
    LoadCapabilityCallPart,
    LoadCapabilityReturnPart,
    ModelMessage,
    ModelRequest,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.usage import RunUsage

from app.agents.fetch.models import RouteDecision, ThinkingLevel
from app.runtime.events import RunEvent
from app.runtime.pydantic_runtime import PydanticFetchRuntime, SkillSelectionError
from app.runtime.skill_runtime import SkillRuntimeRegistry
from app.runtime.skills import SkillRegistry


async def _ignore_event(event: RunEvent) -> None:
    del event


def _chat_completion_stream(
    content: str,
    *,
    finish_reason: Literal["stop", "length"] = "stop",
) -> httpx.Response:
    chunks: tuple[dict[str, object], ...] = (
        {
            "id": "chatcmpl-test",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "deepseek-chat",
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": content},
                    "finish_reason": None,
                }
            ],
        },
        {
            "id": "chatcmpl-test",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "deepseek-chat",
            "choices": [
                {
                    "index": 0,
                    "delta": {},
                    "finish_reason": finish_reason,
                }
            ],
        },
    )
    body = "".join(
        f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n" for chunk in chunks
    )
    body += "data: [DONE]\n\n"
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content=body.encode(),
    )


def _openai_compatible_model(
    handler: httpx.AsyncBaseTransport,
) -> tuple[OpenAIChatModel, AsyncOpenAI]:
    client = AsyncOpenAI(
        api_key="test-api-key",
        base_url="https://api.deepseek.test",
        http_client=httpx.AsyncClient(transport=handler),
    )
    provider = DeepSeekProvider(openai_client=client)
    return OpenAIChatModel("deepseek-chat", provider=provider), client


def _write_skill(root: Path, skill_id: str, description: str, role: str) -> None:
    skill_root = root / skill_id
    skill_root.mkdir()
    (skill_root / "SKILL.md").write_text(
        "---\n"
        f"name: {skill_id}\n"
        f"description: {description}\n"
        "metadata:\n"
        f"  role: {role}\n"
        "  enabled: true\n"
        "---\n\n"
        f"{skill_id} full instructions",
        encoding="utf-8",
    )


@pytest.mark.asyncio
async def test_run1_enables_json_object_output_but_run2_does_not(
    tmp_path: Path,
) -> None:
    _write_skill(tmp_path, "document-type-routing", "分类材料类型", "intent")
    _write_skill(
        tmp_path,
        "business-license-extraction",
        "处理Business_License营业执照",
        "business",
    )
    request_payloads: list[dict[str, object]] = []
    responses = iter(
        (
            '{"document_type":"Business_License","tag":""}',
            "已识别为营业执照，但当前暂未配置对应业务 Skill。",
        )
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        request_payloads.append(json.loads(request.content))
        return _chat_completion_stream(next(responses))

    model, client = _openai_compatible_model(httpx.MockTransport(handler))
    registry = SkillRegistry(tmp_path)
    runtime = PydanticFetchRuntime(
        model=model,
        skill_registry=registry,
        runtime_registry=SkillRuntimeRegistry(tmp_path, registry),
        tool_retries=0,
    )
    usage = RunUsage()
    try:
        intent = await runtime.run_intent(
            prompt="营业执照OCR",
            thinking_level=ThinkingLevel.LOW,
            usage=usage,
            emit=_ignore_event,
        )
        assert intent.raw_output is not None
        await runtime.run_extraction(
            routing_result=intent.raw_output,
            document="营业执照OCR",
            thinking_level=ThinkingLevel.LOW,
            usage=usage,
            emit=_ignore_event,
        )
    finally:
        await client.close()

    assert request_payloads[0]["response_format"] == {"type": "json_object"}
    assert "response_format" not in request_payloads[1]


@pytest.mark.asyncio
async def test_run2_preserves_model_finish_reason(tmp_path: Path) -> None:
    _write_skill(tmp_path, "document-type-routing", "分类材料类型", "intent")

    async def handler(request: httpx.Request) -> httpx.Response:
        del request
        return _chat_completion_stream(
            "未完整的业务结果",
            finish_reason="length",
        )

    model, client = _openai_compatible_model(httpx.MockTransport(handler))
    registry = SkillRegistry(tmp_path)
    runtime = PydanticFetchRuntime(
        model=model,
        skill_registry=registry,
        runtime_registry=SkillRuntimeRegistry(tmp_path, registry),
        tool_retries=0,
    )
    try:
        result = await runtime.run_extraction(
            routing_result='{"document_type":"other","tag":""}',
            document="你好",
            thinking_level=ThinkingLevel.LOW,
            usage=RunUsage(),
            emit=_ignore_event,
        )
    finally:
        await client.close()

    assert getattr(result, "finish_reason", None) == "length"


def _loaded_capabilities(messages: list[ModelMessage]) -> set[str]:
    calls: dict[str, str] = {}
    loaded: set[str] = set()
    for message in messages:
        for part in message.parts:
            if isinstance(part, LoadCapabilityCallPart) and part.capability_id is not None:
                calls[part.tool_call_id] = part.capability_id
            elif isinstance(part, LoadCapabilityReturnPart):
                capability_id = calls.get(part.tool_call_id)
                if capability_id is not None:
                    loaded.add(capability_id)
    return loaded


def _latest_user_prompt(messages: list[ModelMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            for part in reversed(message.parts):
                if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                    return part.content
    raise AssertionError("user prompt not found")


async def test_run1_injects_intent_skill_and_run2_loads_one_business_skill(
    tmp_path: Path,
) -> None:
    _write_skill(tmp_path, "document-type-routing", "分类材料类型", "intent")
    _write_skill(
        tmp_path,
        "business-license-extraction",
        "处理Business_License营业执照",
        "business",
    )
    _write_skill(tmp_path, "id-card-extraction", "处理ID_Card居民身份证", "business")
    model_requests = 0

    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[str | DeltaToolCalls]:
        nonlocal model_requests
        model_requests += 1
        loaded = _loaded_capabilities(messages)
        load_tools = [tool for tool in info.function_tools if tool.name == "load_capability"]
        if "document-type-routing full instructions" in (info.instructions or ""):
            assert load_tools == []
            yield '{"document_type":"Business_License","tag":""}'
            return
        assert len(load_tools) == 1
        assert _latest_user_prompt(messages) == (
            "<routing_result>\n"
            '{"document_type":"Business_License","tag":""}\n'
            "</routing_result>\n\n"
            "<document>\n"
            "营业执照OCR\n"
            "</document>"
        )
        assert "business-license-extraction" in (info.instructions or "")
        assert "id-card-extraction" in (info.instructions or "")
        if not loaded:
            yield {
                0: DeltaToolCall(
                    name="load_capability",
                    json_args='{"id":"business-license-extraction"}',
                    tool_call_id="load-business-license",
                )
            }
            return
        yield '{"company_name":"示例企业"}'

    registry = SkillRegistry(tmp_path)
    runtime_registry = SkillRuntimeRegistry(tmp_path, registry)
    runtime = PydanticFetchRuntime(
        model=FunctionModel(stream_function=stream_function),
        skill_registry=registry,
        runtime_registry=runtime_registry,
        tool_retries=0,
    )
    events: list[RunEvent] = []

    async def emit(event: RunEvent) -> None:
        events.append(event)

    usage = RunUsage()
    intent_run = await runtime.run_intent(
        prompt="营业执照OCR",
        thinking_level=ThinkingLevel.LOW,
        usage=usage,
        emit=emit,
    )
    assert intent_run.loaded_capabilities == set()
    assert isinstance(intent_run.output, RouteDecision)
    assert intent_run.output.intent.tag == ""
    assert intent_run.raw_output == '{"document_type":"Business_License","tag":""}'

    extraction_run = await runtime.run_extraction(
        routing_result=intent_run.raw_output,
        document="营业执照OCR",
        thinking_level=ThinkingLevel.LOW,
        usage=usage,
        emit=emit,
    )

    assert extraction_run.output == '{"company_name":"示例企业"}'
    assert extraction_run.loaded_capabilities == {"business-license-extraction"}
    assert model_requests == 3
    stage_events = [event for event in events if event.event_type == "stage.started"]
    assert [event.stage for event in stage_events] == ["intent", "extraction"]
    for stage in ("intent", "extraction"):
        stage_started_index = next(
            index
            for index, event in enumerate(events)
            if event.event_type == "stage.started" and event.stage == stage
        )
        request_completed_index = next(
            index
            for index, event in enumerate(events)
            if event.event_type == "model.request.completed" and event.stage == stage
        )
        assert stage_started_index < request_completed_index
    assert any(event.event_type == "output.delta" for event in events)
    assert not any(event.event_type == "output.snapshot" for event in events)


@pytest.mark.asyncio
async def test_run2_without_matching_skill_returns_normal_text_result(tmp_path: Path) -> None:
    _write_skill(tmp_path, "document-type-routing", "分类材料类型", "intent")
    _write_skill(tmp_path, "id-card-extraction", "处理ID_Card居民身份证", "business")

    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[str]:
        del messages
        if "document-type-routing full instructions" in (info.instructions or ""):
            yield '{"document_type":"Business_License","tag":""}'
            return
        yield "已识别为营业执照，但当前暂未配置对应业务 Skill。"

    registry = SkillRegistry(tmp_path)
    runtime = PydanticFetchRuntime(
        model=FunctionModel(stream_function=stream_function),
        skill_registry=registry,
        runtime_registry=SkillRuntimeRegistry(tmp_path, registry),
        tool_retries=0,
    )
    usage = RunUsage()
    intent = await runtime.run_intent(
        prompt="营业执照OCR",
        thinking_level=ThinkingLevel.LOW,
        usage=usage,
        emit=_ignore_event,
    )
    assert isinstance(intent.output, RouteDecision)
    assert intent.raw_output is not None
    result = await runtime.run_extraction(
        routing_result=intent.raw_output,
        document="营业执照OCR",
        thinking_level=ThinkingLevel.LOW,
        usage=usage,
        emit=_ignore_event,
    )

    assert result.loaded_capabilities == set()
    assert "暂未配置" in result.output
    assert usage.requests == 2


@pytest.mark.asyncio
async def test_run2_loading_multiple_skills_is_selection_failure(tmp_path: Path) -> None:
    _write_skill(tmp_path, "document-type-routing", "分类材料类型", "intent")
    _write_skill(tmp_path, "first-skill", "处理Business_License营业执照", "business")
    _write_skill(tmp_path, "second-skill", "也处理Business_License营业执照", "business")

    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[str | DeltaToolCalls]:
        loaded = _loaded_capabilities(messages)
        if "document-type-routing full instructions" in (info.instructions or ""):
            yield '{"document_type":"Business_License","tag":""}'
            return
        if not loaded:
            yield {
                0: DeltaToolCall(
                    name="load_capability",
                    json_args='{"id":"first-skill"}',
                    tool_call_id="load-first",
                ),
                1: DeltaToolCall(
                    name="load_capability",
                    json_args='{"id":"second-skill"}',
                    tool_call_id="load-second",
                ),
            }
            return
        yield "不应同时执行"

    registry = SkillRegistry(tmp_path)
    runtime = PydanticFetchRuntime(
        model=FunctionModel(stream_function=stream_function),
        skill_registry=registry,
        runtime_registry=SkillRuntimeRegistry(tmp_path, registry),
        tool_retries=0,
    )
    usage = RunUsage()
    intent = await runtime.run_intent(
        prompt="营业执照OCR",
        thinking_level=ThinkingLevel.LOW,
        usage=usage,
        emit=_ignore_event,
    )
    assert isinstance(intent.output, RouteDecision)
    assert intent.raw_output is not None

    with pytest.raises(SkillSelectionError, match="multiple"):
        await runtime.run_extraction(
            routing_result=intent.raw_output,
            document="营业执照OCR",
            thinking_level=ThinkingLevel.LOW,
            usage=usage,
            emit=_ignore_event,
        )


@pytest.mark.asyncio
async def test_run1_rejects_fenced_json_without_output_retry(tmp_path: Path) -> None:
    _write_skill(tmp_path, "document-type-routing", "分类材料类型", "intent")

    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[str]:
        del messages, info
        yield '```json\n{"document_type":"other","tag":""}\n```'

    registry = SkillRegistry(tmp_path)
    runtime = PydanticFetchRuntime(
        model=FunctionModel(stream_function=stream_function),
        skill_registry=registry,
        runtime_registry=SkillRuntimeRegistry(tmp_path, registry),
        tool_retries=0,
    )
    usage = RunUsage()

    with pytest.raises(ValueError, match="intent output"):
        await runtime.run_intent(
            prompt="你好",
            thinking_level=ThinkingLevel.LOW,
            usage=usage,
            emit=_ignore_event,
        )

    assert usage.requests == 1


@pytest.mark.asyncio
async def test_stage_started_is_emitted_before_model_fails_without_output(
    tmp_path: Path,
) -> None:
    _write_skill(tmp_path, "document-type-routing", "分类材料类型", "intent")

    async def stream_function(
        messages: list[ModelMessage],
        info: AgentInfo,
    ) -> AsyncIterator[str]:
        del messages, info
        raise RuntimeError("model failed before first output")
        yield  # pragma: no cover

    registry = SkillRegistry(tmp_path)
    runtime = PydanticFetchRuntime(
        model=FunctionModel(stream_function=stream_function),
        skill_registry=registry,
        runtime_registry=SkillRuntimeRegistry(tmp_path, registry),
        tool_retries=0,
    )
    events: list[RunEvent] = []

    async def emit(event: RunEvent) -> None:
        events.append(event)

    with pytest.raises(RuntimeError, match="before first output"):
        await runtime.run_intent(
            prompt="营业执照OCR",
            thinking_level=ThinkingLevel.LOW,
            usage=RunUsage(),
            emit=emit,
        )

    assert [event.event_type for event in events] == ["stage.started"]
    assert events[0].stage == "intent"
