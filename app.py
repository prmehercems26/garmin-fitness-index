"""
Garmin Fitness Index dashboard

Start:  streamlit run app.py
"""

from __future__ import annotations

import io
import zipfile
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import style as ui
from fitness_index import COMPONENTS, COMPONENT_BY_KEY, compute_all, demo_data

st.set_page_config(page_title="Fitness Index", page_icon=":material/monitor_heart:", layout="wide")
ui.inject()
ui.disclaimer()

MIN_DAYS, MAX_DAYS, DEFAULT_DAYS = 42, 365, 120
DEMO_DAYS = 150


# --------------------------------------------------------------------------- #
# Session state
# --------------------------------------------------------------------------- #
def init_state():
    defaults = {"stage": "login", "api": None, "mfa_state": None, "tokens": None, "cache": None,
                "activities": None, "daily": None, "loaded_days": 0, "days": DEFAULT_DAYS,
                "demo": False, "user": None, "last_sync": None, "force_refresh": False,
                "remember": False, "resume_tried": False}
    for k, v in defaults.items():
        st.session_state.setdefault(k, v)


def logout():
    from storage import clear_session
    clear_session()
    for k in list(st.session_state.keys()):
        del st.session_state[k]
    init_state()
    st.session_state.resume_tried = True  # do not resume the session that was just ended


def try_resume() -> bool:
    """Sign in with saved tokens from an earlier "stay signed in" login."""
    from storage import clear_session, load_session
    st.session_state.resume_tried = True
    tokens = load_session()
    if not tokens:
        return False
    from garmin_client import client_from_tokens
    try:
        with st.spinner("Signing you back in ..."):
            api = client_from_tokens(tokens)
    except Exception:  # noqa: BLE001  expired or revoked: fall back to the login form
        clear_session()
        st.session_state.resume_notice = "Your saved session has expired. Please sign in again."
        return False
    st.session_state.update(api=api, tokens=tokens, remember=True, stage="loading")
    return True


init_state()


# --------------------------------------------------------------------------- #
# Login
# --------------------------------------------------------------------------- #
def login_view():
    with st.container(key="narrow"):
        ui.html('<div style="height:6vh"></div>')
        ui.hero_header(
            "Garmin Fitness Index",
            'Your fitness.<br><span class="grad">Measured against you.</span>',
            "One number that tracks how your running efficiency, VO2max, resting heart rate, "
            "sleep and consistency develop compared to your own starting point.")

        if st.session_state.stage == "login":
            if notice := st.session_state.pop("resume_notice", None):
                st.info(notice)
            with st.form("login", border=False):
                email = st.text_input("Email")
                password = st.text_input("Password", type="password")
                days = st.slider("Period (days)", MIN_DAYS, MAX_DAYS, DEFAULT_DAYS, step=7,
                                 help="At least 6 weeks so a baseline and a trend can form. "
                                      "You can change this later.")
                remember = st.checkbox("Stay signed in", value=True,
                                       help="Keeps a Garmin session token on this computer, so you skip "
                                            "the login next time. Your password is never stored. "
                                            "Signing out deletes the token.")
                submitted = st.form_submit_button("Sign in and load data", type="primary",
                                                  width="stretch")
            if submitted:
                if not email or not password:
                    st.error("Please enter email and password.")
                    return
                st.session_state.update(days=days, remember=remember)
                do_login(email, password)

            ui.html('<div style="height:0.6rem"></div>')
            if st.button("Try without login (demo data)", width="stretch"):
                acts, daily = demo_data(DEMO_DAYS)
                st.session_state.update(activities=acts, daily=daily, demo=True, loaded_days=DEMO_DAYS,
                                        days=min(st.session_state.days, DEMO_DAYS),
                                        stage="dashboard", user="Demo")
                st.rerun()
            ui.html('<div class="fineprint">Your password is never stored. It is only passed to Garmin '
                    'for the login. Downloaded data and, if you choose to stay signed in, a session '
                    'token are kept locally on this computer.</div>')

        elif st.session_state.stage == "mfa":
            st.info("Garmin has sent you a verification code (email or app).")
            with st.form("mfa", border=False):
                code = st.text_input("Code")
                ok = st.form_submit_button("Confirm", type="primary", width="stretch")
            if ok and code:
                do_mfa(code)
            if st.button("Cancel", width="stretch"):
                logout()
                st.rerun()


def do_login(email: str, password: str):
    from garmin_client import GarminConnectAuthenticationError, start_login
    try:
        with st.spinner("Connecting to Garmin ..."):
            res = start_login(email, password)
    except GarminConnectAuthenticationError:
        st.error("Login failed. Check email and password.")
        return
    except Exception as e:  # noqa: BLE001
        st.error(f"Garmin rejected the login or is unreachable: {e}")
        return
    if res["status"] == "needs_mfa":
        st.session_state.update(stage="mfa", api=res["api"], mfa_state=res["state"])
    else:
        st.session_state.update(api=res["api"], tokens=res["tokens"], stage="loading")
    st.rerun()


