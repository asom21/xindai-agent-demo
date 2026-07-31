from pathlib import Path

import pytest

from app.agents.fetch.models import MaterialType, OtherTag
from app.agents.fetch.router import (
    FetchRouteConfigError,
    FetchRouteTable,
    UnsupportedMaterialTypeError,
)

VALID_CONFIG = """\
intent_skill: document-type-routing
routes:
  Balance_Sheet:
    skill_id: balance-sheet-extraction
    output_kind: financial_statement
    validator: balance_sheet
  Cash_Flow_Statement:
    skill_id: cash-flow-statement-extraction
    output_kind: financial_statement
    validator: cash_flow_statement
  Income_Statement:
    skill_id: income-statement-extraction
    output_kind: financial_statement
    validator: income_statement
  Bank_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
  Alipay_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
  WeChatPay_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
  other:
    skill_id: other-material-handling
    output_kind: other_material
    validator: other_material
unsupported_types:
  - Valueadded_invoice
  - Common_invoice
  - Quota_invoice
  - Taxi_invoice
  - Train_ticket
  - ID_Card
  - Business_License
"""


@pytest.fixture
def route_table() -> FetchRouteTable:
    config_path = Path(__file__).resolve().parents[3] / "config" / "fetch-routes.yml"
    return FetchRouteTable.load(config_path)


def _load_config(tmp_path: Path, contents: str) -> FetchRouteTable:
    config_path = tmp_path / "fetch-routes.yml"
    config_path.write_text(contents, encoding="utf-8")
    return FetchRouteTable.load(config_path)


def test_material_type_and_other_tag_values_are_frozen() -> None:
    assert {member.value for member in MaterialType} == {
        "Valueadded_invoice",
        "Common_invoice",
        "Quota_invoice",
        "Taxi_invoice",
        "Train_ticket",
        "ID_Card",
        "Business_License",
        "Balance_Sheet",
        "Cash_Flow_Statement",
        "Income_Statement",
        "Bank_Statement",
        "Alipay_Statement",
        "WeChatPay_Statement",
        "other",
    }
    assert {member.value for member in OtherTag} == {
        "主体与股权信息",
        "治理与人员信息",
        "经营与产品信息",
        "合作与资信信息",
        "财务信息",
    }


def test_three_account_types_share_one_skill(route_table: FetchRouteTable) -> None:
    skill_ids = {
        route_table.select(material_type).skill_id
        for material_type in (
            MaterialType.BANK_STATEMENT,
            MaterialType.ALIPAY_STATEMENT,
            MaterialType.WECHAT_PAY_STATEMENT,
        )
    }
    assert skill_ids == {"account-statement-extraction"}


@pytest.mark.parametrize(
    "material_type",
    ["Bank_Statement", "Alipay_Statement", "WeChatPay_Statement"],
)
def test_account_route_skill_id_drift_is_rejected(
    tmp_path: Path,
    material_type: str,
) -> None:
    original = (
        f"  {material_type}:\n"
        "    skill_id: account-statement-extraction\n"
        "    output_kind: account_statement\n"
        "    validator: account_statement\n"
    )
    mutated = original.replace(
        "skill_id: account-statement-extraction",
        "skill_id: alternate-statement-extraction",
    )
    contents = VALID_CONFIG.replace(original, mutated)
    with pytest.raises(FetchRouteConfigError, match=rf"route definition.*{material_type}"):
        _load_config(tmp_path, contents)


def test_known_but_unconfigured_type_stops_after_intent(
    route_table: FetchRouteTable,
) -> None:
    with pytest.raises(UnsupportedMaterialTypeError, match="Valueadded_invoice"):
        route_table.select(MaterialType.VALUE_ADDED_INVOICE)


def test_route_config_covers_every_material_type_once(
    route_table: FetchRouteTable,
) -> None:
    assert route_table.covered_types == set(MaterialType)
    covered = route_table.covered_types
    covered.clear()
    assert route_table.covered_types == set(MaterialType)


@pytest.mark.parametrize(
    ("contents", "duplicate_key"),
    [
        (
            VALID_CONFIG.replace(
                "intent_skill: document-type-routing\n",
                "intent_skill: document-type-routing\nintent_skill: duplicated\n",
            ),
            "intent_skill",
        ),
        (
            VALID_CONFIG.replace(
                "  Cash_Flow_Statement:\n",
                "  Balance_Sheet:\n"
                "    skill_id: duplicated-route\n"
                "    output_kind: financial_statement\n"
                "    validator: balance_sheet\n"
                "  Cash_Flow_Statement:\n",
            ),
            "Balance_Sheet",
        ),
        (
            VALID_CONFIG.replace(
                "    skill_id: balance-sheet-extraction\n",
                "    skill_id: balance-sheet-extraction\n"
                "    skill_id: duplicated-field\n",
            ),
            "skill_id",
        ),
    ],
)
def test_duplicate_yaml_keys_are_rejected_at_every_mapping_level(
    tmp_path: Path,
    contents: str,
    duplicate_key: str,
) -> None:
    with pytest.raises(FetchRouteConfigError, match=rf"duplicate key.*{duplicate_key}"):
        _load_config(tmp_path, contents)


