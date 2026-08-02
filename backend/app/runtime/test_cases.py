from __future__ import annotations

import tomllib
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agents.contracts import FetchTestCaseContent, FetchTestCaseMetadata


class _CatalogEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=300)
    order: int = Field(ge=0)
    file: str = Field(min_length=1)

    @field_validator("name", "description")
    @classmethod
    def reject_blank_metadata(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("catalog metadata must not be blank")
        return value


class _Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cases: list[_CatalogEntry]


def _validate_catalog_file_path(value: str) -> PurePosixPath:
    segments = value.split("/")
    if (
        value.startswith("/")
        or "\\" in value
        or ":" in value
        or any(
            not segment
            or segment in {".", ".."}
            or segment.endswith((".", " "))
            for segment in segments
        )
    ):
        raise ValueError("Test case file must be a canonical POSIX relative file path")

    relative_path = PurePosixPath(value)
    if relative_path.is_absolute() or relative_path.as_posix() != value:
        raise ValueError("Test case file must be a canonical POSIX relative file path")
    if relative_path.suffix.casefold() not in {".txt", ".md"}:
        raise ValueError("Only .txt and .md test case files are supported")
    return relative_path


class TestCaseRegistry:
    __test__ = False

    def __init__(self, root: Path) -> None:
        resolved_root = root.resolve(strict=True)
        catalog_path = resolved_root / "catalog.toml"
        catalog = _Catalog.model_validate(tomllib.loads(catalog_path.read_text("utf-8")))

        contents: dict[str, FetchTestCaseContent] = {}
        metadata: list[tuple[int, FetchTestCaseMetadata]] = []
        for entry in catalog.cases:
            if entry.id in contents:
                raise ValueError(f"Duplicate test case id: {entry.id}")

            relative_path = _validate_catalog_file_path(entry.file)
            content_path = resolved_root.joinpath(*relative_path.parts).resolve(
                strict=False
            )
            if not content_path.is_relative_to(resolved_root):
                raise ValueError("Test case file must stay within test case root")
            if not content_path.exists():
                raise FileNotFoundError(content_path)
            if not content_path.is_file():
                raise ValueError("Test case path must reference a regular file")

            content = content_path.read_text("utf-8")
            if not content.strip():
                raise ValueError(f"Test case content must not be empty: {entry.id}")
            contents[entry.id] = FetchTestCaseContent(
                id=entry.id,
                name=entry.name,
                content=content,
            )
            metadata.append(
                (
                    entry.order,
                    FetchTestCaseMetadata(
                        id=entry.id,
                        name=entry.name,
                        description=entry.description,
                        char_count=len(content),
                    ),
                )
            )

        self._contents = contents
        self._metadata = tuple(
            item for _, item in sorted(metadata, key=lambda pair: (pair[0], pair[1].id))
        )

    def list_metadata(self) -> tuple[FetchTestCaseMetadata, ...]:
        return self._metadata

    def get(self, case_id: str) -> FetchTestCaseContent:
        try:
            return self._contents[case_id].model_copy(deep=True)
        except KeyError:
            raise KeyError(f"Unknown test case: {case_id}") from None
