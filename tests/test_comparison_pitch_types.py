import pandas as pd
import pytest

from comparison_pitch_types import MLB_NON_PITCH_CODES, normalize_pitch_classification


@pytest.mark.parametrize("obu,mlb,expected", [
    (" SINKER ", " si ", "sinker"),
    ("Cutter", "FC", "cutter"),
    ("Changeup", "CH", "changeup"),
    ("Splitter", "FS", "splitter"),
    ("Slider", "SL", "slider"),
    ("Curveball", "CU", "curveball"),
])
def test_shared_pitch_classifications(obu, mlb, expected):
    assert normalize_pitch_classification("obu", obu) == expected
    assert normalize_pitch_classification("mlb", mlb) == expected


def test_fastball_keys_keep_generic_and_specific_classifications_distinct():
    keys = [normalize_pitch_classification("obu", "Fastball")]
    keys.extend(normalize_pitch_classification("mlb", code) for code in ("FA", "FF", "FT", "SI"))
    assert keys == ["fastball_unspecified", "mlb:fastball_unspecified", "four_seam_fastball",
                    "two_seam_fastball", "sinker"]


@pytest.mark.parametrize("code,expected", [
    ("ST", "sweeper"), ("SV", "slurve"), ("KC", "knuckle_curve"), ("CS", "slow_curve"),
    ("KN", "knuckleball"), ("SC", "screwball"), ("GY", "gyroball"), ("EP", "eephus"),
    ("FO", "forkball"), ("IN", "intentional_ball"), ("PO", "pitchout"),
])
def test_other_mlb_codes_keep_distinct_classifications(code, expected):
    assert normalize_pitch_classification("mlb", code) == expected


def test_mlb_administrative_events_have_distinct_non_pitch_keys():
    assert MLB_NON_PITCH_CODES == {"AB", "AS", "NP"}
    assert normalize_pitch_classification("mlb", "AB") == "mlb:non_pitch:automatic_ball"
    assert normalize_pitch_classification("mlb", "AS") == "mlb:non_pitch:automatic_strike"
    assert normalize_pitch_classification("mlb", "NP") == "mlb:non_pitch:no_pitch"


@pytest.mark.parametrize("value", [None, pd.NA, float("nan"), "", " \t ", True, 4, ["FF"]])
def test_missing_or_malformed_classifications_stay_unclassified(value):
    assert normalize_pitch_classification("obu", value) == "obu:unclassified"
    assert normalize_pitch_classification("mlb", value) == "mlb:unclassified"


def test_unknown_labels_keep_source_and_do_not_infer_other_classifications():
    assert normalize_pitch_classification("obu", "FF") == "obu:unknown:ff"
    assert normalize_pitch_classification("obu", " Unknown ") == "obu:unknown:unknown"
    assert normalize_pitch_classification("obu", "Other") == "obu:unknown:other"
    assert normalize_pitch_classification("mlb", " OTHER ") == "mlb:unknown:other"
    assert normalize_pitch_classification("mlb", "UN") == "mlb:unknown:un"
    assert normalize_pitch_classification("mlb", "CU/KC") == "mlb:unknown:cu/kc"


def test_rejects_unsupported_classification_source():
    with pytest.raises(ValueError, match="Unsupported pitch classification source"):
        normalize_pitch_classification("alternate", "FF")
