"""JSON export / trim logic (moved from sync_workouts.py)."""

import json
import gzip
import os
from typing import List, Dict

from .api import get_workout_template

# Known Tonal workout types (anything else is likely custom)
KNOWN_WORKOUT_TYPES = ['PROGRAM', 'ON_DEMAND', 'QUICK_FIT', 'LIVE', 'MOVEMENT', 'ASSESSMENT']


# ============================================================================
# DATA TRIMMING
# Remove fields the dashboard doesn't use to reduce file size
# ============================================================================

SET_FIELDS_TO_REMOVE = [
    'beginTimeMCB', 'endTimeMCB',
    'romWeightMode', 'romWeight', 'romWeightFrac',
    'isoModeSpeed', 'dualMotorReps', 'suggestedResistanceLevel',
    'offMachineModifiedWeight', 'userWeightPounds', 'meanMaxPos',
    'velAtMaxConPower', 'weightAtMaxConPower',
    'inchesUpdated', 'powerUpdated',
    'triggeredFeedback', 'reps',
    'workoutActivityID', 'workoutId', 'userId', 'setId',
]

WORKOUT_FIELDS_TO_REMOVE = ['deletedAt']

USER_FIELDS_TO_REMOVE = [
    'recentMobileDevice', 'auth0Id', 'isGuestAccount', 'isDemoAccount',
    'watchedSafetyVideo', 'social', 'profileAssetID', 'mobileWorkoutsEnabled',
    'accountType', 'sharingCustomWorkoutsDisabled', 'workoutDurationMin',
    'workoutDurationMax', 'updatedPreferencesAt', 'primaryDeviceType',
    'emailVerified', 'workoutsPerWeek',
]


def trim_dict(data: dict, fields_to_remove: list) -> dict:
    """Remove specified fields from a dictionary."""
    return {k: v for k, v in data.items() if k not in fields_to_remove}


def trim_set(set_data: dict) -> dict:
    """Remove unused fields from a single set."""
    return trim_dict(set_data, SET_FIELDS_TO_REMOVE)


def trim_workout(workout: dict) -> dict:
    """Remove unused fields from a workout and its sets."""
    trimmed = trim_dict(workout, WORKOUT_FIELDS_TO_REMOVE)

    if trimmed.get('workoutSetActivity'):
        trimmed['workoutSetActivity'] = [
            trim_set(s) for s in trimmed['workoutSetActivity']
        ]

    return trimmed


def trim_export(data: dict) -> dict:
    """Trim entire export to remove unused fields."""
    trimmed = data.copy()

    if 'user' in trimmed and trimmed['user']:
        trimmed['user'] = trim_dict(trimmed['user'], USER_FIELDS_TO_REMOVE)

    if 'profile' in trimmed and trimmed['profile']:
        trimmed['profile'] = trim_dict(trimmed['profile'], USER_FIELDS_TO_REMOVE)

    if 'workouts' in trimmed:
        trimmed['workouts'] = [trim_workout(w) for w in trimmed['workouts']]

    return trimmed


# ============================================================================
# WORKOUT NAMES
# ============================================================================

def is_custom_workout(workout: dict) -> bool:
    """Return True when a workout activity references a custom template."""
    workout_type = workout.get('workoutType', '')
    return workout_type == 'Custom' or workout_type not in KNOWN_WORKOUT_TYPES


def build_workout_template_entry(details: dict, workout_type: str = None) -> dict:
    """Keep only minimal template metadata useful for naming user activities."""
    title = (
        details.get("title")
        or details.get("name")
        or details.get("displayName")
        or details.get("workoutTitle")
    )

    entry = {
        "id": details.get("id"),
        "title": title,
    }

    if workout_type:
        entry["workoutType"] = workout_type

    if details.get("userId"):
        entry["userId"] = details.get("userId")

    return {key: value for key, value in entry.items() if value is not None}


def fetch_workout_catalog(id_token: str, workouts: List[dict]) -> Dict[str, dict]:
    """
    Fetch minimal name metadata for workout templates referenced by user activities.

    This does not export program structure or instructional content; it only keeps
    IDs and titles so activity records can be associated with human-readable names.
    """
    template_types: Dict[str, str] = {}

    for workout in workouts:
        template_id = workout.get('workoutId')
        if template_id:
            template_types.setdefault(template_id, workout.get('workoutType', ''))

    if not template_types:
        return {}

    print(f"\n🏋️  Fetching names for {len(template_types)} workout templates...")

    workout_catalog = {}
    for i, (workout_id, workout_type) in enumerate(template_types.items(), 1):
        details = get_workout_template(id_token, workout_id)
        if details:
            entry = build_workout_template_entry(details, workout_type)
            if entry.get("title"):
                workout_catalog[workout_id] = entry

        if i % 20 == 0:
            print(f"   Fetched {i}/{len(template_types)}...")

    print(f"   ✅ Fetched names for {len(workout_catalog)} workout templates!")
    return workout_catalog


