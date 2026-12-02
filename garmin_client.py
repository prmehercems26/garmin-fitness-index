"""
Garmin Connect Anbindung ueber die inoffizielle Bibliothek `garminconnect`.

- Login mit E-Mail und Passwort, optional mit 2FA/MFA Code
- Passwort wird nirgends gespeichert. Nach dem Login wird nur das Token
  (als String) in der Streamlit Session gehalten.
- Alle Abrufe sind fehlertolerant: Fehlt ein Wert (z. B. HRV bei Uhren ohne
  HRV Status), bleibt er NaN und die Indexberechnung rechnet ohne ihn.
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from typing import TYPE_CHECKING, Callable

import numpy as np
import pandas as pd
from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

if TYPE_CHECKING:
    from storage import Cache

__all__ = [
    "start_login", "finish_mfa", "client_from_tokens", "sync", "account_identifier",
    "GarminConnectAuthenticationError", "GarminConnectConnectionError",
    "GarminConnectTooManyRequestsError",
]


# --------------------------------------------------------------------------- #
# Login
# --------------------------------------------------------------------------- #
def _complete(api: Garmin) -> tuple[Garmin, str]:
    """Profil laden und Token exportieren."""
    tokens = api.client.dumps()
    api.return_on_mfa = False
    api.login(tokenstore=tokens)  # laedt Profil und Einstellungen
    return api, tokens


def start_login(email: str, password: str) -> dict:
    """
    Schritt 1 des Logins.
    Rueckgabe:
      {"status": "ok", "api": Garmin, "tokens": str}
      {"status": "needs_mfa", "api": Garmin, "state": dict}
    """
    api = Garmin(email=email, password=password, return_on_mfa=True)
    status, state = api.login()
    if status == "needs_mfa":
        return {"status": "needs_mfa", "api": api, "state": state}
    api, tokens = _complete(api)
    return {"status": "ok", "api": api, "tokens": tokens}


def finish_mfa(api: Garmin, state: dict, code: str) -> tuple[Garmin, str]:
    """Schritt 2 des Logins, nur bei aktivierter Zwei-Faktor-Authentifizierung."""
    api.resume_login(state, code.strip())
    return api, api.client.dumps()


def client_from_tokens(tokens: str) -> Garmin:
    api = Garmin()
    api.login(tokenstore=tokens)
    return api


# --------------------------------------------------------------------------- #
# Helfer
# --------------------------------------------------------------------------- #
def _safe(fn: Callable, *args, retries: int = 2, pause: float = 1.5):
    for attempt in range(retries + 1):
        try:
            return fn(*args)
        except GarminConnectTooManyRequestsError:
            time.sleep(pause * (attempt + 2) * 2)
        except GarminConnectAuthenticationError:
            raise
        except Exception:  # noqa: BLE001  einzelne fehlende Tage sind ok
            if attempt == retries:
                return None
            time.sleep(pause)
    return None


def _get(d, *path, default=np.nan):
    for p in path:
        if isinstance(d, dict):
            d = d.get(p)
        elif isinstance(d, list) and isinstance(p, int) and len(d) > p:
            d = d[p]
        else:
            return default
        if d is None:
            return default
    return d


# --------------------------------------------------------------------------- #
# Abruf
# --------------------------------------------------------------------------- #
def fetch_activities(api: Garmin, start: date, end: date) -> pd.DataFrame:
    raw = _safe(api.get_activities_by_date, start.isoformat(), end.isoformat()) or []
    rows = []
    for a in raw:
        rows.append({
            "activity_id": a.get("activityId"),
            "date": pd.to_datetime(str(a.get("startTimeLocal", ""))[:10], errors="coerce"),
            "start": a.get("startTimeLocal"),
            "type": _get(a, "activityType", "typeKey", default="unknown"),
            "name": a.get("activityName"),
            "distance_km": (a.get("distance") or 0) / 1000,
            "duration_min": (a.get("duration") or 0) / 60,
            "avg_hr": a.get("averageHR") or np.nan,
            "max_hr": a.get("maxHR") or np.nan,
            "vo2max": a.get("vO2MaxValue") or np.nan,
            "training_load": a.get("activityTrainingLoad") or np.nan,
            "calories": a.get("calories") or np.nan,
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return pd.DataFrame(columns=["activity_id", "date", "start", "type", "name", "distance_km",
                                     "duration_min", "avg_hr", "max_hr", "vo2max",
                                     "training_load", "calories"])
    return df.dropna(subset=["date"]).sort_values("date").reset_index(drop=True)


def fetch_day(api: Garmin, day: date, with_vo2: bool) -> dict:
    ds = day.isoformat()
    stats = _safe(api.get_stats, ds) or {}
    sleep = _safe(api.get_sleep_data, ds) or {}
    hrv = _safe(api.get_hrv_data, ds) or {}

    sleep_sec = _get(sleep, "dailySleepDTO", "sleepTimeSeconds")
    stress = stats.get("averageStressLevel")  # Garmin uses negative values for "no data"; 0 is valid
    row = {
        "date": pd.Timestamp(day),
        "rhr": stats.get("restingHeartRate") or np.nan,
        "steps": stats.get("totalSteps") or np.nan,
        "stress_avg": stress if isinstance(stress, (int, float)) and stress >= 0 else np.nan,
        "body_battery_max": stats.get("bodyBatteryHighestValue") or np.nan,
        "body_battery_min": stats.get("bodyBatteryLowestValue") or np.nan,
        "sleep_hours": sleep_sec / 3600 if isinstance(sleep_sec, (int, float)) and sleep_sec > 0 else np.nan,
        "sleep_score": _get(sleep, "dailySleepDTO", "sleepScores", "overall", "value"),
        "hrv": _get(hrv, "hrvSummary", "lastNightAvg"),
        "vo2max": np.nan,
    }
    if with_vo2:
        mm = _safe(api.get_max_metrics, ds)
        row["vo2max"] = _get(mm, 0, "generic", "vo2MaxPreciseValue")
    return row


def account_identifier(api: Garmin) -> str:
    """Stable identifier of the logged-in account, used as cache key."""
    for attr in ("display_name", "full_name", "username"):
        val = getattr(api, attr, None)
        if val:
            return str(val)
    return str(api.get_full_name())


def sync(api: Garmin, cache: "Cache", days: int,
         progress: Callable[[float, str], None] | None = None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """
    Load the last `days` days. Only days and activity ranges that are not in the
    cache yet (plus the most recent days) are requested from Garmin.
    Returns activities, daily values and a small summary of what was fetched.
    """
    end = date.today()
    start = end - timedelta(days=days - 1)

    gaps = cache.activity_gaps(start, end)
    for lo, hi in gaps:
        if progress:
            progress(0.0, f"Loading activities {lo:%b %d} – {hi:%b %d, %Y}")
        cache.save_activities(fetch_activities(api, lo, hi), lo, hi)

    todo = cache.missing_days(start, end)
    rows = []
    for i, day in enumerate(todo):
        rows.append(fetch_day(api, day, with_vo2=(day.toordinal() % 7 == 0 or day == end)))
        if progress:
            progress((i + 1) / len(todo), f"Loading daily values {day:%b %d, %Y} ({i + 1}/{len(todo)})")
        if len(rows) >= 10:  # save in batches, so an interrupted download is not lost
            cache.save_daily(pd.DataFrame(rows).set_index("date"))
            rows = []
        time.sleep(0.15)  # schont die Garmin API und vermeidet Rate Limits
    if rows:
        cache.save_daily(pd.DataFrame(rows).set_index("date"))

    summary = {"days_fetched": len(todo), "days_cached": days - len(todo),
               "activity_ranges": len(gaps)}
    return cache.load_activities(start, end), cache.load_daily(start, end), summary
