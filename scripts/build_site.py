#!/usr/bin/env python3
"""
Static SEO site builder.

Turns data/archive/*.json into fully crawlable HTML pages (no JavaScript needed to read them):

  /                                   Hindi home (interactive app + server-rendered headlines)
  /en/                                English home
  /news/<date>/<slug>/                Hindi article page   (NewsArticle JSON-LD, OG, hreflang)
  /en/news/<date>/<slug>/             English article page
  /current-affairs/<date>/            Hindi daily edition  (ItemList JSON-LD)
  /en/current-affairs/<date>/         English daily edition
  /current-affairs/  /en/current-affairs/   Archive of all editions
  /about/ /contact/ /privacy-policy/ /disclaimer/ /terms/   Pages required for AdSense
  /sitemap.xml /news-sitemap.xml /rss.xml /en/rss.xml /robots.txt /ads.txt /404.html

Run:  python scripts/build_site.py
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape

from jinja2 import Environment, FileSystemLoader, select_autoescape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_and_generate import (  # noqa: E402
    ARCHIVE_DIR, CATEGORY_EN, DATA_DIR, EXAM_TAGS_EN, IST, ROOT, english_date, hindi_date, log,
    read_json,
)

CONFIG = read_json(ROOT / "config" / "site.json", {})
SITE_URL = (CONFIG.get("site_url") or "https://gk.nxra.in").rstrip("/")
BASE = (urlparse(SITE_URL).path.rstrip("/") + "/") or "/"
TEMPLATES = ROOT / "templates" / "site"
GENERATED_DIRS = ["news", "current-affairs", "en"]
STATIC_PAGES = ["about", "contact", "privacy-policy", "disclaimer", "terms"]

CATEGORY_SLUG = {
    "राष्ट्रीय": "national", "अंतर्राष्ट्रीय": "international", "अर्थव्यवस्था": "economy",
    "राजव्यवस्था": "polity", "विज्ञान-प्रौद्योगिकी": "science-tech", "पर्यावरण": "environment",
    "सरकारी योजनाएँ": "schemes", "रक्षा": "defence", "खेल": "sports", "ट्रेंडिंग": "trending",
}

L = {
    "hi": {
        "home": "होम", "today_ca": "आज का करेंट अफेयर्स", "archive": "आर्काइव", "pdf": "PDF",
        "lang_label": "भाषा", "other_lang": "English", "other_lang_code": "en",
        "by": "लेखक", "desk": "NXRA GK डेस्क", "min_read": "मिनट में पढ़ें", "published": "प्रकाशित",
        "key_points": "मुख्य बिंदु", "exam_view": "परीक्षा दृष्टि", "creator": "वीडियो क्रिएटर हुक",
        "hook": "हुक (पहले 3 सेकंड)", "caption": "कैप्शन", "copy": "कॉपी करें",
        "source": "स्रोत", "verify": "मूल खबर पढ़ें / सत्यापित करें", "via_gn": "Google News के माध्यम से",
        "share": "शेयर करें", "related": "आज की अन्य महत्वपूर्ण खबरें", "prev": "पिछली खबर", "next": "अगली खबर",
        "topics": "संबंधित विषय", "download_pdf": "आज का PDF डाउनलोड करें",
        "pdf_desc": "सभी खबरें, मुख्य बिंदु व परीक्षा दृष्टि — एक PDF में",
        "read_more": "पूरा पढ़ें", "stories": "खबरें", "all_editions": "सभी दैनिक अंक",
        "day_title": "{d} करेंट अफेयर्स हिंदी में",
        "day_intro": "{d} के सबसे महत्वपूर्ण करेंट अफेयर्स — UPSC, राज्य PSC, SSC, बैंकिंग व रेलवे परीक्षाओं के लिए चुनी गई {n} खबरें, मुख्य बिंदुओं और परीक्षा दृष्टि के साथ। नीचे हर खबर का सार पढ़ें या पूरा PDF डाउनलोड करें।",
        "archive_title": "करेंट अफेयर्स आर्काइव — सभी दैनिक अंक",
        "archive_intro": "प्रतियोगी परीक्षाओं की तैयारी के लिए हर दिन का करेंट अफेयर्स, तारीख़ के अनुसार। किसी भी दिन पर क्लिक करके उस दिन की सभी खबरें और PDF पाएँ।",
        "quick_revision": "त्वरित पुनरावृत्ति", "footer_note": "हर सुबह 6 बजे (IST) अपडेट • सार्वजनिक स्रोतों पर आधारित, परीक्षा से पहले आधिकारिक स्रोतों से पुष्टि करें।",
        "trending": "ट्रेंडिंग", "not_found": "पेज नहीं मिला", "go_home": "होम पेज पर जाएँ",
    },
    "en": {
        "home": "Home", "today_ca": "Today's Current Affairs", "archive": "Archive", "pdf": "PDF",
        "lang_label": "Language", "other_lang": "हिंदी", "other_lang_code": "hi",
        "by": "By", "desk": "NXRA GK Desk", "min_read": "min read", "published": "Published",
        "key_points": "Key Points", "exam_view": "Exam Perspective", "creator": "Video Creator Hook",
        "hook": "Hook (first 3 seconds)", "caption": "Caption", "copy": "Copy",
        "source": "Source", "verify": "Read / verify the original report", "via_gn": "via Google News",
        "share": "Share", "related": "Other important news today", "prev": "Previous story", "next": "Next story",
        "topics": "Related topics", "download_pdf": "Download today's PDF",
        "pdf_desc": "All stories, key points & exam notes in one PDF",
        "read_more": "Read full story", "stories": "stories", "all_editions": "All daily editions",
        "day_title": "Current Affairs {d}",
        "day_intro": "The most important current affairs of {d} — {n} stories hand-picked for UPSC, State PSC, SSC, Banking and Railway exams, with key points and an exam perspective. Read each summary below or download the full PDF.",
        "archive_title": "Current Affairs Archive — All Daily Editions",
        "archive_intro": "Every day's current affairs for competitive-exam preparation, organised by date. Click any date to get all of that day's stories and the PDF.",
        "quick_revision": "Quick Revision", "footer_note": "Updated every day at 6 AM IST • Based on public sources; verify with official sources before your exam.",
        "trending": "Trending", "not_found": "Page not found", "go_home": "Go to home page",
    },
}


# ------------------------------------------------------------------ helpers
def url_for(path: str) -> str:
    """Site-relative URL (respects a sub-path deployment such as /repo-name/)."""
    return BASE + path.lstrip("/")


def abs_url(path: str) -> str:
    return SITE_URL + "/" + path.lstrip("/")


def prefix(lang: str) -> str:
    return "en/" if lang == "en" else ""


def article_path(lang: str, day: str, slug: str) -> str:
    return f"{prefix(lang)}news/{day}/{slug}/"


def day_path(lang: str, day: str) -> str:
    return f"{prefix(lang)}current-affairs/{day}/"


def trunc(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def date_label(d: str, lang: str) -> str:
    dd = date.fromisoformat(d)
    return hindi_date(dd) if lang == "hi" else english_date(dd)


def short_date(d: str, lang: str) -> str:
    """'13 दिसंबर 2026' / '13 December 2026' (no weekday) for titles."""
    return date_label(d, lang).split(",")[0]


def source_display(src: dict) -> dict:
    url = src.get("url") or ""
    host = urlparse(url).netloc.removeprefix("www.")
    via_gn = host == "news.google.com"
    shown = url
    if via_gn:
        site = src.get("site") or ""
        shown = urlparse(site).netloc.removeprefix("www.") if site else "news.google.com"
    else:
        p = urlparse(url)
        shown = (host + p.path).rstrip("/")
        if len(shown) > 70:
            shown = shown[:69] + "…"
    return {"name": src.get("name", ""), "url": url, "shown": shown, "via_gn": via_gn}


def localize(it: dict, lang: str, d: str) -> dict:
    """Flatten an item into one language and attach URLs."""
    en = it.get("en") or {}
    use_en = lang == "en" and bool(en)
    x = {
        "id": it.get("id"),
        "rank": it.get("rank"),
        "slug": it.get("slug") or it.get("id"),
        "category": it.get("category"),
        "category_label": CATEGORY_EN.get(it.get("category"), it.get("category")) if lang == "en" else it.get("category"),
        "category_slug": CATEGORY_SLUG.get(it.get("category"), "news"),
        "exam_tags": [EXAM_TAGS_EN.get(t, t) for t in it.get("exam_tags", [])] if lang == "en" else it.get("exam_tags", []),
        "exam_focus": it.get("exam_focus"),
        "viral": it.get("viral"),
        "headline": (en if use_en else it).get("headline", ""),
        "summary": (en if use_en else it).get("summary", ""),
        "details": (en if use_en else it).get("details", ""),
        "key_points": (en if use_en else it).get("key_points", []),
        "exam_notes": (en if use_en else it).get("exam_notes", ""),
        "social": (en if use_en else it).get("social") or {},
        "keywords": it.get("keywords", []),
        # Images are deleted after RETENTION_DAYS (storage limit): fall back to the brand image.
        "image": it.get("image", "") if it.get("image") and (ROOT / it["image"]).is_file() else "assets/og-default.png",
        "source": source_display(it.get("source") or {}),
        "published": (it.get("source") or {}).get("published"),
        "has_en": bool(en),
    }
    x["paragraphs"] = [p for p in x["details"].split("\n\n") if p.strip()]
    x["path"] = article_path(lang, d, x["slug"])
    x["alt_path"] = article_path("hi" if lang == "en" else "en", d, x["slug"])
    words = len((x["summary"] + " " + x["details"] + " " + " ".join(x["key_points"])).split())
    x["read_min"] = max(1, round(words / 200))
    return x


def load_days() -> list[dict]:
    days = []
    for entry in read_json(ARCHIVE_DIR / "index.json", []):
        d = read_json(ARCHIVE_DIR / f"{entry['date']}.json", None)
        if d and d.get("items"):
            for it in d["items"]:
                it.setdefault("slug", it.get("id"))
            days.append(d)
    days.sort(key=lambda d: d["date"], reverse=True)
    return days


def write(path: str, content: str) -> None:
    out = ROOT / path
    if path.endswith("/") or not Path(path).suffix:
        out = out / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")


def iso_time(d: str, published: str | None, generated: str | None) -> str:
    """Publication time shown to Google: when we published the edition (IST)."""
    if generated:
        return generated
    return f"{d}T06:00:00+05:30"


# ------------------------------------------------------------------ JSON-LD
def jsonld(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def org_ld() -> dict:
    same_as = [v for v in (CONFIG.get("social") or {}).values() if v]
    org = {
        "@type": "NewsMediaOrganization",
        "@id": abs_url("#org"),
        "name": CONFIG.get("brand", "NXRA GK"),
        "url": abs_url(""),
        "logo": {"@type": "ImageObject", "url": abs_url("assets/logo-512.png"), "width": 512, "height": 512},
    }
    if same_as:
        org["sameAs"] = same_as
    if CONFIG.get("contact_email"):
        org["email"] = CONFIG["contact_email"]
    return org


def breadcrumb_ld(crumbs: list[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": abs_url(path)}
            for i, (name, path) in enumerate(crumbs)
        ],
    }


# ------------------------------------------------------------------ assets
def ensure_brand_images() -> None:
    """Raster logo + default social image (Google requires a raster publisher logo)."""
    from PIL import Image, ImageDraw, ImageFont

    logo = ROOT / "assets" / "logo-512.png"
    og = ROOT / "assets" / "og-default.png"
    if logo.exists() and og.exists():
        return

    def gradient(w, h):
        top = Image.new("RGB", (w, h), "#f97316")
        bottom = Image.new("RGB", (w, h), "#e11d48")
        mask = Image.linear_gradient("L").resize((w, h))
        return Image.composite(bottom, top, mask)

    img = gradient(512, 512)
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=230)
    d.text((256, 230), "GK", font=font, fill="white", anchor="mm")
    d.text((256, 410), "NXRA", font=ImageFont.load_default(size=80), fill="white", anchor="mm")
    img.save(logo, "PNG", optimize=True)

    img = Image.new("RGB", (1200, 630), "#1e1b4b")
    g = gradient(1200, 630)
    img = Image.blend(img, g, 0.35)
    d = ImageDraw.Draw(img)
    d.text((80, 230), "NXRA GK", font=ImageFont.load_default(size=150), fill="white", anchor="lm")
    d.text((84, 380), "Daily Current Affairs & GK", font=ImageFont.load_default(size=56), fill="#fde68a", anchor="lm")
    d.text((84, 460), "UPSC • SSC • Banking • Railway • State PSC", font=ImageFont.load_default(size=40), fill="white", anchor="lm")
    img.save(og, "PNG", optimize=True)


# ------------------------------------------------------------------ builders
def build() -> None:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html", "xml"]))
    env.filters["trunc"] = trunc
    env.globals.update(cfg=CONFIG, url=url_for, abs_url=abs_url, base=BASE, site_url=SITE_URL,
                       year=datetime.now(IST).year)

    ensure_brand_images()
    for d in GENERATED_DIRS:
        shutil.rmtree(ROOT / d, ignore_errors=True)

    days = load_days()
    pdf_index = {p["date"]: p for p in read_json(DATA_DIR / "pdfs.json", [])}
    now_iso = datetime.now(IST).isoformat(timespec="seconds")
    sitemap: list[dict] = []
    news_entries: list[dict] = []
    rss_items: dict[str, list[dict]] = {"hi": [], "en": []}

    def ctx(lang: str, **kw):
        base = {"lang": lang, "L": L[lang], "brand": CONFIG.get("brand", "NXRA GK")}
        base.update(kw)
        return base

    # ---------- articles + day pages
    for di, day in enumerate(days):
        d = day["date"]
        generated = day.get("generated_at")
        pdf = pdf_index.get(d, {})
        for lang in ("hi", "en"):
            items = [localize(it, lang, d) for it in day["items"]]
            if lang == "en" and not any(i["has_en"] for i in items):
                continue
            pdf_file = (pdf.get("file_en") if lang == "en" else None) or pdf.get("file")
            dlabel = date_label(d, lang)
            sdate = short_date(d, lang)

            for idx, it in enumerate(items):
                if lang == "en" and not it["has_en"]:
                    continue
                published = iso_time(d, it["published"], generated)
                title = f"{it['headline']} | {CONFIG.get('brand', 'NXRA GK')}"
                image_abs = abs_url(it["image"]) if it["image"] else abs_url("assets/og-default.png")
                crumbs = [
                    (L[lang]["home"], prefix(lang)),
                    (L[lang]["today_ca"] if di == 0 else sdate, day_path(lang, d)),
                    (trunc(it["headline"], 60), it["path"]),
                ]
                ld = {
                    "@context": "https://schema.org",
                    "@graph": [
                        {
                            "@type": "NewsArticle",
                            "@id": abs_url(it["path"]) + "#article",
                            "mainEntityOfPage": abs_url(it["path"]),
                            "headline": trunc(it["headline"], 110),
                            "description": trunc(it["summary"], 300),
                            "image": [image_abs],
                            "datePublished": published,
                            "dateModified": published,
                            "inLanguage": "hi-IN" if lang == "hi" else "en-IN",
                            "articleSection": it["category_label"],
                            "keywords": ", ".join(it["keywords"]),
                            "author": {"@type": "Organization", "name": L[lang]["desk"], "url": abs_url("about/")},
                            "publisher": {"@id": abs_url("#org")},
                            "isBasedOn": it["source"]["url"],
                        },
                        org_ld(),
                        breadcrumb_ld(crumbs),
                    ],
                }
                related = [r for r in items if r["id"] != it["id"] and (lang == "hi" or r["has_en"])][:6]
                # prev/next only among items that have a page in this language
                seq = [i for i in items if lang == "hi" or i["has_en"]]
                pos = seq.index(it)
                prev_it = seq[pos - 1] if pos > 0 else None
                next_it = seq[pos + 1] if pos + 1 < len(seq) else None
                alt_ok = lang == "en" or it["has_en"]
                page = env.get_template("article.html").render(ctx(
                    lang,
                    title=title,
                    description=trunc(it["summary"], 158),
                    canonical=abs_url(it["path"]),
                    alternates=(
                        {"hi": abs_url(article_path("hi", d, it["slug"])), "en": abs_url(article_path("en", d, it["slug"]))}
                        if alt_ok else None
                    ),
                    alt_link=url_for(it["alt_path"]) if alt_ok else url_for(prefix("hi" if lang == "en" else "en")),
                    og_type="article",
                    og_image=image_abs,
                    published=published,
                    keywords=", ".join(it["keywords"]),
                    jsonld=jsonld(ld),
                    crumbs=crumbs,
                    it=it,
                    day=d,
                    date_label=dlabel,
                    related=related,
                    prev_it=prev_it,
                    next_it=next_it,
                    pdf_file=pdf_file,
                ))
                write(it["path"], page)
                sitemap.append({"loc": abs_url(it["path"]), "lastmod": published, "image": image_abs,
                                "alt": alternates_for(alt_ok, d, it["slug"])})
                news_entries.append({"loc": abs_url(it["path"]), "lang": lang, "date": published,
                                     "title": it["headline"]})
                rss_items[lang].append({"title": it["headline"], "link": abs_url(it["path"]),
                                        "desc": it["summary"], "date": published, "image": image_abs,
                                        "category": it["category_label"]})

            # day page
            visible = [i for i in items if lang == "hi" or i["has_en"]]
            title = (L[lang]["day_title"].format(d=sdate)
                     + (" | Current Affairs in Hindi" if lang == "hi" else " | Daily GK for UPSC, SSC")
                     + f" | {CONFIG.get('brand', 'NXRA GK')}")
            crumbs = [(L[lang]["home"], prefix(lang)), (L[lang]["archive"], f"{prefix(lang)}current-affairs/"),
                      (sdate, day_path(lang, d))]
            ld = {
                "@context": "https://schema.org",
                "@graph": [
                    {
                        "@type": "CollectionPage",
                        "@id": abs_url(day_path(lang, d)),
                        "name": L[lang]["day_title"].format(d=sdate),
                        "inLanguage": "hi-IN" if lang == "hi" else "en-IN",
                        "datePublished": iso_time(d, None, generated),
                        "publisher": {"@id": abs_url("#org")},
                        "mainEntity": {
                            "@type": "ItemList",
                            "itemListElement": [
                                {"@type": "ListItem", "position": n + 1, "url": abs_url(i["path"]), "name": i["headline"]}
                                for n, i in enumerate(visible)
                            ],
                        },
                    },
                    org_ld(),
                    breadcrumb_ld(crumbs),
                ],
            }
            page = env.get_template("day.html").render(ctx(
                lang,
                title=title,
                description=trunc(L[lang]["day_intro"].format(d=sdate, n=len(visible)), 158),
                canonical=abs_url(day_path(lang, d)),
                alternates={"hi": abs_url(day_path("hi", d)), "en": abs_url(day_path("en", d))},
                alt_link=url_for(day_path("hi" if lang == "en" else "en", d)),
                og_type="website",
                og_image=abs_url(visible[0]["image"]) if visible and visible[0]["image"] else abs_url("assets/og-default.png"),
                jsonld=jsonld(ld),
                crumbs=crumbs,
                items=visible,
                day=d,
                date_label=dlabel,
                heading=L[lang]["day_title"].format(d=sdate),
                intro=L[lang]["day_intro"].format(d=sdate, n=len(visible)),
                pdf_file=pdf_file,
                prev_day=days[di + 1]["date"] if di + 1 < len(days) else None,
                next_day=days[di - 1]["date"] if di > 0 else None,
            ))
            write(day_path(lang, d), page)
            sitemap.append({"loc": abs_url(day_path(lang, d)), "lastmod": iso_time(d, None, generated),
                            "alt": {"hi": abs_url(day_path("hi", d)), "en": abs_url(day_path("en", d))}})

    # ---------- archive pages
    for lang in ("hi", "en"):
        months: dict[str, list[dict]] = {}
        for day in days:
            if lang == "en" and not any(it.get("en") for it in day["items"]):
                continue
            key = day["date"][:7]
            months.setdefault(key, []).append({
                "date": day["date"], "label": date_label(day["date"], lang), "count": len(day["items"]),
                "path": day_path(lang, day["date"]),
                "top": [localize(it, lang, day["date"])["headline"] for it in day["items"][:3]],
            })
        month_groups = []
        for key, entries in months.items():
            label = date_label(f"{key}-01", lang).split(",")[0].split(" ", 1)[1]
            month_groups.append({"label": label, "entries": entries})
        path = f"{prefix(lang)}current-affairs/"
        crumbs = [(L[lang]["home"], prefix(lang)), (L[lang]["archive"], path)]
        page = env.get_template("archive.html").render(ctx(
            lang,
            title=f"{L[lang]['archive_title']} | {CONFIG.get('brand', 'NXRA GK')}",
            description=trunc(L[lang]["archive_intro"], 158),
            canonical=abs_url(path),
            alternates={"hi": abs_url("current-affairs/"), "en": abs_url("en/current-affairs/")},
            alt_link=url_for(f"{prefix('hi' if lang == 'en' else 'en')}current-affairs/"),
            og_type="website",
            og_image=abs_url("assets/og-default.png"),
            jsonld=jsonld({"@context": "https://schema.org", "@graph": [org_ld(), breadcrumb_ld(crumbs)]}),
            crumbs=crumbs,
            months=month_groups,
        ))
        write(path, page)
        sitemap.append({"loc": abs_url(path), "lastmod": now_iso,
                        "alt": {"hi": abs_url("current-affairs/"), "en": abs_url("en/current-affairs/")}})

    # ---------- home pages (interactive app with server-rendered headlines)
    latest = days[0] if days else None
    for lang in ("hi", "en"):
        items = []
        if latest:
            items = [localize(it, lang, latest["date"]) for it in latest["items"]]
            if lang == "en":
                items = [i for i in items if i["has_en"]]
        sdate = short_date(latest["date"], lang) if latest else ""
        if lang == "hi":
            title = f"आज का करेंट अफेयर्स {sdate} | Current Affairs in Hindi, GK, UPSC | {CONFIG.get('brand')}"
        else:
            title = f"Today's Current Affairs {sdate} | Daily GK for UPSC, SSC, Banking | {CONFIG.get('brand')}"
        ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "WebSite",
                    "@id": abs_url("#website"),
                    "url": abs_url(""),
                    "name": CONFIG.get("brand", "NXRA GK"),
                    "alternateName": [CONFIG.get("name_hi"), CONFIG.get("name_en")],
                    "inLanguage": ["hi-IN", "en-IN"],
                    "publisher": {"@id": abs_url("#org")},
                    "potentialAction": {
                        "@type": "SearchAction",
                        "target": {"@type": "EntryPoint", "urlTemplate": abs_url(prefix(lang)) + "?q={search_term_string}"},
                        "query-input": "required name=search_term_string",
                    },
                },
                org_ld(),
            ],
        }
        page = env.get_template("home.html").render(ctx(
            lang,
            title=title,
            description=CONFIG.get("tagline_hi" if lang == "hi" else "tagline_en", ""),
            canonical=abs_url(prefix(lang)),
            alternates={"hi": abs_url(""), "en": abs_url("en/")},
            alt_link=url_for(prefix("hi" if lang == "en" else "en")),
            og_type="website",
            og_image=abs_url(items[0]["image"]) if items and items[0]["image"] else abs_url("assets/og-default.png"),
            jsonld=jsonld(ld),
            items=items,
            latest_date=latest["date"] if latest else None,
            date_label=date_label(latest["date"], lang) if latest else "",
            today_path=day_path(lang, latest["date"]) if latest else f"{prefix(lang)}current-affairs/",
            short_date=sdate,
        ))
        write(f"{prefix(lang)}index.html", page)
        sitemap.append({"loc": abs_url(prefix(lang)), "lastmod": now_iso,
                        "alt": {"hi": abs_url(""), "en": abs_url("en/")}, "priority": "1.0"})

    # ---------- static policy pages (bilingual on one URL)
    for name in STATIC_PAGES:
        page = env.get_template(f"pages/{name}.html").render(ctx(
            "hi",
            canonical=abs_url(f"{name}/"),
            alternates=None,
            alt_link=None,
            og_type="website",
            og_image=abs_url("assets/og-default.png"),
            jsonld=jsonld({"@context": "https://schema.org", "@graph": [org_ld()]}),
            updated=date.today().strftime("%d-%m-%Y"),
        ))
        write(f"{name}/", page)
        sitemap.append({"loc": abs_url(f"{name}/"), "lastmod": now_iso, "priority": "0.3"})

    write("404.html", env.get_template("404.html").render(ctx(
        "hi", title=f"{L['hi']['not_found']} | {CONFIG.get('brand')}", description="", canonical=None,
        alternates=None, alt_link=None, og_type="website", og_image=abs_url("assets/og-default.png"),
        jsonld=None, noindex=True,
    )))

    # ---------- sitemaps, feeds, robots, ads.txt
    write("sitemap.xml", env.get_template("sitemap.xml").render(urls=sitemap))
    cutoff = sorted({e["date"][:10] for e in news_entries}, reverse=True)[:2]
    recent = [e for e in news_entries if e["date"][:10] in cutoff][:1000]
    write("news-sitemap.xml", env.get_template("news-sitemap.xml").render(entries=recent))
    for lang in ("hi", "en"):
        write(f"{prefix(lang)}rss.xml", env.get_template("rss.xml").render(
            lang=lang,
            title=CONFIG.get("name_hi" if lang == "hi" else "name_en"),
            link=abs_url(prefix(lang)),
            description=CONFIG.get("tagline_hi" if lang == "hi" else "tagline_en"),
            self_url=abs_url(f"{prefix(lang)}rss.xml"),
            items=rss_items[lang][:60],
            build_date=datetime.now(IST).strftime("%a, %d %b %Y %H:%M:%S %z"),
            rfc822=rfc822,
            xml=xml_escape,
        ))
    robots = [
        "User-agent: *",
        "Allow: /",
        f"Disallow: {BASE}scripts/",
        f"Disallow: {BASE}templates/",
        f"Disallow: {BASE}config/",
        "",
        f"Sitemap: {abs_url('sitemap.xml')}",
        f"Sitemap: {abs_url('news-sitemap.xml')}",
        "",
    ]
    (ROOT / "robots.txt").write_text("\n".join(robots), encoding="utf-8")
    client = (CONFIG.get("adsense_client") or "").strip()
    ads_txt = ROOT / "ads.txt"
    if client:
        pub = client.removeprefix("ca-")
        ads_txt.write_text(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n", encoding="utf-8")
    elif ads_txt.exists():
        ads_txt.unlink()

    log.info("Static site built: %d URLs in sitemap (%d editions)", len(sitemap), len(days))


def alternates_for(alt_ok: bool, d: str, slug: str):
    if not alt_ok:
        return None
    return {"hi": abs_url(article_path("hi", d, slug)), "en": abs_url(article_path("en", d, slug))}


def rfc822(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%a, %d %b %Y %H:%M:%S %z")
    except (TypeError, ValueError):
        return ""


if __name__ == "__main__":
    build()
