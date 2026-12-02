"""Offline validation of the seven-metric comparison settings."""

from dataclasses import FrozenInstanceError, replace
from fractions import Fraction

import numpy as np
import pytest

from comparison_config import (
    METRIC_DEFINITIONS,
    MetricConfig,
    _index_definitions,
    default_comparison_config,
    validate_comparison_config,
)


def test_all_seven_metrics_are_enabled_with_their_own_defaults():
    config = default_comparison_config()
    assert tuple(config) == tuple(METRIC_DEFINITIONS) == (
        "release_height", "induced_vertical_break", "horizontal_break",
        "release_velocity", "spin_rate", "release_side", "extension",
    )
    for metric_id, definition in METRIC_DEFINITIONS.items():
        assert config[metric_id] == MetricConfig(metric_id, definition.default_tolerance)
        assert definition.default_enabled is True
        assert 0 <= definition.min_tolerance < definition.max_tolerance
        assert definition.min_tolerance <= definition.default_tolerance <= definition.max_tolerance
        assert 0 < definition.slider_step <= definition.max_tolerance - definition.min_tolerance
        assert definition.unit in {"ft", "in", "mph", "rpm"}


def test_metrics_can_be_disabled_and_adjusted_independently():
    original = default_comparison_config()
    changes = [
        replace(original["horizontal_break"], enabled=False),
        replace(original["release_height"], tolerance=0.37),
    ]
    updated = validate_comparison_config(reversed(changes))

    assert tuple(updated) == tuple(original)
    assert updated["horizontal_break"] == changes[0]
    assert updated["release_height"] == changes[1]
    assert all(setting.enabled for metric_id, setting in updated.items() if metric_id != "horizontal_break")
    assert updated["induced_vertical_break"] == original["induced_vertical_break"]
    assert original == default_comparison_config()
    assert updated == validate_comparison_config(updated.values())


def test_configs_and_definitions_are_immutable():
    metric_id = "release_height"
    config = default_comparison_config()
    assert config is not default_comparison_config()
    with pytest.raises(TypeError):
        config[metric_id] = MetricConfig(metric_id, 1, False)
    with pytest.raises(FrozenInstanceError):
        config[metric_id].tolerance = 1
    with pytest.raises(TypeError):
        METRIC_DEFINITIONS[metric_id] = METRIC_DEFINITIONS["release_side"]
    with pytest.raises(FrozenInstanceError):
        METRIC_DEFINITIONS[metric_id].default_enabled = False


@pytest.mark.parametrize("metric_id", tuple(METRIC_DEFINITIONS))
def test_tolerance_bounds_are_inclusive_and_specific_to_the_metric(metric_id):
    definition = METRIC_DEFINITIONS[metric_id]
    for bound in (definition.min_tolerance, definition.max_tolerance):
        setting = validate_comparison_config([MetricConfig(metric_id, bound)])[metric_id]
        assert setting.tolerance == bound
        assert isinstance(setting.tolerance, float)
    with pytest.raises(ValueError, match="must be between"):
        validate_comparison_config([MetricConfig(metric_id, definition.max_tolerance + 0.01)])


@pytest.mark.parametrize("value", [-1, Fraction(-1, 10**400), Fraction(2) + Fraction(1, 10**400)])
def test_out_of_range_tolerance_does_not_round_into_range(value):
    with pytest.raises(ValueError, match="must be between"):
        validate_comparison_config([MetricConfig("release_height", value)])


@pytest.mark.parametrize("value", [
    float("nan"), float("inf"), float("-inf"), True, False, np.bool_(True),
    1 + 2j, None, "0.5", 10**400,
])
def test_tolerance_requires_a_finite_non_boolean_real_value(value):
    with pytest.raises(ValueError, match="finite real number"):
        validate_comparison_config([MetricConfig("release_height", value)])


def test_numpy_real_tolerance_is_normalized_to_python_float():
    config = validate_comparison_config([MetricConfig("release_height", np.float32(0.5))])
    assert type(config["release_height"].tolerance) is float
    assert config["release_height"].tolerance == 0.5


@pytest.mark.parametrize("value", [1, 0, None, "false", np.bool_(False)])
def test_enabled_state_requires_a_python_boolean(value):
    with pytest.raises(ValueError, match="Enabled state"):
        validate_comparison_config([MetricConfig("release_height", 1, enabled=value)])


@pytest.mark.parametrize("metric_id", ["vertical_break", "", None, 1, []])
def test_unsupported_metric_identifiers_are_rejected(metric_id):
    with pytest.raises(ValueError, match="Unsupported metric identifier"):
        validate_comparison_config([MetricConfig(metric_id, 1)])


def test_duplicate_definitions_and_settings_are_rejected():
    metric_id = "release_height"
    definition = METRIC_DEFINITIONS[metric_id]
    with pytest.raises(ValueError, match="Duplicate metric definition"):
        _index_definitions([definition, definition])
    with pytest.raises(ValueError, match="Duplicate metric setting"):
        validate_comparison_config([MetricConfig(metric_id, 1), MetricConfig(metric_id, 0.5, False)])


def test_settings_require_explicit_metric_config_objects():
    with pytest.raises(TypeError, match="MetricConfig objects"):
        validate_comparison_config([{"metric_id": "release_height", "tolerance": 1}])
