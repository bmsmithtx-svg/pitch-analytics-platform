"""Metric definitions and tolerance settings for pitch-level comparisons.

Statcast fields and units follow the Baseball Savant CSV documentation
(https://baseballsavant.mlb.com/csv-docs). OBU fields refer to the cleaned
CSV described in data/README.md. A missing OBU scale indicates the field is
absent or its cross-source definition is unverified. Settings are independent
of data and availability. The tolerance defaults, bounds, and slider steps
are configurable engineering choices, without scientific threshold validation.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from math import isfinite
from numbers import Real
from types import MappingProxyType


@dataclass(frozen=True)
class MetricDefinition:
    metric_id: str
    display_name: str
    unit: str
    obu_field: str | None
    mlb_field: str
    obu_scale: float | None
    mlb_scale: float
    normalization: str
    default_tolerance: float
    min_tolerance: float
    max_tolerance: float
    slider_step: float
    default_enabled: bool = True


def _index_definitions(
    definitions: Iterable[MetricDefinition],
) -> Mapping[str, MetricDefinition]:
    indexed: dict[str, MetricDefinition] = {}
    for definition in definitions:
        if definition.metric_id in indexed:
            raise ValueError(f"Duplicate metric definition: {definition.metric_id!r}.")
        indexed[definition.metric_id] = definition
    return MappingProxyType(indexed)


METRIC_DEFINITIONS = _index_definitions((
    MetricDefinition(
        metric_id="release_height", display_name="Release height", unit="ft",
        obu_field="obu_release_height_source", mlb_field="release_pos_z",
        obu_scale=None, mlb_scale=1,
        normalization="Statcast vertical release position stays in feet. "
        "The OBU release-height unit and reference are unverified.",
        default_tolerance=0.25, min_tolerance=0, max_tolerance=2, slider_step=0.05,
    ),
    MetricDefinition(
        metric_id="induced_vertical_break", display_name="Induced vertical break", unit="in",
        obu_field="obu_induced_vertical_break_source", mlb_field="pfx_z",
        obu_scale=None, mlb_scale=12,
        normalization="Convert Statcast's signed induced movement from feet to inches. "
        "OBU induced break needs verified units and definitions. "
        "Gravity-inclusive vertical break is a separate measurement.",
        default_tolerance=3, min_tolerance=0, max_tolerance=18, slider_step=0.5,
    ),
    MetricDefinition(
        metric_id="horizontal_break", display_name="Horizontal break", unit="in",
        obu_field="obu_horizontal_break_source", mlb_field="pfx_x",
        obu_scale=None, mlb_scale=12,
        normalization="Convert Statcast feet to inches and retain the catcher's "
        "perspective and signs for both handednesses. OBU units, signs, "
        "and reference frame are unverified.",
        default_tolerance=3, min_tolerance=0, max_tolerance=18, slider_step=0.5,
    ),
    MetricDefinition(
        metric_id="release_velocity", display_name="Release velocity", unit="mph",
        obu_field="obu_release_speed_mph", mlb_field="release_speed",
        obu_scale=None, mlb_scale=1,
        normalization="Statcast velocity stays in mph. OBU mph is established, "
        "but equivalence of the release-speed measurement plane is unverified.",
        default_tolerance=3, min_tolerance=0, max_tolerance=15, slider_step=0.5,
    ),
    MetricDefinition(
        metric_id="spin_rate", display_name="Spin rate", unit="rpm",
        obu_field="obu_spin_rate_source", mlb_field="release_spin_rate",
        obu_scale=None, mlb_scale=1,
        normalization="Statcast release spin rate stays in rpm. "
        "The OBU spin-rate unit and definition are unverified.",
        default_tolerance=200, min_tolerance=0, max_tolerance=1500, slider_step=25,
    ),
    MetricDefinition(
        metric_id="release_side", display_name="Release side", unit="ft",
        obu_field="obu_release_side_source", mlb_field="release_pos_x",
        obu_scale=None, mlb_scale=1,
        normalization="Statcast horizontal release position stays in feet with its "
        "catcher-perspective signs. OBU units, signs, and reference are unverified.",
        default_tolerance=0.5, min_tolerance=0, max_tolerance=4, slider_step=0.05,
    ),
    MetricDefinition(
        metric_id="extension", display_name="Extension", unit="ft",
        obu_field=None, mlb_field="release_extension",
        obu_scale=None, mlb_scale=1,
        normalization="Statcast release extension stays in feet. "
        "The OBU export lacks an extension field.",
        default_tolerance=0.5, min_tolerance=0, max_tolerance=3, slider_step=0.1,
    ),
))


@dataclass(frozen=True)
class MetricConfig:
    """Input for one independently adjustable comparison metric."""

    metric_id: str
    tolerance: float
    enabled: bool = True


def _validated_tolerance(value: object, definition: MetricDefinition) -> float:
    message = f"Tolerance for {definition.metric_id!r} must be a finite real number."
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(message)
    try:
        tolerance = float(value)
    except OverflowError as exc:
        raise ValueError(message) from exc
    if not isfinite(tolerance):
        raise ValueError(message)
    # Check the original real value so rounding cannot conceal an out-of-range input.
    if value < definition.min_tolerance or not (value <= definition.max_tolerance):
        raise ValueError(
            f"Tolerance for {definition.metric_id!r} must be between "
            f"{definition.min_tolerance} and {definition.max_tolerance} {definition.unit}."
        )
    return tolerance


def validate_comparison_config(settings: Iterable[MetricConfig]) -> Mapping[str, MetricConfig]:
    """Overlay unique validated settings on all seven defaults in schema order.

    Tolerances use each metric's normalized unit and inclusive bounds. Slider
    increments are presentation metadata. Enabled state requires a Python bool.
    The returned mapping and its settings are immutable and independent of data.
    """
    overrides: dict[str, MetricConfig] = {}
    for setting in settings:
        if not isinstance(setting, MetricConfig):
            raise TypeError("Comparison settings must be MetricConfig objects.")
        metric_id = setting.metric_id
        if not isinstance(metric_id, str) or metric_id not in METRIC_DEFINITIONS:
            raise ValueError(f"Unsupported metric identifier: {metric_id!r}.")
        if metric_id in overrides:
            raise ValueError(f"Duplicate metric setting: {metric_id!r}.")
        if not isinstance(setting.enabled, bool):
            raise ValueError(f"Enabled state for {metric_id!r} must be a Boolean.")
        tolerance = _validated_tolerance(setting.tolerance, METRIC_DEFINITIONS[metric_id])
        overrides[metric_id] = replace(setting, tolerance=tolerance)

    config = {
        metric_id: MetricConfig(metric_id, float(definition.default_tolerance), definition.default_enabled)
        for metric_id, definition in METRIC_DEFINITIONS.items()
    }
    config.update(overrides)
    return MappingProxyType(config)


def default_comparison_config() -> Mapping[str, MetricConfig]:
    """Return a fresh configuration with all seven metrics enabled."""
    return validate_comparison_config(())
