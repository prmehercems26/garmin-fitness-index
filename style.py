"""
Visual design: colors, global CSS and small HTML building blocks.

Look: dark, minimal, generous whitespace, large tight headlines and
translucent "glass" cards, inspired by Apple product pages.
"""

from __future__ import annotations

from html import escape

import streamlit as st

# Colors
BG = "#000000"
SURFACE = "rgba(255,255,255,0.04)"
BORDER = "rgba(255,255,255,0.09)"
TEXT = "#f5f5f7"
MUTED = "#86868b"
FAINT = "#48484c"
BLUE = "#2997ff"     # accent and "better than start"
RED = "#ff453a"      # "worse than start"
GRID = "rgba(255,255,255,0.06)"
FONT = '-apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Helvetica Neue", sans-serif'

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [data-testid="stApp"],
[data-testid="stApp"] *:not([data-testid="stIconMaterial"]):not([class*="material-symbols"]) {{
  font-family: {FONT};
  -webkit-font-smoothing: antialiased;
}}

/* Centered narrow column for login and sync screens */
.st-key-narrow {{ max-width: 600px; margin: 0 auto; }}
.st-key-narrow .headline {{ font-size: clamp(2.4rem, 5vw, 3.6rem); }}
[data-testid="stApp"] {{
  background:
    radial-gradient(1200px 600px at 15% -10%, rgba(41,151,255,0.16), transparent 60%),
    radial-gradient(900px 500px at 95% 0%, rgba(140,82,255,0.13), transparent 60%),
    {BG};
  background-attachment: fixed;
}}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stDecoration"], footer, #MainMenu {{ display: none; }}
[data-testid="stMainBlockContainer"] {{ max-width: 1180px; padding-top: 3.5rem; padding-bottom: 6rem; }}

