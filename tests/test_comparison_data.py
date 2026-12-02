"""Offline comparison coverage using synthetic observations and the OBU loader."""

from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import pytest

from comparison_config import METRIC_DEFINITIONS
from comparison_data import (
    MetricAvailability,
    PitchMetric,
    aggregate_comparison_observations,
    filter_comparison_pitch_type,
    get_obu_comparison_observations,
    normalize_obu_observations,
    prepare_mlb_comparison_data,
)
from obu_data import OBUDataError


def test_obu_retains_provenance_and_withholds_unverified_measurements():
    data = pd.DataFrame({
        "pitcher_id": ["obu-one", "obu-one", "obu-one"],
        "pitcher_name": ["Test, Pitcher"] * 3,
        "pitch_type": ["Fastball", "Curveball", pd.NA],
        "tagged_pitch_type_source": ["Fastball", "Curveball", "Unknown example"],
        "auto_pitch_type_source": ["Sinker", "Slider", "ChangeUp"],
        "pitch_date": [pd.NA, "2025-10-28", "2026-02-30"],
        "obu_release_height_source": [6.1, 0, -1],
        "obu_induced_vertical_break_source": [-13, 9, None],
        "obu_vertical_break_source": [-19, -12, -8],
        "obu_horizontal_break_source": [8, -14, 0],
        "obu_release_speed_mph": [88, 76, 83],
        "obu_spin_rate_source": [2210, 2710, None],
        "obu_release_side_source": [-2.1, 1.7, 1.9],
    })
    original = data.copy(deep=True)
    rows = normalize_obu_observations(data)

    assert [row.pitch_type for row in rows] == [
        "fastball_unspecified", "curveball", "obu:unclassified",
    ]
    assert rows[2].source_pitch_type == "Unknown example"
    assert rows[0].pitcher_id == "obu-one"
    assert rows[0].pitcher_name == "Test, Pitcher"
    assert rows[0].source == "obu"
    assert all(row.handedness is None for row in rows)
    assert [(row.pitch_date, row.season) for row in rows] == [
        (None, None), (date(2025, 10, 28), 2025), (None, None),
    ]
    for row in rows:
        assert tuple(row.metrics) == tuple(METRIC_DEFINITIONS)
        for metric_id, result in row.metrics.items():
            expected = (MetricAvailability.SOURCE_UNAVAILABLE if metric_id == "extension"
                        else MetricAvailability.INCOMPATIBLE)
            assert result == PitchMetric(None, 0, expected)
    pd.testing.assert_frame_equal(data, original)


def test_mlb_normalizes_verified_units_and_retains_catcher_perspective():
    data = pd.DataFrame({
        "pitcher": [123, 123, 456],
        "player_name": ["Event participant"] * 3,
        "pitch_type": ["FF", "FF", "SI"],
        "p_throws": ["l", " R ", "unknown"],
        "game_date": [pd.Timestamp("2025-05-16"), pd.NaT, pd.NaT],
        "game_year": [2020, "2026", True],
        "release_pos_z": [5.75, 6.25, 6.0],
        "pfx_z": [1.5, -0.25, 0],
        "pfx_x": [-0.75, -0.75, 0],
        "release_speed": ["94.5", "95", None],
        "release_spin_rate": [2250, 2450, 0],
        "release_pos_x": [-1.75, 1.25, 0],
        "release_extension": [6.75, 6.4, 6.0],
        "plate_z": [2.5, 3.0, 4.0],
    })
    original = data.copy(deep=True)
    left, right, third = prepare_mlb_comparison_data(data, pitcher_names={123: "Verified name"})

    assert left.pitcher_id == "123"
    assert left.pitcher_name == right.pitcher_name == "Verified name"
    assert third.pitcher_name is None
    assert left.source == "mlb"
    assert left.pitch_type == "four_seam_fastball"
    assert left.source_pitch_type == "FF"
    assert third.pitch_type == "sinker"
    assert (left.handedness, right.handedness, third.handedness) == ("L", "R", None)
    assert (left.pitch_date, left.season) == (date(2025, 5, 16), 2025)
    assert (right.pitch_date, right.season) == (None, 2026)
    assert (third.pitch_date, third.season) == (None, None)
    expected = {
        "release_height": 5.75, "induced_vertical_break": 18.0,
        "horizontal_break": -9.0, "release_velocity": 94.5,
        "spin_rate": 2250.0, "release_side": -1.75, "extension": 6.75,
    }
    assert left.metrics == {
        metric_id: PitchMetric(value, 1, MetricAvailability.AVAILABLE)
        for metric_id, value in expected.items()
    }
    assert right.metrics["horizontal_break"].value == -9.0
    assert right.metrics["induced_vertical_break"].value == -3.0
    for metric_id in ("horizontal_break", "induced_vertical_break", "spin_rate", "release_side"):
        assert third.metrics[metric_id] == PitchMetric(0.0, 1, MetricAvailability.AVAILABLE)
    pd.testing.assert_frame_equal(data, original)


