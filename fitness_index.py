"""
Fitness-Index Berechnung.

Reine Logik ohne Garmin- oder UI-Abhaengigkeit, damit man sie einzeln testen kann.

Idee: Jede Komponente wird relativ zur eigenen Baseline gemessen
(Median der ersten BASELINE_DAYS Tage im Zeitraum = 100).
Der Index ist der gewichtete Mittelwert aller Komponenten, fuer die Daten da sind.
Fehlt eine Komponente (z. B. HRV bei Uhren ohne HRV), werden die Gewichte
der restlichen Komponenten automatisch neu normiert.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

BASELINE_DAYS = 28
CLIP_LOW, CLIP_HIGH = 70.0, 130.0  # verhindert, dass eine Komponente alles dominiert


@dataclass(frozen=True)
class Component:
    key: str
    label: str
    unit: str
    higher_is_better: bool
    default_weight: float
    help: str


COMPONENTS: list[Component] = [
    Component("efficiency", "Running efficiency", "m/beat", True, 0.30,
              "Meters per heartbeat on runs of 3 km or more (speed divided by average heart rate). "
              "Rolling 28-day median."),
    Component("vo2max", "VO2max", "ml/kg/min", True, 0.25,
              "Garmin VO2max estimate, last known value."),
    Component("rhr", "Resting heart rate", "bpm", False, 0.20,
              "Median of the last 14 days. Lower is better."),
    Component("sleep", "Sleep", "score/h", True, 0.15,
              "Garmin Sleep Score if available, otherwise sleep duration in hours. 14-day mean."),
    Component("consistency", "Training consistency", "days/week", True, 0.10,
              "Active training days per week, rolling over 28 days."),
    Component("hrv", "HRV", "ms", True, 0.10,
              "Overnight HRV (only on watches with HRV Status). 14-day mean."),
]
COMPONENT_BY_KEY = {c.key: c for c in COMPONENTS}

RUN_TYPES = ("running",)  # trifft running, treadmill_running, trail_running, track_running ...


# --------------------------------------------------------------------------- #
# Rohmetriken
# --------------------------------------------------------------------------- #
def run_efficiency(activities: pd.DataFrame, min_km: float = 3.0) -> pd.Series:
    """Meter pro Herzschlag je Lauf, indexiert nach Datum."""
    if activities.empty:
        return pd.Series(dtype=float)
    runs = activities[
        activities["type"].str.contains("|".join(RUN_TYPES), na=False)
        & (activities["distance_km"] >= min_km)
        & (activities["avg_hr"] > 60)
        & (activities["duration_min"] > 0)
    ].copy()
    if runs.empty:
        return pd.Series(dtype=float)
    speed_m_per_min = runs["distance_km"] * 1000 / runs["duration_min"]
    runs["eff"] = speed_m_per_min / runs["avg_hr"]
    return runs.groupby("date")["eff"].mean().sort_index()


def _daily_index(start: pd.Timestamp, end: pd.Timestamp) -> pd.DatetimeIndex:
    return pd.date_range(start.normalize(), end.normalize(), freq="D")


def build_levels(activities: pd.DataFrame, daily: pd.DataFrame) -> pd.DataFrame:
    """Geglättete Tageswerte (Levels) je Komponente."""
    dates = []
    if not activities.empty:
        dates += [activities["date"].min(), activities["date"].max()]
    if not daily.empty:
        dates += [daily.index.min(), daily.index.max()]
    if not dates:
        return pd.DataFrame()
    idx = _daily_index(min(dates), max(dates))
    levels = pd.DataFrame(index=idx)
    d = daily.reindex(idx) if not daily.empty else pd.DataFrame(index=idx)

    # Laufeffizienz: rollierender Median ueber Laeufe der letzten 28 Tage
    eff = run_efficiency(activities)
    if not eff.empty:
        eff_roll = eff.rolling("28D", min_periods=1).median()
        levels["efficiency"] = eff_roll.reindex(idx).ffill()

    # VO2max: letzter bekannter Wert (Aktivitaeten + Tageswerte kombiniert)
    vo2 = pd.Series(np.nan, index=idx)
    if "vo2max" in d:
        vo2 = d["vo2max"].copy()
    if not activities.empty and "vo2max" in activities:
        act_vo2 = activities.dropna(subset=["vo2max"]).groupby("date")["vo2max"].max()
        vo2 = vo2.combine_first(act_vo2.reindex(idx))
    if vo2.notna().any():
        levels["vo2max"] = vo2.ffill()

    if "rhr" in d and d["rhr"].notna().sum() >= 3:
        levels["rhr"] = d["rhr"].rolling("14D", min_periods=3).median()

    sleep_col = None
    if "sleep_score" in d and d["sleep_score"].notna().sum() >= 7:
        sleep_col = "sleep_score"
    elif "sleep_hours" in d and d["sleep_hours"].notna().sum() >= 7:
        sleep_col = "sleep_hours"
    if sleep_col:
        levels["sleep"] = d[sleep_col].rolling("14D", min_periods=3).mean()
        levels.attrs["sleep_source"] = sleep_col

    if "hrv" in d and d["hrv"].notna().sum() >= 7:
        levels["hrv"] = d["hrv"].rolling("14D", min_periods=3).mean()

    # Konstanz: aktive Tage pro Woche (jede Aktivitaet zaehlt, Padel, Gym usw.)
    active = pd.Series(0.0, index=idx)
    if not activities.empty:
        active_days = activities["date"].dt.normalize().unique()
        active.loc[active.index.isin(active_days)] = 1.0
    levels["consistency"] = active.rolling("28D", min_periods=7).mean() * 7.0

    return levels


# --------------------------------------------------------------------------- #
# Scores und Index
# --------------------------------------------------------------------------- #
def baselines(levels: pd.DataFrame, baseline_days: int = BASELINE_DAYS) -> dict[str, float]:
    """Baseline je Komponente: Median der ersten baseline_days Tage mit Daten."""
    out = {}
    for col in levels.columns:
        s = levels[col].dropna()
        if s.empty:
            continue
        window = s[s.index < s.index[0] + pd.Timedelta(days=baseline_days)]
        val = float(window.median())
        if col == "consistency":
            val = max(val, 1.0)  # verhindert Division durch ~0 bei Trainingspause zu Beginn
        if val > 0:
            out[col] = val
    return out


def component_scores(levels: pd.DataFrame, base: dict[str, float]) -> pd.DataFrame:
    """Score je Komponente in % der Baseline (100 = Startniveau)."""
    scores = pd.DataFrame(index=levels.index)
    for key, b in base.items():
        comp = COMPONENT_BY_KEY[key]
        ratio = levels[key] / b if comp.higher_is_better else b / levels[key]
        scores[key] = (ratio * 100).clip(CLIP_LOW, CLIP_HIGH)
    return scores


def fitness_index(scores: pd.DataFrame, weights: dict[str, float]) -> pd.Series:
    """Gewichteter Mittelwert. Fehlende Komponenten werden pro Tag herausgerechnet."""
    cols = [c for c in scores.columns if weights.get(c, 0) > 0]
    if not cols:
        return pd.Series(np.nan, index=scores.index)
    w = pd.Series({c: weights[c] for c in cols})
    vals = scores[cols]
    mask = vals.notna()
    num = (vals.fillna(0) * w).sum(axis=1)
    den = (mask * w).sum(axis=1)
    return (num / den).where(den > 0)


def compute_all(activities: pd.DataFrame, daily: pd.DataFrame,
                weights: dict[str, float] | None = None,
                baseline_days: int = BASELINE_DAYS) -> dict:
    """Komplette Pipeline. Gibt alles zurueck, was das Dashboard braucht."""
    weights = weights or {c.key: c.default_weight for c in COMPONENTS}
    levels = build_levels(activities, daily)
    if levels.empty:
        return {"levels": levels, "baselines": {}, "scores": pd.DataFrame(), "index": pd.Series(dtype=float)}
    base = baselines(levels, baseline_days)
    scores = component_scores(levels, base)
    idx = fitness_index(scores, weights)
    return {"levels": levels, "baselines": base, "scores": scores, "index": idx}


# --------------------------------------------------------------------------- #
# Demo Daten (fuer Praesentation ohne Garmin Login)
# --------------------------------------------------------------------------- #
def demo_data(days: int = 150, seed: int = 7) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    end = pd.Timestamp.today().normalize()
    idx = pd.date_range(end - pd.Timedelta(days=days - 1), end, freq="D")
    t = np.linspace(0, 1, days)

    daily = pd.DataFrame(index=idx)
    daily["rhr"] = (52 - 4 * t + rng.normal(0, 1.2, days)).round()
    daily["sleep_score"] = (72 + 6 * t + rng.normal(0, 7, days)).clip(30, 100).round()
    daily["sleep_hours"] = (7.0 + 0.3 * t + rng.normal(0, 0.6, days)).round(2)
    daily["body_battery_max"] = (70 + 15 * t + rng.normal(0, 8, days)).clip(5, 100).round()
    daily["stress_avg"] = (35 - 5 * t + rng.normal(0, 6, days)).clip(5, 90).round()
    daily["hrv"] = np.nan
    daily["vo2max"] = np.nan

    rows = []
    for i, day in enumerate(idx):
        p = rng.random()
        if p < 0.38:  # Lauf
            km = float(np.clip(rng.normal(7 + 4 * t[i], 2), 3, 21))
            pace = float(rng.normal(5.6 - 0.45 * t[i], 0.25))  # min/km
            hr = float(rng.normal(152 - 5 * t[i], 5))
            rows.append(dict(date=day, type="running", name="Run", distance_km=round(km, 2),
                             duration_min=round(km * pace, 1), avg_hr=round(hr),
                             vo2max=round(48 + 4 * t[i] + rng.normal(0, 0.3))))
        elif p < 0.50:
            rows.append(dict(date=day, type="other", name="Padel", distance_km=0.0,
                             duration_min=90.0, avg_hr=135, vo2max=np.nan))
        elif p < 0.58:
            rows.append(dict(date=day, type="hiit", name="Calisthenics", distance_km=0.0,
                             duration_min=45.0, avg_hr=120, vo2max=np.nan))
    activities = pd.DataFrame(rows)
    activities["date"] = pd.to_datetime(activities["date"])
    return activities, daily
