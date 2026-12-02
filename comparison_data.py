"""Normalize and summarize supplied pitch observations for PAP comparisons.

Sources: PAP's cleaned OBU export and Baseball Savant Statcast pitcher rows.
See COMPARISON_DATA.md for field definitions, provenance and compatibility.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from math import isfinite
from numbers import Integral
from pathlib import Path
from statistics import mean
from typing import Literal

import pandas as pd

from comparison_config import METRIC_DEFINITIONS
from comparison_pitch_types import MLB_NON_PITCH_CODES, normalize_pitch_classification
from pitch_arsenal import _finite_measurement
from pitcher_search import SearchValidationError, validate_player_id

DataSource = Literal["obu", "mlb"]
Handedness = Literal["L", "R"]


class MetricAvailability(StrEnum):
    AVAILABLE = "available"
    MISSING = "missing"
    INCOMPATIBLE = "incompatible"
    SOURCE_UNAVAILABLE = "source_unavailable"


@dataclass(frozen=True)
class PitchMetric:
    value: float | None
    valid_count: int
    availability: MetricAvailability


@dataclass(frozen=True)
class PitchObservation:
    """One supplied pitch, with 0 or 1 valid observation for each metric."""

    source: DataSource
    pitcher_id: str
    pitcher_name: str | None
    pitch_type: str
    source_pitch_type: str | None
    handedness: Handedness | None
    pitch_date: date | None
    season: int | None
    metrics: Mapping[str, PitchMetric]


@dataclass(frozen=True)
class PitchTypeAggregate:
    """One source/pitcher/classification group over the supplied observations."""

    source: DataSource
    pitcher_id: str
    pitcher_name: str | None
    pitch_type: str
    throwing_hands: tuple[Handedness, ...]
    first_pitch_date: date | None
    last_pitch_date: date | None
    seasons: tuple[int, ...]
    total_pitch_count: int
    metrics: Mapping[str, PitchMetric]


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def _date(value: object) -> date | None:
    if value is pd.NaT:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            result = date.fromisoformat(value)
        except ValueError:
            return None
        return result if result.isoformat() == value else None
    return None


def _season(value: object) -> int | None:
    number = _finite_measurement(value)
    return int(number) if number.is_integer() and 1 <= number <= 9999 else None


def _rows(data: pd.DataFrame, identity_column: str) -> Iterable[dict[str, object]]:
    if not isinstance(data, pd.DataFrame):
        raise TypeError("Comparison observations must be a DataFrame.")
    if not data.columns.is_unique:
        raise ValueError("Comparison observations must have unique column names.")
    if len(data.index) and identity_column not in data:
        raise ValueError(f"Comparison observations require {identity_column}.")
    return (dict(zip(data.columns, cells)) for cells in data.itertuples(index=False, name=None))


def _normalize_metrics(row: Mapping[str, object], source: DataSource) -> dict[str, PitchMetric]:
    metrics: dict[str, PitchMetric] = {}
    for metric_id, definition in METRIC_DEFINITIONS.items():
        field, scale = (
            (definition.obu_field, definition.obu_scale) if source == "obu"
            else (definition.mlb_field, definition.mlb_scale)
        )
        if field is None:
            metrics[metric_id] = PitchMetric(None, 0, MetricAvailability.SOURCE_UNAVAILABLE)
            continue
        if scale is None:
            metrics[metric_id] = PitchMetric(None, 0, MetricAvailability.INCOMPATIBLE)
            continue

        value = _finite_measurement(row.get(field)) * scale
        # Speed is positive. Height, spin and extension are nonnegative; the
        # two lateral coordinates and IVB retain genuine negative/zero values.
        if (not isfinite(value)
                or (metric_id == "release_velocity" and value <= 0)
                or (metric_id in {"release_height", "spin_rate", "extension"} and value < 0)):
            metrics[metric_id] = PitchMetric(None, 0, MetricAvailability.MISSING)
        else:
            metrics[metric_id] = PitchMetric(value, 1, MetricAvailability.AVAILABLE)
    return metrics


def normalize_obu_observations(data: pd.DataFrame) -> tuple[PitchObservation, ...]:
    """Project cleaned OBU rows without changing measurements or inferring metadata.

    The cleaned tagged classification is authoritative. Handedness and extension
    are absent. Pitch dates are present only when reviewed metadata was supplied.
    Existing OBU measurements lack verified comparison definitions and are excluded
    from the normalized metrics; the input retains every original measurement.
    """
    observations = []
    for row in _rows(data, "pitcher_id"):
        pitcher_id = _text(row["pitcher_id"])
        if pitcher_id is None:
            raise ValueError("An OBU observation has no usable pitcher_id.")
        pitch_date = _date(row.get("pitch_date"))
        observations.append(PitchObservation(
            "obu", pitcher_id, _text(row.get("pitcher_name")),
            normalize_pitch_classification("obu", row.get("pitch_type")),
            _text(row.get("tagged_pitch_type_source")), None, pitch_date,
            pitch_date.year if pitch_date else None, _normalize_metrics(row, "obu"),
        ))
    return tuple(observations)


def prepare_mlb_comparison_data(
    data: pd.DataFrame, *, pitcher_names: Mapping[int, str] | None = None,
) -> tuple[PitchObservation, ...]:
    """Normalize supplied Savant pitcher observations without retrieval or mutation.

    Optionally supply names keyed by verified MLBAM ID. Savant's event search
    `player_name` may refer to a different participant; absent verified names stay
    missing. `p_throws` is metadata, never a sign transform. Seasons use the game
    date if available, otherwise `game_year`. Explicit administrative no-pitch
    codes are excluded; unclassified or unmeasured pitches still count.
    """
    names = pitcher_names if pitcher_names is not None else {}
    observations = []
    for row in _rows(data, "pitcher"):
        pitch_code = _text(row.get("pitch_type"))
        if pitch_code and pitch_code.upper() in MLB_NON_PITCH_CODES:
            continue
        identifier = row["pitcher"]
        if isinstance(identifier, Integral) and not isinstance(identifier, bool):
            identifier = int(identifier)
        try:
            pitcher_id = validate_player_id(identifier)
        except SearchValidationError as exc:
            raise ValueError("An MLB observation has no usable pitcher MLBAM ID.") from exc
        pitch_date = _date(row.get("game_date"))
        throwing_hand = (_text(row.get("p_throws")) or "").upper()
        hand: Handedness | None = None
        if throwing_hand == "L":
            hand = "L"
        elif throwing_hand == "R":
            hand = "R"
        observations.append(PitchObservation(
            "mlb", str(pitcher_id), _text(names.get(pitcher_id)),
            normalize_pitch_classification("mlb", pitch_code), pitch_code, hand, pitch_date,
            pitch_date.year if pitch_date else _season(row.get("game_year")),
            _normalize_metrics(row, "mlb"),
        ))
    return tuple(observations)


def get_obu_comparison_observations(
    pitcher_id: str, *, path: Path | None = None,
) -> tuple[PitchObservation, ...]:
    """Load one exact OBU identity through the existing validated local CSV cache."""
    from obu_analytics import DATA_PATH, filter_pitcher, load_obu_dataset

    data, _ = load_obu_dataset(DATA_PATH if path is None else path)
    return normalize_obu_observations(filter_pitcher(data, pitcher_id))


def filter_comparison_pitch_type(
    observations: Iterable[PitchObservation], pitch_type: str,
) -> tuple[PitchObservation, ...]:
    """Select a single exact canonical type, retaining source order."""
    return tuple(row for row in observations if row.pitch_type == pitch_type)


def _summarize_metric(readings: Iterable[PitchMetric]) -> PitchMetric:
    values: list[float] = []
    statuses = set()
    for reading in readings:
        statuses.add(reading.availability)
        if (reading.availability == MetricAvailability.AVAILABLE
                and reading.value is not None and isfinite(reading.value)):
            values.append(reading.value)
    if values:
        return PitchMetric(mean(values), len(values), MetricAvailability.AVAILABLE)
    for status in (MetricAvailability.INCOMPATIBLE, MetricAvailability.SOURCE_UNAVAILABLE):
        if status in statuses:
            return PitchMetric(None, 0, status)
    return PitchMetric(None, 0, MetricAvailability.MISSING)


def aggregate_comparison_observations(
    observations: Iterable[PitchObservation],
) -> tuple[PitchTypeAggregate, ...]:
    """Compute unrounded arithmetic means, using each metric's valid count.

    Each normalized pitch counts once toward the group total, including missing
    and unclassified observations. Groups sort by source, pitcher ID and class.
    All supplied dates/seasons are pooled; there is no deduplication, date or
    game-type filter, weighting, or minimum sample size. Conflicting names yield
    missing group names rather than selecting an alias from the input order.
    """
    groups: dict[tuple[DataSource, str, str], list[PitchObservation]] = defaultdict(list)
    for row in observations:
        groups[row.source, row.pitcher_id, row.pitch_type].append(row)

    aggregates = []
    for (source, pitcher_id, pitch_type), rows in sorted(groups.items()):
        names = {row.pitcher_name for row in rows if row.pitcher_name is not None}
        dates = [row.pitch_date for row in rows if row.pitch_date is not None]
        aggregates.append(PitchTypeAggregate(
            source, pitcher_id, next(iter(names)) if len(names) == 1 else None, pitch_type,
            tuple(sorted({row.handedness for row in rows if row.handedness is not None})),
            min(dates, default=None), max(dates, default=None),
            tuple(sorted({row.season for row in rows if row.season is not None})), len(rows),
            {metric_id: _summarize_metric(row.metrics[metric_id] for row in rows)
             for metric_id in METRIC_DEFINITIONS},
        ))
    return tuple(aggregates)