@pytest.mark.parametrize("invalid", [None, pd.NA, " ", "bad", complex(1, 2), True,
                                     np.bool_(False), float("nan"), float("inf"), "-inf"])
def test_mlb_invalid_or_missing_values_remain_missing(invalid):
    row = {definition.mlb_field: invalid for definition in METRIC_DEFINITIONS.values()}
    observation, = prepare_mlb_comparison_data(pd.DataFrame([{**row, "pitcher": 123}]))
    assert all(result == PitchMetric(None, 0, MetricAvailability.MISSING)
               for result in observation.metrics.values())


def test_mlb_rejects_invalid_domains_and_overflow_without_using_fallback_fields():
    observation, = prepare_mlb_comparison_data(pd.DataFrame([{
        "pitcher": 123, "release_pos_z": -6, "release_speed": 0,
        "release_spin_rate": -1, "release_extension": -2, "pfx_x": 1e308,
        "vertical_drop": 25, "plate_z": 4, "effective_speed": 90, "release_pos_y": 55,
    }]))
    assert all(result == PitchMetric(None, 0, MetricAvailability.MISSING)
               for result in observation.metrics.values())


def test_administrative_events_are_omitted_but_unknown_and_unclassified_pitches_count():
    data = pd.DataFrame({
        "pitcher": [123] * 8,
        "pitch_type": ["AB", "as", " NP ", "IN", "PO", "UN", None, "unlisted"],
    })
    rows = prepare_mlb_comparison_data(data)
    assert [row.pitch_type for row in rows] == [
        "intentional_ball", "pitchout", "mlb:unknown:un", "mlb:unclassified", "mlb:unknown:unlisted",
    ]
    aggregates = aggregate_comparison_observations(rows)
    assert sum(row.total_pitch_count for row in aggregates) == 5


def test_aggregation_independent_denominators_identity_metadata_and_order():
    obu = normalize_obu_observations(pd.DataFrame({
        "pitcher_id": ["123"], "pitcher_name": ["OBU fixture"], "pitch_type": ["Slider"],
    }))
    mlb = prepare_mlb_comparison_data(pd.DataFrame({
        "pitcher": [123, 456, 123, 123, 123],
        "pitch_type": ["SL", "SL", "FF", "SL", "SL"],
        "game_date": ["2025-07-04", None, None, "2026-04-05", None],
        "p_throws": ["L", None, "R", "R", None],
        "release_speed": [88, 86, 98, None, 90],
        "pfx_x": [None, 0, -1.5, 0, 0.5],
        "pfx_z": [-0.25, None, 1.5, None, None],
    }), pitcher_names={123: "MLB fixture"})
    rows = obu + mlb
    aggregates = aggregate_comparison_observations(rows)
    assert aggregates == aggregate_comparison_observations(reversed(rows))
    assert [(a.source, a.pitcher_id, a.pitch_type) for a in aggregates] == [
        ("mlb", "123", "four_seam_fastball"), ("mlb", "123", "slider"),
        ("mlb", "456", "slider"), ("obu", "123", "slider"),
    ]
    match = aggregates[1]
    assert match.pitcher_name == "MLB fixture"
    assert match.throwing_hands == ("L", "R")
    assert match.first_pitch_date == date(2025, 7, 4)
    assert match.last_pitch_date == date(2026, 4, 5)
    assert match.seasons == (2025, 2026)
    assert match.total_pitch_count == 3
    assert match.metrics["release_velocity"] == PitchMetric(89.0, 2, MetricAvailability.AVAILABLE)
    assert match.metrics["horizontal_break"] == PitchMetric(3.0, 2, MetricAvailability.AVAILABLE)
    assert match.metrics["induced_vertical_break"] == PitchMetric(-3.0, 1, MetricAvailability.AVAILABLE)
    assert match.metrics["release_height"] == PitchMetric(None, 0, MetricAvailability.MISSING)
    assert aggregates[3].metrics["release_height"].availability == MetricAvailability.INCOMPATIBLE
    assert aggregates[3].metrics["extension"].availability == MetricAvailability.SOURCE_UNAVAILABLE
    assert filter_comparison_pitch_type(rows, "slider") == (obu[0], mlb[0], mlb[1], mlb[3], mlb[4])
    assert filter_comparison_pitch_type(rows, "sweeper") == ()