def do_mfa(code: str):
    from garmin_client import finish_mfa
    try:
        api, tokens = finish_mfa(st.session_state.api, st.session_state.mfa_state, code)
    except Exception as e:  # noqa: BLE001
        st.error(f"Code was not accepted: {e}")
        return
    st.session_state.update(api=api, tokens=tokens, mfa_state=None, stage="loading")
    st.rerun()


# --------------------------------------------------------------------------- #
# Loading (incremental, through the local cache)
# --------------------------------------------------------------------------- #
def get_cache():
    from garmin_client import account_identifier
    from storage import Cache, account_key
    if st.session_state.cache is None:
        st.session_state.cache = Cache(account_key(account_identifier(st.session_state.api)))
    return st.session_state.cache


def loading_view():
    from garmin_client import sync
    api = st.session_state.api
    if st.session_state.user is None:
        try:
            st.session_state.user = api.get_full_name()
        except Exception:  # noqa: BLE001
            st.session_state.user = None

    cache = get_cache()
    if st.session_state.force_refresh:
        cache.clear()
        st.session_state.force_refresh = False

    days = st.session_state.days
    with st.container(key="narrow"):
        ui.html('<div style="height:14vh"></div>')
        ui.hero_header("Syncing", "Loading your data.",
                       f"Last {days} days. Days already stored on this computer are taken from the "
                       "cache, only new days are requested from Garmin.")
        bar = st.progress(0.0, text="Checking cache ...")
        acts, daily, summary = sync(api, cache, days,
                                    progress=lambda p, t: bar.progress(min(p, 1.0), text=t))
    if st.session_state.remember:
        from storage import save_session
        try:
            save_session(api.client.dumps())  # tokens may have been refreshed during the sync
        except Exception:  # noqa: BLE001
            pass
    st.session_state.update(activities=acts, daily=daily, loaded_days=days, stage="dashboard",
                            last_sync=summary)
    st.rerun()


# --------------------------------------------------------------------------- #
# Charts
# --------------------------------------------------------------------------- #
def style_fig(fig: go.Figure, height: int = 320) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=4, r=4, t=8, b=4),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=ui.FONT, color=ui.MUTED, size=12),
        hovermode="x unified", showlegend=False,
        hoverlabel=dict(bgcolor="#1c1c1e", bordercolor=ui.BORDER, font=dict(color=ui.TEXT, family=ui.FONT)))
    fig.update_xaxes(showgrid=False, showline=False, ticks="", tickfont=dict(color=ui.MUTED))
    fig.update_yaxes(gridcolor=ui.GRID, zeroline=False, showline=False, ticks="",
                     tickfont=dict(color=ui.MUTED))
    return fig


def index_chart(idx: pd.Series) -> go.Figure:
    s = idx.dropna()
    lo, hi = float(s.min()), float(s.max())
    pad = max(2.0, (hi - lo) * 0.15)
    ymin, ymax = min(lo, 100) - pad, max(hi, 100) + pad
    fig = go.Figure()
    fig.add_hline(y=100, line=dict(color=ui.FAINT, width=1, dash="dot"),
                  annotation_text="Starting level 100", annotation_position="bottom right",
                  annotation_font=dict(color=ui.MUTED, size=11))
    fig.add_trace(go.Scatter(
        x=s.index, y=s.values, mode="lines", line=dict(color=ui.BLUE, width=2, shape="spline", smoothing=0.6),
        fill="tozeroy",
        fillgradient=dict(type="vertical", start=ymin, stop=ymax,
                          colorscale=[[0, "rgba(41,151,255,0)"], [1, "rgba(41,151,255,0.28)"]]),
        name="Fitness Index", hovertemplate="%{y:.1f}<extra>Index</extra>"))
    fig.update_yaxes(range=[ymin, ymax])
    return style_fig(fig, 360)


def components_bar(latest: pd.Series) -> go.Figure:
    latest = latest.dropna().sort_values()
    labels = [COMPONENT_BY_KEY[k].label for k in latest.index]
    colors = [ui.BLUE if v >= 100 else ui.RED for v in latest.values]
    fig = go.Figure(go.Bar(
        x=latest.values - 100, y=labels, base=100, orientation="h",
        marker=dict(color=colors, cornerradius=4), width=0.55,
        text=[f"{v:.0f}" for v in latest.values], textposition="outside",
        textfont=dict(color=ui.TEXT, size=12), cliponaxis=False,
        hovertemplate="%{y}: %{text}<extra></extra>"))
    fig.add_vline(x=100, line=dict(color=ui.FAINT, width=1))
    lo, hi = min(90, latest.min() - 6), max(110, latest.max() + 6)
    fig.update_xaxes(range=[lo, hi], gridcolor=ui.GRID, showgrid=True)
    fig.update_yaxes(showgrid=False, tickfont=dict(color=ui.TEXT, size=13))
    fig.update_layout(hovermode="closest")
    return style_fig(fig, 360)


