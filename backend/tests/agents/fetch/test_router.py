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


def _load_error(tmp_path: Path, contents: str) -> str:
    with pytest.raises(FetchRouteConfigError) as error:
        _load_config(tmp_path, contents)
    message = str(error.value)
    assert "Traceback" not in message
    return message


def _config_with_financial_merge() -> str:
    cash_flow_route = """\
  Cash_Flow_Statement:
    skill_id: cash-flow-statement-extraction
    output_kind: financial_statement
    validator: cash_flow_statement
"""
    merged_cash_flow_route = """\
  Cash_Flow_Statement:
    <<: *financial-route
    skill_id: cash-flow-statement-extraction
    validator: cash_flow_statement
"""
    return VALID_CONFIG.replace(
        "  Balance_Sheet:\n",
        "  Balance_Sheet: &financial-route\n",
    ).replace(cash_flow_route, merged_cash_flow_route)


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


def test_standard_yaml_merge_key_and_explicit_overrides_are_supported(tmp_path: Path) -> None:
    route_table = _load_config(tmp_path, _config_with_financial_merge())

    route = route_table.select(MaterialType.CASH_FLOW_STATEMENT)
    assert route.model_dump(mode="json") == {
        "skill_id": "cash-flow-statement-extraction",
        "output_kind": "financial_statement",
        "validator": "cash_flow_statement",
    }


def test_mapping_and_value_aliases_preserve_valid_route_configuration(tmp_path: Path) -> None:
    bank_route = """\
  Bank_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
"""
    anchored_bank_route = """\
  Bank_Statement: &account-route
    skill_id: &account-skill account-statement-extraction
    output_kind: account_statement
    validator: account_statement
"""
    alipay_route = """\
  Alipay_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
"""
    wechat_route = """\
  WeChatPay_Statement:
    skill_id: account-statement-extraction
    output_kind: account_statement
    validator: account_statement
"""
    aliased_wechat_route = """\
  WeChatPay_Statement:
    skill_id: *account-skill
    output_kind: account_statement
    validator: account_statement
"""
    contents = (
        VALID_CONFIG.replace(bank_route, anchored_bank_route)
        .replace(alipay_route, "  Alipay_Statement: *account-route\n")
        .replace(wechat_route, aliased_wechat_route)
    )

    route_table = _load_config(tmp_path, contents)
    assert {
        route_table.select(material_type).skill_id
        for material_type in (
            MaterialType.BANK_STATEMENT,
            MaterialType.ALIPAY_STATEMENT,
            MaterialType.WECHAT_PAY_STATEMENT,
        )
    } == {"account-statement-extraction"}


def test_explicit_duplicate_key_inside_merge_source_is_rejected(tmp_path: Path) -> None:
    contents = _config_with_financial_merge().replace(
        "    output_kind: financial_statement\n",
        "    output_kind: financial_statement\n"
        "    output_kind: financial_statement\n",
        1,
    )
    message = _load_error(tmp_path, contents)
    assert "duplicate mapping key" in message
    assert "output_kind" not in message


def test_duplicate_key_inside_inline_merge_source_is_rejected(tmp_path: Path) -> None:
    cash_flow_route = """\
  Cash_Flow_Statement:
    skill_id: cash-flow-statement-extraction
    output_kind: financial_statement
    validator: cash_flow_statement
"""
    inline_merge_route = (
        "  Cash_Flow_Statement:\n"
        "    <<: {skill_id: cash-flow-statement-extraction, "
        "output_kind: account_statement, output_kind: financial_statement, "
        "validator: cash_flow_statement}\n"
    )
    message = _load_error(
        tmp_path,
        VALID_CONFIG.replace(cash_flow_route, inline_merge_route),
    )
    assert "duplicate mapping key" in message
    assert "output_kind" not in message
    assert "account_statement" not in message


def test_duplicate_key_inside_merge_sequence_source_is_rejected(tmp_path: Path) -> None:
    cash_flow_route = """\
  Cash_Flow_Statement:
    skill_id: cash-flow-statement-extraction
    output_kind: financial_statement
    validator: cash_flow_statement
"""
    sequence_merge_route = (
        "  Cash_Flow_Statement:\n"
        "    <<:\n"
        "      - {skill_id: cash-flow-statement-extraction, "
        "output_kind: account_statement, output_kind: financial_statement, "
        "validator: cash_flow_statement}\n"
        "      - {output_kind: other_material}\n"
    )
    message = _load_error(
        tmp_path,
        VALID_CONFIG.replace(cash_flow_route, sequence_merge_route),
    )
    assert "duplicate mapping key" in message
    assert "output_kind" not in message
    assert "account_statement" not in message


