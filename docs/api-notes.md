# Tonal API notes

Field names observed in a real export and a live probe (2026-11-18). No IDs,
names or values from any account are recorded here. Tonal's API is
unofficial and these can change; Muscle Memory treats every field as optional.

## Workout activity (`GET /v6/users/{id}/workout-activities`)

| Purpose | Field |
|---|---|
| id | `id` |
| start | `beginTime` (ISO 8601 UTC, e.g. `2026-01-01T12:00:00.123Z`) |
| end_time | `endTime` |
| duration | `totalDuration` (seconds, ≈ endTime − beginTime). Also `activeDuration`, `restDuration` |
| type | `workoutType` |
| template | `workoutId` |
| program | `programId` (null when not part of a program) |
| totals | `totalVolume` (lbs, = sum of set `volume`), `totalReps`, `totalSets` |
| sets | `workoutSetActivity` (list, **can be null**) |
| deleted | `deletedAt` — see probe results below |

## Set (`workoutSetActivity[]`)

| Purpose | Field |
|---|---|
| id | `id` |
| movement | `movementId` |
| start | `beginTime` |
| weight | `avgWeight` (lbs). There is **no** `weight` key. Epley on `avgWeight` matches Tonal's `oneRepMax` (median ratio ≈ 0.99). `maxWeight` / `minWeight` / `baseWeight` also exist |
| reps | `repCount` (0 for duration-based sets; those have `prescribedDuration`) |
| one_rep_max | `oneRepMax` (0 for some off-machine sets) |
| volume | `volume` (lbs; ≈ `avgWeight × repCount`, ×2 for some bilateral movements) |
| rom | `rom` / `avgRom` |
| power | `maxConPower` |
| order | `sortOrder` (nullable), else `beginTime` |

### Mode fields

Booleans: `eccentric`, `chains`, `dropSet`, `warmUp`, `burnout`, `spotter`,
`progressive` (+ `progressiveType`), `flex`, `calibration`, `practice`.
String: `spotterMode` ∈ {`SPOTTER`, `BURNOUT`, `OFF`, `DROPSET`, `""`}.

Muscle Memory derives one `mode` string per set, first match wins:
`warmup` (warmUp) → `eccentric` → `chains` → `dropset` (dropSet or
spotterMode DROPSET) → `iso` (see probe) → otherwise `spotterMode` lower-cased
(`spotter`, `burnout`, `off`) or `standard` when empty.

`NON_STANDARD_MODES = {warmup, eccentric, chains, dropset, iso}`. Spotter and
burnout are kept as standard: they are on for most working sets, and Tonal's
own `oneRepMax` is still computed for them.

## Workout types

| `workoutType` | Group |
|---|---|
| `Linear` with `programId` | Coach programs (`coach`) |
| `Linear` without `programId` | Other (`other`) |
| `DailyLift` | Other (`other`) |
| `Custom` | Custom (`custom`) |
| any value containing `free` (case-insensitive) | Free lift (`free`) |
| anything else | Other (`other`) |

Confirmed with the owner 2026-11-18. Note the legacy `KNOWN_WORKOUT_TYPES`
list in the export code doesn't include `Linear`, so the export's
`is_custom_workout` treats every Linear workout as custom; the dashboard uses
the table above instead.

## Strength score history (`GET /v6/users/{id}/strength-scores/history`)

Entry keys: `activityTime` (ISO 8601 with offset), `overall`, `upper`,
`lower`, `core`, `workoutActivityId`. One entry per scored workout, returned
**newest first**. Muscle Memory stores one row per calendar day (the date part of
`activityTime`), keeping the latest entry of that day.

## Current strength scores (`GET /v6/users/{id}/strength-scores/current`)

List of regions: `strengthBodyRegion` (`Upper Body`, `Lower Body`, `Core`,
`Overall`), `score`, `updatedAt`, `familyActivity[]`. Each family:
`strengthFamily`, `score`, `updatedAt` (ISO 8601 UTC with fractional
seconds, `Z`).

## Probe results (live API)

- `API_NEWEST_FIRST: false`. The list is returned **oldest first**. On weekdays
  the sync starts at `pg-offset = known − 5`, so it fetches only the tail; the
  5-workout overlap must contain known IDs, otherwise the list has shifted
  (hard deletes) and it refetches everything. Full refetch on Sundays,
  `--full-refresh` and an empty DB.
- `deletedAt` is present on every raw workout (null when not deleted). The
  trimmed export drops it.
- ISO mode field: `isoModeSpeed` (int; 0 = off). `iso` when > 0.
  `romWeightMode` / `romWeight` are also ints (non-zero on some sets; meaning
  unknown, not used).
- The raw list has no `weight` key either (`weight`/`reps` exist but are
  always null). `avgWeight` / `repCount` are the fields to use.
- `MOVEMENT_ENDPOINT: /v6/movements/{id}` → dict with `name`, `shortName`,
  `muscleGroups` (list), `bodyRegionDisplay`, `familyDisplay`, …
- `GET /v6/movements` returns the whole movement list (no pagination
  headers) with the same `id` / `name` / `muscleGroups` keys. The sync uses
  it once when more than 5 movement names are missing, and per-ID lookups
  otherwise. Only `id`, `name` and the first muscle group are stored.
