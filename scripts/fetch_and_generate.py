#!/usr/bin/env python3
"""
Daily Hindi News & Current Affairs generator.

Pipeline:
  1. Fetch RSS feeds (PIB, The Hindu, Indian Express, BBC, Reuters via Google News, Google News).
  2. Clean, de-duplicate, score (UPSC relevance + viral potential), drop stories already used recently.
  3. Ask Gemini to pick the best 10-15 stories (heuristic fallback if the LLM is unavailable).
  4. Ask Gemini to rewrite every story in Shuddh Hindi (headline, summary, key points, exam notes,
     social-media hook/caption, English image prompt) and validate the output.
  5. Download an AI image for every story from Pollinations (local gradient fallback, never broken).
  6. Write data/latest.json, data/archive/YYYY-MM-DD.json, data/archive/index.json.
  7. Render a magazine-style Hindi PDF with Playwright (headless Chromium) -> pdfs/YYYY-MM-DD.pdf
     and update data/pdfs.json.

Environment variables (all optional except GEMINI_API_KEY):
  GEMINI_API_KEY        Google AI Studio key (GitHub secret).
  GEMINI_MODELS         Comma-separated model fallback chain.
  TARGET_ITEMS          Stories to publish (default 15, clamped to 10..20).
  MIN_ITEMS             Warn if fewer than this were produced (default 10).
  LLM_MIN_INTERVAL      Seconds between Gemini calls (default 6.5, free-tier friendly).
  POLLINATIONS_URL      Image endpoint template containing {prompt}.
  POLLINATIONS_TOKEN    Optional Pollinations token (higher rate limits).
  IMAGE_MIN_INTERVAL    Seconds between image requests (default 12).
  MAX_AGE_HOURS         Ignore RSS entries older than this (default 36).

CLI:
  python scripts/fetch_and_generate.py               # full daily run
  python scripts/fetch_and_generate.py --pdf-only    # re-render PDF from data/archive/<date>.json
  python scripts/fetch_and_generate.py --date 2026-01-26 --no-images --no-pdf
"""
from __future__ import annotations

import argparse
import base64
import difflib
import hashlib
import html
import io
import json
import logging
import os
import random
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import feedparser
import requests
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image, ImageDraw, ImageFilter
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# --------------------------------------------------------------------------------------
# Paths & configuration
# --------------------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ARCHIVE_DIR = DATA_DIR / "archive"
IMAGES_DIR = ROOT / "assets" / "images"
PDF_DIR = ROOT / "pdfs"
TEMPLATE_DIR = ROOT / "templates"

IST = ZoneInfo("Asia/Kolkata")
HARD_MAX_ITEMS = 20


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def load_dotenv(path: Path) -> None:
    """Minimal .env loader for local runs (KEY=VALUE lines). Real env vars always win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip().removeprefix("export ").strip()
        value = value.strip().strip('"').strip("'")
        if key and value and not os.environ.get(key):
            os.environ[key] = value


load_dotenv(ROOT / ".env")

TARGET_ITEMS = max(10, min(HARD_MAX_ITEMS, env_int("TARGET_ITEMS", 15)))
# Keep only the last N days of editions (JSON, images, PDFs, pages) so the repo stays small. 0 = keep all.
RETENTION_DAYS = env_int("RETENTION_DAYS", 7)
MIN_ITEMS = max(1, min(TARGET_ITEMS, env_int("MIN_ITEMS", 10)))
MAX_AGE_HOURS = env_int("MAX_AGE_HOURS", 36)
LLM_MIN_INTERVAL = env_float("LLM_MIN_INTERVAL", 6.5)
IMAGE_MIN_INTERVAL = env_float("IMAGE_MIN_INTERVAL", 12)
# Optional preferred models. Leave empty: the script asks the API which models exist and
# picks the newest "flash" models automatically, so model retirements never break the run.
GEMINI_MODELS = [m.strip() for m in os.environ.get("GEMINI_MODELS", "").split(",") if m.strip()]
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_ENDPOINT = GEMINI_API_BASE + "/models/{model}:generateContent"
POLLINATIONS_URL = os.environ.get(
    "POLLINATIONS_URL", "https://image.pollinations.ai/prompt/{prompt}"
)
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 HindiNewsBot/1.0"
)

for _stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("news")


def gh_annotate(level: str, msg: str) -> None:
    """Emit a GitHub Actions annotation (shows up in the run summary)."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::{level}::{msg}", flush=True)


# --------------------------------------------------------------------------------------
# Feeds
# --------------------------------------------------------------------------------------
GN = "https://news.google.com/rss"
FEEDS = [
    # name, url, weight (source trust/importance), hint
    ("PIB India", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3", 3.0, "exam"),
    # Backup route to PIB releases (the official feed sometimes refuses data-centre IPs).
    ("PIB India", f"{GN}/search?q=site:pib.gov.in+when:2d&hl=en-IN&gl=IN&ceid=IN:en", 2.8, "exam"),
    ("The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss", 2.5, "exam"),
    ("The Hindu", "https://www.thehindu.com/news/international/feeder/default.rss", 2.0, "intl"),
    ("The Hindu", "https://www.thehindu.com/business/Economy/feeder/default.rss", 2.2, "exam"),
    ("The Hindu", "https://www.thehindu.com/sci-tech/feeder/default.rss", 2.2, "exam"),
    ("Indian Express", "https://indianexpress.com/section/india/feed/", 2.2, "exam"),
    ("Indian Express", "https://indianexpress.com/section/explained/feed/", 2.6, "exam"),
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml", 2.0, "intl"),
    ("BBC Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", 1.8, "exam"),
    ("Reuters", f"{GN}/search?q=site:reuters.com+when:1d&hl=en-IN&gl=IN&ceid=IN:en", 1.9, "intl"),
    ("Google News India", f"{GN}?hl=en-IN&gl=IN&ceid=IN:en", 1.6, "viral"),
    (
        "Google News",
        f"{GN}/search?q=(ISRO+OR+RBI+OR+%22Supreme+Court%22+OR+scheme+OR+Cabinet+OR+treaty+OR+summit)+when:1d"
        "&hl=en-IN&gl=IN&ceid=IN:en",
        1.8,
        "exam",
    ),
    ("Google News Trending", f"{GN}/headlines/section/topic/WORLD?hl=en-IN&gl=IN&ceid=IN:en", 1.5, "viral"),
    ("Google News Trending", f"{GN}/headlines/section/topic/SCIENCE?hl=en-IN&gl=IN&ceid=IN:en", 1.5, "viral"),
]

EXAM_KEYWORDS = [
    "supreme court", "high court", "parliament", "lok sabha", "rajya sabha", "constitution",
    "constitutional", "bill", "act", "ordinance", "election commission", "governor", "president",
    "prime minister", "cabinet", "ministry", "rbi", "repo", "gdp", "inflation", "budget", "gst",
    "fiscal", "monetary", "sebi", "niti aayog", "scheme", "yojana", "mission", "policy",
    "isro", "drdo", "satellite", "launch", "missile", "nuclear", "space", "semiconductor",
    "quantum", "artificial intelligence", "climate", "cop", "biodiversity", "tiger", "wildlife",
    "pollution", "renewable", "solar", "green hydrogen", "g20", "brics", "quad", "sco", "asean",
    "united nations", "un", "wto", "imf", "world bank", "treaty", "summit", "bilateral",
    "agreement", "mou", "defence", "exercise", "index", "report", "ranking", "census", "tribal",
    "vaccine", "health", "pib", "tariff", "export", "import", "monsoon", "glacier", "unesco",
    "heritage", "nobel", "award", "appointed", "panchayat", "judiciary", "fundamental rights",
]
VIRAL_KEYWORDS = [
    "viral", "record", "first", "historic", "breaking", "world cup", "cricket", "ipl", "olympic",
    "bollywood", "trend", "massive", "earthquake", "cyclone", "flood", "war", "attack", "ai",
    "chatgpt", "openai", "iphone", "moon", "mars", "billion", "richest", "ban", "protest",
    "shock", "stunning", "rescue", "crash", "wins", "champion", "elon", "biggest", "fastest",
]
NEGATIVE_KEYWORDS = [
    "horoscope", "live updates", "live:", "quiz", "photos:", "in pictures", "watch:", "opinion",
    "podcast", "crossword", "obituary", "sudoku", "wordle", "recipe", "box office collection",
    "lottery", "result today", "match highlights", "editorial", "letters to the editor",
]


def _kw_regex(words: list[str]) -> re.Pattern:
    return re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")\b", re.I)