def test_two_explicit_merge_keys_in_one_mapping_are_rejected(tmp_path: Path) -> None:
    cash_flow_route = """\
  Cash_Flow_Statement:
    skill_id: cash-flow-statement-extraction
    output_kind: financial_statement
    validator: cash_flow_statement
"""
    duplicate_merge_route = """\
  Cash_Flow_Statement:
    <<: *financial-route
    <<: {skill_id: cash-flow-statement-extraction, validator: cash_flow_statement}
"""
    contents = VALID_CONFIG.replace(
        "  Balance_Sheet:\n",
        "  Balance_Sheet: &financial-route\n",
    ).replace(cash_flow_route, duplicate_merge_route)

    message = _load_error(tmp_path, contents)
    assert "duplicate mapping key" in message
    assert "financial-route" not in message
    assert "cash-flow-statement-extraction" not in message


def test_single_merge_sequence_with_two_sources_is_supported(tmp_path: Path) -> None:
    cash_flow_route = """\
  Cash_Flow_Statement:
    skill_id: cash-flow-statement-extraction
    output_kind: financial_statement
    validator: cash_flow_statement
"""
    sequence_merge_route = """\
  Cash_Flow_Statement:
    <<:
      - {skill_id: cash-flow-statement-extraction, validator: cash_flow_statement}
      - *financial-route
"""
    contents = VALID_CONFIG.replace(
        "  Balance_Sheet:\n",
        "  Balance_Sheet: &financial-route\n",
    ).replace(cash_flow_route, sequence_merge_route)

    route = _load_config(tmp_path, contents).select(MaterialType.CASH_FLOW_STATEMENT)
    assert route.model_dump(mode="json") == {
        "skill_id": "cash-flow-statement-extraction",
        "output_kind": "financial_statement",
        "validator": "cash_flow_statement",
    }


def test_business_skill_id_can_be_changed_by_configuration(tmp_path: Path) -> None:
    original = (
        "  Bank_Statement:\n"
        "    skill_id: account-statement-extraction\n"
        "    output_kind: account_statement\n"
        "    validator: account_statement\n"
    )
    mutated = original.replace(
        "skill_id: account-statement-extraction",
        "skill_id: alternate-statement-extraction",
    )
    route_table = _load_config(tmp_path, VALID_CONFIG.replace(original, mutated))

    assert (
        route_table.select(MaterialType.BANK_STATEMENT).skill_id
        == "alternate-statement-extraction"
    )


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
    message = _load_error(tmp_path, contents)
    assert "duplicate mapping key" in message
    assert duplicate_key not in message


def test_unknown_material_type_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace("  Balance_Sheet:\n", "  Unknown_Statement:\n")
    message = _load_error(tmp_path, contents)
    assert "enum" in message
    assert "routes" in message
    assert "Unknown_Statement" not in message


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


def test_configuration_can_mark_a_type_unsupported_without_fallback(tmp_path: Path) -> None:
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
    route_table = _load_config(tmp_path, contents)

    with pytest.raises(UnsupportedMaterialTypeError, match="Balance_Sheet"):
        route_table.select(MaterialType.BALANCE_SHEET)


def test_unknown_output_kind_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "    output_kind: financial_statement\n",
        "    output_kind: executable_path\n",
        1,
    )
    message = _load_error(tmp_path, contents)
    assert "string_pattern_mismatch" in message
    assert "routes.Balance_Sheet.output_kind" in message
    assert "executable_path" not in message


def test_validator_id_rejects_path_like_values(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "    validator: balance_sheet\n",
        "    validator: ../../dynamic-import\n",
        1,
    )
    message = _load_error(tmp_path, contents)
    assert "string_pattern_mismatch" in message
    assert "routes.Balance_Sheet.validator" in message
    assert "../../dynamic-import" not in message


def test_duplicate_unsupported_type_is_rejected(tmp_path: Path) -> None:
    contents = VALID_CONFIG + "  - Valueadded_invoice\n"
    message = _load_error(tmp_path, contents)
    assert "value_error" in message
    assert "unsupported_types" in message
    assert "Valueadded_invoice" not in message


@pytest.mark.parametrize("intent_skill", ["''", "'   '"])
def test_empty_intent_skill_is_rejected(tmp_path: Path, intent_skill: str) -> None:
    contents = VALID_CONFIG.replace(
        "intent_skill: document-type-routing",
        f"intent_skill: {intent_skill}",
    )
    message = _load_error(tmp_path, contents)
    assert "string_pattern_mismatch" in message
    assert "intent_skill" in message


def test_intent_skill_can_be_changed_by_configuration(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "intent_skill: document-type-routing",
        "intent_skill: alternate-document-routing",
    )
    route_table = _load_config(tmp_path, contents)

    assert route_table.intent_skill == "alternate-document-routing"


