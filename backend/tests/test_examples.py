import hashlib
import json
from pathlib import Path
from typing import cast

import pytest

from app.runtime.test_cases import TestCaseRegistry

IMPORTED_TEST_CASES = {
    "id-card": (
        "id-card.txt",
        10_670,
        "d5bcf899fd9faf3a308ab9db469d86f8fc9e72c1cce11466622de452170925bf",
        "身份证",
    ),
    "business-license": (
        "business-license.txt",
        18_133,
        "a5cad7fdd1e6468c5c72e1fe9cda5ffecc52c142003f32667296940dd00c5864",
        "营业执照",
    ),
    "common-invoice": (
        "common-invoice.txt",
        7_498,
        "28d2a2bdac5864a7eff705edda96f4b68174551526acf12da618f230b8ae3a67",
        "智能票据",
    ),
}


@pytest.fixture
def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _contains_key(value: object, target: str) -> bool:
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        return target in mapping or any(_contains_key(item, target) for item in mapping.values())
    if isinstance(value, list):
        sequence = cast(list[object], value)
        return any(_contains_key(item, target) for item in sequence)
    return False


@pytest.mark.parametrize(
    ("case_id", "file_name", "char_count", "expected_hash", "removed_label"),
    [
        (case_id, file_name, char_count, expected_hash, removed_label)
        for case_id, (file_name, char_count, expected_hash, removed_label) in (
            IMPORTED_TEST_CASES.items()
        )
    ],
)
def test_imported_test_cases_are_bare_byte_stable_json(
    project_root: Path,
    case_id: str,
    file_name: str,
    char_count: int,
    expected_hash: str,
    removed_label: str,
) -> None:
    path = project_root / "examples/fetch-agent/test-cases/texts" / file_name
    raw = path.read_text(encoding="utf-8")
    payload: object = json.loads(raw)

    assert case_id
    assert isinstance(payload, dict)
    assert raw.startswith("{")
    assert raw.endswith("}\n")
    assert not raw.startswith(removed_label)
    assert len(raw) == char_count
    assert hashlib.sha256(raw.encode("utf-8")).hexdigest() == expected_hash


def test_test_case_catalog_lists_four_cases_in_configured_order(project_root: Path) -> None:
    registry = TestCaseRegistry(project_root / "examples/fetch-agent/test-cases")

    assert [item.id for item in registry.list_metadata()] == [
        "balance-sheet",
        "id-card",
        "business-license",
        "common-invoice",
    ]
    assert [item.char_count for item in registry.list_metadata()] == [
        14_541,
        10_670,
        18_133,
        7_498,
    ]
    for case_id in IMPORTED_TEST_CASES:
        assert registry.get(case_id).content


def test_balance_sheet_text_case_preserves_json_style_source(project_root: Path) -> None:
    decoded: object = json.loads(
        (project_root / "examples/fetch-agent/test-cases/texts/balance-sheet.txt").read_text(
            "utf-8"
        )
    )
    assert isinstance(decoded, list)
    payload = cast(list[dict[str, object]], decoded)
    assert any(block.get("type") == "table" for block in payload)


def test_balance_sheet_example_contains_only_the_fenced_payload(
    project_root: Path,
) -> None:
    example_path = project_root / "examples/fetch-agent/test-cases/texts/balance-sheet.txt"
    raw = example_path.read_text("utf-8")
    payload: object = json.loads(raw)

    assert raw.startswith("[\n")
    assert raw.endswith("]\n")
    assert "inputjson" not in raw
    assert "进行文档识别" not in raw
    assert "```" not in raw
    assert not _contains_key(payload, "img_path")


def test_balance_sheet_example_preserves_all_source_blocks_and_metadata(
    project_root: Path,
) -> None:
    decoded: object = json.loads(
        (project_root / "examples/fetch-agent/test-cases/texts/balance-sheet.txt").read_text(
            "utf-8"
        )
    )
    assert isinstance(decoded, list)
    payload = cast(list[dict[str, object]], decoded)

    # The source fence is truncated at the final `"pag`; the minimal structural repair
    # closes that key as page_idx=2 and the surrounding object/array.
    assert len(payload) == 5
    assert [block["type"] for block in payload] == ["text", "text", "table", "table", "table"]
    assert [block["page_idx"] for block in payload] == [0, 0, 0, 1, 2]
    assert all("bbox" in block for block in payload)
    assert payload[2]["table_caption"] == [
        "编制单位：北京宇信科技集团股份有限公司",
        "单位：元",
    ]
    assert payload[2]["table_footnote"] == ["会计机构负责人：梁文芳"]
    assert payload[3]["table_footnote"] == [""]
    assert payload[4]["bbox"] == [2, 0, 973, 966]
    assert "table_body" not in payload[3]
    assert "table_body" not in payload[4]


def test_balance_sheet_table_html_is_complete_and_byte_stable(
    project_root: Path,
) -> None:
    decoded: object = json.loads(
        (project_root / "examples/fetch-agent/test-cases/texts/balance-sheet.txt").read_text(
            "utf-8"
        )
    )
    assert isinstance(decoded, list)
    payload = cast(list[dict[str, object]], decoded)
    table_html = payload[2]["table_body"]
    assert isinstance(table_html, str)

    assert table_html.startswith('<table><tr><td colspan="1" rowspan="1">项目</td>')
    assert table_html.endswith("</tr></table>")
    assert table_html.count("<tr>") == 99
    assert table_html.count("<td") == 297
    assert hashlib.sha256(table_html.encode()).hexdigest() == (
        "dd29bee05680f9029ffb10bce0cc10e4369ce0490f1aa50a7068d359634771dc"
    )


@pytest.mark.parametrize(
    "source_value",
    [
        "2023年12月31日",
        "单位：元",
        "2,038,010,622.09",
        "5,566,284,502.98",
        "-15,392,851.69",
        ",451,/51.4",
    ],
)
def test_balance_sheet_example_preserves_source_values_exactly(
    project_root: Path,
    source_value: str,
) -> None:
    raw = (
        project_root / "examples/fetch-agent/test-cases/texts/balance-sheet.txt"
    ).read_text("utf-8")
    assert source_value in raw
