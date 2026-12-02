# Milestone 4.1 — MLB comparison data foundation

PAP represents cleaned OBU observations and caller-supplied Baseball Savant
Statcast rows in one comparison schema. The backend keeps pitcher identity,
classification, measurement coverage, and date or season metadata. It summarizes
each pitch type independently. Release height, induced vertical break, and
horizontal break are the priority measurements. Velocity, spin rate, release
side, and extension are provisional choices based on the candidate source fields
and the Statcast schema. The repository had no approved Phase 4 definition for
the remaining four metrics.

## Backend interfaces

| Function or module | Responsibility |
| --- | --- |
| `comparison_data.get_obu_comparison_observations(pitcher_id, path=...)` | Load the cleaned local CSV through the existing content-keyed cache and schema/provenance checks. Select one exact OBU ID and normalize its rows. The default path is the checked-in CSV. |
| `comparison_data.normalize_obu_observations(data)` | Normalize a supplied cleaned OBU DataFrame. |
| `comparison_data.prepare_mlb_comparison_data(data, pitcher_names=...)` | Normalize a supplied Statcast pitcher DataFrame. Optionally attach verified names keyed by integer MLBAM ID. |
| `comparison_pitch_types.normalize_pitch_classification(source, value)` | Produce a canonical grouping key from a cleaned OBU label or MLB pitch code. |
| `comparison_data.filter_comparison_pitch_type(observations, pitch_type)` | Filter by one exact canonical key and retain input order. |
| `comparison_data.aggregate_comparison_observations(observations)` | Return summaries by source, pitcher ID, and canonical pitch type. |
| `comparison_config` | Define the metric registry, produce default settings, and validate overrides independently of Streamlit and pitch data. |