def test_aggregate_uses_full_samples_and_excludes_nonfinite_values_even_after_normalization():
    one, = prepare_mlb_comparison_data(pd.DataFrame([{
        "pitcher": 123, "pitch_type": "SL", "release_speed": 1e308,
    }]))
    another = replace(one, pitcher_id="456", pitcher_name="Example")
    nonfinite = replace(another, pitcher_name="Conflicting example", metrics={
        **another.metrics, "release_velocity": PitchMetric(float("inf"), 1, MetricAvailability.AVAILABLE),
    })
    first, second = aggregate_comparison_observations([one] * 5 + [another] * 499 + [nonfinite])
    assert (first.total_pitch_count, second.total_pitch_count) == (5, 500)
    assert first.metrics["release_velocity"] == PitchMetric(1e308, 5, MetricAvailability.AVAILABLE)
    assert second.metrics["release_velocity"] == PitchMetric(1e308, 499, MetricAvailability.AVAILABLE)
    assert second.pitcher_name is None


@pytest.mark.parametrize("adapter,identity", [(normalize_obu_observations, "pitcher_id"),
                                              (prepare_mlb_comparison_data, "pitcher")])
def test_empty_input_and_invalid_identity_failures(adapter, identity):
    assert adapter(pd.DataFrame()) == ()
    assert adapter(pd.DataFrame(columns=[identity])) == ()
    assert aggregate_comparison_observations(()) == ()
    with pytest.raises(TypeError, match="DataFrame"):
        adapter([])
    with pytest.raises(ValueError, match="require"):
        adapter(pd.DataFrame({"unknown": [1]}))
    with pytest.raises(ValueError, match="unique"):
        adapter(pd.DataFrame([[1, 1]], columns=[identity, identity]))
    for invalid in (None, " ", True):
        with pytest.raises(ValueError, match="identity|pitcher_id|MLBAM"):
            adapter(pd.DataFrame({identity: [invalid]}))


def test_obu_retrieval_reuses_existing_loader_and_exact_identity(monkeypatch, tmp_path):
    path = tmp_path / "cleaned.csv"
    data = pd.DataFrame({
        "pitcher_id": ["obu-one", "obu-two", "obu-one"],
        "pitcher_name": ["Pitcher one", "Pitcher two", "Pitcher one"],
        "pitch_type": ["Slider", "Fastball", "Cutter"],
    })

    def load(requested_path):
        assert requested_path == path
        return data, "synthetic-digest"

    monkeypatch.setattr("obu_analytics.load_obu_dataset", load)
    observations = get_obu_comparison_observations("obu-one", path=path)
    assert [row.pitch_type for row in observations] == ["slider", "cutter"]
    assert all(row.pitcher_id == "obu-one" for row in observations)
    with pytest.raises(OBUDataError, match="selected pitcher"):
        get_obu_comparison_observations("OBU-ONE", path=path)
