import hashlib
import hmac
import html
import json
import os
import re
import uuid
from datetime import datetime, date, timedelta

import pandas as pd
import streamlit as st
from google import genai
from google.genai import types

st.set_page_config(page_title="Study Buddy | AI Study Assistant", page_icon="📚", layout="wide")


# ---------- settings: environment variables first, then Streamlit secrets ----------
def get_secret(name, default=""):
    value = os.environ.get(name)
    if value:
        return value
    try:
        value = st.secrets.get(name)
        if value:
            return str(value)
    except Exception:
        pass
    return default


# Primary model first, then fallbacks that are tried automatically if it is
# renamed, overloaded or rate limited. Edit this list or set GEMINI_MODEL.
MODEL = get_secret("GEMINI_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODELS = ["gemini-2.5-flash-lite", "gemini-2.5-flash"]
MODELS = [MODEL] + [m for m in FALLBACK_MODELS if m != MODEL]

# Data lives next to app.py by default. On hosting that wipes files on restart,
# point DATA_DIR at a persistent disk, and tell students to use Backup / restore.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = get_secret("DATA_DIR", os.path.join(BASE_DIR, "data"))
os.makedirs(DATA_DIR, exist_ok=True)
STUDENTS_FILE = os.path.join(DATA_DIR, "students.json")
ATTEMPTS_FILE = os.path.join(DATA_DIR, "login_attempts.json")
LEGACY_FILE = os.path.join(BASE_DIR, "saved_quizzes.json")  # from before accounts existed
ADMIN_PASSWORD = get_secret("ADMIN_PASSWORD")  # optional, for the teacher view

API_KEY = get_secret("GEMINI_API_KEY") or get_secret("GOOGLE_API_KEY")
if not API_KEY:
    st.error("The Gemini API key is missing. Set GEMINI_API_KEY as an environment variable "
             "or in .streamlit/secrets.toml, then restart the app.")
    st.stop()
client = genai.Client(api_key=API_KEY)

MAX_UPLOAD_MB = 10
MAX_BACKUP_MB = 5
MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 5

LEVEL_TITLES = ["Beginner", "Learner", "Scholar", "Achiever", "Master", "Expert"]
TAB_NAMES = ["Notes", "Flashcards", "Quiz", "Progress"]
BRAND = "#8B80E0"

LEVELS = ["School student", "College student", "Preparing for an exam", "Other"]
LANGS = ["English", "Hindi", "Hinglish (Hindi written in English letters)"]
CLASSES = [f"Class {n}" for n in range(6, 13)]
BOARDS = ["CBSE", "RBSE (Rajasthan)", "ICSE / ISC", "Other state board", "Other"]
STREAMS = ["Science (PCM)", "Science (PCB)", "Commerce", "Arts / Humanities", "Not decided"]
COLLEGE_YEARS = ["1st year", "2nd year", "3rd year", "4th year", "Postgraduate"]
EXAMS = ["JEE (Main / Advanced)", "NEET", "UPSC (Civil Services)", "SSC", "Banking (IBPS / SBI)",
         "CUET", "GATE", "CAT", "RPSC / State PSC", "Other"]
TARGET_YEARS = [date.today().year + i for i in range(0, 4)]

# ---------- styling ----------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap');

:root {
  color-scheme: light;
  --ink: #2F3350; --muted: #6B7090; --line: #E8E6F3;
  --violet: #6D63C9; --violet-d: #5B51B8; --violet-l: #E9E5FA;
}

.stApp {font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif; color: var(--ink);}
h1, h2, h3, .hero h1, .stat-value, .lvlbox .title, .score .big, .fcard, .auth-title, .steps-title, .st-t {
  font-family: 'Plus Jakarta Sans', 'Inter', sans-serif !important; letter-spacing: -0.02em;}

#MainMenu, footer {visibility: hidden;}
header[data-testid="stHeader"] {background: transparent;}

/* soft pastel canvas with blurred colour glows */
.stApp {
  background:
    radial-gradient(540px 400px at 5% 0%, rgba(196,186,245,.50), transparent 70%),
    radial-gradient(560px 440px at 98% 6%, rgba(176,224,244,.50), transparent 70%),
    radial-gradient(520px 420px at 50% 102%, rgba(190,235,212,.42), transparent 70%),
    #FAF8FF;
  background-attachment: fixed;
}
.block-container {padding-top: 1.8rem; max-width: 1180px;}
section[data-testid="stSidebar"] {background: linear-gradient(180deg, #F1EDFE 0%, #E9F3FB 100%); border-right: 1px solid var(--line);}

/* ===== text stays readable in light OR dark Streamlit theme ===== */
.stApp :is(label, p, li, h1, h2, h3, h4, h5, h6, summary, small) {color: var(--ink) !important;}
.stApp [data-testid="stCaptionContainer"] :is(p, span, div), .stApp [data-testid="stCaptionContainer"] {color: var(--muted) !important;}
.stApp input[type="text"], .stApp input[type="password"], .stApp textarea {
  background: #FFFFFF !important; color: var(--ink) !important; -webkit-text-fill-color: var(--ink) !important; caret-color: var(--ink);}
.stApp input::placeholder, .stApp textarea::placeholder {color: #9A9DB8 !important; opacity: 1; -webkit-text-fill-color: #9A9DB8 !important;}
.stApp div[data-baseweb="input"], .stApp div[data-baseweb="base-input"], .stApp div[data-baseweb="textarea"] {
  background: #FFFFFF !important; border-radius: 14px !important;}
.stApp div[data-baseweb="input"] {border: 1.5px solid #DAD6EE !important;}
.stApp div[data-baseweb="textarea"] {border: 1.5px solid #DAD6EE !important;}
.stApp div[data-baseweb="input"]:focus-within, .stApp div[data-baseweb="textarea"]:focus-within {
  border-color: #8F86E0 !important; box-shadow: 0 0 0 3px rgba(143,134,224,.22);}
.stApp div[data-baseweb="select"] > div {background: #FFFFFF !important; border: 1.5px solid #DAD6EE !important; border-radius: 14px !important;}
.stApp div[data-baseweb="select"] :is(div, span, input) {color: var(--ink) !important; -webkit-text-fill-color: var(--ink) !important;}
div[data-baseweb="popover"] :is(ul, div[role="listbox"]) {background: #FFFFFF !important;}
div[data-baseweb="popover"] li {color: var(--ink) !important; background: #FFFFFF !important;}
div[data-baseweb="popover"] li:hover {background: #F1EDFE !important;}
.stApp [data-testid="stSlider"] :is(div, span, p) {color: var(--ink) !important;}
.stApp [data-testid="stFileUploaderDropzone"] {background: #F6F4FF !important; border: 1.5px dashed #CFC9EE !important; border-radius: 16px !important;}
.stApp [data-testid="stFileUploaderDropzone"] :is(span, small, p, div) {color: var(--ink) !important;}
.stApp [data-testid="stFileUploaderDropzone"] button {background: #FFFFFF !important; border: 1px solid #CFC9EE !important; border-radius: 10px !important;}
.stApp [data-testid="stFileUploaderDropzone"] button :is(p, span) {color: var(--violet-d) !important;}
.stApp [data-testid="stExpander"] :is(summary, summary *) {color: var(--ink) !important;}
.stApp div[data-testid="stAlert"] :is(p, span, div) {color: var(--ink) !important;}

/* ===== hero banner ===== */
.hero {position: relative; overflow: hidden;
  background: linear-gradient(120deg, #E4DEFA 0%, #D9ECFA 55%, #D8F1E4 100%);
  border: 1px solid rgba(255,255,255,.85); border-radius: 28px; padding: 38px 44px; margin-bottom: 26px;
  box-shadow: 0 18px 40px rgba(109,99,201,.14);}
.hero::before {content: ""; position: absolute; right: -70px; top: -90px; width: 280px; height: 280px;
  border-radius: 50%; background: rgba(255,255,255,.45);}
.hero::after {content: ""; position: absolute; left: 38%; bottom: -110px; width: 220px; height: 220px;
  border-radius: 50%; background: rgba(253,235,221,.60);}
.hero > * {position: relative; z-index: 1;}
.hero .eyebrow {display: inline-block; background: rgba(255,255,255,.75); color: var(--violet-d);
  font-size: .72rem; font-weight: 700; letter-spacing: .16em; text-transform: uppercase;
  padding: 5px 14px; border-radius: 999px; margin-bottom: 14px;}
.stApp .hero h1 {color: var(--ink) !important; font-size: 2.7rem; margin: 0; padding: 0; font-weight: 800; line-height: 1.12;}
.stApp .hero p {color: #55597A !important; margin: 12px 0 0 0; font-size: 1.04rem; max-width: 600px; line-height: 1.65;}
.chip {display: inline-block; background: rgba(255,255,255,.75); color: #4B4F72; font-size: .82rem;
  font-weight: 600; padding: 6px 14px; border-radius: 999px; margin: 20px 8px 0 0;
  border: 1px solid rgba(109,99,201,.18);}
.hero .deco {position: absolute !important; right: 48px; top: 50%; transform: translateY(-50%);
  display: flex; gap: 14px; z-index: 1;}
.hero .deco span {display: inline-flex; width: 70px; height: 70px; align-items: center; justify-content: center;
  background: rgba(255,255,255,.72); border-radius: 22px; font-size: 1.9rem;
  box-shadow: 0 10px 24px rgba(109,99,201,.16);}
.hero .deco span:nth-child(1) {transform: rotate(-8deg);}
.hero .deco span:nth-child(2) {transform: translateY(18px) rotate(5deg);}
.hero .deco span:nth-child(3) {transform: rotate(-3deg);}

/* ===== buttons ===== */
.stButton > button, .stDownloadButton > button {
  background: linear-gradient(135deg, #7468D4 0%, #6159C2 100%); color: #FFFFFF; border: none; border-radius: 14px;
  font-weight: 600; padding: .55rem 1.3rem; box-shadow: 0 6px 16px rgba(109,99,201,.28);
  transition: transform .15s ease, box-shadow .2s ease;}
.stApp .stButton > button :is(p, span), .stApp .stDownloadButton > button :is(p, span) {color: #FFFFFF !important;}
.stButton > button:hover, .stDownloadButton > button:hover {transform: translateY(-2px); box-shadow: 0 12px 24px rgba(109,99,201,.36);}
.stButton > button:focus:not(:active), .stDownloadButton > button:focus:not(:active) {box-shadow: 0 0 0 3px rgba(143,134,224,.35);}

/* ===== expanders ===== */
div[data-testid="stExpander"] {border: 1px solid var(--line); border-radius: 22px; background: #FFFFFF;
  box-shadow: 0 6px 20px rgba(109,99,201,.07);}
div[data-testid="stAlert"] {border-radius: 16px;}

/* ===== radio pills (tabs and account switch) ===== */
.stApp div[data-testid="stRadio"] > div[role="radiogroup"] {gap: 10px;}
.stApp div[data-testid="stRadio"] > div[role="radiogroup"] > label {
  background: #FFFFFF; border: 1.5px solid var(--line); padding: 8px 18px; border-radius: 14px;
  transition: all .15s ease; margin: 0;}
.stApp div[data-testid="stRadio"] > div[role="radiogroup"] > label:hover {border-color: #A59CE8; background: #FBFAFF;}
.stApp div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) {
  background: var(--violet-l); border-color: #9C92E6; box-shadow: 0 4px 12px rgba(109,99,201,.16);}
.stApp div[data-testid="stRadio"] > div[role="radiogroup"] > label:has(input:checked) p {color: var(--violet-d) !important; font-weight: 700;}
.menu-line {border-bottom: 1px solid var(--line); margin: 8px 0 22px 0;}

/* ===== stat cards with icon bubbles ===== */
.stat {display: flex; align-items: center; gap: 14px; background: #FFFFFF; border: 1px solid var(--line);
  border-radius: 22px; padding: 16px 18px; box-shadow: 0 8px 22px rgba(109,99,201,.08);
  transition: transform .18s ease, box-shadow .18s ease;}
.stat:hover {transform: translateY(-3px); box-shadow: 0 14px 28px rgba(109,99,201,.14);}
.stat .ico {flex: 0 0 48px; width: 48px; height: 48px; border-radius: 16px; display: flex;
  align-items: center; justify-content: center; font-size: 1.4rem;}
.stat.t1 .ico {background: #E9E5FA;} .stat.t2 .ico {background: #DDF0FA;} .stat.t3 .ico {background: #DDF3E8;}
.stat.t4 .ico {background: #FDEBDD;} .stat.t5 .ico {background: #FFF4D6;}
.stat.noico {display: block; border-top: 4px solid #C9C3E8;}
.stat .txt {min-width: 0;}
.stat-label {font-size: .66rem; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: var(--muted);}
.stat-value {font-size: 1.75rem; font-weight: 800; color: var(--ink); line-height: 1.2; margin-top: 2px;}

/* ===== sidebar cards ===== */
.lvlbox {background: rgba(255,255,255,.85); border: 1px solid var(--line); border-radius: 18px; padding: 14px 16px;
  margin-bottom: 10px; box-shadow: 0 4px 14px rgba(109,99,201,.07);}
.lvlbox .small {font-size: .66rem; font-weight: 700; letter-spacing: .16em; color: #8A82C0;}
.lvlbox .title {font-size: 1.2rem; font-weight: 800; color: var(--ink);}
.lvlbox .sub {font-size: .85rem; color: var(--muted); margin-top: 2px;}

/* ===== sign-in page ===== */
.feat-grid {display: grid; grid-template-columns: 1fr 1fr; gap: 14px; margin-top: 4px;}
.feat {background: rgba(255,255,255,.88); border: 1px solid var(--line); border-radius: 22px; padding: 16px 18px;
  box-shadow: 0 8px 22px rgba(109,99,201,.08);}
.feat .fi {width: 42px; height: 42px; border-radius: 14px; display: flex; align-items: center; justify-content: center;
  font-size: 1.25rem; margin-bottom: 10px;}
.feat .ft {font-weight: 700; color: var(--ink); font-size: .98rem;}
.feat .fd {color: var(--muted); font-size: .86rem; line-height: 1.5; margin-top: 3px;}
.langs {margin-top: 18px;}
.langchip {display: inline-block; background: #FFFFFF; border: 1px solid var(--line); border-radius: 999px;
  padding: 5px 14px; font-size: .82rem; font-weight: 600; color: var(--ink); margin: 0 8px 8px 0;}
div[data-testid="stColumn"]:has(.auth-marker), div[data-testid="column"]:has(.auth-marker) {
  background: #FFFFFF; border: 1px solid var(--line); border-radius: 30px; padding: 30px 32px !important;
  box-shadow: 0 22px 54px rgba(109,99,201,.16);}
.auth-title {font-size: 1.75rem; font-weight: 800; color: var(--ink);}
.auth-sub {color: var(--muted); font-size: .95rem; margin: 2px 0 14px 0;}

/* ===== how it works ===== */
.steps-title {font-size: 1.25rem; font-weight: 800; color: var(--ink); margin: 10px 0 12px 2px;}
.steps {display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px;}
.step {background: #FFFFFF; border: 1px solid var(--line); border-radius: 24px; padding: 22px 22px 24px;
  box-shadow: 0 8px 22px rgba(109,99,201,.08);}
.step .num {width: 36px; height: 36px; border-radius: 50%; background: var(--violet-l); color: var(--violet-d);
  font-weight: 800; display: flex; align-items: center; justify-content: center; margin-bottom: 12px;}
.step:nth-child(2) .num {background: #DDF0FA; color: #2F7FA6;}
.step:nth-child(3) .num {background: #DDF3E8; color: #3F8A5E;}
.st-t {font-weight: 800; font-size: 1.05rem; color: var(--ink);}
.st-d {color: var(--muted); font-size: .9rem; line-height: 1.55; margin-top: 4px;}

/* ===== flashcards ===== */
.fcard {min-height: 250px; display: flex; flex-direction: column; align-items: center; justify-content: center;
  text-align: center; padding: 40px; background: linear-gradient(155deg, #FFFFFF 0%, #F1EDFE 100%);
  border: 1px solid #DCD6F5; border-radius: 28px; box-shadow: 0 16px 38px rgba(109,99,201,.14);
  color: var(--ink); font-size: 1.45rem; font-weight: 700; line-height: 1.5; margin-bottom: 18px; position: relative;}
.fcard::before {content: ""; position: absolute; inset: 12px; border: 1.5px dashed #DCD6F5; border-radius: 20px; pointer-events: none;}
.fcard.back {background: linear-gradient(155deg, #F4FBF7 0%, #DDF3E8 100%); border-color: #BFE3CF;
  box-shadow: 0 16px 38px rgba(80,160,120,.14);}
.fcard.back::before {border-color: #BFE3CF;}
.fcard .lab {font-family: 'Inter', sans-serif; font-size: .72rem; letter-spacing: .2em; text-transform: uppercase;
  color: #7A70D2; margin-bottom: 14px; font-weight: 800;}
.fcard.back .lab {color: #3F8A5E;}

/* ===== score summary ===== */
.score {background: #FFFFFF; border: 1px solid var(--line); border-left: 6px solid #B8B2E0; border-radius: 22px;
  padding: 24px 30px; margin-bottom: 18px; box-shadow: 0 12px 30px rgba(109,99,201,.1);}
.score .lab {font-size: .72rem; font-weight: 700; letter-spacing: .14em; text-transform: uppercase; color: var(--muted);}
.score .big {font-size: 2.8rem; font-weight: 800; color: var(--ink); line-height: 1.15;}
.score .verdict {font-size: 1.02rem; font-weight: 700; margin-top: 4px;}
.sq {display: inline-block; width: 26px; height: 9px; border-radius: 999px; margin: 12px 5px 0 0;}
.sq.ok {background: #8CC5A2;} .sq.no {background: #E8A7A0;}

/* ===== quiz review ===== */
.opt {padding: 11px 15px; border-radius: 14px; border: 1px solid var(--line); margin: 7px 0; color: var(--ink);
  background: #FFFFFF; font-size: .95rem;}
.opt.right {background: #EAF6EF; border-color: #AED7BD;}
.opt.wrong {background: #FCEDEB; border-color: #EDBDB7;}
.tag {font-size: .7rem; font-weight: 800; margin-left: 10px; letter-spacing: .06em; text-transform: uppercase;}
.tag.g {color: #3F8A5E;} .tag.r {color: #B5524B;}
.explain {background: #F6F3FB; border-left: 4px solid #B8B2E0; padding: 12px 16px; border-radius: 12px;
  color: #55546E; font-size: .94rem; margin-top: 12px; line-height: 1.6;}
.explain b {color: var(--ink);}

.foot {text-align: center; color: #8E8CA6; font-size: .82rem; margin-top: 42px; padding-top: 18px; border-top: 1px solid var(--line);}

@media (max-width: 900px) {
  .hero .deco {display: none;}
  .stApp .hero h1 {font-size: 2.1rem;}
  .hero {padding: 28px 26px;}
  .steps, .feat-grid {grid-template-columns: 1fr;}
}
</style>
""", unsafe_allow_html=True)


TAB_LABELS = {"Notes": "📝 Notes", "Flashcards": "🧠 Flashcards", "Quiz": "✅ Quiz", "Progress": "📈 Progress"}
LEVEL_ICONS = ["🌱", "📖", "🎓", "🏅", "👑", "🚀"]
STUDY_TIPS = [
    "Test yourself before you re-read. Recalling an answer beats reading it again.",
    "Study in short bursts of 25 minutes, then take a 5 minute break.",
    "Explain a topic out loud as if you were teaching a friend. The gaps show up fast.",
    "Review today's notes again tomorrow morning. Spaced revision sticks longer.",
    "Mix subjects in one session instead of one long block of the same topic.",
    "Sleep is part of studying. Your memory settles while you rest.",
    "Start with the hardest topic while your mind is fresh.",
    "Wrong answers are useful. Read each explanation before you move on.",
    "Keep your phone in another room for one focused session.",
    "After each chapter, write a one-line summary in your own words.",
]


def stat_card(label, value, icon="", tone="t1"):
    ico = f'<div class="ico">{icon}</div>' if icon else ""
    cls = f"stat {tone}" + ("" if icon else " noico")
    return (f'<div class="{cls}">{ico}<div class="txt">'
            f'<div class="stat-label">{html.escape(str(label))}</div>'
            f'<div class="stat-value">{html.escape(str(value))}</div></div></div>')


def render_hero(extra="", eyebrow="Your AI study companion", title="Study Buddy",
                sub="Turn any topic, notes, PDF or photo into revision notes, flashcards and a quiz in seconds.",
                deco=False):
    """title, sub and extra must already be HTML-safe."""
    deco_html = '<div class="deco"><span>📚</span><span>✨</span><span>🎯</span></div>' if deco else ""
    st.markdown(
        f'<div class="hero">{deco_html}<div class="eyebrow">{html.escape(eyebrow)}</div>'
        f'<h1>{title}</h1><p>{sub}</p>{extra}</div>',
        unsafe_allow_html=True,
    )


def render_getting_started():
    steps = [
        ("1", "Pick a topic", "Type a topic, paste your notes, or upload a PDF or photo."),
        ("2", "Press Generate", "Study Buddy writes notes, 8 flashcards and a quiz matched to your level."),
        ("3", "Learn and track", "Revise, take the quiz and watch your streak and points grow."),
    ]
    cards = "".join(
        f'<div class="step"><div class="num">{n}</div><div class="st-t">{t}</div><div class="st-d">{d}</div></div>'
        for n, t, d in steps
    )
    st.markdown(f'<div class="steps-title">How it works</div><div class="steps">{cards}</div>',
                unsafe_allow_html=True)


# ---------- generic file helpers ----------
def read_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def write_json(path, data):
    """Write to a temp file first so a crash can never leave a half-written file."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def hash_pin(pin, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), 100_000).hex()


def same_text(a, b):
    return hmac.compare_digest(str(a).encode("utf-8"), str(b).encode("utf-8"))


# ---------- sign-in attempt limiter (survives page refresh) ----------
def lock_seconds_left(sid):
    rec = read_json(ATTEMPTS_FILE, {}).get(sid, {})
    until = rec.get("until")
    if not until:
        return 0
    try:
        left = (datetime.fromisoformat(until) - datetime.now()).total_seconds()
    except Exception:
        return 0
    return max(0, int(left))


def register_failed_login(sid):
    data = read_json(ATTEMPTS_FILE, {})
    rec = data.get(sid, {"count": 0})
    rec["count"] = rec.get("count", 0) + 1
    if rec["count"] >= MAX_FAILED_LOGINS:
        rec = {"count": 0, "until": (datetime.now() + timedelta(minutes=LOCK_MINUTES)).isoformat()}
    data[sid] = rec
    write_json(ATTEMPTS_FILE, data)


def clear_failed_logins(sid):
    data = read_json(ATTEMPTS_FILE, {})
    if sid in data:
        del data[sid]
        write_json(ATTEMPTS_FILE, data)


# ---------- per-student file helpers ----------
def quiz_file(sid):
    return os.path.join(DATA_DIR, f"{sid}_quizzes.json")


def last_file(sid):
    return os.path.join(DATA_DIR, f"{sid}_last.json")


def current_sid():
    return st.session_state.get("student_id")


def load_saved():
    return read_json(quiz_file(current_sid()), [])


def write_saved(data):
    write_json(quiz_file(current_sid()), data)


def remember(name, review_idx):
    """Remember what is open so a page reload can bring it back."""
    write_json(last_file(current_sid()), {"name": name, "review": review_idx})


def forget():
    p = last_file(current_sid())
    if os.path.exists(p):
        os.remove(p)


def get_quiz(saved, name):
    return next((s for s in saved if s["name"] == name), None)


def open_quiz(name, review_idx, tab=None):
    """review_idx=None -> fresh quiz to answer; a number -> show that saved attempt.
    tab (optional) -> which section to show next."""
    st.session_state.current_name = name
    st.session_state.review_idx = review_idx
    st.session_state.nonce = st.session_state.get("nonce", 0) + 1  # fresh radio buttons
    st.session_state.fc_i = 0
    st.session_state.fc_show = False
    if tab:
        st.session_state.goto_tab = tab
    remember(name, review_idx)


def auto_restore(saved):
    """Once per sign-in: reopen whatever this student had open last time."""
    if st.session_state.get("booted"):
        return
    st.session_state.booted = True
    last = read_json(last_file(current_sid()), None)
    if not last:
        return
    entry = get_quiz(saved, last.get("name"))
    if entry:
        idx = last.get("review")
        if idx is not None and not (0 <= idx < len(entry.get("scores", []))):
            idx = None
        open_quiz(entry["name"], idx, tab="Quiz" if idx is not None else "Notes")
        st.session_state.flash = f"Welcome back. Reopened '{entry['name']}'."


def compute_stats(saved):
    attempts = [h for s in saved for h in s.get("scores", [])]
    pcts = [h["score"] / h["total"] * 100 for h in attempts if h.get("total")]
    avg = round(sum(pcts) / len(pcts)) if pcts else 0
    points = sum(h.get("score", 0) for h in attempts) * 10
    level = points // 100 + 1

    days = set()
    for h in attempts:
        if h.get("ts"):
            try:
                days.add(datetime.fromisoformat(h["ts"]).date())
            except Exception:
                pass
    streak = 0
    d = date.today()
    if d not in days:
        d -= timedelta(days=1)
    while d in days:
        streak += 1
        d -= timedelta(days=1)

    return {"quizzes": len(saved), "attempts": len(attempts), "avg": avg,
            "points": points, "level": level, "streak": streak}

# ---------- AI helpers: validation, fallback models, friendly errors ----------
class StudyError(Exception):
    def __init__(self, user_msg, detail=""):
        super().__init__(user_msg)
        self.user_msg = user_msg
        self.detail = detail


def friendly_error(e):
    msg = str(e).lower()
    if any(x in msg for x in ("429", "quota", "resource_exhausted", "rate limit", "rate_limit")):
        return "The AI is busy right now (too many requests). Please wait a minute and press Generate again."
    if any(x in msg for x in ("api key", "api_key", "401", "403", "permission", "unauthenticated")):
        return "There is a problem with the AI key or its permissions. Please tell the app owner."
    if any(x in msg for x in ("404", "not found", "not supported")):
        return "The AI model is not available right now. Please tell the app owner."
    if any(x in msg for x in ("empty", "safety", "blocked", "prohibited")):
        return ("The AI could not make a study set from this material. "
                "Try a different topic, shorter notes or another file.")
    if any(x in msg for x in ("503", "unavailable", "overloaded", "timeout", "timed out", "deadline", "connection")):
        return "The AI service is not reachable at the moment. Please try again in a minute."
    return "Something went wrong while making your study set. Please try again."


def ask_model(contents):
    """Try each model in order. Returns the text of the first usable answer."""
    last = None
    for m in MODELS:
        try:
            resp = client.models.generate_content(
                model=m,
                contents=contents,
                config=types.GenerateContentConfig(response_mime_type="application/json"),
            )
            try:
                text = resp.text
            except Exception:
                text = None
            if text and text.strip():
                return text
            last = RuntimeError(f"empty response from {m}")
        except Exception as e:
            last = e
    raise StudyError(friendly_error(last), str(last))


def parse_json(text):
    text = text.replace("```json", "").replace("```", "").strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        a, b = text.find("{"), text.rfind("}")
        if a == -1 or b <= a:
            raise ValueError("no JSON object found")
        data = json.loads(text[a:b + 1])
    if isinstance(data, list):  # in case only questions came back
        data = {"title": "", "short_notes": "", "questions": data, "flashcards": []}
    if not isinstance(data, dict):
        raise ValueError("unexpected JSON shape")
    return data


def resolve_answer(answer, options):
    """Map the model's 'answer' onto one of the options, or return None."""
    a = str(answer or "").strip()
    if not a:
        return None
    if a in options:
        return a
    lowered = [o.lower() for o in options]
    if a.lower() in lowered:
        return options[lowered.index(a.lower())]
    m = re.match(r"^(?:option\s*)?\(?([A-Da-d])\)?[.):]?$", a)  # "B", "(b)", "Option B", "B)"
    if m:
        return options[ord(m.group(1).upper()) - ord("A")]
    return None


def clean_questions(raw):
    """Keep only well-formed questions: 4 distinct options and an answer that is one of them."""
    good = []
    if not isinstance(raw, list):
        return good
    for q in raw:
        if not isinstance(q, dict):
            continue
        question = str(q.get("question", "")).strip()
        opts = q.get("options")
        if not question or not isinstance(opts, list):
            continue
        opts = [str(o).strip() for o in opts]
        if len(opts) != 4 or any(not o for o in opts) or len({o.lower() for o in opts}) != 4:
            continue
        ans = resolve_answer(q.get("answer"), opts)
        if ans is None:
            continue
        good.append({"question": question, "options": opts, "answer": ans,
                     "explanation": str(q.get("explanation", "")).strip()})
    return good


def clean_flashcards(raw):
    cards = []
    if isinstance(raw, list):
        for c in raw:
            if isinstance(c, dict) and str(c.get("front", "")).strip() and str(c.get("back", "")).strip():
                cards.append({"front": str(c["front"]).strip(), "back": str(c["back"]).strip()})
    return cards


def build_study_set(contents, num_q):
    """Ask the AI, validate the result, retry once. Returns (data, dropped_count)."""
    problem = ""
    for _ in range(2):
        text = ask_model(contents)  # raises StudyError if every model failed
        try:
            data = parse_json(text)
        except ValueError as e:
            problem = f"bad JSON: {e}"
            continue
        raw_q = data.get("questions")
        questions = clean_questions(raw_q)
        if len(questions) >= min(3, num_q):
            data["questions"] = questions[:num_q]
            data["flashcards"] = clean_flashcards(data.get("flashcards"))
            data["short_notes"] = str(data.get("short_notes", "") or "")
            dropped = (len(raw_q) if isinstance(raw_q, list) else 0) - len(data["questions"])
            return data, max(0, dropped)
        problem = f"only {len(questions)} valid question(s)"
    raise StudyError("The AI's answer was not in a usable format. Please press Generate again.", problem)


# ---------- student profile helpers ----------
def idx_of(options, value, default=0):
    return options.index(value) if value in options else default


def profile_fields(prefix, d=None):
    """Draws the profile form fields and returns the chosen values."""
    d = d or {}
    p = {}
    p["level"] = st.selectbox("I am a...", LEVELS, index=idx_of(LEVELS, d.get("level")), key=f"{prefix}_level")

    if p["level"] == "School student":
        c1, c2 = st.columns(2)
        p["class"] = c1.selectbox("Class", CLASSES, index=idx_of(CLASSES, d.get("class"), 4), key=f"{prefix}_class")
        p["board"] = c2.selectbox("Board", BOARDS, index=idx_of(BOARDS, d.get("board")), key=f"{prefix}_board")
        if p["class"] in ("Class 11", "Class 12"):
            p["stream"] = st.selectbox("Stream", STREAMS, index=idx_of(STREAMS, d.get("stream")), key=f"{prefix}_stream")
    elif p["level"] == "College student":
        c1, c2 = st.columns(2)
        p["course"] = c1.text_input("Course / degree", value=d.get("course", ""),
                                    placeholder="e.g. B.Tech Computer Science", key=f"{prefix}_course")
        p["year"] = c2.selectbox("Year", COLLEGE_YEARS, index=idx_of(COLLEGE_YEARS, d.get("year")), key=f"{prefix}_year")
    elif p["level"] == "Preparing for an exam":
        c1, c2 = st.columns(2)
        p["exam"] = c1.selectbox("Exam", EXAMS, index=idx_of(EXAMS, d.get("exam")), key=f"{prefix}_exam")
        p["target_year"] = c2.selectbox("Target year", TARGET_YEARS,
                                        index=idx_of(TARGET_YEARS, d.get("target_year")), key=f"{prefix}_target")
        if p["exam"] == "Other":
            p["exam_other"] = st.text_input("Exam name", value=d.get("exam_other", ""), key=f"{prefix}_exam_other")
    else:
        p["about"] = st.text_input("What are you studying for?", value=d.get("about", ""), key=f"{prefix}_about")

    p["language"] = st.selectbox("Preferred language", LANGS, index=idx_of(LANGS, d.get("language")),
                                 key=f"{prefix}_lang")
    return p


def exam_name(p):
    if p.get("exam") == "Other" and p.get("exam_other"):
        return p["exam_other"]
    return p.get("exam", "")


def profile_summary(p):
    """Sentence used inside the AI prompt."""
    lvl = p.get("level")
    if lvl == "School student":
        s = f"a {p.get('class', 'school')} school student"
        extra = [x for x in (p.get("board"), p.get("stream")) if x and x != "Not decided"]
        if extra:
            s += f" ({', '.join(extra)})"
    elif lvl == "College student":
        s = f"a college student ({p.get('course', '')}, {p.get('year', '')})"
    elif lvl == "Preparing for an exam":
        s = f"a student preparing for {exam_name(p)}"
        if p.get("target_year"):
            s += f" (target year {p['target_year']})"
    else:
        s = "a learner" + (f" studying for: {p['about']}" if p.get("about") else "")
    return s


def profile_label(p):
    """Short text shown on screen."""
    lvl = p.get("level")
    if lvl == "School student":
        parts = [p.get("class", ""), p.get("board", "")]
        if p.get("stream") and p["stream"] != "Not decided":
            parts.append(p["stream"])
        return " · ".join(x for x in parts if x)
    if lvl == "College student":
        return " · ".join(x for x in (p.get("course", ""), p.get("year", "")) if x) or "College student"
    if lvl == "Preparing for an exam":
        return " · ".join(x for x in (exam_name(p), str(p.get("target_year", ""))) if x)
    return p.get("about") or "Learner"


# ---------- sign in / create account ----------
def find_by_name(students, name):
    n = name.strip().lower()
    return next((sid for sid, s in students.items() if s["name"].lower() == n), None)


def show_directory(students):
    rows = []
    for sid, s in students.items():
        st_stats = compute_stats(read_json(quiz_file(sid), []))
        rows.append({
            "Name": s["name"],
            "Category": s["profile"].get("level", ""),
            "Details": profile_label(s["profile"]),
            "Joined": s.get("created", ""),
            "Study sets": st_stats["quizzes"],
            "Attempts": st_stats["attempts"],
            "Avg score %": st_stats["avg"],
        })
    if not rows:
        st.info("No students have registered yet.")
        return
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True)
    st.markdown("**Students by category**")
    st.bar_chart(df["Category"].value_counts(), color=BRAND)
    st.download_button("Download student list (CSV)", df.to_csv(index=False),
                       file_name="students.csv", mime="text/csv")


AUTH_FEATURES = [
    ("📝", "Instant notes", "Short revision notes from any topic, PDF or photo.", "#E9E5FA"),
    ("🧠", "Flashcards", "Flip cards that help ideas stick.", "#DDF0FA"),
    ("✅", "Smart quizzes", "Matched to your class, board or exam.", "#DDF3E8"),
    ("📈", "Track progress", "Streaks, points and levels keep you going.", "#FDEBDD"),
]


def render_auth_left():
    feats = "".join(
        f'<div class="feat"><div class="fi" style="background:{bg}">{ic}</div>'
        f'<div class="ft">{t}</div><div class="fd">{d}</div></div>'
        for ic, t, d, bg in AUTH_FEATURES
    )
    st.markdown(
        '<div class="hero"><div class="eyebrow">Your AI study companion</div>'
        '<h1>Study smarter,<br>not harder.</h1>'
        '<p>Turn any topic, notes, PDF or photo into revision notes, flashcards and a quiz in seconds.</p></div>'
        f'<div class="feat-grid">{feats}</div>'
        '<div class="langs"><span class="langchip">English</span><span class="langchip">हिन्दी</span>'
        '<span class="langchip">Hinglish</span>'
        '<span class="langchip">CBSE · RBSE · JEE · NEET · UPSC</span></div>',
        unsafe_allow_html=True,
    )


def show_auth(students):
    left, right = st.columns([1.15, 1], gap="large")

    with left:
        render_auth_left()

    with right:
        st.markdown(
            '<span class="auth-marker"></span>'
            '<div class="auth-title">Welcome 👋</div>'
            '<div class="auth-sub">Sign in to continue, or create a free account in a minute.</div>',
            unsafe_allow_html=True,
        )
        mode = st.radio("Account", ["Sign in", "Create account"], horizontal=True,
                        key="auth_mode", label_visibility="collapsed")

        if mode == "Sign in":
            name = st.text_input("Your name", key="login_name")
            pin = st.text_input("PIN", type="password", key="login_pin")
            if st.button("Sign in"):
                sid_try = find_by_name(students, name)
                left_s = lock_seconds_left(sid_try) if sid_try else 0
                if left_s:
                    st.error(f"Too many wrong attempts. Please try again in about {max(1, -(-left_s // 60))} minute(s).")
                elif sid_try and same_text(students[sid_try]["pin_hash"], hash_pin(pin, students[sid_try]["salt"])):
                    clear_failed_logins(sid_try)
                    st.session_state.student_id = sid_try
                    st.rerun()
                else:
                    if sid_try:
                        register_failed_login(sid_try)
                    st.error("The name or PIN is incorrect.")
        else:
            name = st.text_input("Your name", key="reg_name",
                                 help="A first name or nickname is enough. You do not need to enter your full name.")
            c1, c2 = st.columns(2)
            pin = c1.text_input("Choose a PIN (4 to 8 digits)", type="password", key="reg_pin")
            pin2 = c2.text_input("Confirm PIN", type="password", key="reg_pin2")
            st.markdown("**About you**")
            profile = profile_fields("reg")

            import_old = False
            if os.path.exists(LEGACY_FILE):
                import_old = st.checkbox("Import the study sets I already made before accounts existed", value=True)

            st.caption("Your PIN is stored only in scrambled (hashed) form. Your name, class or course and study "
                       "sets are kept on this app's server, and teachers can see your name, category and quiz "
                       "totals, not your answers. Please do not enter private information such as phone "
                       "numbers or addresses.")

            if st.button("Create account"):
                name_c = name.strip()
                if not (2 <= len(name_c) <= 40):
                    st.warning("Please enter a name between 2 and 40 characters.")
                elif find_by_name(students, name_c):
                    st.warning("This name is already taken. Please add a number or initial, e.g. 'Riya K'.")
                elif not (pin.isdigit() and 4 <= len(pin) <= 8):
                    st.warning("The PIN must be 4 to 8 digits.")
                elif pin != pin2:
                    st.warning("The two PINs do not match.")
                elif profile["level"] == "College student" and not profile.get("course", "").strip():
                    st.warning("Please enter your course.")
                else:
                    sid_new = uuid.uuid4().hex[:10]
                    salt = os.urandom(16).hex()
                    students[sid_new] = {
                        "name": name_c,
                        "salt": salt,
                        "pin_hash": hash_pin(pin, salt),
                        "created": datetime.now().strftime("%d %b %Y"),
                        "profile": profile,
                    }
                    write_json(STUDENTS_FILE, students)
                    if import_old:
                        write_json(quiz_file(sid_new), read_json(LEGACY_FILE, []))
                        os.replace(LEGACY_FILE, os.path.join(BASE_DIR, "saved_quizzes.imported.json"))
                    st.session_state.student_id = sid_new
                    st.session_state.flash = f"Welcome to Study Buddy, {name_c}!"
                    st.rerun()

    st.write("")
    with st.expander("Teacher / admin access"):
        if not ADMIN_PASSWORD:
            st.info("The teacher view is switched off. To enable it, set an ADMIN_PASSWORD environment "
                    "variable or secret (same way as your API key) and restart the app.")
        else:
            pw = st.text_input("Admin password", type="password", key="admin_pw")
            if pw:
                if same_text(pw, ADMIN_PASSWORD):
                    show_directory(students)
                else:
                    st.error("Wrong password.")

                    # ---------- who is using the app? ----------
students = read_json(STUDENTS_FILE, {})
if st.session_state.get("student_id") not in students:
    st.session_state.pop("student_id", None)
    show_auth(students)
    st.stop()

sid = st.session_state.student_id
student = students[sid]
profile = student["profile"]

# ---------- session setup ----------
for key, default in [("current_name", None), ("review_idx", None), ("nonce", 0),
                     ("flash", None), ("fc_i", 0), ("fc_show", False), ("active_tab", "Notes"),
                     ("confirm_delete", None)]:
    if key not in st.session_state:
        st.session_state[key] = default

saved = load_saved()
auto_restore(saved)
stats = compute_stats(saved)

# ---------- sidebar ----------
st.sidebar.markdown(
    f'<div class="lvlbox"><div class="small">SIGNED IN</div>'
    f'<div class="title">{html.escape(student["name"])}</div>'
    f'<div class="sub">{html.escape(profile_label(profile))}</div></div>',
    unsafe_allow_html=True,
)

level_idx = min(stats["level"] - 1, len(LEVEL_TITLES) - 1)
level_title = LEVEL_TITLES[level_idx]
level_icon = LEVEL_ICONS[level_idx]
st.sidebar.markdown(
    f'<div class="lvlbox"><div class="small">LEVEL {stats["level"]}</div>'
    f'<div class="title">{level_icon} {level_title}</div></div>',
    unsafe_allow_html=True,
)
st.sidebar.progress((stats["points"] % 100) / 100,
                    text=f"{stats['points']} points · {100 - stats['points'] % 100} to next level")

with st.sidebar.expander("My profile"):
    new_profile = profile_fields("edit", profile)
    if st.button("Save profile"):
        students[sid]["profile"] = new_profile
        write_json(STUDENTS_FILE, students)
        st.session_state.flash = "Your profile was updated."
        st.rerun()

if st.sidebar.button("Sign out"):
    st.session_state.clear()
    st.rerun()

st.sidebar.markdown("### My library")
if not saved:
    st.sidebar.info("Nothing here yet. Create a study set and it will be saved automatically.")
else:
    names = [s["name"] for s in saved]
    cur = st.session_state.current_name
    sel_idx = names.index(cur) if cur in names else 0
    choice = st.sidebar.selectbox("Study set", names, index=sel_idx)
    selected = get_quiz(saved, choice)
    history_sb = selected.get("scores", [])

    # a pending delete confirmation only counts for the set it was asked about
    if st.session_state.confirm_delete and st.session_state.confirm_delete != choice:
        st.session_state.confirm_delete = None

    c1, c2 = st.sidebar.columns(2)
    if c1.button("Open"):
        st.session_state.confirm_delete = None
        open_quiz(choice, len(history_sb) - 1 if history_sb else None, tab="Notes")
        st.rerun()
    if c2.button("Delete"):
        st.session_state.confirm_delete = choice
        st.rerun()

    if st.session_state.confirm_delete == choice:
        st.sidebar.warning(f"Delete '{choice}' and all its attempts? This cannot be undone.")
        y1, y2 = st.sidebar.columns(2)
        if y1.button("Yes, delete", key="del_yes"):
            saved = [s for s in saved if s["name"] != choice]
            write_saved(saved)
            if st.session_state.current_name == choice:
                st.session_state.current_name = None
                st.session_state.review_idx = None
                forget()
            st.session_state.confirm_delete = None
            st.session_state.flash = f"Deleted '{choice}'."
            st.rerun()
        if y2.button("Cancel", key="del_no"):
            st.session_state.confirm_delete = None
            st.rerun()

    if history_sb:
        st.sidebar.markdown("### Attempt history")
        labels = [f"{h['date']}  ({h['score']}/{h['total']})" for h in history_sb]
        pick = st.sidebar.selectbox(
            "Attempt", range(len(history_sb)),
            index=len(history_sb) - 1, format_func=lambda i: labels[i],
        )
        if st.sidebar.button("Open attempt"):
            open_quiz(choice, pick, tab="Quiz")
            st.rerun()

with st.sidebar.expander("Backup / restore"):
    st.caption("Keep a copy of your study sets. If the app's storage is ever reset, "
               "you can restore them from this file.")
    st.download_button(
        "Download my study sets",
        data=json.dumps(saved, ensure_ascii=False, indent=2),
        file_name=f"study_buddy_backup_{datetime.now().strftime('%Y%m%d')}.json",
        mime="application/json",
    )
    backup = st.file_uploader("Restore from a backup file", type=["json"], key="restore_file")
    if backup is not None and st.button("Restore"):
        try:
            if backup.size > MAX_BACKUP_MB * 1024 * 1024:
                raise ValueError("file too large")
            incoming = json.loads(backup.getvalue().decode("utf-8"))
            if not isinstance(incoming, list):
                raise ValueError("not a list")
            ok = []
            for item in incoming:
                if (isinstance(item, dict) and str(item.get("name", "")).strip()
                        and isinstance(item.get("questions"), list)
                        and clean_questions(item["questions"])):
                    item["questions"] = clean_questions(item["questions"])
                    item["flashcards"] = clean_flashcards(item.get("flashcards"))
                    item["scores"] = item.get("scores") if isinstance(item.get("scores"), list) else []
                    ok.append(item)
            if not ok:
                raise ValueError("no valid study sets")
            merged = {s["name"]: s for s in saved}
            for item in ok:
                merged[item["name"]] = item
            write_saved(list(merged.values()))
            st.session_state.flash = f"Restored {len(ok)} study set(s) from your backup."
            st.rerun()
        except Exception:
            st.error("That file could not be restored. Please upload a backup made by Study Buddy.")

# ---------- header ----------
render_hero(
    f'<span class="chip">{html.escape(profile_label(profile))}</span>'
    f'<span class="chip">{level_icon} Level {stats["level"]} · {level_title}</span>'
    f'<span class="chip">🔥 {stats["streak"]}-day streak</span>',
    eyebrow="Welcome back",
    title=f"Hello, {html.escape(student['name'])} 👋",
    sub="💡 Tip of the day: " + STUDY_TIPS[date.today().toordinal() % len(STUDY_TIPS)],
    deco=True,
)

if st.session_state.flash:
    st.success(st.session_state.flash)
    st.session_state.flash = None

# ---------- stats row ----------
m1, m2, m3, m4, m5 = st.columns(5)
m1.markdown(stat_card("Study sets", stats["quizzes"], "📚", "t1"), unsafe_allow_html=True)
m2.markdown(stat_card("Attempts", stats["attempts"], "🎯", "t2"), unsafe_allow_html=True)
m3.markdown(stat_card("Average score", f"{stats['avg']}%", "📈", "t3"), unsafe_allow_html=True)
m4.markdown(stat_card("Day streak", stats["streak"], "🔥", "t4"), unsafe_allow_html=True)
m5.markdown(stat_card("Points", stats["points"], "⭐", "t5"), unsafe_allow_html=True)
st.write("")

entry = get_quiz(saved, st.session_state.current_name)

# ---------- create new study set ----------
with st.expander("Create a new study set", expanded=(entry is None)):
    topic = st.text_input("Topic name", placeholder="e.g. Photosynthesis, Newton's laws of motion")
    notes = st.text_area("Or paste your notes", height=130)
    uploaded = st.file_uploader("Or upload a PDF or image", type=["pdf", "jpg", "jpeg", "png"])

    s1, s2, s3 = st.columns(3)
    difficulty = s1.select_slider("Difficulty", options=["Easy", "Medium", "Hard"], value="Medium")
    num_q = s2.slider("Number of questions", 3, 10, 5)
    language = s3.selectbox("Language", LANGS, index=idx_of(LANGS, profile.get("language")))
    quiz_title = st.text_input("Save as (optional)", placeholder="Leave empty to name it automatically")

    if st.button("Generate study set"):
        has_material = bool(notes.strip()) or uploaded is not None
        if not topic.strip() and not has_material:
            st.warning("Please enter a topic, paste notes, or upload a file first.")
        elif uploaded is not None and uploaded.size > MAX_UPLOAD_MB * 1024 * 1024:
            st.warning(f"That file is larger than {MAX_UPLOAD_MB} MB. Please upload a smaller one.")
        else:
            audience = profile_summary(profile)
            if has_material:
                source = "Use ONLY the study material provided (the attached file and/or the notes) as the source."
                if topic.strip():
                    source += f" Focus on this topic: {topic.strip()}."
            else:
                source = (f"The topic is: {topic.strip()}. Use your own accurate knowledge, "
                          "pitched at the level of the student described below.")

            level_hint = (f"The student is {audience}. Match the depth, vocabulary and examples to this "
                          "student's level.")
            if profile.get("level") == "Preparing for an exam":
                level_hint += " Make the quiz questions follow the style and pattern of that exam."
            elif profile.get("level") == "School student":
                level_hint += " Follow the syllabus style of the student's board and class."

            prompt = (
                "You are a study assistant. " + source + "\n" + level_hint + "\n\n"
                "Create three things:\n"
                "1. SHORT REVISION NOTES in Markdown, for last-minute revision. Use headings, short "
                "bullet points, key definitions, important formulas or dates, and end with a "
                "'Quick revision points' list of 5 to 7 one-line points. Keep it under about 300 words.\n"
                f"2. A QUIZ of exactly {num_q} multiple-choice questions, difficulty level: {difficulty}, "
                "with exactly 4 different options each. The 'answer' field must be the full, exact text "
                "of one of the 4 options (not a letter like A or B).\n"
                "3. Exactly 8 FLASHCARDS, each with a short 'front' (a question or term) and a short "
                "'back' (the answer).\n"
                f"Write all the text in this language: {language}.\n\n"
                "Return ONLY valid JSON, no extra text, in exactly this format:\n"
                '{"title": "short topic title", '
                '"short_notes": "markdown text of the notes", '
                '"questions": [{"question": "...", "options": ["A", "B", "C", "D"], '
                '"answer": "exact text of correct option", "explanation": "..."}], '
                '"flashcards": [{"front": "...", "back": "..."}]}'
            )

            contents = []
            if uploaded is not None:
                mime = "application/pdf" if uploaded.name.lower().endswith(".pdf") else uploaded.type
                contents.append(types.Part.from_bytes(data=uploaded.getvalue(), mime_type=mime))
            if notes.strip():
                contents.append("Notes:\n" + notes)
            contents.append(prompt)

            result = None
            with st.spinner("Generating your study set..."):
                try:
                    result = build_study_set(contents, num_q)
                except StudyError as e:
                    st.error(e.user_msg)
                    st.caption("Your topic, notes and file are still here. Press Generate study set to try again.")
                    if e.detail:
                        with st.expander("Technical details (for the app owner)"):
                            st.code(e.detail)
                except Exception as e:
                    st.error("Something went wrong while making your study set. Please try again.")
                    with st.expander("Technical details (for the app owner)"):
                        st.code(str(e))

            if result:
                data, dropped = result
                base = (quiz_title.strip() or topic.strip() or str(data.get("title", "")).strip()
                        or f"Study set {datetime.now().strftime('%d %b %H:%M')}")
                name, n = base, 2
                while any(s["name"] == name for s in saved):
                    name = f"{base} ({n})"
                    n += 1
                saved.append({
                    "name": name,
                    "created": datetime.now().strftime("%d %b %Y"),
                    "difficulty": difficulty,
                    "language": language,
                    "short_notes": data["short_notes"],
                    "flashcards": data["flashcards"],
                    "questions": data["questions"],
                    "scores": [],
                })
                write_saved(saved)
                open_quiz(name, None, tab="Notes")
                msg = f"Your study set '{name}' is ready and saved."
                if len(data["questions"]) < num_q:
                    msg += (f" It has {len(data['questions'])} questions "
                            f"({dropped} unclear question(s) were removed to keep the quiz accurate).")
                st.session_state.flash = msg
                st.rerun()

# ---------- the current study set ----------
if entry is None:
    render_getting_started()

if entry:
    questions = entry["questions"]
    history = entry.get("scores", [])
    idx = st.session_state.review_idx

    st.subheader(entry["name"])
    st.caption(f"Created {entry.get('created', '')}  ·  Difficulty: {entry.get('difficulty', '-')}  ·  "
               f"Language: {entry.get('language', 'English').split(' (')[0]}")

    # section menu that remembers where you are
    if "goto_tab" in st.session_state:
        st.session_state.active_tab = st.session_state.pop("goto_tab")
    if st.session_state.active_tab not in TAB_NAMES:
        st.session_state.active_tab = "Notes"

    active = st.radio("Section", TAB_NAMES, horizontal=True, key="active_tab",
                      label_visibility="collapsed", format_func=lambda t: TAB_LABELS.get(t, t))
    st.markdown('<div class="menu-line"></div>', unsafe_allow_html=True)

    # ===== short notes =====
    if active == "Notes":
        short_notes = entry.get("short_notes", "")
        if short_notes:
            with st.container(border=True):
                st.markdown(short_notes)
            st.download_button(
                "Download notes",
                data=short_notes,
                file_name=f"{entry['name']}_notes.md",
                mime="text/markdown",
            )
        else:
            st.info("This study set has no short notes. Create a new study set to get them.")

    # ===== flashcards =====
    elif active == "Flashcards":
        cards = entry.get("flashcards", [])
        if not cards:
            st.info("This study set has no flashcards (it was created before this feature). "
                    "Create a new study set to get them.")
        else:
            i = st.session_state.fc_i % len(cards)
            card = cards[i]
            st.progress((i + 1) / len(cards), text=f"Card {i + 1} of {len(cards)}")
            if st.session_state.fc_show:
                st.markdown(
                    f'<div class="fcard back"><div class="lab">Answer</div>'
                    f'{html.escape(str(card.get("back", "")))}</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div class="fcard"><div class="lab">Question</div>'
                    f'{html.escape(str(card.get("front", "")))}</div>',
                    unsafe_allow_html=True,
                )
            b1, b2, b3 = st.columns(3)
            if b1.button("Previous", key="fc_prev"):
                st.session_state.fc_i = (i - 1) % len(cards)
                st.session_state.fc_show = False
                st.rerun()
            flip_label = "Show question" if st.session_state.fc_show else "Show answer"
            if b2.button(flip_label, key="fc_flip"):
                st.session_state.fc_show = not st.session_state.fc_show
                st.rerun()
            if b3.button("Next", key="fc_next"):
                st.session_state.fc_i = (i + 1) % len(cards)
                st.session_state.fc_show = False
                st.rerun()

    # ===== quiz =====
    elif active == "Quiz":
        if idx is not None and 0 <= idx < len(history):
            # ----- REVIEW MODE: built straight from the saved file -----
            attempt = history[idx]
            answers = attempt.get("answers")
            pct = round(attempt["score"] / attempt["total"] * 100) if attempt.get("total") else 0

            if pct == 100:
                verdict, accent = "Outstanding. Perfect score.", "#4E9A6F"
            elif pct >= 80:
                verdict, accent = "Excellent work.", "#4E9A6F"
            elif pct >= 60:
                verdict, accent = "Good progress. Review the missed questions.", "#5B7DB1"
            elif pct >= 40:
                verdict, accent = "Fair. Revise the notes and try again.", "#C48A3F"
            else:
                verdict, accent = "Needs more practice. Read the notes and retake the quiz.", "#C96A62"

            strip = ""
            if answers:
                strip = "".join(
                    '<span class="sq ok"></span>' if a == q["answer"] else '<span class="sq no"></span>'
                    for q, a in zip(questions, answers)
                )

            st.markdown(
                f'<div class="score" style="border-left-color:{accent}">'
                f'<div class="lab">Your score</div>'
                f'<div class="big">{attempt["score"]}/{attempt["total"]} '
                f'<span style="font-size:1.2rem;color:#7A788F;font-weight:600">({pct}%)</span></div>'
                f'<div class="verdict" style="color:{accent}">{html.escape(verdict)}</div>'
                f'<div>{strip}</div></div>',
                unsafe_allow_html=True,
            )
            st.caption(f"Attempt taken on {attempt['date']}  ·  Points earned: {attempt['score'] * 10}")

            if not answers:
                st.info("This older attempt has only a score because its answers were not saved. "
                        "Click Retake to try again.")
            else:
                for n, (q, a) in enumerate(zip(questions, answers), 1):
                    with st.container(border=True):
                        st.markdown(f"**Q{n}. {q['question']}**")
                        rows = ""
                        for opt in q["options"]:
                            o = html.escape(str(opt))
                            if opt == q["answer"]:
                                tag = ('<span class="tag g">Your answer · Correct</span>' if opt == a
                                       else '<span class="tag g">Correct answer</span>')
                                rows += f'<div class="opt right">{o}{tag}</div>'
                            elif opt == a:
                                rows += f'<div class="opt wrong">{o}<span class="tag r">Your answer</span></div>'
                            else:
                                rows += f'<div class="opt">{o}</div>'
                        rows += f'<div class="explain"><b>Explanation:</b> {html.escape(str(q["explanation"]))}</div>'
                        st.markdown(rows, unsafe_allow_html=True)

            if st.button("Retake this quiz"):
                open_quiz(entry["name"], None)
                st.rerun()

        else:
            # ----- TAKE MODE -----
            progress_slot = st.empty()
            answers = []
            for i, q in enumerate(questions):
                with st.container(border=True):
                    choice_ = st.radio(
                        f"**Q{i + 1}. {q['question']}**", q["options"],
                        key=f"r_{st.session_state.nonce}_{i}", index=None,
                    )
                answers.append(choice_)

            answered = sum(1 for a in answers if a is not None)
            progress_slot.progress(answered / len(questions), text=f"Answered {answered} of {len(questions)}")

            if st.button("Submit answers"):
                if None in answers:
                    st.warning("Please answer all questions before submitting.")
                else:
                    score = sum(1 for q, a in zip(questions, answers) if a == q["answer"])
                    entry.setdefault("scores", []).append({
                        "date": datetime.now().strftime("%d %b, %H:%M"),
                        "ts": datetime.now().isoformat(),
                        "score": score,
                        "total": len(questions),
                        "answers": answers,
                    })
                    write_saved(saved)
                    open_quiz(entry["name"], len(entry["scores"]) - 1)
                    st.session_state.flash = f"Attempt saved. You earned {score * 10} points."
                    st.rerun()

    # ===== progress =====
    elif active == "Progress":
        if not history:
            st.info("No attempts yet. Take the quiz and your progress will appear here.")
        else:
            pcts = [round(h["score"] / h["total"] * 100) for h in history if h.get("total")]
            p1, p2, p3 = st.columns(3)
            p1.markdown(stat_card("Best score", f"{max(pcts)}%"), unsafe_allow_html=True)
            p2.markdown(stat_card("Latest score", f"{pcts[-1]}%"), unsafe_allow_html=True)
            p3.markdown(stat_card("Attempts", len(pcts)), unsafe_allow_html=True)
            st.write("")
            st.markdown("**Score by attempt (%)**")
            df = pd.DataFrame({"Score %": pcts}, index=range(1, len(pcts) + 1))
            df.index.name = "Attempt"
            st.line_chart(df, color=BRAND)

        st.markdown("**Best score in each study set (%)**")
        rows_ = []
        for s in saved:
            sc = [round(h["score"] / h["total"] * 100) for h in s.get("scores", []) if h.get("total")]
            if sc:
                rows_.append((s["name"], max(sc)))
        if rows_:
            df2 = pd.DataFrame({"Best %": [r[1] for r in rows_]}, index=[r[0] for r in rows_])
            st.bar_chart(df2, color=BRAND)
        else:
            st.caption("Take a quiz to see this chart.")

st.markdown(
    '<div class="foot">Study Buddy · AI-generated content can contain mistakes. '
    'Please verify important facts with your textbook.</div>',
    unsafe_allow_html=True,
)
