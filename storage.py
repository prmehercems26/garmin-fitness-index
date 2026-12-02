"""
Local cache for Garmin data (SQLite, standard library only).

- One database file, shared by all accounts. Rows are keyed by a hash of the
  Garmin account, so different users on the same machine never mix.
- Daily values are stored one row per day. A day counts as cached once it was
  fetched, even if Garmin returned no values for it.
- Activities are stored by activity id, plus the date range that has been
  fully downloaded, so only missing ranges are requested again.
- The most recent days are always refetched, because today is incomplete and
  Garmin finalises sleep and HRV for yesterday with a delay.

Default location: ~/.garmin-fitness-index/cache.sqlite
Override with the environment variable GARMIN_FI_CACHE.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

DAILY_COLS = ["rhr", "steps", "stress_avg", "body_battery_max", "body_battery_min",
              "sleep_hours", "sleep_score", "hrv", "vo2max"]
ACTIVITY_COLS = ["activity_id", "date", "start", "type", "name", "distance_km",
                 "duration_min", "avg_hr", "max_hr", "vo2max", "training_load", "calories"]
REFRESH_RECENT_DAYS = 2


def default_path() -> Path:
    env = os.environ.get("GARMIN_FI_CACHE")
    return Path(env).expanduser() if env else Path.home() / ".garmin-fitness-index" / "cache.sqlite"


# --------------------------------------------------------------------------- #
# Saved login ("stay signed in")
# Only the Garmin session tokens are stored, never the password. The file is
# readable by the current user only. Signing out deletes it.
# --------------------------------------------------------------------------- #
def _private_dir(d: Path):
    """Health data and tokens: folder readable by the current user only."""
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass


def session_path() -> Path:
    return default_path().parent / "session.json"


def save_session(tokens: str):
    p = session_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    _private_dir(p.parent)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(tokens)
    os.chmod(p, 0o600)


def load_session() -> str | None:
    p = session_path()
    try:
        return p.read_text() or None
    except OSError:
        return None


def clear_session():
    session_path().unlink(missing_ok=True)


def account_key(identifier: str) -> str:
    """Stable, non-reversible key for an account (no email or name in the DB)."""
    return hashlib.sha256(identifier.strip().lower().encode()).hexdigest()[:24]


def _to_float(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(f) else f


class Cache:
    def __init__(self, account: str, path: Path | str | None = None):
        self.account = account
        self.path = Path(path) if path else default_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _private_dir(self.path.parent)
        self._init()

    # ------------------------------------------------------------------ #
    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        """Open a connection, commit (or roll back on error) and always close it."""
        conn = sqlite3.connect(self.path)
        try:
            with conn:  # commits on success, rolls back on exception
                yield conn
        finally:
            conn.close()

    def _init(self):
        daily_cols = ", ".join(f"{c} REAL" for c in DAILY_COLS)
        with self._conn() as c:
            c.execute(f"""CREATE TABLE IF NOT EXISTS daily (
                account TEXT, date TEXT, {daily_cols}, fetched_at TEXT,
                PRIMARY KEY (account, date))""")
            c.execute("""CREATE TABLE IF NOT EXISTS activities (
                account TEXT, activity_id INTEGER, date TEXT, start TEXT, type TEXT, name TEXT,
                distance_km REAL, duration_min REAL, avg_hr REAL, max_hr REAL, vo2max REAL,
                training_load REAL, calories REAL,
                PRIMARY KEY (account, activity_id))""")
            c.execute("""CREATE TABLE IF NOT EXISTS coverage (
                account TEXT, kind TEXT, start TEXT, end TEXT,
                PRIMARY KEY (account, kind))""")

    # ------------------------------------------------------------------ #
    # Daily values
    # ------------------------------------------------------------------ #
    def cached_days(self) -> set[date]:
        with self._conn() as c:
            rows = c.execute("SELECT date FROM daily WHERE account=?", (self.account,)).fetchall()
        return {date.fromisoformat(r[0]) for r in rows}

    def missing_days(self, start: date, end: date) -> list[date]:
        """Days in [start, end] that must be fetched (not cached, or recent)."""
        have = self.cached_days()
        refresh_from = date.today() - timedelta(days=REFRESH_RECENT_DAYS - 1)
        out, d = [], start
        while d <= end:
            if d not in have or d >= refresh_from:
                out.append(d)
            d += timedelta(days=1)
        return out

    def save_daily(self, df: pd.DataFrame):
        if df.empty:
            return
        now = datetime.now().isoformat(timespec="seconds")
        rows = [(self.account, pd.Timestamp(ts).date().isoformat(),
                 *[_to_float(r.get(c)) for c in DAILY_COLS], now)
                for ts, r in df.iterrows()]
        ph = ", ".join(["?"] * (len(DAILY_COLS) + 3))
        with self._conn() as c:
            c.executemany(f"INSERT OR REPLACE INTO daily (account, date, {', '.join(DAILY_COLS)}, "
                          f"fetched_at) VALUES ({ph})", rows)

    def load_daily(self, start: date, end: date) -> pd.DataFrame:
        with self._conn() as c:
            df = pd.read_sql_query(
                f"SELECT date, {', '.join(DAILY_COLS)} FROM daily "
                "WHERE account=? AND date BETWEEN ? AND ? ORDER BY date",
                c, params=(self.account, start.isoformat(), end.isoformat()))
        df["date"] = pd.to_datetime(df["date"])
        df = df.set_index("date")
        return df.apply(pd.to_numeric, errors="coerce")

    # ------------------------------------------------------------------ #
    # Activities
    # ------------------------------------------------------------------ #
    def _coverage(self, kind: str) -> tuple[date, date] | None:
        with self._conn() as c:
            r = c.execute("SELECT start, end FROM coverage WHERE account=? AND kind=?",
                          (self.account, kind)).fetchone()
        return (date.fromisoformat(r[0]), date.fromisoformat(r[1])) if r else None

    def activity_gaps(self, start: date, end: date) -> list[tuple[date, date]]:
        """Date ranges whose activities still have to be fetched."""
        cov = self._coverage("activities")
        if cov is None:
            return [(start, end)]
        lo, hi = cov
        gaps = []
        if start < lo:
            gaps.append((start, lo - timedelta(days=1)))
        refresh_from = min(hi, date.today()) - timedelta(days=REFRESH_RECENT_DAYS - 1)
        if end >= refresh_from:
            gaps.append((max(start, refresh_from), end))
        return gaps

    def save_activities(self, df: pd.DataFrame, start: date, end: date):
        """Store activities and extend the covered date range to [start, end]."""
        if not df.empty:
            rows = [(self.account, int(r["activity_id"]), pd.Timestamp(r["date"]).date().isoformat(),
                     r.get("start"), r.get("type"), r.get("name"),
                     *[_to_float(r.get(c)) for c in ACTIVITY_COLS[5:]])
                    for _, r in df.iterrows() if pd.notna(r.get("activity_id"))]
            ph = ", ".join(["?"] * (len(ACTIVITY_COLS) + 1))
            with self._conn() as c:
                c.executemany(f"INSERT OR REPLACE INTO activities (account, {', '.join(ACTIVITY_COLS)}) "
                              f"VALUES ({ph})", rows)
        cov = self._coverage("activities")
        lo, hi = (min(start, cov[0]), max(end, cov[1])) if cov else (start, end)
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO coverage VALUES (?, 'activities', ?, ?)",
                      (self.account, lo.isoformat(), hi.isoformat()))

    def load_activities(self, start: date, end: date) -> pd.DataFrame:
        with self._conn() as c:
            df = pd.read_sql_query(
                f"SELECT {', '.join(ACTIVITY_COLS)} FROM activities "
                "WHERE account=? AND date BETWEEN ? AND ? ORDER BY date, start",
                c, params=(self.account, start.isoformat(), end.isoformat()))
        df["date"] = pd.to_datetime(df["date"])
        for col in ACTIVITY_COLS[5:]:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df.reset_index(drop=True)

    # ------------------------------------------------------------------ #
    def stats(self) -> dict:
        with self._conn() as c:
            n_days, first, last = c.execute(
                "SELECT COUNT(*), MIN(date), MAX(date) FROM daily WHERE account=?",
                (self.account,)).fetchone()
            n_acts = c.execute("SELECT COUNT(*) FROM activities WHERE account=?",
                               (self.account,)).fetchone()[0]
        return {"days": n_days, "first": first, "last": last, "activities": n_acts}

    def clear(self):
        with self._conn() as c:
            for t in ("daily", "activities", "coverage"):
                c.execute(f"DELETE FROM {t} WHERE account=?", (self.account,))
