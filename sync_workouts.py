#!/usr/bin/env python3
"""
ToneGet - Tonal Workout Data Export

Download your personal Tonal workout history to a local JSON file.
Includes strength scores, custom workouts, and full set-by-set data.

This script authenticates with your Tonal account and downloads your
workout data for backup, analysis, or use with third-party tools.

Usage:
    python sync_workouts.py [options]

Options:
    --full          Export all raw data (no trimming, larger file)
    --no-gzip       Skip gzip compression
    --json-only     Only output JSON (no gzip), same as --no-gzip

Credentials:
    Uses TONAL_EMAIL / TONAL_PASSWORD from the environment when both are set;
    otherwise prompts for them.

Output:
    tonal_workouts_YYYYMMDD_HHMMSS.json.gz  (compressed, recommended)
    tonal_workouts_YYYYMMDD_HHMMSS.json     (uncompressed)

Requirements:
    pip install -r requirements.txt

DISCLAIMER: This is an unofficial tool, not affiliated with Tonal Systems, Inc.
Use at your own risk. See LICENSE for details.
"""

import sys
from datetime import datetime

from toneget import __version__
from toneget.config import get_credentials, MissingCredentialsError
from toneget.api import (  # noqa: F401  (re-exported for existing callers)
    AUTH0_DOMAIN, CLIENT_ID, API_BASE,
    authenticate, get_user_info, get_user_profile, download_workouts,
    get_workout_template, get_strength_score_history, get_current_strength_scores,
)
from toneget.export import (  # noqa: F401
    KNOWN_WORKOUT_TYPES, SET_FIELDS_TO_REMOVE, WORKOUT_FIELDS_TO_REMOVE, USER_FIELDS_TO_REMOVE,
    trim_dict, trim_set, trim_workout, trim_export,
    is_custom_workout, build_workout_template_entry, fetch_workout_catalog,
    apply_workout_titles, build_activity_names, build_custom_workouts,
    format_size, save_export, print_summary,
)


# ============================================================================
# MAIN
# ============================================================================

def main():
    # Parse command line args
    use_full = '--full' in sys.argv
    skip_gzip = '--no-gzip' in sys.argv or '--json-only' in sys.argv

    print("=" * 50)
    print(f"🏋️  TONEGET v{__version__}")
    print("   Export your Tonal workout data")
    print("=" * 50)

    if use_full:
        print("\n   Mode: FULL (all raw data, larger file)")
    else:
        print("\n   Mode: Optimized (trimmed for smaller files)")

    print("\n⚠️  Disclaimer: Unofficial tool, not affiliated with Tonal.")

    # Get credentials (env vars if set, otherwise prompt)
    print("\n" + "-" * 50)
    try:
        email, password = get_credentials(interactive=True)
    except MissingCredentialsError as e:
        print(f"❌ {e}")
        sys.exit(1)

    try:
        # Authenticate
        tokens = authenticate(email, password)
        id_token = tokens["id_token"]

        # Get user info
        user_info = get_user_info(id_token)
        user_id = user_info.get("id")
        print(f"\n👤 Logged in as: {user_info.get('firstName')} {user_info.get('lastName')}")

        # Get profile
        profile = get_user_profile(id_token, user_id)
        if profile.get('totalWorkouts'):
            print(f"   Total workouts on record: {profile.get('totalWorkouts')}")

        # Download workouts
        workouts = download_workouts(id_token, user_id)

        if not workouts:
            print("\n❌ No workouts to export")
            sys.exit(0)

        # Fetch minimal workout title metadata
        workout_catalog = fetch_workout_catalog(id_token, workouts)
        apply_workout_titles(workouts, workout_catalog)
        activity_names = build_activity_names(workouts)
        custom_workouts = build_custom_workouts(workouts, workout_catalog)

        # Fetch strength scores
        strength_history = get_strength_score_history(id_token, user_id)
        current_strength = get_current_strength_scores(id_token, user_id)

        # Sort by date (newest first)
        workouts.sort(key=lambda x: x.get('beginTime', ''), reverse=True)

        # Build export
        export_data = {
            'version': '3.0',
            'exportedAt': datetime.now().isoformat() + 'Z',
            'exportedWith': f'ToneGet v{__version__}',
            'user': user_info,
            'profile': profile,
            'workouts': workouts,
            'activityNames': activity_names,
            'workoutCatalog': workout_catalog,
            'customWorkouts': custom_workouts,
            'strengthScoreHistory': strength_history,
            'currentStrengthScores': current_strength,
        }

        # Save files
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        base_filename = f"tonal_workouts_{timestamp}"

        print("\n" + "=" * 50)
        print("💾 SAVING EXPORT")
        print("=" * 50)

        file_results = save_export(
            export_data,
            base_filename,
            use_gzip=not skip_gzip,
            trim=not use_full
        )

        # Print summary
        print_summary(workouts, custom_workouts, workout_catalog, strength_history)

        # Print file info
        print("\n" + "=" * 50)
        print("📁 FILES CREATED")
        print("=" * 50)

        json_info = file_results.get('json', {})
        print(f"\n   {json_info.get('filename')}")
        print(f"      Size: {format_size(json_info.get('size', 0))}")

        if 'gzip' in file_results:
            gz_info = file_results['gzip']
            print(f"\n   {gz_info.get('filename')} ⬅️  RECOMMENDED")
            print(f"      Size: {format_size(gz_info.get('size', 0))}")
            print(f"      Compression: {gz_info.get('compression_ratio', 0):.0f}% smaller")

        print("\n" + "=" * 50)
        print("✅ EXPORT COMPLETE!")
        print("=" * 50)
        print("\n🎉 Your Tonal workout data has been exported!")
        print("   This is YOUR data - do with it what you will.\n")

    except ValueError as e:
        print(f"\n❌ {e}")
        sys.exit(1)
    except ConnectionError as e:
        print(f"\n❌ Connection error: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n\n⚠️  Cancelled by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
