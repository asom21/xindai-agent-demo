import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.runtime.test_cases import TestCaseRegistry


def _write_catalog(root: Path, cases: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "catalog.toml").write_text(cases, encoding="utf-8")


def _case(
    *,
    case_id: str,
    name: str = "案例",
    description: str = "说明",
    order: int = 10,
    file: str = "texts/case.txt",
) -> str:
    return (
        "[[cases]]\n"
        f'id = "{case_id}"\n'
        f'name = "{name}"\n'
        f'description = "{description}"\n'
        f"order = {order}\n"
        f"file = '{file}'\n"
    )


def test_registry_sorts_by_order_then_id_and_keeps_json_style_text_raw(
    tmp_path: Path,
) -> None:
    root = tmp_path / "cases"
    texts = root / "texts"
    texts.mkdir(parents=True)
    raw_json_style_text = '{"type":"table","rows":[1,2]}\n'
    (texts / "zeta.md").write_text("# Markdown\n", encoding="utf-8")
    (texts / "alpha.txt").write_text(raw_json_style_text, encoding="utf-8")
    (texts / "first.txt").write_text("普通文本", encoding="utf-8")
    _write_catalog(
        root,
        _case(case_id="zeta", order=20, file="texts/zeta.md")
        + _case(case_id="alpha", order=20, file="texts/alpha.txt")
        + _case(case_id="first", order=1, file="texts/first.txt"),
    )

    registry = TestCaseRegistry(root)

    assert [item.id for item in registry.list_metadata()] == ["first", "alpha", "zeta"]
    assert registry.get("alpha").content == raw_json_style_text
    assert isinstance(registry.get("alpha").content, str)


