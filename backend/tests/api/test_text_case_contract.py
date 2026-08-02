import pytest
from fastapi.testclient import TestClient


def test_health_has_no_application_input_limits(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert "input_limits" not in response.json()


def test_test_case_catalog_and_text_content_are_separate(client: TestClient) -> None:
    catalog = client.get("/api/agents/fetch/test-cases")

    assert catalog.status_code == 200
    assert catalog.json() == {
        "items": [
            {
                "id": "balance-sheet",
                "name": "资产负债表",
                "description": "结构化资产负债表测试材料",
                "char_count": 14_541,
            }
        ]
    }
    assert "合并资产负债表" not in catalog.text

    content = client.get("/api/agents/fetch/test-cases/balance-sheet")

    assert content.status_code == 200
    assert content.json()["id"] == "balance-sheet"
    assert content.json()["name"] == "资产负债表"
    assert "合并资产负债表" in content.json()["content"]


def test_legacy_json_example_endpoint_is_removed(client: TestClient) -> None:
    assert client.get("/api/examples/fetch/balance-sheet").status_code == 404


def test_unknown_test_case_uses_a_dedicated_safe_404(client: TestClient) -> None:
    response = client.get("/api/agents/fetch/test-cases/not-present")

    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "test_case_not_found",
            "message": "测试案例不存在",
        }
    }


def test_text_run_contract_reaches_model_preflight(
    client_without_model: TestClient,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "帮我分析一下",
            "document_text": '{"type":"text","text":"测试材料"}',
            "thinking_level": "low",
        },
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


@pytest.mark.parametrize(
    "document_fields",
    [{}, {"document_text": None}, {"document_text": ""}, {"document_text": "   "}],
)
def test_missing_null_or_blank_document_text_reaches_model_preflight(
    client_without_model: TestClient,
    document_fields: dict[str, object],
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "帮我分析一下",
            "thinking_level": "low",
            **document_fields,
        },
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


@pytest.mark.parametrize("message", ["", "   ", "\u2003\t\r\n"])
def test_blank_message_returns_generic_safe_422_before_model_preflight(
    client_without_model: TestClient,
    message: str,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": message,
            "document_text": "有效材料",
            "thinking_level": "low",
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "invalid_run_request",
            "message": "运行请求格式无效",
            "stage": "run",
        }
    }
    assert {"detail", "input", "body", "cause"}.isdisjoint(response.json())


@pytest.mark.parametrize(
    "document_fields",
    [
        {"document_text": 42},
        {"document_text": True},
        {"document_text": []},
        {"document_text": {"secret": "DOCUMENT-TEXT-SECRET"}},
    ],
    ids=["number", "boolean", "array", "object"],
)
def test_non_string_document_text_uses_generic_safe_422(
    client_without_model: TestClient,
    document_fields: dict[str, object],
    caplog: pytest.LogCaptureFixture,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "帮我分析一下",
            "thinking_level": "low",
            **document_fields,
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "invalid_run_request",
            "message": "运行请求格式无效",
            "stage": "run",
        }
    }
    assert "DOCUMENT-TEXT-SECRET" not in response.text
    assert "DOCUMENT-TEXT-SECRET" not in caplog.text


def test_message_longer_than_old_limit_reaches_model_preflight(
    client_without_model: TestClient,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "字" * 50_001,
            "document_text": "有效材料",
            "thinking_level": "low",
        },
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


def test_other_request_validation_uses_generic_safe_error(
    client_without_model: TestClient,
) -> None:
    secret = "SECRET-THINKING-VALUE"

    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "提取",
            "document_text": "有效材料",
            "thinking_level": secret,
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "invalid_run_request",
            "message": "运行请求格式无效",
            "stage": "run",
        }
    }
    assert secret not in response.text
