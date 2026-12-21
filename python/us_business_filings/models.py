"""Typed models for the US Secretary of State New Business Filings API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional

FIELD_NAMES = (
    "state",
    "entity_id",
    "entity_name",
    "entity_type",
    "raw_entity_type",
    "status",
    "raw_status",
    "formation_date",
    "city",
    "postal_code",
    "county",
    "registered_agent",
    "source_agency",
    "synced_at",
)

NULLABLE_FIELDS = frozenset(
    {
        "raw_entity_type",
        "raw_status",
        "formation_date",
        "city",
        "postal_code",
        "county",
        "registered_agent",
    }
)

REQUIRED_FIELDS = tuple(name for name in FIELD_NAMES if name not in NULLABLE_FIELDS)


def _required_text(value: Any) -> str:
    return "" if value is None else str(value)


def _optional_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value)


@dataclass(frozen=True)
class Filing:
    """One normalized state business filing row."""

    state: str
    entity_id: str
    entity_name: str
    entity_type: str
    raw_entity_type: Optional[str]
    status: str
    raw_status: Optional[str]
    formation_date: Optional[str]
    city: Optional[str]
    postal_code: Optional[str]
    county: Optional[str]
    registered_agent: Optional[str]
    source_agency: str
    synced_at: str

    @property
    def dedupe_key(self) -> str:
        return f"{self.state}:{self.entity_id}"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Filing":
        if not isinstance(data, Mapping):
            raise ValueError("filing must be a JSON object")
        missing = [name for name in REQUIRED_FIELDS if name not in data]
        if missing:
            raise ValueError(f"filing is missing required fields: {', '.join(missing)}")
        values: Dict[str, Any] = {}
        for name in FIELD_NAMES:
            converter = _optional_text if name in NULLABLE_FIELDS else _required_text
            values[name] = converter(data.get(name))
        return cls(**values)

    def to_dict(self) -> Dict[str, Any]:
        return {name: getattr(self, name) for name in FIELD_NAMES}


@dataclass(frozen=True)
class SearchResult:
    total: int
    count: int
    limit: int
    offset: int
    filings: List[Filing]
    filters: Dict[str, Any]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SearchResult":
        if not isinstance(data, Mapping):
            raise ValueError("search response must be a JSON object")
        rows = data.get("filings")
        if not isinstance(rows, list):
            raise ValueError("search response is missing the filings array")
        return cls(
            total=int(data.get("total") or 0),
            count=int(data.get("count") or len(rows)),
            limit=int(data.get("limit") or 0),
            offset=int(data.get("offset") or 0),
            filings=[Filing.from_dict(row) for row in rows],
            filters=dict(data.get("filters") or {}),
        )


@dataclass(frozen=True)
class EntityResult:
    source: str
    entity: Filing

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EntityResult":
        if not isinstance(data, Mapping) or not isinstance(data.get("entity"), Mapping):
            raise ValueError("entity response must contain an entity object")
        return cls(source=str(data.get("source") or ""), entity=Filing.from_dict(data["entity"]))


@dataclass(frozen=True)
class StateFilingCount:
    state: str
    filings: int
    latest_formation_date: Optional[str]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StateFilingCount":
        if not isinstance(data, Mapping):
            raise ValueError("by_state row must be a JSON object")
        return cls(
            state=_required_text(data.get("state")),
            filings=int(data.get("filings") or 0),
            latest_formation_date=_optional_text(data.get("latest_formation_date")),
        )


@dataclass(frozen=True)
class EntityTypeCount:
    entity_type: str
    filings: int

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "EntityTypeCount":
        if not isinstance(data, Mapping):
            raise ValueError("by_entity_type row must be a JSON object")
        return cls(
            entity_type=_required_text(data.get("entity_type")),
            filings=int(data.get("filings") or 0),
        )


@dataclass(frozen=True)
class StatsResult:
    window_days: int
    since: Optional[str]
    state_filter: Optional[str]
    total_filings: int
    by_state: List[StateFilingCount]
    by_entity_type: List[EntityTypeCount]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StatsResult":
        if not isinstance(data, Mapping):
            raise ValueError("stats response must be a JSON object")
        by_state = data.get("by_state") or []
        by_type = data.get("by_entity_type") or []
        if not isinstance(by_state, list) or not isinstance(by_type, list):
            raise ValueError("stats response lists must be arrays")
        return cls(
            window_days=int(data.get("window_days") or 0),
            since=_optional_text(data.get("since")),
            state_filter=_optional_text(data.get("state_filter")),
            total_filings=int(data.get("total_filings") or 0),
            by_state=[StateFilingCount.from_dict(row) for row in by_state],
            by_entity_type=[EntityTypeCount.from_dict(row) for row in by_type],
        )


@dataclass(frozen=True)
class StateCoverage:
    state: str
    name: str
    source_agency: str
    cached_filings: int
    latest_formation_date: Optional[str]
    last_sync_at: Optional[str]
    last_sync_rows: int
    last_sync_ok: bool

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StateCoverage":
        if not isinstance(data, Mapping):
            raise ValueError("state row must be a JSON object")
        return cls(
            state=_required_text(data.get("state")),
            name=_required_text(data.get("name")),
            source_agency=_required_text(data.get("source_agency")),
            cached_filings=int(data.get("cached_filings") or 0),
            latest_formation_date=_optional_text(data.get("latest_formation_date")),
            last_sync_at=_optional_text(data.get("last_sync_at")),
            last_sync_rows=int(data.get("last_sync_rows") or 0),
            last_sync_ok=bool(data.get("last_sync_ok")),
        )


@dataclass(frozen=True)
class StatesResult:
    count: int
    states: List[StateCoverage]
    data_notice: Optional[str]

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StatesResult":
        if not isinstance(data, Mapping):
            raise ValueError("states response must be a JSON object")
        raw_rows = data.get("states")
        if not isinstance(raw_rows, list):
            raise ValueError("states response is missing the states array")
        rows = [StateCoverage.from_dict(row) for row in raw_rows]
        return cls(
            count=int(data.get("count") or len(rows)),
            states=rows,
            data_notice=_optional_text(data.get("data_notice")),
        )


@dataclass(frozen=True)
class Health:
    status: str
    supported_states: int
    states_loaded: int
    total_filings: int
    last_sync: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Health":
        if not isinstance(data, Mapping):
            raise ValueError("health response must be a JSON object")
        return cls(
            status=_required_text(data.get("status")),
            supported_states=int(data.get("supported_states") or 0),
            states_loaded=int(data.get("states_loaded") or 0),
            total_filings=int(data.get("total_filings") or 0),
            last_sync=_required_text(data.get("last_sync")),
        )
