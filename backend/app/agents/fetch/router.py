from __future__ import annotations

from collections.abc import Hashable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Literal, Protocol, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode, Node, SequenceNode

from app.agents.fetch.models import MaterialType

_STABLE_ID_PATTERN: Final = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
_YAML_MERGE_TAG: Final = "tag:yaml.org,2002:merge"
_ALLOWED_ERROR_PATH_SEGMENTS: Final = frozenset(
    {
        "intent_skill",
        "routes",
        "unsupported_types",
        "skill_id",
        "output_kind",
        "validator",
        *(material_type.value for material_type in MaterialType),
    }
)


class FetchRouteConfigError(ValueError):
    """Raised when fetch routing configuration is unsafe or incomplete."""


class UnsupportedMaterialTypeError(LookupError):
    """Raised when intent routing recognizes a deliberately unsupported material."""


class OutputKind(str):
    FINANCIAL_STATEMENT: Final = "financial_statement"
    ACCOUNT_STATEMENT: Final = "account_statement"
    OTHER_MATERIAL: Final = "other_material"


class ValidatorId(str):
    BALANCE_SHEET: Final = "balance_sheet"
    CASH_FLOW_STATEMENT: Final = "cash_flow_statement"
    INCOME_STATEMENT: Final = "income_statement"
    ACCOUNT_STATEMENT: Final = "account_statement"
    OTHER_MATERIAL: Final = "other_material"