Normalization creates `PitchObservation` records with the source (`obu` or
`mlb`), a string pitcher ID, optional name, canonical class, original tagged
label or MLB code when supplied, optional throwing hand, optional calendar date
and season, and seven metric readings. OBU IDs and names come from the cleaned
export. MLB IDs reuse PAP's MLBAM validator. Use independently resolved names
for MLB rows because Savant's event-oriented `player_name` can identify a
different participant. MLB `p_throws` is retained when it is `L` or `R`. The
cleaned OBU export lacks throwing hand. Dates come from OBU `pitch_date` or MLB
`game_date` when usable. The date's year is used as the season, with MLB
`game_year` available as a fallback. OBU `pitch_date` reflects reviewed file
metadata when populated and is missing in the checked-in dataset. PAP never
derives dates from export filenames. [OBU data dictionary](data/README.md) ·
[Savant CSV dictionary](https://baseballsavant.mlb.com/csv-docs)

Both adapters preserve the input DataFrame and its measurements. Empty adapter
inputs return an empty result. Duplicate columns and unusable required pitcher
IDs are input errors. The local OBU loader also rejects empty or invalid source
files and reports a pitcher ID with no matching observations. The MLB adapter
works offline and accepts optional measurements. The existing retrieval service
owns network requests, input validation, cache behavior, and the inclusive
30-day limit for an individual pitcher request. The comparison module can
process rows acquired through that service without extending its limits.

## Metric definitions and defaults

All seven settings default to enabled. Tolerances, inclusive bounds, and future
slider increments are configurable engineering defaults. They have no
statistical validation as similarity thresholds. Increments describe future
controls. Backend validation accepts any finite real tolerance within bounds.
`validate_comparison_config` overlays unique `MetricConfig` entries on the
defaults and returns an immutable mapping. It rejects unsupported or repeated
metric identifiers, negative or out-of-range tolerances, nonfinite values,
Boolean tolerances, and enabled values other than Python Booleans. The metric
registry also rejects duplicate definitions. Settings never change data or
availability.

| Metric and identifier | Cleaned OBU field (export field) | MLB field | Unit | Default | Bounds | Step | Enabled | OBU compatibility |
| --- | --- | --- | --- | ---: | --- | ---: | --- | --- |
| Release height (`release_height`) | `obu_release_height_source` (`RelHeight`) | `release_pos_z` | ft | 0.25 | 0–2 | 0.05 | Yes | Incompatible pending unit and coordinate/reference verification |
| Induced vertical break (`induced_vertical_break`) | `obu_induced_vertical_break_source` (`InducedVertBreak`) | `pfx_z` | in | 3 | 0–18 | 0.5 | Yes | Incompatible pending unit, sign, and movement-baseline verification |
| Horizontal break (`horizontal_break`) | `obu_horizontal_break_source` (`HorzBreak`) | `pfx_x` | in | 3 | 0–18 | 0.5 | Yes | Incompatible pending unit, sign, perspective, and movement-baseline verification |
| Release velocity (`release_velocity`) | `obu_release_speed_mph` (`RelSpeed`) | `release_speed` | mph | 3 | 0–15 | 0.5 | Yes | Incompatible pending measurement-plane verification. OBU mph corroborated |
| Spin rate (`spin_rate`) | `obu_spin_rate_source` (`SpinRate`) | `release_spin_rate` | rpm | 200 | 0–1,500 | 25 | Yes | Incompatible pending unit and total release-spin definition verification |
| Release side (`release_side`) | `obu_release_side_source` (`RelSide`) | `release_pos_x` | ft | 0.5 | 0–4 | 0.05 | Yes | Incompatible pending unit, sign, perspective, and coordinate-origin verification |
| Extension (`extension`) | Absent | `release_extension` | ft | 0.5 | 0–3 | 0.1 | Yes | Source unavailable |

### Statcast measurements

- Release height and release side are the vertical and horizontal ball
  positions at release. Both stay in feet, preserving catcher's-view horizontal
  signs. Extension is the distance in front of the pitching rubber at release
  in feet. Spin rate is total revolutions per minute at release. Release
  velocity stays in mph. Savant reports out-of-hand readings from 2017 onward
  and adjusts the older PITCHf/x velocities to approximately that point.
  The adapter uses `release_spin_rate` and `p_throws`, the column names in
  pybaseball's published CSV schema example.
  [Savant CSV dictionary](https://baseballsavant.mlb.com/csv-docs) ·
  [MLB Statcast glossary](https://www.mlb.com/glossary/statcast) ·
  [pybaseball CSV column example](https://github.com/jldbc/pybaseball#statcast-pull-advanced-metrics-from-major-league-baseballs-statcast-system)
- Signed `pfx_x × 12` and `pfx_z × 12` convert movement in feet to inches and
  reuse PAP's existing Statcast convention. The horizontal coordinate is from
  the catcher's view, with positive toward the catcher's right. The adapter
  keeps these signs for both hands. Positive IVB indicates induced rise relative
  to the gravity-only reference. Negative IVB indicates induced drop. The
  adapter uses the published CSV movements directly. The CSV glossary leaves
  their full calculation and flight interval unspecified. Equivalence with
  leaderboard movement measures remains unverified.
  [Savant CSV dictionary](https://baseballsavant.mlb.com/csv-docs) ·
  [MLB IVB definition](https://www.mlb.com/glossary/statcast/induced-vertical-break) ·
  [Statcast coordinate conventions](https://baseball.physics.illinois.edu/trackman/SpinAxis.pdf)
- Statcast's tracking technology changed from TrackMan radar to Hawk-Eye
  cameras in 2020. Release and movement values are processed as supplied. The
  documented 2026 plate-location reference change concerns `plate_x` and
  `plate_z`. The comparison schema uses release and movement fields. Any
  cross-system comparability assessment should account for the tracking era and
  reference definitions.
  [MLB pitch-tracking glossary](https://www.mlb.com/glossary/miscellaneous/pitch-tracking-era) ·
  [Savant CSV dictionary](https://baseballsavant.mlb.com/csv-docs)

### OBU measurement verification

The cleaned export preserves the six candidate source fields. The archived
reports corroborate velocity in mph and label their movement charts from the
pitcher's view and location charts from the catcher's view. The export's tracking
vendor, release measurement plane, coordinate signs, and movement definition
remain unverified. Six OBU metrics therefore carry
`incompatible` in the comparison schema. The existing OBU dashboard can still
report its descriptive metrics in their documented source units.
[OBU data dictionary](data/README.md)

TrackMan's official glossary gives useful definitions for similarly named
fields. It allows imperial and metric output, distinguishes `VertBreak` with
gravity from `InducedVertBreak` relative to a gravity-affected baseline, and
defines `InducedVertBreak` and `HorzBreak` from release to the plate. The vendor
documents separate last-40-foot `pfxz` and `pfxx` measurements. Its API example
reports different magnitudes for these readings and shows a different horizontal
sign on the same pitch. These examples illustrate why field names and PDF chart
labels are insufficient to determine an OBU unit conversion or sign change.
The backend preserves OBU scales and signs in the source data and keeps
`VertBreak` outside the comparison schema. Extension requires a source
measurement. [TrackMan glossary](https://support.trackmanbaseball.com/hc/en-us/articles/5089413493787-Radar-Glossary-Of-V3-Terms) ·
[TrackMan API example](https://support.trackmanbaseball.com/hc/en-us/article_attachments/31178864380699#page=13)

## Pitch classification

OBU's existing cleaned `pitch_type` controls grouping. The original tagged
label is preserved when available, and the automatic label never supplies a
fallback. MLB codes use trimmed, case-insensitive matching. The six shared
grouping keys below mean the labels identify the same pitch type. Measurement
compatibility is assessed separately. [OBU classification rules](data/README.md) ·
[MLB pitch codes](https://statsapi.mlb.com/api/v1/pitchTypes) ·
[MLB pitch-tracking glossary](https://www.mlb.com/glossary/miscellaneous/pitch-tracking-era)

| OBU cleaned label | MLB code | Canonical key |
| --- | --- | --- |
| Sinker | `SI` | `sinker` |
| Cutter | `FC` | `cutter` |
| Changeup | `CH` | `changeup` |
| Splitter | `FS` | `splitter` |
| Slider | `SL` | `slider` |
| Curveball | `CU` | `curveball` |
| Fastball | — | `fastball_unspecified` |
| — | `FA` | `mlb:fastball_unspecified` |
| — | `FF` | `four_seam_fastball` |
| — | `FT` | `two_seam_fastball` |
| — | `FO` | `forkball` |
| — | `ST` | `sweeper` |
| — | `SV` | `slurve` |
| — | `KC` | `knuckle_curve` |
| — | `CS` | `slow_curve` |
| — | `SC` | `screwball` |
| — | `GY` | `gyroball` |
| — | `KN` | `knuckleball` |
| — | `EP` | `eephus` |
| — | `IN` | `intentional_ball` |
| — | `PO` | `pitchout` |

The generic fastball groups stay separate from one another, from `FF`, and from
`SI`. The current OBU label is subtype-ambiguous. Missing or non-text
classifications become `<source>:unclassified`. Unrecognized supplied labels
use `<source>:unknown:<case-folded label>`, including MLB `UN`. OBU preparation
already puts unrecognized tags in the unclassified group and retains the raw
tag. MLB administrative codes `AB`, `AS`, and `NP` identify automatic balls,
automatic strikes, and no-pitch events. They receive `mlb:non_pitch:*` keys when
classified directly and are excluded from the normalized MLB pitch sample.

## Availability and aggregation

Each `PitchMetric` carries a value, valid observation count, and status.

| Status | Meaning |
| --- | --- |
| `available` | A finite value in the configured unit. Each normalized observation contributes one valid value for this metric. |
| `missing` | A known field was absent or had an unusable value. This includes malformed, nonfinite, nonnumeric, and out-of-domain measurements. |
| `incompatible` | A candidate source measurement lacks a verified comparison definition. |
| `source_unavailable` | The source schema lacks the metric field. |

The adapter accepts real numeric values and numeric strings. It rejects Boolean
values, conversion overflow, nonpositive velocity, and negative release height,
spin, or extension. It retains finite signed movement and release side, and
genuine zeroes wherever the metric domain permits them. Unavailable values use
`None` with zero valid observations.

Groups use source, pitcher ID, and exact canonical pitch type. A
`PitchTypeAggregate` reports the total pitch sample, available date range,
distinct seasons and throwing hands, and a pitcher name when all supplied
nonmissing group names agree. Each admitted observation contributes once to the
group total, including unknown types and missing measurements. Each mean is the
unrounded arithmetic mean of that metric's own finite available measurements.
Its denominator is `valid_count`, which may differ from `total_pitch_count` and
from other metrics' valid counts. If there are zero valid values, the result is
`None`. The group reports `incompatible` if present, then `source_unavailable`
if present, and otherwise `missing`. Aggregate groups sort deterministically by
source, pitcher ID, and canonical type. An empty sample returns an empty result.

Aggregation pools the supplied seasons and dates. The caller defines the sample
scope. There is no date or game-type filter, deduplication, minimum pitch count,
weighting, or imputation inside these functions. Repeated observations supplied
to the backend count toward the sample, consistent with the OBU data preparation
policy. Counts describe the supplied sample and provide the input for future
sample-size filtering. [OBU observation policy](data/README.md)

## Requirements for later milestones

Future matching can reuse exact classifications, validated per-metric settings,
and the measurement coverage provided by the aggregates. Before using the OBU
measurements for matching, verify the exporter, units, origin, signs, release
definition, and movement reference against the intended MLB fields. Obtain an
extension field if all seven metrics are required. An MLB reference dataset
still needs an agreed date or season and game-type scope, acquisition coverage
and refresh rules, and checks for duplicates and missing measurements. The MLB
adapter processes supplied observations. Similarity scoring, ranking,
recommendations, sliders, and comparison views are deferred.