def test_registry_rejects_duplicate_ids(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    texts = root / "texts"
    texts.mkdir(parents=True)
    (texts / "one.txt").write_text("一", encoding="utf-8")
    (texts / "two.txt").write_text("二", encoding="utf-8")
    _write_catalog(
        root,
        _case(case_id="duplicate", file="texts/one.txt")
        + _case(case_id="duplicate", file="texts/two.txt"),
    )

    with pytest.raises(ValueError, match="Duplicate test case id"):
        TestCaseRegistry(root)


@pytest.mark.parametrize("field", ["name", "description"])
def test_registry_rejects_whitespace_only_catalog_metadata(
    tmp_path: Path,
    field: str,
) -> None:
    root = tmp_path / "cases"
    texts = root / "texts"
    texts.mkdir(parents=True)
    (texts / "case.txt").write_text("内容", encoding="utf-8")
    values = {"name": "案例", "description": "说明", field: "   "}
    _write_catalog(
        root,
        _case(
            case_id="blank-metadata",
            name=values["name"],
            description=values["description"],
        ),
    )

    with pytest.raises(ValidationError, match=field):
        TestCaseRegistry(root)


def test_registry_rejects_missing_content_file(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    _write_catalog(root, _case(case_id="missing"))

    with pytest.raises(FileNotFoundError):
        TestCaseRegistry(root)


def test_registry_rejects_non_utf8_content(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    texts = root / "texts"
    texts.mkdir(parents=True)
    (texts / "case.txt").write_bytes(b"\xff\xfe")
    _write_catalog(root, _case(case_id="bad-encoding"))

    with pytest.raises(UnicodeDecodeError):
        TestCaseRegistry(root)


@pytest.mark.parametrize(
    "file",
    [
        "/absolute.txt",
        "C:/outside.txt",
        "texts/case.txt:secret.txt",
        "texts\\case.txt",
        "//server/share/case.txt",
        "//?/C:/case.txt",
        "//./C:/case.txt",
        ".",
        "./texts/case.txt",
        "texts/../case.txt",
        "texts//case.txt",
        "texts/case.txt/",
        "texts./case.txt",
        "texts /case.txt",
    ],
    ids=[
        "posix-absolute",
        "windows-drive",
        "ntfs-ads",
        "backslash",
        "unc",
        "windows-device-question",
        "windows-device-dot",
        "dot-only",
        "dot-segment",
        "parent-segment",
        "empty-middle-segment",
        "empty-final-segment",
        "segment-trailing-dot",
        "segment-trailing-space",
    ],
)
def test_registry_rejects_noncanonical_or_nonportable_catalog_paths(
    tmp_path: Path,
    file: str,
) -> None:
    root = tmp_path / "cases"
    _write_catalog(root, _case(case_id="unsafe", file=file))

    with pytest.raises(ValueError, match="canonical POSIX relative file path"):
        TestCaseRegistry(root)


@pytest.mark.skipif(os.name != "nt", reason="NTFS alternate streams are Windows-only")
def test_registry_rejects_existing_ntfs_alternate_data_stream(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    texts = root / "texts"
    texts.mkdir(parents=True)
    base_file = texts / "case.txt"
    base_file.write_text("base", encoding="utf-8")
    Path(f"{base_file}:secret.txt").write_text("hidden", encoding="utf-8")
    _write_catalog(
        root,
        _case(case_id="ads", file="texts/case.txt:secret.txt"),
    )

    with pytest.raises(ValueError, match="canonical POSIX relative file path"):
        TestCaseRegistry(root)


@pytest.mark.parametrize("file", ["texts/case.TXT", "texts/case.MD"])
def test_registry_accepts_txt_and_md_extensions_case_insensitively(
    tmp_path: Path,
    file: str,
) -> None:
    root = tmp_path / "cases"
    content_path = root / file
    content_path.parent.mkdir(parents=True, exist_ok=True)
    content_path.write_text("内容", encoding="utf-8")
    _write_catalog(root, _case(case_id="supported", file=file))

    registry = TestCaseRegistry(root)

    assert registry.get("supported").content == "内容"


def test_registry_rejects_unsupported_extension(tmp_path: Path) -> None:
    root = tmp_path / "cases"
    content_path = root / "texts" / "case.json"
    content_path.parent.mkdir(parents=True, exist_ok=True)
    content_path.write_text("内容", encoding="utf-8")
    _write_catalog(root, _case(case_id="unsupported", file="texts/case.json"))

    with pytest.raises(ValueError, match="Only .txt and .md"):
        TestCaseRegistry(root)


def test_registry_rejects_directory_masquerading_as_supported_file(
    tmp_path: Path,
) -> None:
    root = tmp_path / "cases"
    (root / "texts" / "case.txt").mkdir(parents=True)
    _write_catalog(root, _case(case_id="directory"))

    with pytest.raises(ValueError, match="must reference a regular file"):
        TestCaseRegistry(root)


def test_registry_rejects_symlink_that_resolves_outside_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "cases"
    texts = root / "texts"
    texts.mkdir(parents=True)
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    link = texts / "case.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        original_resolve = Path.resolve
        resolved_outside = outside.resolve(strict=True)

        def simulate_symlink_resolution(
            path: Path,
            strict: bool = False,
        ) -> Path:
            if path == link:
                return resolved_outside
            return original_resolve(path, strict=strict)

        monkeypatch.setattr(Path, "resolve", simulate_symlink_resolution)
    _write_catalog(root, _case(case_id="symlink"))

    with pytest.raises(ValueError, match="must stay within test case root"):
        TestCaseRegistry(root)


@pytest.mark.parametrize("content", ["", " \r\n\t"])
def test_registry_rejects_empty_or_whitespace_only_content(
    tmp_path: Path,
    content: str,
) -> None:
    root = tmp_path / "cases"
    texts = root / "texts"
    texts.mkdir(parents=True)
    (texts / "case.txt").write_text(content, encoding="utf-8")
    _write_catalog(root, _case(case_id="empty"))

    with pytest.raises(ValueError, match="must not be empty"):
        TestCaseRegistry(root)


@pytest.mark.parametrize(
    "catalog",
    [
        "name = 'not-a-case-list'\n",
        "[[cases]]\nid = 'missing-fields'\n",
        (
            "[[cases]]\n"
            "id = 'valid'\n"
            "name = '案例'\n"
            "description = '说明'\n"
            "order = 1\n"
            "file = 'texts/case.txt'\n"
            "unexpected = true\n"
        ),
    ],
)
def test_registry_rejects_invalid_catalog_structure(
    tmp_path: Path,
    catalog: str,
) -> None:
    root = tmp_path / "cases"
    _write_catalog(root, catalog)

    with pytest.raises(ValidationError):
        TestCaseRegistry(root)
