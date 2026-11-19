"""Tonal HTTP calls (moved from sync_workouts.py).

Never log tokens or credentials, and never put an Auth0 response body in an
error message: it can contain tokens.
"""

import requests
from datetime import datetime
from typing import List, Dict, Any, Iterator, Optional

# Tonal's public OAuth2 client (used by their mobile app)
AUTH0_DOMAIN = "tonal.auth0.com"
CLIENT_ID = "ERCyexW-xoVG_Yy3RDe-eV4xsOnRHP6L"
API_BASE = "https://api.tonal.com"

# Path template for a movement's details (see docs/api-notes.md); None disables lookups.
MOVEMENT_ENDPOINT: Optional[str] = "/v6/movements/{id}"


# ============================================================================
# AUTHENTICATION & API
# ============================================================================

def authenticate(email: str, password: str) -> dict:
    """
    Authenticate with Tonal using OAuth2 Resource Owner Password Grant.

    This is the same authentication flow used by Tonal's mobile app.
    Credentials are sent directly to Tonal's Auth0 instance over HTTPS.
    """
    print("\n🔐 Authenticating with Tonal...")

    try:
        response = requests.post(
            f"https://{AUTH0_DOMAIN}/oauth/token",
            json={
                "grant_type": "password",
                "client_id": CLIENT_ID,
                "username": email,
                "password": password,
                "scope": "openid profile email offline_access"
            },
            timeout=30
        )
    except requests.exceptions.RequestException as e:
        raise ConnectionError(f"Failed to connect to Tonal: {e}")

    if response.status_code == 401:
        raise ValueError("Invalid email or password")
    elif response.status_code == 403:
        raise PermissionError("Access denied. Your account may be locked or require verification.")
    elif response.status_code != 200:
        raise Exception(f"Authentication failed: HTTP {response.status_code}")

    print("✅ Authentication successful!")
    return response.json()


def get_user_info(id_token: str) -> dict:
    """Get basic user info including user ID."""
    headers = {"Authorization": f"Bearer {id_token}"}
    response = requests.get(f"{API_BASE}/v6/users/userinfo", headers=headers, timeout=30)

    if response.status_code != 200:
        raise Exception(f"Failed to get user info: {response.status_code}")

    return response.json()


def get_user_profile(id_token: str, user_id: str) -> dict:
    """Get user profile with stats like total workouts and volume."""
    headers = {"Authorization": f"Bearer {id_token}"}
    response = requests.get(
        f"{API_BASE}/v6/users/{user_id}/profile",
        headers=headers,
        timeout=30
    )

    if response.status_code != 200:
        return {}

    return response.json()


def download_workouts(id_token: str, user_id: str) -> List[Dict[Any, Any]]:
    """
    Download all workout activities using header-based pagination.

    Tonal's API uses custom headers (pg-offset, pg-limit, pg-total) for pagination.
    """
    all_workouts = []
    offset = 0
    limit = 100  # API maximum

    base_url = f"{API_BASE}/v6/users/{user_id}/workout-activities"

    # First request to get total count
    headers = {
        "Authorization": f"Bearer {id_token}",
        "pg-offset": "0",
        "pg-limit": str(limit)
    }

    response = requests.get(base_url, headers=headers, timeout=30)

    if response.status_code != 200:
        raise Exception(f"Failed to fetch workouts: {response.status_code}")

    total = int(response.headers.get('pg-total', 0))

    if total == 0:
        print("📭 No workouts found.")
        return []

    print(f"\n📊 Found {total} workouts to download")
    print("-" * 40)

    while offset < total:
        headers = {
            "Authorization": f"Bearer {id_token}",
            "pg-offset": str(offset),
            "pg-limit": str(limit)
        }

        response = requests.get(base_url, headers=headers, timeout=30)

        if response.status_code != 200:
            print(f"⚠️  Error at offset {offset}, continuing...")
            offset += limit
            continue

        batch = response.json()
        all_workouts.extend(batch)

        # Progress indicator
        downloaded = min(offset + limit, total)
        pct = (downloaded / total) * 100
        bar_len = 20
        filled = int(bar_len * downloaded / total)
        bar = "█" * filled + "░" * (bar_len - filled)
        print(f"\r   [{bar}] {downloaded}/{total} ({pct:.0f}%)", end="", flush=True)

        offset += limit

    print()  # Newline after progress bar
    print(f"✅ Downloaded {len(all_workouts)} workouts!")

    return all_workouts


def get_workout_template(id_token: str, workout_id: str) -> dict:
    """Fetch a single workout template by ID."""
    headers = {"Authorization": f"Bearer {id_token}"}
    response = requests.get(
        f"{API_BASE}/v6/workouts/{workout_id}",
        headers=headers,
        timeout=30
    )

    if response.status_code != 200:
        return None

    return response.json()


def get_strength_score_history(id_token: str, user_id: str) -> List[dict]:
    """Fetch complete strength score history."""
    print("\n💪 Fetching Strength Score history...")

    headers = {"Authorization": f"Bearer {id_token}"}
    today = datetime.now().strftime('%Y-%m-%d')

    response = requests.get(
        f"{API_BASE}/v6/users/{user_id}/strength-scores/history",
        headers=headers,
        params={'limit': 5000, 'endDate': today},
        timeout=30
    )

    if response.status_code != 200:
        print(f"   ⚠️ Failed to fetch strength score history: {response.status_code}")
        return []

    history = response.json()

    if history:
        print(f"   ✅ Got {len(history)} strength score entries")
        latest = history[0] if history else None
        if latest:
            print(f"   🏆 Current Score: {latest.get('overall', 'N/A')}")
    else:
        print("   ⚠️ No strength score history found")

    return history