EXAM_RE = _kw_regex(EXAM_KEYWORDS)
VIRAL_RE = _kw_regex(VIRAL_KEYWORDS)
NEG_RE = re.compile("|".join(re.escape(w) for w in NEGATIVE_KEYWORDS), re.I)

# --------------------------------------------------------------------------------------
# Hindi metadata
# --------------------------------------------------------------------------------------
CATEGORIES = [
    "राष्ट्रीय", "अंतर्राष्ट्रीय", "अर्थव्यवस्था", "राजव्यवस्था", "विज्ञान-प्रौद्योगिकी",
    "पर्यावरण", "सरकारी योजनाएँ", "रक्षा", "खेल", "ट्रेंडिंग",
]
CATEGORY_COLORS = {
    "राष्ट्रीय": ("#f97316", "#7c2d12"),
    "अंतर्राष्ट्रीय": ("#0ea5e9", "#0c4a6e"),
    "अर्थव्यवस्था": ("#22c55e", "#14532d"),
    "राजव्यवस्था": ("#6366f1", "#312e81"),
    "विज्ञान-प्रौद्योगिकी": ("#06b6d4", "#164e63"),
    "पर्यावरण": ("#84cc16", "#365314"),
    "सरकारी योजनाएँ": ("#eab308", "#713f12"),
    "रक्षा": ("#64748b", "#1e293b"),
    "खेल": ("#ef4444", "#7f1d1d"),
    "ट्रेंडिंग": ("#ec4899", "#831843"),
}
EXAM_TAGS = [
    "UPSC प्रीलिम्स", "UPSC मेन्स", "राज्य PSC", "SSC", "बैंकिंग", "रेलवे", "रक्षा परीक्षाएँ",
]
HINDI_MONTHS = [
    "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
    "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
]
HINDI_WEEKDAYS = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]


def hindi_date(d: date) -> str:
    return f"{d.day} {HINDI_MONTHS[d.month - 1]} {d.year}, {HINDI_WEEKDAYS[d.weekday()]}"


def english_date(d: date) -> str:
    return d.strftime("%d %B %Y, %A").lstrip("0")


CATEGORY_EN = {
    "राष्ट्रीय": "National", "अंतर्राष्ट्रीय": "International", "अर्थव्यवस्था": "Economy",
    "राजव्यवस्था": "Polity", "विज्ञान-प्रौद्योगिकी": "Science & Tech", "पर्यावरण": "Environment",
    "सरकारी योजनाएँ": "Govt Schemes", "रक्षा": "Defence", "खेल": "Sports", "ट्रेंडिंग": "Trending",
}
EXAM_TAGS_EN = {
    "UPSC प्रीलिम्स": "UPSC Prelims", "UPSC मेन्स": "UPSC Mains", "राज्य PSC": "State PSC",
    "SSC": "SSC", "बैंकिंग": "Banking", "रेलवे": "Railway", "रक्षा परीक्षाएँ": "Defence Exams",
}


def slugify(text: str, max_len: int = 70) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    if len(s) > max_len:
        s = s[:max_len].rsplit("-", 1)[0]
    return s


DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
LATIN_RE = re.compile(r"[A-Za-z]")


def mostly_hindi(text: str, threshold: float = 0.55) -> bool:
    dev = len(DEVANAGARI_RE.findall(text or ""))
    lat = len(LATIN_RE.findall(text or ""))
    return dev > 0 and dev / max(1, dev + lat) >= threshold


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------
TAG_RE = re.compile(r"<[^>]+>")


