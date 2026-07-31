from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Final, Literal, Protocol, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode, Node
from yaml.resolver import BaseResolver

from app.agents.fetch.models import MaterialType

_STABLE_ID_PATTERN: Final = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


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


class _ObjectConstructor(Protocol):
    def construct_object(self, node: Node, deep: bool = False) -> object: ...


def _construct_unique_mapping(
    loader: _UniqueKeyLoader,
    node: MappingNode,
    deep: bool = False,
) -> dict[object, object]:
    mapping: dict[object, object] = {}
    object_constructor = cast(_ObjectConstructor, loader)
    for key_node, value_node in node.value:
        key = object_constructor.construct_object(key_node, deep)
        try:
            hash(key)
            is_duplicate = key in mapping
        except TypeError as exc:
            key_type = type(key).__name__
            line = key_node.start_mark.line + 1
            column = key_node.start_mark.column + 1
            raise ConstructorError(
                "while constructing a mapping",
                None,
                f"found unhashable mapping key of type {key_type} "
                f"at line {line}, column {column}",
                None,
            ) from exc
        if is_duplicate:
            raise ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = object_constructor.construct_object(value_node, deep)
    return mapping


_UniqueKeyLoader.add_constructor(BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping)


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
            raw_config = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            raise FetchRouteConfigError(f"invalid fetch route YAML at {path}: {exc}") from exc

        try:
            config = _FetchRouteConfig.model_validate(raw_config)
        except ValidationError as exc:
            raise FetchRouteConfigError(f"invalid fetch route configuration: {exc}") from exc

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
                    f"route definition mismatch for {material_type.value}: "
                    f"expected {expected_definition}, got {actual_definition}"
                )

    def select(self, material_type: MaterialType) -> FetchRoute:
        material_type = _require_material_type(material_type)
        if material_type in self._unsupported_types:
            raise UnsupportedMaterialTypeError(
                f"material type {material_type.value!r} is recognized but unsupported; "
                "routing stopped after intent detection and no fallback was selected"
            )
        return self._routes[material_type]