/* Typography */
h1, h2, h3 {{ letter-spacing: -0.025em; color: {TEXT}; }}
.eyebrow {{
  font-size: 0.78rem; font-weight: 600; letter-spacing: 0.18em; text-transform: uppercase;
  background: linear-gradient(90deg, {BLUE}, #a675ff); -webkit-background-clip: text;
  background-clip: text; color: transparent; margin-bottom: 0.6rem;
}}
.headline {{
  font-size: clamp(2.4rem, 5.2vw, 4.2rem); font-weight: 700; line-height: 1.04;
  letter-spacing: -0.035em; color: {TEXT}; margin: 0 0 0.9rem 0;
}}
.headline .grad {{
  background: linear-gradient(90deg, #ffffff 0%, #9fd0ff 45%, #b58cff 100%);
  -webkit-background-clip: text; background-clip: text; color: transparent;
}}
.sub {{ font-size: 1.2rem; line-height: 1.5; color: {MUTED}; max-width: 40rem; margin-bottom: 2.4rem; }}
.section {{
  font-size: 1.75rem; font-weight: 700; letter-spacing: -0.025em; color: {TEXT};
  margin: 3.2rem 0 0.3rem 0;
}}
.section-sub {{ color: {MUTED}; font-size: 1rem; margin-bottom: 1.2rem; }}

/* Glass cards */
.card, [data-testid="stForm"], [data-testid="stExpander"] details {{
  background: {SURFACE};
  border: 1px solid {BORDER} !important;
  border-radius: 22px !important;
  backdrop-filter: blur(24px) saturate(140%);
  -webkit-backdrop-filter: blur(24px) saturate(140%);
}}
[data-testid="stForm"] {{ padding: 1.8rem 1.8rem 1.4rem 1.8rem; }}
.card {{ padding: 1.4rem 1.5rem; height: 100%; }}

/* Hero number */
.hero {{ padding: 2rem 2rem 1.8rem 2rem; }}
.hero .label {{ color: {MUTED}; font-size: 0.95rem; font-weight: 500; }}
.hero .value {{
  font-size: clamp(3.2rem, 8vw, 7.5rem); font-weight: 700; letter-spacing: -0.05em; line-height: 1;
  white-space: nowrap;
  background: linear-gradient(180deg, #ffffff 20%, #7cbcff 100%);
  -webkit-background-clip: text; background-clip: text; color: transparent; margin: 0.4rem 0 0.9rem 0;
}}
.hero .note {{ color: {MUTED}; font-size: 0.9rem; margin-top: 0.9rem; }}

/* KPI tiles */
.kpi .label {{ color: {MUTED}; font-size: 0.85rem; font-weight: 500; }}
.kpi .value {{ color: {TEXT}; font-size: 2.1rem; font-weight: 600; letter-spacing: -0.03em; margin-top: 0.35rem; }}
.kpi .unit {{ color: {MUTED}; font-size: 1rem; font-weight: 500; margin-left: 0.2rem; letter-spacing: 0; }}
.kpi-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; height: 100%; }}

/* Pills */
.pill {{
  display: inline-block; padding: 0.28rem 0.75rem; border-radius: 980px; font-size: 0.85rem; font-weight: 600;
}}
.pill.up {{ background: rgba(41,151,255,0.14); color: #6cb6ff; }}
.pill.down {{ background: rgba(255,69,58,0.14); color: #ff8079; }}
.pill.flat {{ background: rgba(255,255,255,0.08); color: {MUTED}; }}

/* Buttons */
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {{
  background: #0071e3 !important; border: none !important; border-radius: 980px !important;
  padding: 0.55rem 1.4rem !important; font-weight: 500 !important; color: #fff !important;
  transition: background .2s ease, transform .2s ease;
}}
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {{
  background: #0077ed !important; transform: translateY(-1px);
}}
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"] {{
  background: rgba(255,255,255,0.06) !important; border: 1px solid {BORDER} !important;
  border-radius: 980px !important; color: {TEXT} !important; font-weight: 500 !important;
}}
[data-testid="stBaseButton-secondary"]:hover, [data-testid="stBaseButton-secondaryFormSubmit"]:hover {{
  background: rgba(255,255,255,0.11) !important; border-color: rgba(255,255,255,0.18) !important;
}}

/* Inputs */
[data-testid="stTextInput"] input {{ border-radius: 12px; }}
[data-testid="stTextInputRootElement"] {{
  border-radius: 12px !important; background: rgba(255,255,255,0.05) !important; border-color: {BORDER} !important;
}}
label, [data-testid="stWidgetLabel"] p {{ color: {MUTED} !important; font-weight: 500 !important; }}

/* Progress */
[data-testid="stProgress"] > div > div > div {{ background: rgba(255,255,255,0.08); border-radius: 980px; }}
[data-testid="stProgress"] > div > div > div > div {{
  background: linear-gradient(90deg, {BLUE}, #a675ff) !important; border-radius: 980px;
}}

/* Sidebar */
[data-testid="stSidebar"] {{
  background: rgba(10,10,12,0.85); border-right: 1px solid {BORDER};
  backdrop-filter: blur(24px); -webkit-backdrop-filter: blur(24px);
}}
[data-testid="stSidebar"] .side-title {{
  font-size: 0.75rem; letter-spacing: 0.16em; text-transform: uppercase; color: {MUTED};
  font-weight: 600; margin: 1.4rem 0 0.5rem 0;
}}
[data-testid="stSidebar"] .side-note {{ color: {MUTED}; font-size: 0.82rem; line-height: 1.45; }}

/* Disclaimer banner */
.disclaimer {{
  display: flex; gap: 0.9rem; align-items: flex-start;
  max-width: 1180px; margin: 0 auto 2.6rem auto; padding: 0.85rem 1.2rem;
  border-radius: 16px; border: 1px solid rgba(255,214,10,0.22);
  background: linear-gradient(90deg, rgba(255,214,10,0.08), rgba(255,214,10,0.03));
  color: #d9d9de; font-size: 0.86rem; line-height: 1.5;
}}
.disclaimer .tag {{
  flex: none; font-size: 0.68rem; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase;
  color: #ffd60a; border: 1px solid rgba(255,214,10,0.35); border-radius: 980px; padding: 0.18rem 0.6rem;
  margin-top: 0.08rem;
}}
.disclaimer b {{ color: {TEXT}; font-weight: 600; }}

/* Alerts, tabs, divider */
[data-testid="stAlert"] {{ border-radius: 16px; }}
hr {{ border-color: {BORDER} !important; }}
.muted {{ color: {MUTED}; }}
.fineprint {{ color: {FAINT}; font-size: 0.8rem; margin-top: 1rem; }}
</style>
"""


def inject():
    st.html(CSS)


def html(s: str):
    st.markdown(s, unsafe_allow_html=True)


def disclaimer():
    html('<div class="disclaimer"><span class="tag">Disclaimer</span><div>'
         '<b>This is not medical advice.</b> The Fitness Index is an experimental combination of '
         'Garmin metrics. Its components, weights and caps are chosen by hand and are '
         '<b>not scientifically validated</b>, so treat it as a rough personal trend, not as a '
         'measure of health. Talk to a doctor about any health concerns.</div></div>')


def hero_header(eyebrow: str, headline: str, sub: str | None = None):
    sub_html = f'<div class="sub">{sub}</div>' if sub else ""
    html(f'<div class="eyebrow">{escape(eyebrow)}</div><div class="headline">{headline}</div>{sub_html}')


def section(title: str, sub: str | None = None):
    html(f'<div class="section">{escape(title)}</div>'
         + (f'<div class="section-sub">{escape(sub)}</div>' if sub else ""))


def pill(delta: float | None, suffix: str) -> str:
    if delta is None:
        return ""
    cls = "up" if delta > 0.05 else "down" if delta < -0.05 else "flat"
    arrow = "↑" if cls == "up" else "↓" if cls == "down" else "→"
    return f'<span class="pill {cls}">{arrow} {abs(delta):.1f} {escape(suffix)}</span>'


def kpi(label: str, value: str, unit: str = "") -> str:
    u = f'<span class="unit">{escape(unit)}</span>' if unit else ""
    return f'<div class="card kpi"><div class="label">{escape(label)}</div><div class="value">{escape(value)}{u}</div></div>'