def clean_text(s: str | None) -> str:
    s = TAG_RE.sub(" ", s or "")
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def normalize_title(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", s.lower()).strip()


def similar(a: str, b: str, threshold: float) -> bool:
    sm = difflib.SequenceMatcher(None, a, b)
    return sm.real_quick_ratio() >= threshold and sm.quick_ratio() >= threshold and sm.ratio() >= threshold


def write_json(path: Path, obj) -> None:
    """Atomic JSON write (never leaves a half-written file in the repo)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def make_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(
        total=3, backoff_factor=1.5, status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
    )
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-IN,en;q=0.9"})
    return s


class Throttle:
    def __init__(self, interval: float):
        self.interval = interval
        self.last = 0.0

    def wait(self) -> None:
        delta = time.monotonic() - self.last
        if delta < self.interval:
            time.sleep(self.interval - delta)
        self.last = time.monotonic()


# --------------------------------------------------------------------------------------
# Step 1-2: Fetch, clean, score
# --------------------------------------------------------------------------------------
@dataclass
class Candidate:
    title: str
    summary: str
    link: str
    source: str
    published: datetime | None
    weight: float
    hint: str
    site: str = ""  # publisher homepage (Google News items link via news.google.com)
    score: float = 0.0
    norm: str = field(default="", repr=False)


def fetch_feed(session: requests.Session, name: str, url: str, weight: float, hint: str) -> list[Candidate]:
    try:
        resp = session.get(url, timeout=25)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning("Feed failed: %s (%s)", name, e)
        return []
    parsed = feedparser.parse(resp.content)
    out: list[Candidate] = []
    is_google = "news.google.com" in url
    for entry in parsed.entries[:40]:
        title = clean_text(entry.get("title"))
        link = entry.get("link") or ""
        if not title or not link:
            continue
        source = name
        site = ""
        if is_google:
            src = entry.get("source") or {}
            publisher = clean_text(src.get("title") if isinstance(src, dict) else "")
            site = (src.get("href") if isinstance(src, dict) else "") or ""
            if " - " in title:
                title, tail = title.rsplit(" - ", 1)
                publisher = publisher or tail.strip()
            if publisher and name not in ("Reuters", "PIB India"):
                source = publisher
        summary = clean_text(entry.get("summary") or entry.get("description"))
        if is_google or summary.lower().startswith(title.lower()[:40]):
            # Google News summaries just repeat the headline.
            summary = "" if is_google else summary
        published = None
        tm = entry.get("published_parsed") or entry.get("updated_parsed")
        if tm:
            try:
                published = datetime(*tm[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError):
                published = None
        out.append(Candidate(title, summary[:700], link, source, published, weight, hint, site))
    log.info("Feed %-22s -> %3d entries", name, len(out))
    return out


def score_candidate(c: Candidate, now: datetime) -> float:
    text = f"{c.title} {c.summary}"
    exam_hits = len(set(m.lower() for m in EXAM_RE.findall(text)))
    viral_hits = len(set(m.lower() for m in VIRAL_RE.findall(text)))
    s = c.weight + 2.0 * min(exam_hits, 4) + 1.5 * min(viral_hits, 3)
    if c.hint == "exam":
        s += 0.8
    if c.published:
        age_h = (now - c.published).total_seconds() / 3600
        s += 1.2 if age_h < 12 else (0.5 if age_h < 24 else 0.0)
    if len(c.title) < 25:
        s -= 1.0
    return round(s, 3)


def load_recent_titles(today: date, days: int = 3) -> list[str]:
    titles = []
    for i in range(1, days + 1):
        d = today - timedelta(days=i)
        data = read_json(ARCHIVE_DIR / f"{d.isoformat()}.json", {})
        for it in data.get("items", []):
            t = (it.get("source") or {}).get("original_title")
            if t:
                titles.append(normalize_title(t))
    return titles


def collect_candidates(today: date) -> list[Candidate]:
    session = make_session()
    now = datetime.now(timezone.utc)
    raw: list[Candidate] = []
    for name, url, weight, hint in FEEDS:
        raw.extend(fetch_feed(session, name, url, weight, hint))
    log.info("Fetched %d raw entries", len(raw))

    cutoff = now - timedelta(hours=MAX_AGE_HOURS)
    recent = load_recent_titles(today)
    filtered: list[Candidate] = []
    for c in raw:
        if c.published and c.published < cutoff:
            continue
        if NEG_RE.search(c.title):
            continue
        c.norm = normalize_title(c.title)
        if len(c.norm) < 15:
            continue
        if any(similar(c.norm, r, 0.8) for r in recent):
            continue
        c.score = score_candidate(c, now)
        filtered.append(c)

    # De-duplicate (keep highest score; merge summary if the winner lacks one)
    filtered.sort(key=lambda x: x.score, reverse=True)
    unique: list[Candidate] = []
    for c in filtered:
        dup = next((u for u in unique if similar(c.norm, u.norm, 0.72)), None)
        if dup:
            if not dup.summary and c.summary:
                dup.summary = c.summary
            dup.score += 0.3  # covered by multiple outlets -> more important
            continue
        unique.append(c)
    unique.sort(key=lambda x: x.score, reverse=True)
    log.info("Candidates after filtering/dedupe: %d", len(unique))
    return unique


def heuristic_pick(cands: list[Candidate], n: int) -> list[Candidate]:
    """Diverse top-N without an LLM: cap per source, guarantee some international items."""
    picked: list[Candidate] = []
    per_source: dict[str, int] = {}
    intl = [c for c in cands if c.hint == "intl"][:3]
    for c in intl + cands:
        if c in picked or len(picked) >= n:
            continue
        if per_source.get(c.source, 0) >= 4:
            continue
        picked.append(c)
        per_source[c.source] = per_source.get(c.source, 0) + 1
    return picked


# --------------------------------------------------------------------------------------
# Gemini client
# --------------------------------------------------------------------------------------
class LLMError(RuntimeError):
    pass


def parse_json_loose(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", t, re.S)
        if not m:
            raise
        return json.loads(m.group(1))


_SKIP_MODEL_WORDS = ("image", "tts", "audio", "live", "embedding", "vision", "robotics", "computer-use", "native")


def _model_sort_key(name: str):
    """Newest version first; stable before preview/experimental; full flash before lite."""
    m = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    version = float(m.group(1)) if m else 0.0
    unstable = any(w in name for w in ("preview", "exp"))
    lite = "lite" in name
    dated = bool(re.search(r"-\d{3}$|-\d{2}-\d{4}$|-\d{2}-\d{2}$", name))  # pinned snapshots
    return (-version, unstable, lite, dated, name)


class Gemini:
    def __init__(self, api_key: str, models: list[str]):
        self.api_key = api_key
        self.session = requests.Session()
        self.throttle = Throttle(LLM_MIN_INTERVAL)
        self.models = self._resolve_models(list(models))
        log.info("Gemini model chain: %s", ", ".join(self.models) or "(none)")

    def list_available_models(self) -> list[str]:
        """Ask the API which models this key can call with generateContent."""
        names: list[str] = []
        page_token = ""
        for _ in range(5):
            params = {"pageSize": 200}
            if page_token:
                params["pageToken"] = page_token
            r = self.session.get(
                f"{GEMINI_API_BASE}/models", headers={"x-goog-api-key": self.api_key},
                params=params, timeout=30,
            )
            if r.status_code in (401, 403) or "API_KEY_INVALID" in r.text:
                raise LLMError(
                    f"Gemini rejected the API key (HTTP {r.status_code}). Create a key at "
                    "https://aistudio.google.com/apikey (it starts with 'AIza') and update GEMINI_API_KEY."
                )
            r.raise_for_status()
            data = r.json()
            for m in data.get("models", []):
                if "generateContent" in (m.get("supportedGenerationMethods") or []):
                    names.append(m.get("name", "").removeprefix("models/"))
            page_token = data.get("nextPageToken", "")
            if not page_token:
                break
        return names

    def _resolve_models(self, preferred: list[str]) -> list[str]:
        try:
            available = self.list_available_models()
        except LLMError:
            raise
        except (requests.RequestException, ValueError) as e:
            log.warning("Could not list Gemini models (%s); using configured list", e)
            return preferred
        auto = sorted(
            (
                n for n in available
                if n.startswith("gemini-") and "flash" in n
                and not any(w in n for w in _SKIP_MODEL_WORDS)
            ),
            key=_model_sort_key,
        )
        chain = [m for m in preferred if m in available]
        for m in preferred:
            if m not in available:
                log.warning("Configured model %s is not available for this key; ignoring it", m)
        for m in auto:
            if m not in chain:
                chain.append(m)
        return chain[:4]

    def generate_json(self, prompt: str, temperature: float = 0.7, max_tokens: int = 8192):
        body = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
                "responseMimeType": "application/json",
            },
        }
        headers = {"x-goog-api-key": self.api_key, "Content-Type": "application/json"}
        last_err: Exception | None = None
        if not self.models:
            raise LLMError("No usable Gemini model is available for this API key")
        for model in list(self.models):
            for attempt in range(3):
                self.throttle.wait()
                try:
                    r = self.session.post(
                        GEMINI_ENDPOINT.format(model=model), headers=headers, json=body, timeout=150
                    )
                except requests.RequestException as e:
                    last_err = e
                    log.warning("Gemini %s network error (attempt %d): %s", model, attempt + 1, e)
                    time.sleep(5 * (attempt + 1))
                    continue
                if r.status_code == 429 and "PerDay" in r.text:
                    # Daily free-tier quota for this model is used up: retrying only wastes
                    # time, so drop it for the rest of the run (quotas are per model).
                    last_err = LLMError(f"{model} daily quota exhausted")
                    log.warning("Gemini %s: daily quota exhausted, switching model", model)
                    if model in self.models:
                        self.models.remove(model)
                    break
                if r.status_code in (429, 500, 502, 503, 504):
                    last_err = LLMError(f"{model} HTTP {r.status_code}")
                    m = re.search(r'"retryDelay":\s*"(\d+)', r.text)
                    wait = (int(m.group(1)) + 2) if m else 15 * (attempt + 1) + random.uniform(0, 5)
                    wait = min(wait, 70)
                    log.warning("Gemini %s HTTP %d, retrying in %.0fs", model, r.status_code, wait)
                    time.sleep(wait)
                    continue
                if r.status_code in (401, 403) or "API_KEY_INVALID" in r.text:
                    raise LLMError(f"Gemini rejected the API key (HTTP {r.status_code}): {r.text[:300]}")
                if r.status_code != 200:
                    # 404 -> model retired/unavailable: drop it for the rest of the run.
                    # 400 -> this request didn't suit this model: try the next one this time.
                    last_err = LLMError(f"{model} HTTP {r.status_code}: {r.text[:300]}")
                    log.warning("Gemini %s unusable (HTTP %d), trying next model", model, r.status_code)
                    if r.status_code == 404 and model in self.models:
                        self.models.remove(model)
                    break
                try:
                    data = r.json()
                    cands = data.get("candidates") or []
                    if not cands:
                        raise LLMError(f"No candidates (feedback: {data.get('promptFeedback')})")
                    parts = (cands[0].get("content") or {}).get("parts") or []
                    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                    if not text.strip():
                        raise LLMError(f"Empty response (finishReason={cands[0].get('finishReason')})")
                    return parse_json_loose(text)
                except (ValueError, LLMError) as e:
                    last_err = e
                    log.warning("Gemini %s bad output (attempt %d): %s", model, attempt + 1, e)
                    continue
        raise LLMError(f"All Gemini models failed: {last_err}")


# --------------------------------------------------------------------------------------
# Step 3: LLM selection
# --------------------------------------------------------------------------------------
SELECT_PROMPT = """You are the chief editor of a Hindi current-affairs portal whose audience is
(a) UPSC / State PSC / SSC / Banking aspirants and (b) short-video creators (YouTube Shorts,
Instagram Reels, Facebook videos).

From the CANDIDATES below choose the {n} best stories for today, ordered from most to least important,
plus {extra} backup stories at the end (total {total} ids).

Selection rules:
- Every pick must be a distinct event (no two stories about the same thing).
- About 65% must be strongly exam-relevant: polity & governance, economy & banking, international
  relations, science & technology, space & defence, environment & ecology, government schemes,
  reports/indices/rankings, appointments & awards.
- About 35% should have high viral / trending potential (big surprises, records, major global events,
  technology, sports milestones) while still being factual and newsworthy.
- Include at least 3 international stories.
- Reject: live blogs, opinion pieces, crime gossip, celebrity gossip, horoscopes, minor local news.

Return ONLY JSON in this exact shape:
{{"selected": [{{"id": <candidate id as integer>, "type": "exam" | "viral" | "both"}}]}}

CANDIDATES:
{candidates}
"""


def llm_select(llm: Gemini, cands: list[Candidate], n: int) -> list[Candidate]:
    pool = cands[:70]
    lines = []
    for i, c in enumerate(pool):
        summ = f" — {c.summary[:220]}" if c.summary else ""
        lines.append(f"[{i}] ({c.source}) {c.title}{summ}")
    extra = 8
    prompt = SELECT_PROMPT.format(n=n, extra=extra, total=n + extra, candidates="\n".join(lines))
    data = llm.generate_json(prompt, temperature=0.2, max_tokens=4096)
    rows = data.get("selected", []) if isinstance(data, dict) else data
    picked: list[Candidate] = []
    seen = set()
    for row in rows or []:
        try:
            idx = int(row["id"] if isinstance(row, dict) else row)
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= idx < len(pool) and idx not in seen:
            seen.add(idx)
            picked.append(pool[idx])
    if len(picked) < min(n, len(pool)) // 2:
        raise LLMError(f"Selection returned only {len(picked)} valid ids")
    return picked


# --------------------------------------------------------------------------------------
# Step 4: Hindi rewriting
# --------------------------------------------------------------------------------------
REWRITE_PROMPT = """आप एक अनुभवी हिंदी समाचार संपादक और UPSC करेंट अफेयर्स विशेषज्ञ हैं।
नीचे दी गई अंग्रेज़ी खबर को पूरी तरह अपने शब्दों में, शुद्ध और सरल हिंदी (शुद्ध हिंदी) में पुनर्लेखित करें।

कड़े नियम:
1. भाषा शुद्ध, परिनिष्ठित, सहज हिंदी हो। अंग्रेज़ी शब्द न्यूनतम रखें; केवल अनिवार्य संक्षिप्त नाम
   (जैसे ISRO, RBI, UPSC, G20) रोमन में लिख सकते हैं।
2. मूल वाक्यों का अनुवाद या नकल न करें — पूर्णतः मौलिक, रोचक, संवादात्मक शैली में लिखें (plagiarism-free)।
3. केवल दिए गए तथ्यों का प्रयोग करें। कोई नई संख्या, तारीख, उद्धरण या नाम न गढ़ें। पृष्ठभूमि के लिए
   केवल सर्वमान्य स्थैतिक तथ्य (जैसे संविधान का अनुच्छेद, संस्था की स्थापना) जोड़ सकते हैं।
4. "category" केवल इनमें से एक हो: {categories}
5. "exam_tags" केवल इनमें से चुनें (1 से 4): {exam_tags}
6. "image_prompt" अंग्रेज़ी में हो: खबर को दर्शाने वाला एक साफ़ editorial illustration दृश्य;
   उसमें कोई लिखा हुआ टेक्स्ट, लोगो, झंडे का विकृत रूप या किसी वास्तविक व्यक्ति का चेहरा न हो।

केवल इस JSON आकार में उत्तर दें:
{{
  "headline": "आकर्षक, तथ्यपरक हिंदी शीर्षक (50-90 अक्षर)",
  "category": "...",
  "exam_tags": ["..."],
  "exam_focus": true या false (क्या यह प्रतियोगी परीक्षाओं के लिए महत्वपूर्ण है),
  "viral": true या false (क्या इसमें सोशल मीडिया पर वायरल होने की क्षमता है),
  "summary": "2-3 वाक्यों का सारांश",
  "details": "120-180 शब्दों का विस्तृत विवरण, दो अनुच्छेद, अनुच्छेदों के बीच \\n\\n",
  "key_points": ["4 से 6 छोटे, याद रखने योग्य मुख्य बिंदु"],
  "exam_notes": "परीक्षा दृष्टि से 2-3 वाक्य: संबंधित स्थैतिक तथ्य/संभावित प्रश्न का कोण",
  "social_hook": "रील/शॉर्ट्स के पहले 3 सेकंड के लिए एक दमदार हिंदी हुक पंक्ति",
  "social_caption": "2-3 वाक्यों का आकर्षक हिंदी कैप्शन (इमोजी वैकल्पिक)",
  "hashtags": ["#करेंटअफेयर्स", "5 से 8 प्रासंगिक हैशटैग"],
  "keywords": ["6 से 10 SEO खोज-वाक्यांश जो भारत में लोग Google पर खोजते हैं — हिंदी और अंग्रेज़ी दोनों, जैसे 'भारत कनाडा व्यापार समझौता', 'India Canada trade deal UPSC'"],
  "image_prompt": "English visual description, 20-40 words",
  "en": {{
    "headline": "The same story's headline in clear, natural English (50-90 characters)",
    "summary": "2-3 sentence English summary",
    "details": "120-180 word English explanation, two paragraphs separated by \\n\\n",
    "key_points": ["4 to 6 short English key points"],
    "exam_notes": "2-3 English sentences: exam angle / related static facts",
    "social_hook": "Punchy English hook line for the first 3 seconds of a Reel/Short",
    "social_caption": "2-3 sentence engaging English caption",
    "hashtags": ["#CurrentAffairs", "5 to 8 relevant hashtags"]
  }}
}}

"en" भाग भी उन्हीं तथ्यों पर आधारित, मौलिक और स्रोत से अलग शब्दों में लिखा हो (शब्दशः अनुवाद नहीं)।

खबर:
स्रोत: {source}
शीर्षक: {title}
विवरण: {summary}
"""

IMAGE_STYLE = (
    ", editorial news illustration, clean modern flat vector style, soft lighting, vibrant but "
    "balanced colors, 16:9 composition, high detail, no text, no letters, no watermark, no logo"
)


def as_list(v) -> list[str]:
    if isinstance(v, list):
        return [clean_text(str(x)) for x in v if clean_text(str(x))]
    if isinstance(v, str) and v.strip():
        return [clean_text(x) for x in re.split(r"\n|•|;", v) if clean_text(x)]
    return []


def as_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("true", "yes", "1", "हाँ", "हां")


def rewrite_item(llm: Gemini, c: Candidate) -> dict:
    prompt = REWRITE_PROMPT.format(
        categories=", ".join(CATEGORIES),
        exam_tags=", ".join(EXAM_TAGS),
        source=c.source,
        title=c.title,
        summary=c.summary or "(केवल शीर्षक उपलब्ध है — शीर्षक के तथ्यों तक ही सीमित रहें)",
    )
    data = llm.generate_json(prompt, temperature=0.75)
    if not isinstance(data, dict):
        raise LLMError("Rewrite response is not an object")

    headline = clean_text(data.get("headline"))
    summary = clean_text(data.get("summary"))
    details = "\n\n".join(
        clean_text(p) for p in str(data.get("details") or "").split("\n") if clean_text(p)
    )
    key_points = as_list(data.get("key_points"))[:6]
    if not (headline and summary and len(key_points) >= 3):
        raise LLMError("Rewrite missing required fields")
    if not (mostly_hindi(headline) and mostly_hindi(summary) and mostly_hindi(" ".join(key_points))):
        raise LLMError("Rewrite is not in Hindi")

    category = clean_text(data.get("category"))
    if category not in CATEGORIES:
        category = next((k for k in CATEGORIES if k.split("-")[0] in category), None) or (
            "अंतर्राष्ट्रीय" if c.hint == "intl" else "राष्ट्रीय"
        )
    tags = [t for t in as_list(data.get("exam_tags")) if t in EXAM_TAGS][:4]
    exam_focus = as_bool(data.get("exam_focus")) or bool(tags and "UPSC प्रीलिम्स" in tags)
    if exam_focus and not tags:
        tags = ["UPSC प्रीलिम्स", "राज्य PSC"]
    hashtags = clean_hashtags(data.get("hashtags"))
    image_prompt = clean_text(data.get("image_prompt")) or f"Editorial illustration about: {c.title}"
    if DEVANAGARI_RE.search(image_prompt):
        image_prompt = f"Editorial illustration about: {c.title}"
    try:
        en = parse_english(data.get("en"))
    except LLMError as e:
        log.warning("  ↳ English version invalid (%s); will translate separately", e)
        en = None

    item = {
        "headline": headline,
        "category": category,
        "exam_tags": tags,
        "exam_focus": exam_focus,
        "viral": as_bool(data.get("viral")) or category == "ट्रेंडिंग",
        "summary": summary,
        "details": details or summary,
        "key_points": key_points,
        "exam_notes": clean_text(data.get("exam_notes")),
        "social": {
            "hook": clean_text(data.get("social_hook")),
            "caption": clean_text(data.get("social_caption")),
            "hashtags": hashtags,
        },
        "image_prompt": image_prompt[:400],
        "keywords": [k for k in as_list(data.get("keywords")) if len(k) <= 80][:10],
        "en": en,
        "source": {
            "name": c.source,
            "url": c.link,
            "site": c.site,
            "original_title": c.title,
            "published": c.published.isoformat() if c.published else None,
        },
    }
    if item["en"] is None:
        item["en"] = translate_item(llm, item)
    return item


def clean_hashtags(v) -> list[str]:
    out: list[str] = []
    for h in as_list(v)[:8]:
        h = "#" + re.sub(r"[\s#]+", "", h)
        if len(h) > 1 and h not in out:
            out.append(h)
    return out


def parse_english(data) -> dict:
    """Validate the English block of an item."""
    if not isinstance(data, dict):
        raise LLMError("missing 'en' object")
    headline = clean_text(data.get("headline"))
    summary = clean_text(data.get("summary"))
    key_points = as_list(data.get("key_points"))[:6]
    if not (headline and summary and len(key_points) >= 3):
        raise LLMError("English block missing fields")
    if DEVANAGARI_RE.search(headline + summary):
        raise LLMError("English block contains Hindi")
    details = "\n\n".join(
        clean_text(p) for p in str(data.get("details") or "").split("\n") if clean_text(p)
    )
    return {
        "headline": headline,
        "summary": summary,
        "details": details or summary,
        "key_points": key_points,
        "exam_notes": clean_text(data.get("exam_notes")),
        "social": {
            "hook": clean_text(data.get("social_hook")),
            "caption": clean_text(data.get("social_caption")),
            "hashtags": clean_hashtags(data.get("hashtags")),
        },
    }


TRANSLATE_PROMPT = """You are a senior editor of an English current-affairs portal for Indian competitive-exam
aspirants (UPSC, State PSC, SSC, Banking). Below is a Hindi news item in JSON. Write the English edition of the
same story: natural, clear, engaging English (not a word-for-word translation), using ONLY the facts present.
Do not invent numbers, dates, names or quotes.

Also produce "keywords": 6-10 SEO search phrases people in India type into Google for this story, mixing
Hindi and English (e.g. "भारत कनाडा व्यापार समझौता", "India Canada trade deal UPSC").

Return ONLY JSON:
{{
  "headline": "50-90 characters",
  "summary": "2-3 sentences",
  "details": "120-180 words, two paragraphs separated by \\n\\n",
  "key_points": ["4 to 6 short points"],
  "exam_notes": "2-3 sentences: exam angle / related static facts",
  "social_hook": "punchy hook line for a Reel/Short",
  "social_caption": "2-3 sentence caption",
  "hashtags": ["#CurrentAffairs", "5 to 8 hashtags"],
  "keywords": ["..."]
}}

HINDI ITEM:
{item}
"""


def translate_item(llm: Gemini, item: dict) -> dict | None:
    """Create the English edition for an existing Hindi item (also used to backfill old data)."""
    payload = {k: item.get(k) for k in ("headline", "summary", "details", "key_points", "exam_notes", "social")}
    payload["source_title"] = (item.get("source") or {}).get("original_title")
    try:
        data = llm.generate_json(
            TRANSLATE_PROMPT.format(item=json.dumps(payload, ensure_ascii=False)), temperature=0.5
        )
        en = parse_english(data)
    except LLMError as e:
        log.warning("  ↳ English translation failed: %s", e)
        return None
    if not item.get("keywords"):
        item["keywords"] = [k for k in as_list(data.get("keywords")) if len(k) <= 80][:10]
    return en


def assign_slugs(items: list[dict]) -> None:
    """SEO-friendly, unique-per-day URL slugs from the English headline (fallback: id)."""
    # Published URLs must never change (Google may already have indexed them).
    used: set[str] = {it["slug"] for it in items if it.get("slug")}
    for it in items:
        if it.get("slug"):
            continue
        base = slugify((it.get("en") or {}).get("headline") or (it.get("source") or {}).get("original_title", ""))
        slug = base or it["id"]
        if slug in used:
            slug = f"{slug}-{it['rank']}"
        used.add(slug)
        it["slug"] = slug


# --------------------------------------------------------------------------------------
# Step 5: Images
# --------------------------------------------------------------------------------------
class ImageMaker:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        token = os.environ.get("POLLINATIONS_TOKEN", "").strip()
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        self.throttle = Throttle(IMAGE_MIN_INTERVAL)

    def fetch_ai_image(self, prompt: str, seed: int) -> Image.Image | None:
        url = POLLINATIONS_URL.format(prompt=quote(prompt + IMAGE_STYLE, safe=""))
        params = {"width": 1024, "height": 576, "seed": seed, "nologo": "true", "model": "flux"}
        for attempt in range(3):
            self.throttle.wait()
            try:
                r = self.session.get(url, params=params, timeout=120)
                ctype = r.headers.get("Content-Type", "")
                if r.status_code == 200 and ctype.startswith("image/") and len(r.content) > 5000:
                    img = Image.open(io.BytesIO(r.content))
                    img.load()
                    return img
                log.warning("Image HTTP %d (%s), attempt %d", r.status_code, ctype, attempt + 1)
                if r.status_code == 429:
                    time.sleep(20 * (attempt + 1))
            except (requests.RequestException, OSError) as e:
                log.warning("Image request failed (attempt %d): %s", attempt + 1, e)
                time.sleep(5 * (attempt + 1))
        return None

    @staticmethod
    def placeholder(category: str, seed: int) -> Image.Image:
        """Local gradient artwork so an article never shows a broken image."""
        c1, c2 = CATEGORY_COLORS.get(category, ("#f97316", "#1e293b"))
        w, h = 1024, 576
        top = Image.new("RGB", (w, h), c1)
        bottom = Image.new("RGB", (w, h), c2)
        mask = Image.linear_gradient("L").resize((w, h))
        img = Image.composite(bottom, top, mask)
        rnd = random.Random(seed)
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        for _ in range(9):
            r = rnd.randint(40, 220)
            x, y = rnd.randint(-50, w), rnd.randint(-50, h)
            d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, rnd.randint(18, 45)))
        overlay = overlay.filter(ImageFilter.GaussianBlur(6))
        return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    def make(self, item: dict, dest: Path, seed: int) -> bool:
        dest.parent.mkdir(parents=True, exist_ok=True)
        img = self.fetch_ai_image(item["image_prompt"], seed) if self.enabled else None
        generated = img is not None
        if img is None:
            img = self.placeholder(item["category"], seed)
        img = img.convert("RGB")
        img.thumbnail((1024, 1024))
        img.save(dest, "JPEG", quality=80, optimize=True, progressive=True)
        return generated


# --------------------------------------------------------------------------------------
# Step 7: PDF
# --------------------------------------------------------------------------------------
def image_data_uri(rel_path: str) -> str:
    p = ROOT / rel_path
    if not p.exists():
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode("ascii")


PDF_LABELS = {
    "hi": {
        "html_lang": "hi", "title": "दैनिक करेंट अफेयर्स", "eyebrow": "UPSC • राज्य PSC • SSC • बैंकिंग",
        "tagline": "आज की सबसे महत्वपूर्ण राष्ट्रीय व अंतर्राष्ट्रीय खबरें — सरल, शुद्ध हिंदी में, परीक्षा-दृष्टि के साथ।",
        "stories": "प्रमुख खबरें", "exam": "परीक्षा विशेष", "points": "मुख्य बिंदु", "toc": "इस अंक में",
        "trending": "ट्रेंडिंग", "exam_view": "परीक्षा दृष्टि", "source": "स्रोत",
        "source_note": "मूल समाचार पर आधारित, हिंदी में पुनर्लिखित",
        "revision": "त्वरित पुनरावृत्ति — एक नज़र में", "generated": "स्वचालित रूप से तैयार",
        "disclaimer": "यह सामग्री सार्वजनिक समाचार स्रोतों पर आधारित है; परीक्षा से पहले आधिकारिक स्रोतों से तथ्यों की पुष्टि अवश्य करें।",
        "page": "पृष्ठ",
    },
    "en": {
        "html_lang": "en", "title": "Daily Current Affairs", "eyebrow": "UPSC • State PSC • SSC • Banking",
        "tagline": "Today's most important national & international news — simple English, with an exam perspective.",
        "stories": "Top stories", "exam": "Exam special", "points": "Key points", "toc": "In this issue",
        "trending": "Trending", "exam_view": "Exam perspective", "source": "Source",
        "source_note": "based on the original report, rewritten",
        "revision": "Quick Revision — At a Glance", "generated": "Auto-generated",
        "disclaimer": "Content is based on public news sources; verify facts with official sources before your exam.",
        "page": "Page",
    },
}


def localized_item(it: dict, lang: str) -> dict:
    """Flatten an item into the requested language (falls back to Hindi if English is missing)."""
    x = dict(it)
    en = it.get("en") or {}
    if lang == "en" and en:
        for k in ("headline", "summary", "details", "key_points", "exam_notes", "social"):
            if en.get(k):
                x[k] = en[k]
        x["category_label"] = CATEGORY_EN.get(it.get("category"), it.get("category"))
        x["exam_tags"] = [EXAM_TAGS_EN.get(t, t) for t in it.get("exam_tags", [])]
    else:
        x["category_label"] = it.get("category")
    return x


def render_pdf(day: dict, lang: str = "hi") -> Path:
    from playwright.sync_api import sync_playwright  # imported lazily: optional for --no-pdf

    L = PDF_LABELS[lang]
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("pdf_template.html")
    items = []
    for it in day["items"]:
        x = localized_item(it, lang)
        x["image_data"] = image_data_uri(it.get("image", ""))
        x["paragraphs"] = [p for p in (x.get("details") or "").split("\n\n") if p.strip()]
        x["color"] = CATEGORY_COLORS.get(it.get("category"), ("#f97316", "#7c2d12"))[0]
        items.append(x)
    d = date.fromisoformat(day["date"])
    date_label = day["date_hindi"] if lang == "hi" else english_date(d)
    html_str = template.render(
        L=L,
        date=day["date"],
        date_hindi=date_label,
        items=items,
        exam_count=sum(1 for i in items if i.get("exam_focus")),
        generated_at=datetime.now(IST).strftime("%d-%m-%Y %H:%M IST"),
        site_url=os.environ.get("SITE_URL") or read_json(ROOT / "config" / "site.json", {}).get("site_url", ""),
    )
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    out = PDF_DIR / (f"{day['date']}.pdf" if lang == "hi" else f"{day['date']}-en.pdf")
    footer = (
        "<div style=\"width:100%;font-size:8px;color:#64748b;padding:0 14mm;"
        "font-family:'Noto Sans Devanagari','Noto Sans',sans-serif;display:flex;"
        "justify-content:space-between;\">"
        f"<span>{html.escape(L['title'])} • {html.escape(date_label)}</span>"
        f"<span>{L['page']} <span class=\"pageNumber\"></span> / <span class=\"totalPages\"></span></span>"
        "</div>"
    )
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--font-render-hinting=none"])
        try:
            page = browser.new_page()
            page.set_content(html_str, wait_until="networkidle", timeout=90_000)
            page.evaluate("document.fonts.ready.then(() => true)")
            page.wait_for_timeout(500)
            page.pdf(
                path=str(out),
                format="A4",
                print_background=True,
                display_header_footer=True,
                header_template="<span></span>",
                footer_template=footer,
                margin={"top": "12mm", "bottom": "16mm", "left": "12mm", "right": "12mm"},
            )
        finally:
            browser.close()
    log.info("PDF written: %s (%.0f KB)", out.relative_to(ROOT), out.stat().st_size / 1024)
    return out


def update_pdf_index(day: dict, pdf_hi: Path, pdf_en: Path | None) -> None:
    index = [e for e in read_json(DATA_DIR / "pdfs.json", []) if e.get("date") != day["date"]]
    entry = {
        "date": day["date"],
        "date_hindi": day["date_hindi"],
        "date_en": english_date(date.fromisoformat(day["date"])),
        "file": f"pdfs/{pdf_hi.name}",
        "size_kb": round(pdf_hi.stat().st_size / 1024),
        "count": day["count"],
    }
    if pdf_en and pdf_en.exists():
        entry["file_en"] = f"pdfs/{pdf_en.name}"
        entry["size_kb_en"] = round(pdf_en.stat().st_size / 1024)
    index.append(entry)
    index = [e for e in index if (ROOT / e["file"]).exists()]
    index.sort(key=lambda e: e["date"], reverse=True)
    write_json(DATA_DIR / "pdfs.json", index)


def update_archive_index(day: dict) -> None:
    index = [e for e in read_json(ARCHIVE_DIR / "index.json", []) if e.get("date") != day["date"]]
    index.append({
        "date": day["date"],
        "date_hindi": day["date_hindi"],
        "date_en": english_date(date.fromisoformat(day["date"])),
        "count": day["count"],
    })
    index.sort(key=lambda e: e["date"], reverse=True)
    write_json(ARCHIVE_DIR / "index.json", index)


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------
def make_llm() -> Gemini | None:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        msg = "GEMINI_API_KEY is not set. Add it under Settings → Secrets and variables → Actions."
        log.error(msg)
        gh_annotate("error", msg)
        return None
    try:
        llm = Gemini(api_key, GEMINI_MODELS)
    except LLMError as e:
        log.error("%s", e)
        gh_annotate("error", str(e))
        return None
    if not llm.models:
        msg = "No Gemini 'flash' model is available for this API key. Set GEMINI_MODELS explicitly."
        log.error(msg)
        gh_annotate("error", msg)
        return None
    return llm


def build_day(today: date, with_images: bool) -> dict | None:
    llm = make_llm()
    if llm is None:
        return None

    cands = collect_candidates(today)
    if not cands:
        log.error("No candidates fetched from any feed.")
        gh_annotate("error", "No RSS candidates could be fetched.")
        return None

    try:
        ordered = llm_select(llm, cands, TARGET_ITEMS)
        log.info("Gemini selected %d stories", len(ordered))
    except LLMError as e:
        log.warning("LLM selection failed, using heuristic ranking: %s", e)
        gh_annotate("warning", f"LLM selection failed, heuristic fallback used: {e}")
        ordered = heuristic_pick(cands, TARGET_ITEMS + 8)
    # Append heuristic backups so failed rewrites can be replaced.
    backups = [c for c in heuristic_pick(cands, len(cands)) if c not in ordered]
    queue = ordered + backups

    date_str = today.isoformat()
    img_dir = IMAGES_DIR / date_str
    images = ImageMaker(enabled=with_images)
    items: list[dict] = []
    max_attempts = TARGET_ITEMS + 10
    attempts = 0
    seen_headlines: list[str] = []
    for c in queue:
        if len(items) >= TARGET_ITEMS or attempts >= max_attempts:
            break
        attempts += 1
        log.info("[%d/%d] Rewriting: %s", len(items) + 1, TARGET_ITEMS, c.title[:90])
        try:
            item = rewrite_item(llm, c)
        except LLMError as e:
            log.warning("  ↳ skipped: %s", e)
            if "rejected the API key" in str(e):
                gh_annotate("error", str(e))
                return None
            continue
        if any(similar(item["headline"], h, 0.8) for h in seen_headlines):
            log.info("  ↳ skipped: duplicate headline")
            continue
        seen_headlines.append(item["headline"])
        rank = len(items) + 1
        rel = f"assets/images/{date_str}/{rank:02d}.jpg"
        seed = int(hashlib.sha1(c.link.encode()).hexdigest()[:8], 16)
        item["image_generated"] = images.make(item, ROOT / rel, seed)
        log.info("  ↳ image %s (%s)", rel, "AI" if item["image_generated"] else "placeholder")
        item["image"] = rel
        item["id"] = f"{date_str}-{rank:02d}"
        item["rank"] = rank
        items.append(item)

    if not items:
        log.error("No items could be generated; keeping previous data untouched.")
        gh_annotate("error", "Zero news items generated — check Gemini quota/key and feed availability.")
        return None
    if len(items) < MIN_ITEMS:
        gh_annotate("warning", f"Only {len(items)} items generated (minimum target {MIN_ITEMS}).")

    # Remove stale images from an earlier run of the same day.
    keep = {Path(i["image"]).name for i in items}
    if img_dir.exists():
        for f in img_dir.iterdir():
            if f.is_file() and f.name not in keep:
                f.unlink()

    assign_slugs(items)
    return {
        "date": date_str,
        "date_hindi": hindi_date(today),
        "date_en": english_date(today),
        "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "count": len(items),
        "pdf": None,
        "items": items,
    }


def save_day(day: dict) -> None:
    write_json(ARCHIVE_DIR / f"{day['date']}.json", day)
    latest = read_json(DATA_DIR / "latest.json", {})
    if not latest.get("date") or latest["date"] <= day["date"]:
        write_json(DATA_DIR / "latest.json", day)
    update_archive_index(day)


def prune_old(today: date, keep_days: int) -> None:
    """Storage limit: keep only the newest `keep_days` editions (JSON, images, PDFs).
    Their HTML pages disappear too, because build_site rebuilds pages from the archive."""
    if keep_days <= 0:
        return
    cutoff = (today - timedelta(days=keep_days - 1)).isoformat()  # e.g. 7 -> today + 6 previous days
    date_re = re.compile(r"^(\d{4}-\d{2}-\d{2})")
    # Safety: never delete the newest edition, even if generation failed for a whole week.
    dates = sorted(m.group(1) for f in ARCHIVE_DIR.glob("*.json") if (m := date_re.match(f.name)))
    if dates and dates[-1] < cutoff:
        cutoff = dates[-1]
    removed: list[str] = []

    def old(name: str) -> bool:
        m = date_re.match(name)
        return bool(m) and m.group(1) < cutoff

    for f in ARCHIVE_DIR.glob("*.json"):
        if old(f.name):
            f.unlink(missing_ok=True)
            removed.append(f"data/archive/{f.name}")
    for f in PDF_DIR.glob("*.pdf"):
        if old(f.name):
            f.unlink(missing_ok=True)
            removed.append(f"pdfs/{f.name}")
    if IMAGES_DIR.exists():
        for d in IMAGES_DIR.iterdir():
            if d.is_dir() and old(d.name):
                shutil.rmtree(d, ignore_errors=True)
                removed.append(f"assets/images/{d.name}/")

    idx = read_json(ARCHIVE_DIR / "index.json", [])
    write_json(ARCHIVE_DIR / "index.json", [e for e in idx if e.get("date", "") >= cutoff])
    pdfs = read_json(DATA_DIR / "pdfs.json", [])
    write_json(DATA_DIR / "pdfs.json", [e for e in pdfs if e.get("date", "") >= cutoff])
    if removed:
        log.info("Retention (%d days): removed %d old file(s)/folder(s): %s",
                 keep_days, len(removed), ", ".join(removed[:10]) + (" …" if len(removed) > 10 else ""))
    else:
        log.info("Retention (%d days): nothing older than %s", keep_days, cutoff)


def backfill_recent_english(today: date, days: int = 3, max_calls: int = 8) -> None:
    """Self-heal: translate items from the last few editions whose English version failed
    earlier (e.g. Gemini quota ran out). Capped so it never eats today's quota."""
    llm = None
    calls = 0
    for back in range(1, days + 1):
        d = (today - timedelta(days=back)).isoformat()
        day = read_json(ARCHIVE_DIR / f"{d}.json", None)
        missing = [it for it in (day or {}).get("items", []) if not it.get("en")]
        if not missing:
            continue
        llm = llm or make_llm()
        if llm is None:
            return
        fixed = 0
        for it in missing:
            if calls >= max_calls or not llm.models:
                break
            calls += 1
            it["en"] = translate_item(llm, it)
            fixed += bool(it["en"])
        if not fixed:
            continue
        assign_slugs(day["items"])
        save_day(day)
        log.info("Backfilled English for %d item(s) of %s", fixed, d)
        try:
            pdf_en = render_pdf(day, "en")
            update_pdf_index(day, ROOT / day.get("pdf", f"pdfs/{d}.pdf"), pdf_en)
            day["pdf_en"] = f"pdfs/{pdf_en.name}"
            save_day(day)
        except Exception as e:  # noqa: BLE001
            log.warning("English PDF re-render for %s failed: %s", d, e)
        if calls >= max_calls:
            return


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate the daily Hindi news edition.")
    ap.add_argument("--date", help="Edition date YYYY-MM-DD (default: today in IST)")
    ap.add_argument("--no-images", action="store_true", help="Skip AI images (use local placeholders)")
    ap.add_argument("--no-pdf", action="store_true", help="Skip PDF generation")
    ap.add_argument("--pdf-only", action="store_true", help="Only re-render the PDF from archived JSON")
    ap.add_argument("--translate-missing", action="store_true",
                    help="Add English versions/slugs/keywords to an existing edition, then rebuild PDFs and site")
    ap.add_argument("--no-site", action="store_true", help="Skip building the static SEO pages")
    ap.add_argument("--prune-only", action="store_true",
                    help=f"Only delete editions older than RETENTION_DAYS (now {RETENTION_DAYS}) and rebuild the site")
    args = ap.parse_args()
    real_today = datetime.now(IST).date()

    if args.prune_only:
        prune_old(real_today, RETENTION_DAYS)
        if not args.no_site:
            import build_site  # same folder
            build_site.build()
        return 0

    today = date.fromisoformat(args.date) if args.date else datetime.now(IST).date()
    log.info("Edition date: %s (%s)", today.isoformat(), hindi_date(today))

    if args.pdf_only or args.translate_missing:
        day = read_json(ARCHIVE_DIR / f"{today.isoformat()}.json", None)
        if not day:
            log.error("No archive JSON for %s", today)
            return 1
        day.setdefault("date_en", english_date(today))
        if args.translate_missing:
            llm = make_llm()
            if llm is None:
                return 1
            for it in day["items"]:
                if not it.get("en"):
                    log.info("Translating: %s", it["headline"][:80])
                    it["en"] = translate_item(llm, it)
            assign_slugs(day["items"])
            save_day(day)
    else:
        day = build_day(today, with_images=not args.no_images)
        if day is None:
            return 1
        backfill_recent_english(today)
        prune_old(max(today, real_today), RETENTION_DAYS)
        save_day(day)
        log.info("Saved %d items to data/archive/%s.json", day["count"], day["date"])

    if not args.no_pdf:
        try:
            pdf = render_pdf(day, "hi")
            pdf_en = None
            if any(it.get("en") for it in day["items"]):
                try:
                    pdf_en = render_pdf(day, "en")
                    day["pdf_en"] = f"pdfs/{pdf_en.name}"
                except Exception as e:  # noqa: BLE001
                    log.exception("English PDF failed: %s", e)
            update_pdf_index(day, pdf, pdf_en)
            day["pdf"] = f"pdfs/{pdf.name}"
            save_day(day)
        except Exception as e:  # noqa: BLE001 — never lose the day's news because of the PDF
            log.exception("PDF generation failed: %s", e)
            gh_annotate("warning", f"PDF generation failed: {e}")

    if not args.no_site:
        try:
            import build_site  # same folder
            build_site.build()
        except Exception as e:  # noqa: BLE001
            log.exception("Static site build failed: %s", e)
            gh_annotate("warning", f"Static site build failed: {e}")
    log.info("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
