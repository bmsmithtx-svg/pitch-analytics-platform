"""Canonical pitch classifications for comparison datasets.

OBU classifications use the existing cleaned tagged-pitch vocabulary. The MLB
codes are documented at https://statsapi.mlb.com/api/v1/pitchTypes, with the
current tracked repertoire described at
https://www.mlb.com/news/mlb-pitch-arsenals-are-bigger-than-ever-in-2025.
"""

from typing import Literal

from obu_data import PITCH_TYPES

_MLB_PITCH_TYPES = {
    "FA": "mlb:fastball_unspecified",
    "FF": "four_seam_fastball",
    "FT": "two_seam_fastball",
    "SI": "sinker",
    "FC": "cutter",
    "CH": "changeup",
    "FS": "splitter",
    "FO": "forkball",
    "SL": "slider",
    "ST": "sweeper",
    "SV": "slurve",
    "CU": "curveball",
    "KC": "knuckle_curve",
    "CS": "slow_curve",
    "SC": "screwball",
    "GY": "gyroball",
    "KN": "knuckleball",
    "EP": "eephus",
    "IN": "intentional_ball",
    "PO": "pitchout",
}

_MLB_NON_PITCH_TYPES = {
    "AB": "mlb:non_pitch:automatic_ball",
    "AS": "mlb:non_pitch:automatic_strike",
    "NP": "mlb:non_pitch:no_pitch",
}
MLB_NON_PITCH_CODES = frozenset(_MLB_NON_PITCH_TYPES)


def normalize_pitch_classification(source: Literal["obu", "mlb"], value: object) -> str:
    """Map a cleaned OBU label or Statcast code to an exact grouping key.

    Only Sinker, Cutter, Changeup, Splitter, Slider and Curveball share a key
    between the sources. Generic fastball classifications have distinct keys
    from each other and from any specifically identified fastball. No pitch
    characteristics or auto-classifications are used to infer a subtype.

    A blank or non-text classification is source-scoped as unclassified.
    Unrecognized source labels, including MLB `UN`, are source-scoped as
    unknown and remain distinguishable by their trimmed, case-folded label.
    MLB administrative codes receive distinct keys for inspection by callers;
    the MLB comparison adapter excludes these events from pitch samples.
    """
    if source not in ("obu", "mlb"):
        raise ValueError(f"Unsupported pitch classification source: {source!r}")
    if not isinstance(value, str) or not (label := value.strip()):
        return f"{source}:unclassified"

    if source == "obu":
        classified = PITCH_TYPES.get(label.casefold())
        if classified == "Fastball":
            return "fastball_unspecified"
        if classified is not None:
            return classified.casefold()
    else:
        code = label.upper()
        if code in _MLB_PITCH_TYPES:
            return _MLB_PITCH_TYPES[code]
        if code in _MLB_NON_PITCH_TYPES:
            return _MLB_NON_PITCH_TYPES[code]

    return f"{source}:unknown:{label.casefold()}"