@pytest.mark.parametrize(
    ("missing_skill_ids", "missing_validator_ids", "expected"),
    [
        ({"document-type-routing"}, set[str](), "intent Skill"),
        ({"balance-sheet-extraction"}, set[str](), "business Skill"),
        (set[str](), {"balance_sheet"}, "validator"),
    ],
)
def test_route_references_must_exist_in_runtime_registries(
    route_table: FetchRouteTable,
    missing_skill_ids: set[str],
    missing_validator_ids: set[str],
    expected: str,
) -> None:
    skill_ids = {
        "document-type-routing",
        "balance-sheet-extraction",
        "cash-flow-statement-extraction",
        "income-statement-extraction",
        "account-statement-extraction",
        "other-material-handling",
    } - missing_skill_ids
    validator_ids = {
        "balance_sheet",
        "cash_flow_statement",
        "income_statement",
        "account_statement",
        "other_material",
    } - missing_validator_ids

    with pytest.raises(FetchRouteConfigError, match=expected):
        route_table.validate_references(
            skill_ids=skill_ids,
            validator_ids=validator_ids,
        )


def test_route_references_accept_registered_configured_ids(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "intent_skill: document-type-routing",
        "intent_skill: alternate-document-routing",
    ).replace(
        "skill_id: balance-sheet-extraction",
        "skill_id: alternate-balance-extraction",
        1,
    ).replace(
        "validator: balance_sheet",
        "validator: alternate_balance_validator",
        1,
    )
    route_table = _load_config(tmp_path, contents)

    route_table.validate_references(
        skill_ids={
            "alternate-document-routing",
            "alternate-balance-extraction",
            "cash-flow-statement-extraction",
            "income-statement-extraction",
            "account-statement-extraction",
            "other-material-handling",
        },
        validator_ids={
            "alternate_balance_validator",
            "cash_flow_statement",
            "income_statement",
            "account_statement",
            "other_material",
        },
    )


def test_one_business_skill_cannot_declare_multiple_output_kinds(
    tmp_path: Path,
) -> None:
    contents = VALID_CONFIG.replace(
        "  Bank_Statement:\n    skill_id: account-statement-extraction\n",
        "  Bank_Statement:\n    skill_id: balance-sheet-extraction\n",
    )

    with pytest.raises(FetchRouteConfigError, match="multiple output kinds"):
        _load_config(tmp_path, contents)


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
    assert "nested-key" not in message


def test_recursive_mapping_alias_error_is_sanitized(tmp_path: Path) -> None:
    contents = (
        "secret-recursive-marker: &secret-recursive-marker\n"
        "  self: *secret-recursive-marker\n"
    )
    message = _load_error(tmp_path, contents)
    assert "invalid fetch route configuration" in message
    assert "secret-recursive-marker" not in message
    assert "self: *" not in message


def test_yaml_syntax_error_is_sanitized(tmp_path: Path) -> None:
    contents = "routes: [secret-syntax-marker\n"
    message = _load_error(tmp_path, contents)
    assert "invalid fetch route YAML: syntax error" in message
    assert "secret-syntax-marker" not in message
    assert "routes: [" not in message


@pytest.mark.parametrize(
    "contents",
    ["null\n", "secret-marker\n", "- secret-marker\n"],
)
def test_non_mapping_root_has_stable_sanitized_error(
    tmp_path: Path,
    contents: str,
) -> None:
    message = _load_error(tmp_path, contents)
    assert message == "invalid fetch route configuration: expected a mapping"
    assert "secret-marker" not in message


def test_extra_field_value_and_name_are_not_disclosed(tmp_path: Path) -> None:
    contents = VALID_CONFIG + "secret-extra-field: top-secret-value\n"
    message = _load_error(tmp_path, contents)
    assert "extra_forbidden" in message
    assert "<invalid>" in message
    assert "secret-extra-field" not in message
    assert "top-secret-value" not in message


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
    message = _load_error(tmp_path, contents)
    assert "extra_forbidden" in message
    assert "routes.Balance_Sheet.<invalid>" in message
    assert "executable_path" not in message
    assert "../../skills/evil.py" not in message


def test_skill_id_rejects_path_like_values(tmp_path: Path) -> None:
    contents = VALID_CONFIG.replace(
        "skill_id: balance-sheet-extraction",
        "skill_id: ../../balance-sheet-extraction",
        1,
    )
    message = _load_error(tmp_path, contents)
    assert "string_pattern_mismatch" in message
    assert "routes.Balance_Sheet.skill_id" in message
    assert "../../balance-sheet-extraction" not in message