def levels_grid(levels: pd.DataFrame) -> go.Figure:
    keys = [c.key for c in COMPONENTS if c.key in levels and levels[c.key].notna().any()]
    cols = 3
    rows = (len(keys) + cols - 1) // cols
    titles = []
    for k in keys:
        c = COMPONENT_BY_KEY[k]
        unit = c.unit
        if k == "sleep":
            unit = "score" if levels.attrs.get("sleep_source") == "sleep_score" else "h"
        titles.append(f"{c.label}  ·  {unit}")
    fig = make_subplots(rows=rows, cols=cols, subplot_titles=titles,
                        vertical_spacing=0.2 if rows > 1 else 0.1, horizontal_spacing=0.06)
    for i, k in enumerate(keys):
        s = levels[k].dropna()
        fig.add_trace(go.Scatter(x=s.index, y=s.values, mode="lines",
                                 line=dict(color=ui.BLUE, width=2), name=COMPONENT_BY_KEY[k].label,
                                 hovertemplate="%{y:.2f}"),
                      row=i // cols + 1, col=i % cols + 1)
    fig.update_annotations(font=dict(color=ui.TEXT, size=14, family=ui.FONT), xanchor="left")
    for i, a in enumerate(fig.layout.annotations):  # left-align each title with its chart
        a.x = fig.layout[f"xaxis{i + 1 if i else ''}"].domain[0]
    fig = style_fig(fig, 250 * rows)
    fig.update_layout(margin=dict(l=4, r=4, t=36, b=4))
    fig.update_xaxes(nticks=4)
    fig.update_yaxes(nticks=4)
    return fig


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
def sidebar() -> tuple[dict[str, float], int]:
    sb = st.sidebar
    demo = st.session_state.demo
    max_days = DEMO_DAYS if demo else MAX_DAYS

    sb.markdown('<div class="side-title">Period</div>', unsafe_allow_html=True)
    with sb.form("period", border=False):
        days = st.slider("Days", MIN_DAYS, max_days, min(st.session_state.days, max_days), step=7,
                         label_visibility="collapsed")
        apply = st.form_submit_button("Apply", type="primary", width="stretch")
    if apply and days != st.session_state.days:
        st.session_state.days = days
        if not demo and days > st.session_state.loaded_days:
            st.session_state.stage = "loading"
        st.rerun()

    if not demo:
        if sb.button("Sync latest data", width="stretch"):
            st.session_state.stage = "loading"
            st.rerun()
        s = st.session_state.last_sync
        info = get_cache().stats()
        note = f"{info['days']} days and {info['activities']} activities stored locally."
        if s:
            note += f" Last sync: {s['days_fetched']} days from Garmin, {s['days_cached']} from cache."
        sb.markdown(f'<div class="side-note">{escape(note)}</div>', unsafe_allow_html=True)
    else:
        sb.markdown(f'<div class="side-note">Demo data covers {DEMO_DAYS} days.</div>',
                    unsafe_allow_html=True)

    sb.markdown('<div class="side-title">Weights</div>', unsafe_allow_html=True)
    weights = {}
    with sb.expander("Component weights"):
        st.caption("Missing components are excluded automatically.")
        for c in COMPONENTS:
            weights[c.key] = st.slider(c.label, 0.0, 0.5, c.default_weight, 0.05, help=c.help)
        baseline_days = st.slider("Baseline (first x days)", 14, 56, 28, 7)

    sb.markdown('<div class="side-title">Account</div>', unsafe_allow_html=True)
    if not demo and sb.button("Re-download everything", width="stretch",
                              help="Deletes the local cache for this account and downloads all days again."):
        st.session_state.force_refresh = True
        st.session_state.stage = "loading"
        st.rerun()
    if sb.button("Sign out", width="stretch"):
        logout()
        st.rerun()
    return weights, baseline_days


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
def export_zip(acts: pd.DataFrame, daily: pd.DataFrame, res: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("activities.csv", acts.to_csv(index=False))
        z.writestr("daily.csv", daily.to_csv())
        out = res["scores"].copy()
        out["fitness_index"] = res["index"]
        z.writestr("fitness_index.csv", out.to_csv())
    return buf.getvalue()


def window(acts: pd.DataFrame, daily: pd.DataFrame, days: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Restrict the loaded data to the last `days` days."""
    if daily.empty:
        return acts, daily
    start = daily.index.max().normalize() - pd.Timedelta(days=days - 1)
    acts = acts[acts["date"] >= start].reset_index(drop=True) if not acts.empty else acts
    return acts, daily[daily.index >= start]


def dashboard_view():
    weights, baseline_days = sidebar()
    acts, daily = window(st.session_state.activities, st.session_state.daily, st.session_state.days)
    if daily.empty:
        st.warning("No data available for this period.")
        return
    res = compute_all(acts, daily, weights, baseline_days)
    idx = res["index"].dropna()

    who = st.session_state.user or "Your account"
    period = f"{daily.index.min():%b %d, %Y} – {daily.index.max():%b %d, %Y}"
    ui.hero_header(f"{who} · {st.session_state.days} days" + (" · demo data" if st.session_state.demo else ""),
                   'Fitness <span class="grad">Index</span>', period)

    if idx.empty:
        if not any(w > 0 for w in weights.values()):
            st.warning("All component weights are 0. Raise at least one weight in the sidebar.")
        else:
            st.warning("Not enough data for an index. Choose a longer period.")
        return

    now = idx.iloc[-1]
    week_ago = idx[idx.index <= idx.index[-1] - pd.Timedelta(days=7)]
    d7 = now - week_ago.iloc[-1] if not week_ago.empty else None

    runs = acts[acts["type"].str.contains("running", na=False)] if not acts.empty else acts
    last28 = daily.index.max() - pd.Timedelta(days=27)
    km28 = runs.loc[runs["date"] >= last28, "distance_km"].sum() if not runs.empty else 0

    lv = res["levels"]

    def last(key):
        return lv[key].dropna().iloc[-1] if key in lv and lv[key].notna().any() else None

    tiles = []
    if (v := last("vo2max")) is not None:
        tiles.append(ui.kpi("VO2max", f"{v:.0f}", "ml/kg/min"))
    if (v := last("rhr")) is not None:
        tiles.append(ui.kpi("Resting heart rate · 14 d", f"{v:.0f}", "bpm"))
    if (v := last("efficiency")) is not None:
        tiles.append(ui.kpi("Running efficiency", f"{v:.2f}", "m/beat"))
    tiles.append(ui.kpi("Running distance · 28 d", f"{km28:.0f}", "km"))

    c1, c2 = st.columns([1, 1.25], gap="medium")
    c1.markdown(
        f'<div class="card hero"><div class="label">Today</div><div class="value">{now:.1f}</div>'
        f'{ui.pill(d7, "vs. last week")}'
        f'<div class="note">{now - 100:+.1f} points vs. your starting level of 100.</div></div>',
        unsafe_allow_html=True)
    c2.markdown(f'<div class="kpi-grid">{"".join(tiles)}</div>', unsafe_allow_html=True)

    ui.section("Over time", "Weighted index, 100 equals your level during the first "
                            f"{baseline_days} days of the period.")
    st.plotly_chart(index_chart(res["index"]), width="stretch", config={"displayModeBar": False})

    ui.section("Components today", "Blue is above your starting level, red is below.")
    st.plotly_chart(components_bar(res["scores"].ffill().iloc[-1]), width="stretch",
                    config={"displayModeBar": False})

    ui.section("In detail", "Smoothed daily values in their own units.")
    st.plotly_chart(levels_grid(lv), width="stretch", config={"displayModeBar": False})

    missing = [c.label for c in COMPONENTS if c.key not in res["baselines"]]
    if missing:
        st.info("No data, therefore not in the index: " + ", ".join(missing))

    ui.section("Method & data")
    with st.expander("How the index is calculated"):
        st.markdown(
            "Each component is compared to your own starting level "
            f"(median of the first {baseline_days} days = 100). Values above 100 mean improvement. "
            "Resting heart rate is inverted, because lower is better. "
            "Each component is capped at 70 to 130 so a single outlier cannot dominate the index. "
            "The index is the weighted average.\n\n"
            + "\n".join(f"- **{c.label}** ({weights[c.key]:.2f}): {c.help}" for c in COMPONENTS)
        )

    with st.expander("Raw data"):
        t1, t2 = st.tabs(["Activities", "Daily values"])
        t1.dataframe(acts, width="stretch", hide_index=True)
        t2.dataframe(daily, width="stretch")
        st.download_button("All data as ZIP (CSV)", export_zip(acts, daily, res),
                           file_name="garmin_fitness_index.zip", mime="application/zip")


# --------------------------------------------------------------------------- #
# Router
# --------------------------------------------------------------------------- #
if st.session_state.stage == "login" and not st.session_state.resume_tried and try_resume():
    st.rerun()

stage = st.session_state.stage
if stage in ("login", "mfa"):
    login_view()
elif stage == "loading":
    loading_view()
else:
    dashboard_view()