def test_unknown_material_type_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace("  Balance_Sheet:\n", "  Unknown_Statement:\n")
    with pytest.raises(FetchRouteConfigError, match="Unknown_Statement"):
        _load_config(tmp_path, contents)


def test_route_and_unsupported_overlap_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG + "  - Balance_Sheet\n"
    with pytest.raises(FetchRouteConfigError, match="overlap.*Balance_Sheet"):
        _load_config(tmp_path, contents)


def test_missing_material_type_is_rejected(tmp_path: Path) -> None:
    balance_route = """\
  Balance_Sheet:
    skill_id: balance-sheet-extraction
    output_kind: financial_statement
    validator: balance_sheet
"""
    contents = VALID_CONFIG.replace(balance_route, "")
    with pytest.raises(FetchRouteConfigError, match="missing.*Balance_Sheet"):
        _load_config(tmp_path, contents)


def test_supported_type_cannot_be_reclassified_as_unsupported(tmp_path: Path) -> None:
    balance_route = """\
  Balance_Sheet:
    skill_id: balance-sheet-extraction
    output_kind: financial_statement
    validator: balance_sheet
"""
    contents = VALID_CONFIG.replace(balance_route, "").replace(
        "unsupported_types:\n",
        "unsupported_types:\n  - Balance_Sheet\n",
    )
    with pytest.raises(FetchRouteConfigError, match="route set.*Balance_Sheet"):
        _load_config(tmp_path, contents)


def test_unknown_output_kind_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "    output_kind: financial_statement\n",
        "    output_kind: executable_path\n",
        1,
    )
    with pytest.raises(FetchRouteConfigError, match="output_kind"):
        _load_config(tmp_path, contents)


def test_unknown_validator_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "    validator: balance_sheet\n",
        "    validator: dynamic_import\n",
        1,
    )
    with pytest.raises(FetchRouteConfigError, match="validator"):
        _load_config(tmp_path, contents)


def test_duplicate_unsupported_type_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG + "  - Valueadded_invoice\n"
    with pytest.raises(FetchRouteConfigError, match="duplicate unsupported.*Valueadded_invoice"):
        _load_config(tmp_path, contents)


@pytest.mark.parametrize("intent_skill", ["''", "'   '"])
def test_empty_intent_skill_is_rejected(tmp_path: Path, intent_skill: str) -> None:
    contents = VALID_CONFIG.replace(
        "intent_skill: document-type-routing",
        f"intent_skill: {intent_skill}",
    )
    with pytest.raises(FetchRouteConfigError, match="intent_skill"):
        _load_config(tmp_path, contents)


def test_legal_but_wrong_intent_skill_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "intent_skill: document-type-routing",
        "intent_skill: legal-but-wrong",
    )
    with pytest.raises(FetchRouteConfigError) as error:
        _load_config(tmp_path, contents)

    message = str(error.value)
    assert "intent_skill" in message
    assert "document-type-routing" in message


def test_unhashable_yaml_mapping_key_is_wrapped_without_echoing_content(
    tmp_path: Path,
) -> None:
    contents = "? [secret-marker, nested-key]\n: value\n"
    with pytest.raises(FetchRouteConfigError) as error:
        _load_config(tmp_path, contents)

    message = str(error.value)
    assert "invalid fetch route YAML" in message
    assert "unhashable mapping key" in message
    assert "type list" in message
    assert "line 1, column 3" in message
    assert "secret-marker" not in message


def test_other_has_an_explicit_route_and_unsupported_never_falls_back(
    route_table: FetchRouteTable,
) -> None:
    other_route = route_table.select(MaterialType.OTHER)
    assert other_route.model_dump(mode="json") == {
        "skill_id": "other-material-handling",
        "output_kind": "other_material",
        "validator": "other_material",
    }

    with pytest.raises(UnsupportedMaterialTypeError):
        route_table.select(MaterialType.COMMON_INVOICE)


def test_route_model_exposes_only_stable_dispatch_metadata(
    route_table: FetchRouteTable,
) -> None:
    route = route_table.select(MaterialType.BALANCE_SHEET)
    assert route.model_dump(mode="json") == {
        "skill_id": "balance-sheet-extraction",
        "output_kind": "financial_statement",
        "validator": "balance_sheet",
    }


def test_route_rejects_configuration_fields_that_could_enter_path_execution(
    tmp_path: Path,
) -> None:
    contents = VALID_CONFIG.replace(
        "    validator: balance_sheet\n",
        "    validator: balance_sheet\n    executable_path: ../../skills/evil.py\n",
        1,
    )
    with pytest.raises(FetchRouteConfigError, match="executable_path"):
        _load_config(tmp_path, contents)


def test_skill_id_rejects_path_like_values(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "skill_id: balance-sheet-extraction",
        "skill_id: ../../balance-sheet-extraction",
        1,
    )
    with pytest.raises(FetchRouteConfigError, match="skill_id"):
        _load_config(tmp_path, contents)