class FetchRoute(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    skill_id: str = Field(pattern=_STABLE_ID_PATTERN)
    output_kind: str = Field(
        pattern=r"^(financial_statement|account_statement|other_material)$"
    )
    validator: str = Field(
        pattern=(
            r"^(balance_sheet|cash_flow_statement|income_statement|"
            r"account_statement|other_material)$"
        )
    )


class _FetchRouteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    intent_skill: Literal["document-type-routing"]
    routes: dict[MaterialType, FetchRoute]
    unsupported_types: list[MaterialType]

    @field_validator("unsupported_types")
    @classmethod
    def reject_duplicate_unsupported_types(
        cls,
        values: list[MaterialType],
    ) -> list[MaterialType]:
        duplicates = sorted(
            {material_type.value for material_type in values if values.count(material_type) > 1}
        )
        if duplicates:
            joined = ", ".join(duplicates)
            raise ValueError(f"duplicate unsupported material type(s): {joined}")
        return values


_EXPECTED_ROUTE_DEFINITIONS: Final[
    Mapping[MaterialType, tuple[str, str, str]]
] = MappingProxyType(
    {
        MaterialType.BALANCE_SHEET: (
            "balance-sheet-extraction",
            OutputKind.FINANCIAL_STATEMENT,
            ValidatorId.BALANCE_SHEET,
        ),
        MaterialType.CASH_FLOW_STATEMENT: (
            "cash-flow-statement-extraction",
            OutputKind.FINANCIAL_STATEMENT,
            ValidatorId.CASH_FLOW_STATEMENT,
        ),
        MaterialType.INCOME_STATEMENT: (
            "income-statement-extraction",
            OutputKind.FINANCIAL_STATEMENT,
            ValidatorId.INCOME_STATEMENT,
        ),
        MaterialType.BANK_STATEMENT: (
            "account-statement-extraction",
            OutputKind.ACCOUNT_STATEMENT,
            ValidatorId.ACCOUNT_STATEMENT,
        ),
        MaterialType.ALIPAY_STATEMENT: (
            "account-statement-extraction",
            OutputKind.ACCOUNT_STATEMENT,
            ValidatorId.ACCOUNT_STATEMENT,
        ),
        MaterialType.WECHAT_PAY_STATEMENT: (
            "account-statement-extraction",
            OutputKind.ACCOUNT_STATEMENT,
            ValidatorId.ACCOUNT_STATEMENT,
        ),
        MaterialType.OTHER: (
            "other-material-handling",
            OutputKind.OTHER_MATERIAL,
            ValidatorId.OTHER_MATERIAL,
        ),
    }
)


class _UniqueKeyLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects duplicate keys before Pydantic validation."""

    _validated_mapping_node_ids: set[int]

    def construct_mapping(
        self,
        node: MappingNode,
        deep: bool = False,
    ) -> dict[Hashable, Any]:
        self._reject_invalid_explicit_keys(
            node,
            deep,
            self._validated_mapping_nodes(),
        )
        return super().construct_mapping(node, deep=deep)

    def _validated_mapping_nodes(self) -> set[int]:
        try:
            return self._validated_mapping_node_ids
        except AttributeError:
            self._validated_mapping_node_ids = set()
            return self._validated_mapping_node_ids

    def _reject_invalid_explicit_keys(
        self,
        node: MappingNode,
        deep: bool,
        visited_node_ids: set[int],
    ) -> None:
        node_id = id(node)
        if node_id in visited_node_ids:
            return
        visited_node_ids.add(node_id)

        seen_keys: set[object] = set()
        object_constructor = cast(_ObjectConstructor, self)
        merge_value_nodes: list[Node] = []
        merge_key_seen = False
        for key_node, value_node in node.value:
            if key_node.tag == _YAML_MERGE_TAG:
                if merge_key_seen:
                    raise ConstructorError(
                        "while constructing a mapping",
                        node.start_mark,
                        "duplicate mapping key",
                        key_node.start_mark,
                    )
                merge_key_seen = True
                merge_value_nodes.append(value_node)
                continue
            key = object_constructor.construct_object(key_node, deep)
            try:
                hash(key)
                is_duplicate = key in seen_keys
                seen_keys.add(key)
            except TypeError as exc:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"unhashable mapping key type {type(key).__name__}",
                    key_node.start_mark,
                ) from exc
            if is_duplicate:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    "duplicate mapping key",
                    key_node.start_mark,
                )

        for merge_value_node in merge_value_nodes:
            if isinstance(merge_value_node, MappingNode):
                self._reject_invalid_explicit_keys(
                    merge_value_node,
                    deep,
                    visited_node_ids,
                )
            elif isinstance(merge_value_node, SequenceNode):
                for source_node in merge_value_node.value:
                    if isinstance(source_node, MappingNode):
                        self._reject_invalid_explicit_keys(
                            source_node,
                            deep,
                            visited_node_ids,
                        )


class _ObjectConstructor(Protocol):
    def construct_object(self, node: Node, deep: bool = False) -> object: ...


class _YamlMark(Protocol):
    line: int
    column: int


def _safe_yaml_error_message(exc: yaml.YAMLError) -> str:
    problem = cast(str | None, getattr(exc, "problem", None))
    mark = cast(_YamlMark | None, getattr(exc, "problem_mark", None))
    if problem == "duplicate mapping key":
        category = problem
    elif problem is not None and problem.startswith("unhashable mapping key type "):
        key_type = problem.removeprefix("unhashable mapping key type ")
        safe_key_type = key_type if key_type.isidentifier() else "unknown"
        category = f"unhashable mapping key type {safe_key_type}"
    elif type(exc).__name__ in {"ParserError", "ScannerError"}:
        category = "syntax error"
    else:
        category = "structure error"

    location = ""
    if mark is not None:
        location = f" at line {mark.line + 1}, column {mark.column + 1}"
    return f"invalid fetch route YAML: {category}{location}"


def _safe_validation_location(location: object) -> str:
    if not isinstance(location, (list, tuple)):
        return "<root>"
    parts: list[str] = []
    for segment in cast(list[object] | tuple[object, ...], location):
        if isinstance(segment, int):
            parts.append(str(segment))
        elif isinstance(segment, str) and segment in _ALLOWED_ERROR_PATH_SEGMENTS:
            parts.append(segment)
        else:
            parts.append("<invalid>")
    return ".".join(parts) or "<root>"


def _safe_validation_error_message(exc: ValidationError) -> str:
    summaries: list[str] = []
    for error in exc.errors(include_input=False, include_url=False):
        error_type_value = error["type"]
        error_type = (
            error_type_value
            if error_type_value.replace("_", "").isalnum()
            else "validation_error"
        )
        location = _safe_validation_location(error.get("loc"))
        summaries.append(f"{error_type} at {location}")
    return "invalid fetch route configuration: " + "; ".join(summaries)


def _require_material_type(value: object) -> MaterialType:
    if not isinstance(value, MaterialType):
        raise ValueError(f"unknown material type: {value!r}")
    return value


class FetchRouteTable:
    """Validated, configuration-only material-to-Skill dispatch table."""

    def __init__(self, config: _FetchRouteConfig) -> None:
        self._intent_skill = config.intent_skill
        self._routes: Mapping[MaterialType, FetchRoute] = MappingProxyType(dict(config.routes))
        self._unsupported_types = frozenset(config.unsupported_types)
        self._covered_types = frozenset(self._routes) | self._unsupported_types

    @property
    def intent_skill(self) -> str:
        return self._intent_skill

    @property
    def covered_types(self) -> set[MaterialType]:
        return set(self._covered_types)

    @classmethod
    def load(cls, path: Path) -> FetchRouteTable:
        try:
            config_text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise FetchRouteConfigError("unable to read fetch route configuration") from exc

        try:
            raw_config = yaml.load(config_text, Loader=_UniqueKeyLoader)
        except yaml.YAMLError as exc:
            raise FetchRouteConfigError(_safe_yaml_error_message(exc)) from exc

        if not isinstance(raw_config, Mapping):
            raise FetchRouteConfigError(
                "invalid fetch route configuration: expected a mapping"
            )

        try:
            config = _FetchRouteConfig.model_validate(raw_config)
        except ValidationError as exc:
            raise FetchRouteConfigError(_safe_validation_error_message(exc)) from exc

        cls._validate_coverage_and_metadata(config)
        return cls(config)

    @staticmethod
    def _validate_coverage_and_metadata(config: _FetchRouteConfig) -> None:
        route_types = set(config.routes)
        unsupported_types = set(config.unsupported_types)
        overlap = route_types & unsupported_types
        if overlap:
            names = ", ".join(sorted(material_type.value for material_type in overlap))
            raise FetchRouteConfigError(f"routes and unsupported_types overlap: {names}")

        covered_types = route_types | unsupported_types
        expected_types = set(MaterialType)
        missing = expected_types - covered_types
        unexpected = covered_types - expected_types
        if missing or unexpected:
            details: list[str] = []
            if missing:
                details.append(
                    "missing material type(s): "
                    + ", ".join(sorted(material_type.value for material_type in missing))
                )
            if unexpected:
                details.append(
                    "unknown material type(s): "
                    + ", ".join(sorted(material_type.value for material_type in unexpected))
                )
            raise FetchRouteConfigError("; ".join(details))

        expected_route_types = set(_EXPECTED_ROUTE_DEFINITIONS)
        if route_types != expected_route_types:
            missing_routes = expected_route_types - route_types
            unexpected_routes = route_types - expected_route_types
            details = []
            if missing_routes:
                details.append(
                    "missing route(s): "
                    + ", ".join(sorted(material_type.value for material_type in missing_routes))
                )
            if unexpected_routes:
                details.append(
                    "unexpected route(s): "
                    + ", ".join(sorted(material_type.value for material_type in unexpected_routes))
                )
            raise FetchRouteConfigError("route set mismatch: " + "; ".join(details))

        for material_type, route in config.routes.items():
            expected_definition = _EXPECTED_ROUTE_DEFINITIONS.get(material_type)
            if expected_definition is None:
                raise FetchRouteConfigError(
                    f"material type {material_type.value} must not have an executable route"
                )
            actual_definition = (route.skill_id, route.output_kind, route.validator)
            if actual_definition != expected_definition:
                raise FetchRouteConfigError(
                    f"route definition mismatch for {material_type.value}"
                )

    def select(self, material_type: MaterialType) -> FetchRoute:
        material_type = _require_material_type(material_type)
        if material_type in self._unsupported_types:
            raise UnsupportedMaterialTypeError(
                f"material type {material_type.value!r} is recognized but unsupported; "
                "routing stopped after intent detection and no fallback was selected"
            )
        return self._routes[material_type]