def apply_workout_titles(workouts: List[dict], workout_catalog: Dict[str, dict]) -> None:
    """Add workoutTitle to each activity when a template title is available."""
    for workout in workouts:
        template_id = workout.get('workoutId')
        title = workout_catalog.get(template_id, {}).get('title')
        if title:
            workout['workoutTitle'] = title


def build_activity_names(workouts: List[dict]) -> Dict[str, str]:
    """Build a direct activity ID -> activity name mapping."""
    activity_names = {}

    for workout in workouts:
        activity_id = workout.get('id') or workout.get('workoutActivityID')
        title = workout.get('workoutTitle')
        if activity_id and title:
            activity_names[activity_id] = title

    return activity_names


def build_custom_workouts(workouts: List[dict], workout_catalog: Dict[str, dict]) -> Dict[str, dict]:
    """Return the legacy customWorkouts map from the full workout catalog."""
    custom_workouts = {}

    for workout in workouts:
        template_id = workout.get('workoutId')
        if template_id and is_custom_workout(workout) and template_id in workout_catalog:
            custom_workouts[template_id] = workout_catalog[template_id]

    return custom_workouts


# ============================================================================
# FILE OUTPUT
# ============================================================================

def format_size(size_bytes: int) -> str:
    """Format bytes as human-readable size."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    else:
        return f"{size_bytes / (1024 * 1024):.1f} MB"


def save_export(data: dict, base_filename: str, use_gzip: bool = True, trim: bool = True) -> dict:
    """
    Save export data to file(s).

    Returns dict with filenames and sizes.
    """
    results = {}

    # Apply trimming if requested
    if trim:
        print("\n✂️  Trimming unused fields to reduce file size...")
        output_data = trim_export(data)
    else:
        output_data = data

    # Convert to compact JSON (no pretty-printing)
    json_str = json.dumps(output_data, separators=(',', ':'))
    json_bytes = json_str.encode('utf-8')

    # Always save uncompressed JSON
    json_filename = f"{base_filename}.json"
    with open(json_filename, 'w') as f:
        f.write(json_str)

    json_size = len(json_bytes)
    results['json'] = {
        'filename': json_filename,
        'size': json_size
    }

    # Save gzipped version if requested
    if use_gzip:
        gz_filename = f"{base_filename}.json.gz"
        with gzip.open(gz_filename, 'wb', compresslevel=9) as f:
            f.write(json_bytes)

        gz_size = os.path.getsize(gz_filename)
        compression_ratio = (1 - gz_size / json_size) * 100

        results['gzip'] = {
            'filename': gz_filename,
            'size': gz_size,
            'compression_ratio': compression_ratio
        }

    return results


def print_summary(workouts: List[dict], custom_workouts: dict, workout_catalog: dict, strength_history: List[dict]) -> None:
    """Print summary statistics."""
    total_volume = sum(w.get('totalVolume', 0) for w in workouts)
    total_reps = sum(w.get('totalReps', 0) for w in workouts)
    dates = [w.get('beginTime') for w in workouts if w.get('beginTime')]

    print("\n" + "=" * 50)
    print("📊 YOUR DATA")
    print("=" * 50)
    print(f"   Workouts:        {len(workouts)}")
    if workout_catalog:
        print(f"   Named Templates: {len(workout_catalog)}")
    if custom_workouts:
        print(f"   Custom Workouts: {len(custom_workouts)}")
    print(f"   Total Volume:    {total_volume:,} lbs")
    print(f"   Total Reps:      {total_reps:,}")
    if dates:
        print(f"   Date Range:      {min(dates)[:10]} → {max(dates)[:10]}")

    if strength_history:
        latest = strength_history[0]
        print(f"\n   💪 Strength Score: {latest.get('overall', 'N/A')}")
        upper = latest.get('upper', 'N/A')
        lower = latest.get('lower', 'N/A')
        core = latest.get('core', 'N/A')
        print(f"      Upper: {upper} | Lower: {lower} | Core: {core}")