def parse_current_strength(data) -> dict:
    """Parse the /strength-scores/current list into {'regions', 'muscles'}."""
    parsed = {
        'regions': {},
        'muscles': {}
    }

    for region in data:
        region_name = region.get('strengthBodyRegion', 'Unknown')
        region_score = region.get('score', 0)

        parsed['regions'][region_name] = region_score

        for muscle in region.get('familyActivity', []) or []:
            muscle_name = muscle.get('strengthFamily', 'Unknown')
            muscle_score = muscle.get('score', 0) or 0
            parsed['muscles'][muscle_name] = {
                'score': round(muscle_score),
                'region': region_name,
                'updatedAt': muscle.get('updatedAt')
            }

    return parsed


def get_current_strength_scores(id_token: str, user_id: str) -> dict:
    """
    Fetch current strength scores with granular muscle group breakdown.

    Returns both raw API response and parsed format for easier use.
    """
    print("\n💪 Fetching granular Strength Score breakdown...")

    headers = {"Authorization": f"Bearer {id_token}"}

    response = requests.get(
        f"{API_BASE}/v6/users/{user_id}/strength-scores/current",
        headers=headers,
        timeout=30
    )

    if response.status_code != 200:
        print(f"   ⚠️ Failed to fetch current strength scores: {response.status_code}")
        return {}

    data = response.json()

    if isinstance(data, list) and len(data) > 0:
        print(f"   ✅ Got granular strength score data!")

        parsed = parse_current_strength(data)

        if 'Overall' in parsed['regions']:
            print(f"   🏆 Overall: {parsed['regions']['Overall']}")

        return {
            'raw': data,
            'parsed': parsed
        }
    else:
        print("   ⚠️ No granular strength score data found")
        return {}


# ============================================================================
# CLIENT FOR THE UNATTENDED SYNC
# Fails loudly (raises) instead of printing and carrying on. Error messages
# carry the HTTP status and path only, never a response body.
# ============================================================================

class TonalAPIError(Exception):
    pass


def movement_fields(details: dict) -> tuple:
    """(name, muscle_group) from a movement response; either may be None."""
    name = (details.get("name") or details.get("displayName")
            or details.get("title") or details.get("movementName"))
    group = details.get("muscleGroup")
    groups = details.get("muscleGroups")
    if not group and isinstance(groups, list) and groups:
        first = groups[0]
        group = first.get("name") if isinstance(first, dict) else first
    return (name if isinstance(name, str) else None,
            group if isinstance(group, str) else None)


class TonalClient:
    def __init__(self, id_token: str, user_id: str, session: Optional[requests.Session] = None):
        self._headers = {"Authorization": f"Bearer {id_token}"}
        self.user_id = user_id
        self._http = session or requests.Session()

    def _get(self, path: str, headers: Optional[dict] = None, params: Optional[dict] = None,
             allow_404: bool = False):
        try:
            r = self._http.get(f"{API_BASE}{path}", headers={**self._headers, **(headers or {})},
                               params=params, timeout=30)
        except requests.exceptions.RequestException as e:
            raise TonalAPIError(f"{type(e).__name__} for {path.split('/')[-1]}") from None
        if allow_404 and r.status_code == 404:
            return None
        if r.status_code != 200:
            raise TonalAPIError(f"HTTP {r.status_code} for {path.rsplit('/', 1)[-1]}")
        return r

    def workout_pages(self, limit: int = 100, start_offset: int = 0) -> Iterator[List[dict]]:
        """Pages of workout activities (oldest first), starting at `start_offset`."""
        path = f"/v6/users/{self.user_id}/workout-activities"
        offset = start_offset
        while True:
            r = self._get(path, headers={"pg-offset": str(offset), "pg-limit": str(limit)})
            total = int(r.headers.get("pg-total", 0) or 0)
            batch = r.json() or []
            yield batch
            offset += limit
            if not batch or offset >= total:
                return

    def workout_template(self, id: str) -> Optional[dict]:
        r = self._get(f"/v6/workouts/{id}", allow_404=True)
        return r.json() if r is not None else None

    def movement(self, id: str) -> Optional[dict]:
        if not MOVEMENT_ENDPOINT:
            return None
        r = self._get(MOVEMENT_ENDPOINT.format(id=id), allow_404=True)
        return r.json() if r is not None else None

    def movements(self) -> List[dict]:
        """The whole movement list in one request (callers keep only id + name)."""
        data = self._get("/v6/movements").json()
        return data if isinstance(data, list) else []

    def strength_history(self) -> List[dict]:
        r = self._get(f"/v6/users/{self.user_id}/strength-scores/history",
                      params={"limit": 5000, "endDate": datetime.now().strftime("%Y-%m-%d")})
        return r.json() or []

    def current_strength(self) -> dict:
        r = self._get(f"/v6/users/{self.user_id}/strength-scores/current")
        data = r.json()
        return parse_current_strength(data if isinstance(data, list) else [])


def login(email: str, password: str) -> TonalClient:
    tokens = authenticate(email, password)
    id_token = tokens["id_token"]
    user_id = get_user_info(id_token).get("id")
    if not user_id:
        raise TonalAPIError("user info had no id")
    return TonalClient(id_token, user_id)
