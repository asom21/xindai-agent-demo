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
            },
            {
                "id": "id-card",
                "name": "身份证",
                "description": "居民身份证OCR测试材料",
                "char_count": 10_670,
            },
            {
                "id": "business-license",
                "name": "营业执照",
                "description": "营业执照OCR测试材料",
                "char_count": 18_133,
            },
            {
                "id": "common-invoice",
                "name": "电子发票（普通发票）",
                "description": "电子发票（普通发票）OCR测试材料",
                "char_count": 7_498,
            },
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
            "message": '帮我分析一下：{"type":"text","text":"测试材料"}',
            "thinking_level": "low",
        },
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "model_not_configured"


def test_message_only_request_reaches_model_preflight(
    client_without_model: TestClient,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "帮我分析一下",
            "thinking_level": "low",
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


@pytest.mark.parametrize("legacy_value", [None, "", "   ", 42, True, [], {}])
def test_legacy_document_text_uses_generic_safe_422(
    client_without_model: TestClient,
    legacy_value: object,
    caplog: pytest.LogCaptureFixture,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "帮我分析一下",
            "thinking_level": "low",
            "document_text": legacy_value,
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
    assert "document_text" not in response.text
    assert "document_text" not in caplog.text


def test_message_longer_than_old_limit_reaches_model_preflight(
    client_without_model: TestClient,
) -> None:
    response = client_without_model.post(
        "/api/agents/fetch/runs",
        json={
            "message": "字" * 50_001,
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
