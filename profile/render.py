#!/usr/bin/env python3
"""
Animated GitHub profile cards.

Renders every card of the profile README as a self-contained animated SVG into
profile/cards/, then writes README.md. Works inside GitHub's image sandbox:
no JavaScript, only an inline <style> with CSS keyframes plus a little SMIL,
fonts subset per card and embedded as base64 WOFF.

  GITHUB_TOKEN=... python profile/render.py      # live data
  python profile/render.py                       # clearly labelled sample data
  STATIC=1 python profile/render.py              # final frame, no motion

Edit CONFIG below to change any text on the cards.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import json
import math
import os
import random
import re
import sys
import urllib.request
from pathlib import Path

from fontTools import subset as ft_subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent
CARDS = ROOT / "cards"
FONTS = ROOT / "fonts"
STATIC = os.environ.get("STATIC") == "1"
TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()

# --------------------------------------------------------------------------- #
#  CONFIG — your details. Everything below this block is generated.
# --------------------------------------------------------------------------- #
CONFIG = {
    # Your GitHub handle. In the GitHub Action this is filled in automatically
    # from the repository owner, so it only matters for local runs.
    "username": os.environ.get("GITHUB_REPOSITORY_OWNER") or os.environ.get("PROFILE_USER") or "SIVASANKAR-007",
    "name": "SIVASANKAR T",
    "roles": [
        "Data Analyst",
        "MBA in Finance",
        "Power BI & SQL storyteller",
        "4 years turning data into decisions",
    ],
    "location": "India",
    "education": "MBA · Finance",
    "experience": "4 years of data analysis",
    "status": "analysing data",
    "skills": ["Python", "SQL", "Power BI", "Advanced Excel", "Data Analysis", "Secondary Research"],
    # 8 logos that orbit the avatar (simple-icons slugs or glyph:<name>)
    "orbit": ["python", "glyph:excel", "glyph:powerbi", "mysql", "pandas", "jupyter", "postgresql", "googlesheets"],
    # About card: alternating question / answer
    "chat": [
        ("hey! who are you?", "I'm Sivasankar, a data analyst with 4 years of hands-on experience."),
        ("what's your toolkit?", "Python, SQL, Power BI and advanced Excel, plus a lot of secondary research."),
        ("and your background?", "An MBA in Finance, so I speak both spreadsheets and balance sheets."),
        ("how can I reach you?", "Email or LinkedIn, the links are at the bottom of this page!"),
    ],
    # Tech stack rings: (title, colour, [slugs or glyph:<name>]). Edit freely;
    # the rings adapt to however many items you list.
    "rings": [
        ("CORE ANALYTICS", "#FF8A3D", ["python", "glyph:sql", "glyph:excel", "glyph:powerbi",
                                       "pandas", "numpy", "jupyter", "googlesheets", "glyph:research", "glyph:stats"]),
        ("DATA & DATABASES", "#FFD45C", ["mysql", "postgresql", "sqlite", "googlebigquery", "snowflake", "duckdb",
                                         "databricks", "apachespark", "polars", "json", "glyph:etl", "googlecolab"]),
        ("VIZ, ML & WORKFLOW", "#8FD694", ["plotly", "streamlit", "scikitlearn", "scipy", "r", "kaggle", "git",
                                           "github", "anaconda", "looker", "metabase", "markdown", "notion", "linux"]),
    ],
    # Data Toolkit card (replaces Competitive Programming). level = 0..100
    "toolkit": [
        ("Python", "python", "pandas · NumPy · automation", 85),
        ("SQL", "glyph:sql", "joins · CTEs · windows", 88),
        ("Power BI", "glyph:powerbi", "DAX · data models · dashboards", 86),
        ("Advanced Excel", "glyph:excel", "pivots · Power Query · lookups", 92),
    ],
    # Project cards (from your portfolio site). Leave this list empty to use
    # your pinned repos (or most-starred repos) from the GitHub API instead.
    "projects": [
        ("housing-data-cleaning-sql", "Cleaning a real-estate housing dataset in SQL Server: standardising, splitting and de-duplicating.", "TSQL", ["glyph:sql", "glyph:etl", "glyph:excel"], "https://github.com/SIVASANKAR-007/sivaTheAnalyst1.github.io"),
        ("covid19-data-exploration", "Exploring a COVID-19 dataset in SQL Server with joins, CTEs, temp tables and views.", "TSQL", ["glyph:sql", "glyph:stats", "glyph:research"], "https://github.com/SIVASANKAR-007/sivaTheAnalyst1.github.io"),
        ("power-bi-dashboards", "Power BI dashboards on COVID-19 and finance forecasting.", "DAX", ["glyph:powerbi", "glyph:excel", "glyph:sql"], "https://github.com/SIVASANKAR-007/sivaTheAnalyst1.github.io"),
        ("movie-revenue-correlation", "Which variables drive a film's gross revenue? A correlation study in Python.", "Jupyter Notebook", ["python", "pandas", "jupyter"], "https://github.com/SIVASANKAR-007/sivaTheAnalyst1.github.io"),
    ],
    # Shown only when "projects" is empty and the API has no public repos
    "sample_projects": [
        ("sales-performance-dashboard", "Power BI dashboard tracking revenue, margin and regional sales trends.", "Python", ["glyph:powerbi", "glyph:sql", "glyph:excel"]),
    ],
    "links": [
        ("Email", "gmail", "mailto:sivasankarram01@gmail.com"),
        ("LinkedIn", "glyph:linkedin", "https://www.linkedin.com/in/siva-sankar-t-a8532b2b2/"),
        ("GitHub", "github", "https://github.com/{username}"),
        ("Portfolio", "glyph:research", "https://github.com/SIVASANKAR-007/sivaTheAnalyst1.github.io"),
    ],
    "footer": "Thanks for stopping by — let's build something that scales.",
}

# --------------------------------------------------------------------------- #
#  Palette
# --------------------------------------------------------------------------- #
BG, BORDER, TEXT, MUTED = "#0F1012", "#26292E", "#F3EEE6", "#A29C94"
TANG, BUTTER, SAGE, BLUSH = "#FF8A3D", "#FFD45C", "#8FD694", "#FF9EB1"
HEAT = ["#1C1E22", "#2E4429", "#4C7A38", "#8FD694", "#FFD45C", "#FF8A3D"]
DARK = "#17130F"
SAND, TAUPE = "#E8C9A0", "#B8A48E"
W, HALF = 1280, 630


def esc(s: str) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def f(x: float) -> str:
    """Compact number formatting for SVG attributes."""
    s = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(a[i] + (b[i] - a[i]) * t):02X}" for i in range(3))


def luminance(c: str) -> float:
    r, g, b = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kfmt(n: int) -> str:
    if n >= 10000:
        return f"{n / 1000:.0f}k"
    if n >= 1000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return str(n)


# --------------------------------------------------------------------------- #
#  Fonts: hmtx measurement + per-card subsetting
# --------------------------------------------------------------------------- #
FONT_CDN = {
    "bricolage": "https://cdn.jsdelivr.net/npm/@fontsource/bricolage-grotesque@5/files/",
    "fragment": "https://cdn.jsdelivr.net/npm/@fontsource/fragment-mono@5/files/",
}


def ensure_font(file: str) -> Path:
    """Fonts come from the @fontsource npm packages; download once if missing."""
    path = FONTS / file
    if not path.exists():
        FONTS.mkdir(parents=True, exist_ok=True)
        base = FONT_CDN["bricolage" if file.startswith("bricolage") else "fragment"]
        req = urllib.request.Request(base + file, headers={"User-Agent": "profile-cards"})
        with urllib.request.urlopen(req, timeout=30) as r:
            path.write_bytes(r.read())
        print(f"  downloaded font {file}")
    return path


class Font:
    def __init__(self, key: str, family: str, weight: int, file: str):
        self.key, self.family, self.weight, self.path = key, family, weight, ensure_font(file)
        self.tt = TTFont(self.path)
        self.cmap = self.tt.getBestCmap()
        self.hmtx = self.tt["hmtx"].metrics
        self.upem = self.tt["head"].unitsPerEm
        self.notdef = self.hmtx[".notdef"][0]

    def width(self, text: str, size: float) -> float:
        total = 0
        for ch in text:
            g = self.cmap.get(ord(ch))
            total += self.hmtx[g][0] if g else self.notdef
        return total * size / self.upem

    def data_uri(self, chars: set[str]) -> str:
        opts = ft_subset.Options()
        opts.flavor = "woff"
        opts.hinting = False
        opts.desubroutinize = True
        opts.layout_features = ["kern", "liga"]
        opts.name_IDs = []
        opts.notdef_outline = True
        font = TTFont(self.path)
        sub = ft_subset.Subsetter(opts)
        sub.populate(unicodes={ord(c) for c in chars | {" "}})
        sub.subset(font)
        buf = io.BytesIO()
        font.flavor = "woff"
        font.save(buf)
        return "data:font/woff;base64," + base64.b64encode(buf.getvalue()).decode()


FONT = {
    "b5": Font("b5", "Bric", 500, "bricolage-grotesque-latin-500-normal.woff"),
    "b7": Font("b7", "Bric", 700, "bricolage-grotesque-latin-700-normal.woff"),
    "b8": Font("b8", "Bric", 800, "bricolage-grotesque-latin-800-normal.woff"),
    "m": Font("m", "FMono", 400, "fragment-mono-latin-400-normal.woff"),
}


def tw(text: str, font: str, size: float) -> float:
    return FONT[font].width(text, size)


def wrap(text: str, font: str, size: float, maxw: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        trial = (cur + " " + w_).strip()
        if tw(trial, font, size) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


def fit(text: str, font: str, size: float, maxw: float) -> str:
    if tw(text, font, size) <= maxw:
        return text
    while text and tw(text + "…", font, size) > maxw:
        text = text[:-1]
    return text.rstrip() + "…"


# --------------------------------------------------------------------------- #
#  Icons: simple-icons paths + a few original drawn glyphs
# --------------------------------------------------------------------------- #
SIMPLE_ICONS = "https://cdn.jsdelivr.net/npm/simple-icons@16.39.0/"
ICON_SLUGS = ['anaconda', 'apachespark', 'css', 'databricks', 'docker', 'duckdb', 'git', 'github', 'gmail', 'gnubash', 'googlebigquery', 'googlecolab', 'googlesheets', 'html5', 'javascript', 'json', 'jupyter', 'kaggle', 'latex', 'linux', 'looker', 'markdown', 'metabase', 'mysql', 'notion', 'numpy', 'pandas', 'plotly', 'polars', 'postgresql', 'python', 'r', 'scikitlearn', 'scipy', 'snowflake', 'sqlite', 'streamlit']


def ensure_icons() -> dict:
    """Brand logos come from simple-icons path data, cached in profile/icons.json."""
    path = ROOT / "icons.json"
    have = json.loads(path.read_text()) if path.exists() else {}
    want = set(ICON_SLUGS)
    for _, _, items in CONFIG["rings"]:
        want.update(i for i in items if not i.startswith("glyph:"))
    want.update(x for x in CONFIG["orbit"] if not x.startswith("glyph:"))
    missing = sorted(w for w in want if w not in have)
    if missing:
        meta = {m["slug"]: m for m in json.loads(http(SIMPLE_ICONS + "data/simple-icons.json"))}
        for slug in missing:
            if slug not in meta:
                print(f"  unknown simple-icons slug: {slug}")
                continue
            svg = http(SIMPLE_ICONS + f"icons/{slug}.svg").decode()
            d = re.search(r'<path d="([^"]+)"', svg)
            if d:
                have[slug] = {"title": meta[slug]["title"], "hex": meta[slug]["hex"], "path": d.group(1)}
        path.write_text(json.dumps(have, separators=(",", ":"), sort_keys=True))
        print(f"  icons.json: fetched {len(missing)} icons")
    return have


ICONS: dict = {}

# Original 24x24 glyphs for tools that simple-icons does not ship.
GLYPHS = {
    "excel": ("Excel", "1D6F42", '<rect x="3" y="3" width="18" height="18" rx="3" fill="none" stroke="{c}" stroke-width="2"/>'
              '<path d="M3 9h18M3 15h18M9 3v18M15 3v18" stroke="{c}" stroke-width="1.6"/>'),
    "powerbi": ("Power BI", "C9961A", '<rect x="3" y="12" width="4" height="9" rx="1.2" fill="{c}"/>'
                '<rect x="10" y="7" width="4" height="14" rx="1.2" fill="{c}"/>'
                '<rect x="17" y="3" width="4" height="18" rx="1.2" fill="{c}"/>'),
    "sql": ("SQL", "336791", '<ellipse cx="12" cy="5.5" rx="8" ry="3" fill="none" stroke="{c}" stroke-width="2"/>'
            '<path d="M4 5.5v13c0 1.7 3.6 3 8 3s8-1.3 8-3v-13M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3" fill="none" stroke="{c}" stroke-width="2"/>'),
    "research": ("Research", "A0522D", '<circle cx="10" cy="10" r="6.5" fill="none" stroke="{c}" stroke-width="2.4"/>'
                 '<path d="M15 15l6 6" stroke="{c}" stroke-width="2.8" stroke-linecap="round"/>'),
    "stats": ("Statistics", "8A3FFC".replace("8A3FFC", "B8562B"),
              '<path d="M2 20h20" stroke="{c}" stroke-width="2"/><path d="M3 19C7 19 8 4 12 4s5 15 9 15" fill="none" stroke="{c}" stroke-width="2.2"/>'),
    "etl": ("ETL", "5E7D3A", '<circle cx="5" cy="12" r="3" fill="{c}"/><circle cx="19" cy="5" r="3" fill="{c}"/>'
            '<circle cx="19" cy="19" r="3" fill="{c}"/><path d="M8 12h4l4-6M12 12l4 6" fill="none" stroke="{c}" stroke-width="2"/>'),
    "linkedin": ("LinkedIn", "0A66C2", '<rect x="3" y="7" width="18" height="13" rx="2.5" fill="none" stroke="{c}" stroke-width="2"/>'
                 '<path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3 12.5h18" fill="none" stroke="{c}" stroke-width="2"/>'),
    "mail": ("Email", "C2410C", '<rect x="2.5" y="5" width="19" height="14" rx="2.5" fill="none" stroke="{c}" stroke-width="2"/>'
             '<path d="M3 6.5l9 7 9-7" fill="none" stroke="{c}" stroke-width="2"/>'),
}


def icon_info(slug: str) -> tuple[str, str]:
    """(title, brand hex) for a slug."""
    if slug.startswith("glyph:"):
        t, c, _ = GLYPHS[slug[6:]]
        return t, "#" + c
    ic = ICONS.get(slug)
    if not ic:
        return slug, "#888888"
    return ic["title"], "#" + ic["hex"]


def ui_color(hexc: str, on_light: bool = True) -> str:
    """Darken very light brand colours so they read on cream balls / light cards."""
    if on_light and luminance(hexc) > 0.62:
        return mix(hexc, "#000000", 0.5)
    if on_light and luminance(hexc) < 0.04:
        return "#2A2622"
    return hexc


def icon_svg(slug: str, x: float, y: float, size: float, color: str | None = None, opacity: float = 1) -> str:
    """Icon centred at (x, y)."""
    title, hexc = icon_info(slug)
    c = color or hexc
    s = size / 24
    op = f' opacity="{f(opacity)}"' if opacity != 1 else ""
    tr = f'transform="translate({f(x - size / 2)} {f(y - size / 2)}) scale({f(s)})"'
    if slug.startswith("glyph:"):
        return f'<g {tr}{op}>{GLYPHS[slug[6:]][2].format(c=c)}</g>'
    ic = ICONS.get(slug)
    if not ic:
        return ""
    return f'<path {tr}{op} fill="{c}" d="{ic["path"]}"/>'


# --------------------------------------------------------------------------- #
#  Card builder
# --------------------------------------------------------------------------- #
class Card:
    def __init__(self, name: str, width: int, height: int, sample: bool = False):
        self.name, self.w, self.h, self.sample = name, width, height, sample
        self.chars: dict[str, set[str]] = {k: set() for k in FONT}
        self.defs: list[str] = []
        self.css: list[str] = []
        self.body: list[str] = []

    # text ------------------------------------------------------------------
    def text(self, x, y, s, font="b5", size=16, fill=TEXT, anchor="start", extra="", cls=""):
        s = str(s)
        self.chars[font].update(s)
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        c = f" {cls}" if cls else ""
        return (f'<text x="{f(x)}" y="{f(y)}" class="{font}{c}" font-size="{f(size)}" fill="{fill}"{a}'
                f'{(" " + extra) if extra else ""}>{esc(s)}</text>')

    def add(self, *parts: str):
        self.body.extend(p for p in parts if p)

    def smil(self, s: str) -> str:
        return "" if STATIC else s

    # chrome ----------------------------------------------------------------
    def frame(self, label: str | None = None, title: str | None = None, x: float = 40, y: float = 54):
        out = [f'<rect x="1" y="1" width="{self.w - 2}" height="{self.h - 2}" rx="18" fill="{BG}" stroke="{BORDER}" stroke-width="2"/>']
        if label:
            out.append(self.text(x, y - 26, label, "m", 13, TANG, extra='letter-spacing="1.5"'))
        if title:
            out.append(self.text(x, y, title, "b7", 26, TEXT))
        if self.sample:
            lab = "SAMPLE DATA"
            wdt = tw(lab, "m", 11) + 20
            out.append(f'<g transform="translate({f(self.w - wdt - 22)} 20)"><rect width="{f(wdt)}" height="22" rx="11" '
                       f'fill="none" stroke="{BUTTER}" stroke-opacity=".7"/>{self.text(wdt / 2, 15, lab, "m", 11, BUTTER, "middle")}</g>')
        self.body[:0] = out

    def render(self) -> str:
        faces = []
        for k, chars in self.chars.items():
            if chars:
                fo = FONT[k]
                faces.append(f'@font-face{{font-family:{fo.family};font-weight:{fo.weight};'
                             f'src:url({fo.data_uri(chars)}) format("woff")}}')
        base = (".b5{font-family:Bric,sans-serif;font-weight:500}.b7{font-family:Bric,sans-serif;font-weight:700}"
                ".b8{font-family:Bric,sans-serif;font-weight:800}.m{font-family:FMono,monospace;font-weight:400}"
                ".fb{transform-box:fill-box;transform-origin:center}.fbb{transform-box:fill-box;transform-origin:50% 100%}")
        if STATIC:
            motion = "*{animation:none!important}.smil-only{display:none}"
        else:
            motion = (".static-only{display:none}"
                      "@media (prefers-reduced-motion:reduce){*{animation:none!important}"
                      ".smil-only{display:none}.static-only{display:inline}}")
        style = "".join(faces) + base + "".join(self.css) + motion
        defs = f"<defs>{''.join(self.defs)}</defs>" if self.defs else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
                f'width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}" role="img" '
                f'aria-label="{esc(self.name)}"><style>{style}</style>{defs}{"".join(self.body)}</svg>')

    def save(self, filename: str):
        CARDS.mkdir(parents=True, exist_ok=True)
        svg = self.render()
        assert "&" not in re.sub(r"&(amp|lt|gt|quot|#\d+);", "", svg), f"unescaped & in {filename}"
        (CARDS / filename).write_text(svg, encoding="utf-8")
        print(f"  {filename:28s} {len(svg) / 1024:7.1f} KB")


# --------------------------------------------------------------------------- #
#  Data: GitHub GraphQL + achievements scrape + avatar, with sample fallback
# --------------------------------------------------------------------------- #
def http(url: str, data: bytes | None = None, headers: dict | None = None, timeout: int = 25) -> bytes:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "profile-cards", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def gql(query: str, variables: dict) -> dict:
    body = json.dumps({"query": query, "variables": variables}).encode()
    raw = http("https://api.github.com/graphql", body, {"Authorization": f"bearer {TOKEN}", "Content-Type": "application/json"})
    out = json.loads(raw)
    if out.get("errors"):
        raise RuntimeError(out["errors"])
    return out["data"]


USER_Q = """
query($login:String!){
  user(login:$login){
    name login createdAt avatarUrl
    followers{totalCount}
    pullRequests{totalCount}
    issues{totalCount}
    repositoriesContributedTo(first:1,contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,REPOSITORY]){totalCount}
    repositories(ownerAffiliations:OWNER,isFork:false,first:100,privacy:PUBLIC,orderBy:{field:STARGAZERS,direction:DESC}){
      totalCount
      nodes{ name description url stargazerCount primaryLanguage{name}
        languages(first:10,orderBy:{field:SIZE,direction:DESC}){edges{size node{name}}}
        repositoryTopics(first:6){nodes{topic{name}}} }
    }
    pinnedItems(first:4,types:REPOSITORY){nodes{... on Repository{
      name description url stargazerCount primaryLanguage{name}
      repositoryTopics(first:6){nodes{topic{name}}} }}}
  }
}"""

YEAR_Q = """
query($login:String!,$from:DateTime!,$to:DateTime!){
  user(login:$login){ contributionsCollection(from:$from,to:$to){
    totalCommitContributions restrictedContributionsCount
    contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount } } } } }
}"""


def sample_calendar(today: dt.date, days: int = 900) -> dict[str, int]:
    rnd = random.Random(42)
    cal = {}
    for i in range(days):
        d = today - dt.timedelta(days=days - 1 - i)
        wk = d.weekday() < 5
        base = 0.75 if wk else 0.35
        season = 0.6 + 0.4 * math.sin(i / 37)
        n = 0
        if rnd.random() < base * season + 0.08:
            n = max(1, int(rnd.expovariate(1 / (4 if wk else 2))))
        cal[d.isoformat()] = n
    # keep a visible current streak in the sample
    for k in range(9):
        key = (today - dt.timedelta(days=k)).isoformat()
        cal[key] = max(cal[key], 1 + (k * 3) % 5)
    return cal


def fetch_achievements(user: str) -> list[tuple[str, int]] | None:
    try:
        html = http(f"https://github.com/{user}?tab=achievements").decode("utf-8", "ignore")
    except Exception as e:  # noqa: BLE001
        print(f"  achievements: {e}")
        return None
    out: dict[str, int] = {}
    # each achievement tile carries alt="Achievement: Name" and optionally a tier label xN
    for m in re.finditer(r'alt="Achievement: ([^"]+)"(.{0,1200}?)(?=alt="Achievement: |$)', html, re.S):
        name = m.group(1).strip()
        tier = re.search(r'achievement-tier-label[^>]*>\s*x(\d)', m.group(2))
        out[name] = max(out.get(name, 1), int(tier.group(1)) if tier else 1)
    return list(out.items())


def fetch_avatar(url: str) -> bytes | None:
    try:
        return http(url)
    except Exception as e:  # noqa: BLE001
        print(f"  avatar: {e}")
        return None


def load_data() -> dict:
    user = CONFIG["username"]
    today = dt.date.today()
    d: dict = {"user": user, "today": today, "sample": False}
    live = False
    if TOKEN:
        try:
            u = gql(USER_Q, {"login": user})["user"]
            if not u:
                raise RuntimeError(f"user {user!r} not found")
            created = dt.datetime.fromisoformat(u["createdAt"].replace("Z", "+00:00")).date()
            cal: dict[str, int] = {}
            commits = 0
            for y in range(created.year, today.year + 1):
                fr = dt.datetime(y, 1, 1, tzinfo=dt.timezone.utc)
                to = min(dt.datetime(y, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc),
                         dt.datetime.now(dt.timezone.utc))
                cc = gql(YEAR_Q, {"login": user, "from": fr.isoformat(), "to": to.isoformat()})["user"]["contributionsCollection"]
                commits += cc["totalCommitContributions"] + cc["restrictedContributionsCount"]
                for wk in cc["contributionCalendar"]["weeks"]:
                    for day in wk["contributionDays"]:
                        cal[day["date"]] = day["contributionCount"]
            repos = u["repositories"]["nodes"]
            langs: dict[str, int] = {}
            for r in repos:
                for e in r["languages"]["edges"]:
                    langs[e["node"]["name"]] = langs.get(e["node"]["name"], 0) + e["size"]
            pinned = [p for p in u["pinnedItems"]["nodes"] if p] or repos
            projects = []
            for p in pinned[:4]:
                topics = [t["topic"]["name"] for t in p["repositoryTopics"]["nodes"]]
                projects.append((p["name"], p["description"] or "No description yet.",
                                 (p["primaryLanguage"] or {}).get("name") or "Markdown", topics_to_icons(topics, p), p["url"]))
            d.update(
                name=CONFIG["name"] or u["name"] or user, created=created, calendar=cal, commits=commits,
                prs=u["pullRequests"]["totalCount"], issues=u["issues"]["totalCount"],
                followers=u["followers"]["totalCount"], repos=u["repositories"]["totalCount"],
                stars=sum(r["stargazerCount"] for r in repos),
                contributed=u["repositoriesContributedTo"]["totalCount"], languages=langs,
                projects=projects, avatar_url=u["avatarUrl"],
            )
            live = True
        except Exception as e:  # noqa: BLE001
            print(f"  GitHub API failed, using sample data: {e}")
    if not live:
        d.update(
            sample=True, name=CONFIG["name"], created=today.replace(year=today.year - 3),
            calendar=sample_calendar(today), commits=1184, prs=46, issues=31, followers=58, repos=21,
            stars=74, contributed=9,
            languages={"Python": 520000, "Jupyter Notebook": 310000, "TSQL": 120000, "HTML": 60000, "DAX": 30000},
            projects=[(n, desc, lang, chips, f"https://github.com/{user}") for n, desc, lang, chips in CONFIG["sample_projects"]],
            avatar_url=f"https://avatars.githubusercontent.com/{user}",
        )
    if CONFIG.get("projects"):
        d["projects"] = list(CONFIG["projects"])
        d["projects_sample"] = False
    else:
        d["projects_sample"] = d["sample"] or len(d["projects"]) == 0
    if not d["projects"]:
        d["projects"] = [(n, desc, lang, chips, f"https://github.com/{user}") for n, desc, lang, chips in CONFIG["sample_projects"]]
    ach = fetch_achievements(user) if not d["sample"] or os.environ.get("FORCE_SCRAPE") else None
    d["achievements_sample"] = ach is None
    d["achievements"] = ach if ach is not None else [("Pull Shark", 2), ("Quickdraw", 1), ("YOLO", 1), ("Starstruck", 1),
                                                     ("Pair Extraordinaire", 1), ("Galaxy Brain", 1)]
    d["avatar"] = fetch_avatar(d["avatar_url"] + ("&" if "?" in d["avatar_url"] else "?") + "s=240")
    d["avatar_sample"] = d["avatar"] is None
    derive(d)
    return d


TOPIC_ICON = {"python": "python", "pandas": "pandas", "numpy": "numpy", "jupyter": "jupyter", "jupyter-notebook": "jupyter",
              "sql": "glyph:sql", "mysql": "mysql", "postgresql": "postgresql", "postgres": "postgresql", "sqlite": "sqlite",
              "power-bi": "glyph:powerbi", "powerbi": "glyph:powerbi", "excel": "glyph:excel", "plotly": "plotly",
              "streamlit": "streamlit", "scikit-learn": "scikitlearn", "sklearn": "scikitlearn", "machine-learning": "scikitlearn",
              "data-analysis": "pandas", "data-visualization": "plotly", "kaggle": "kaggle", "r": "r", "bigquery": "googlebigquery",
              "snowflake": "snowflake", "spark": "apachespark", "pyspark": "apachespark", "google-sheets": "googlesheets",
              "research": "glyph:research", "statistics": "glyph:stats", "etl": "glyph:etl", "docker": "docker"}
LANG_ICON = {"Python": "python", "Jupyter Notebook": "jupyter", "TSQL": "glyph:sql", "PLpgSQL": "postgresql", "SQL": "glyph:sql",
             "R": "r", "HTML": "html5", "JavaScript": "javascript", "CSS": "css", "Shell": "gnubash", "TeX": "latex"}


def topics_to_icons(topics: list[str], repo: dict) -> list[str]:
    out = []
    for t in topics:
        s = TOPIC_ICON.get(t.lower())
        if s and s not in out:
            out.append(s)
    lang = (repo.get("primaryLanguage") or {}).get("name")
    if lang in LANG_ICON and LANG_ICON[lang] not in out:
        out.append(LANG_ICON[lang])
    return out[:3] or ["github"]


def derive(d: dict):
    cal, today = d["calendar"], d["today"]
    days = sorted(cal)
    # year grid: 53 columns ending this week (Sunday-first like GitHub)
    end = today + dt.timedelta(days=(5 - today.weekday()) % 7)  # Saturday of this week
    start = end - dt.timedelta(days=53 * 7 - 1)
    grid = []
    for c in range(53):
        col = []
        for r in range(7):
            day = start + dt.timedelta(days=c * 7 + r)
            col.append((day, cal.get(day.isoformat(), 0) if day <= today else None))
        grid.append(col)
    d["grid"] = grid
    year_days = [today - dt.timedelta(days=i) for i in range(365)]
    d["year_total"] = sum(cal.get(x.isoformat(), 0) for x in year_days)
    d["weekly"] = [sum(v or 0 for _, v in col) for col in grid[-52:]]
    d["last60"] = [(today - dt.timedelta(days=59 - i), cal.get((today - dt.timedelta(days=59 - i)).isoformat(), 0)) for i in range(60)]
    # streaks (today with 0 doesn't break the current streak yet)
    total = sum(cal.values())
    first = next((x for x in days if cal[x] > 0), days[0])
    longest = (0, None, None)
    run, rs = 0, None
    for x in days:
        if cal[x] > 0:
            run += 1
            rs = rs or x
            if run > longest[0]:
                longest = (run, rs, x)
        else:
            run, rs = 0, None
    cur, cs, ce = 0, None, None
    k = today if cal.get(today.isoformat(), 0) > 0 else today - dt.timedelta(days=1)
    while cal.get(k.isoformat(), 0) > 0:
        cur += 1
        ce = ce or k
        cs = k
        k -= dt.timedelta(days=1)
    d["streak"] = dict(total=total, first=first, current=cur, cur_start=cs, cur_end=ce,
                       longest=longest[0], long_start=longest[1], long_end=longest[2])
    d["years"] = max(1, round((today - d["created"]).days / 365.25))
    # rank à la github-readme-stats (S .. B)
    exp_cdf = lambda x: 1 - 2 ** (-x)  # noqa: E731
    log_cdf = lambda x: x / (1 + x)  # noqa: E731
    wsum = 2 + 3 + 1 + 4 + 1
    score = (2 * exp_cdf(d["commits"] / 250) + 3 * exp_cdf(d["prs"] / 50) + 1 * exp_cdf(d["issues"] / 25)
             + 4 * log_cdf(d["stars"] / 50) + 1 * log_cdf(d["followers"] / 10)) / wsum
    pct = (1 - score) * 100
    levels = [(1, "S"), (12.5, "A+"), (25, "A"), (37.5, "A-"), (50, "B+")]
    d["rank"] = next((lv for th, lv in levels if pct <= th), "B")
    d["rank_pct"] = pct


# --------------------------------------------------------------------------- #
#  Shared drawing helpers
# --------------------------------------------------------------------------- #
def heat(v: int | None, mx: int) -> str:
    if not v:
        return HEAT[0]
    q = v / max(mx, 1)
    return HEAT[1] if q <= .15 else HEAT[2] if q <= .35 else HEAT[3] if q <= .55 else HEAT[4] if q <= .8 else HEAT[5]


def ball_defs(card: Card):
    card.defs.append(
        '<radialGradient id="ballG" cx="38%" cy="32%" r="70%"><stop offset="0" stop-color="#FFFFFF"/>'
        '<stop offset=".55" stop-color="#EDE6DA"/><stop offset="1" stop-color="#B7AD9E"/></radialGradient>'
        '<radialGradient id="rimG" cx="50%" cy="50%" r="50%"><stop offset=".72" stop-color="#000" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#3A3128" stop-opacity=".45"/></radialGradient>'
        '<radialGradient id="specG" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#fff" stop-opacity=".95"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="shadG" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#000" stop-opacity=".55"/>'
        '<stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')


def ball(slug: str, r: float, shadow: bool = True) -> str:
    """Glossy cream 3D ball with a brand-coloured logo, centred at 0,0."""
    _, hexc = icon_info(slug)
    out = []
    if shadow:
        out.append(f'<ellipse cx="0" cy="{f(r * 1.05)}" rx="{f(r * .9)}" ry="{f(r * .28)}" fill="url(#shadG)"/>')
    out.append(f'<circle r="{f(r)}" fill="url(#ballG)"/><circle r="{f(r)}" fill="url(#rimG)"/>')
    out.append(icon_svg(slug, 0, r * .04, r * 1.0, ui_color(hexc)))
    out.append(f'<ellipse cx="{f(-r * .34)}" cy="{f(-r * .46)}" rx="{f(r * .34)}" ry="{f(r * .2)}" fill="url(#specG)" '
               f'transform="rotate(-28 {f(-r * .34)} {f(-r * .46)})"/>')
    return "".join(out)


def fmt_date(x) -> str:
    if x is None:
        return "—"
    if isinstance(x, str):
        x = dt.date.fromisoformat(x)
    return x.strftime("%b %-d, %Y")


# --------------------------------------------------------------------------- #
#  (1) Header
# --------------------------------------------------------------------------- #
def avatar_tiles(img_bytes: bytes | None, name: str, size: int = 220, cell: int = 9):
    from PIL import Image, ImageDraw, ImageFont  # noqa: F401
    if img_bytes:
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        s = min(im.size)
        im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2)).resize((size, size))
    else:  # labelled placeholder: warm gradient with initials
        im = Image.new("RGB", (size, size))
        px = im.load()
        for yy in range(size):
            for xx in range(size):
                t = (xx + yy) / (2 * size)
                a, b = (0xFF, 0x8A, 0x3D), (0xFF, 0xD4, 0x5C)
                c2 = (0x8F, 0xD6, 0x94)
                if t < .5:
                    k = t * 2
                    px[xx, yy] = tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))
                else:
                    k = (t - .5) * 2
                    px[xx, yy] = tuple(int(b[i] + (c2[i] - b[i]) * k) for i in range(3))
        dr = ImageDraw.Draw(im)
        initials = "".join(p[0] for p in name.split()[:2]).upper()
        try:
            from PIL import ImageFont as IF
            fnt = IF.truetype(str(FONTS / "bricolage-grotesque-latin-800-normal.woff"), 96)
        except Exception:  # noqa: BLE001
            fnt = None
        if fnt:
            bb = dr.textbbox((0, 0), initials, font=fnt)
            dr.text(((size - bb[2] - bb[0]) / 2, (size - bb[3] - bb[1]) / 2 - 6), initials, font=fnt, fill=(15, 16, 18))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=82)
    photo = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()
    tiles = []
    n = size // cell
    rr = size / 2
    for j in range(n):
        for i in range(n):
            cx, cy = i * cell + cell / 2, j * cell + cell / 2
            if (cx - rr) ** 2 + (cy - rr) ** 2 > (rr - 1) ** 2:
                continue
            box = im.crop((i * cell, j * cell, i * cell + cell, j * cell + cell)).resize((1, 1), Image.Resampling.BOX)
            tiles.append((i * cell, j * cell, "#%02X%02X%02X" % box.getpixel((0, 0))))
    return photo, tiles


def card_header(d: dict):
    c = Card("Header", W, 400, d["sample"] or d["avatar_sample"])
    cx, cy, R = 205, 205, 105
    photo, tiles = avatar_tiles(d["avatar"], d["name"], 2 * R, 9)
    rnd = random.Random(7)
    c.css.append(
        "@keyframes tile{0%,4%{transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.3);opacity:0}"
        "20%,74%{transform:none;opacity:1}86%,100%{transform:translate(var(--dx),var(--dy)) rotate(var(--r)) scale(.3);opacity:0}}"
        ".tile{animation:tile 14s cubic-bezier(.2,.8,.2,1) infinite both}"
        "@keyframes photo{0%,26%{opacity:0}34%,70%{opacity:1}76%,100%{opacity:0}}.photo{animation:photo 14s ease infinite both}"
        "@keyframes scan{0%,38%{transform:translateY(-240px)}52%,100%{transform:translateY(240px)}}.scan{animation:scan 14s ease-in-out infinite both}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        f".ring{{transform-origin:{cx}px {cy}px;animation:spin 9s linear infinite}}"
        f".orbit{{transform-origin:{cx}px {cy}px;animation:spin 48s linear infinite}}"
        ".upright{animation:spin 48s linear infinite reverse}"
        "@keyframes bar{0%{transform:scaleY(0)}100%{transform:scaleY(1)}}"
        ".hb{animation:bar 1.2s cubic-bezier(.3,1.4,.5,1) both}"
        "@keyframes blink{50%{opacity:0}}.blink{animation:blink 1.1s steps(1) infinite}"
        "@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}.pulse{animation:pulse 2s ease-in-out infinite}"
        "@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}.rise{animation:rise .8s ease both}"
    )
    c.defs.append(f'<clipPath id="av"><circle cx="{cx}" cy="{cy}" r="{R}"/></clipPath>'
                  f'<linearGradient id="ringG" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{TANG}"/>'
                  f'<stop offset=".5" stop-color="{BUTTER}"/><stop offset="1" stop-color="{SAGE}"/></linearGradient>'
                  '<linearGradient id="scanG" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  '<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    ball_defs(c)
    # halo of 52 weekly bars
    wk = d["weekly"]
    mx = max(wk) or 1
    bars = []
    for i, v in enumerate(wk):
        a = -math.pi / 2 + i / len(wk) * 2 * math.pi
        L = 4 + 26 * (v / mx) ** .8
        r0 = 127
        x0, y0 = cx + r0 * math.cos(a), cy + r0 * math.sin(a)
        ang = math.degrees(a) + 90
        bars.append(f'<g transform="translate({f(x0)} {f(y0)}) rotate({f(ang)})"><rect class="hb fbb" x="-2.6" y="{f(-L)}" '
                    f'width="5.2" height="{f(L)}" rx="2.6" fill="{heat(v, mx)}" style="animation-delay:{f(i * .02)}s"/></g>')
    c.add("".join(bars))
    # orbit
    c.add(f'<circle cx="{cx}" cy="{cy}" r="178" fill="none" stroke="{BORDER}" stroke-width="1.5" stroke-dasharray="4 7"/>')
    orb = []
    for i, slug in enumerate(CONFIG["orbit"][:8]):
        a = -math.pi / 2 + i / 8 * 2 * math.pi
        x, y = cx + 178 * math.cos(a), cy + 178 * math.sin(a)
        orb.append(f'<g transform="translate({f(x)} {f(y)})"><g class="upright fb">{ball(slug, 17, False)}</g></g>')
    c.add(f'<g class="orbit">{"".join(orb)}</g>')
    # gradient ring
    c.add(f'<circle class="ring" cx="{cx}" cy="{cy}" r="{R + 9}" fill="none" stroke="url(#ringG)" stroke-width="5" '
          f'stroke-dasharray="220 28 90 28"/>')
    # avatar mosaic
    tl = []
    x0, y0 = cx - R, cy - R
    for (tx, ty, col) in tiles:
        ang = rnd.uniform(0, 2 * math.pi)
        dist = rnd.uniform(140, 320)
        dx, dy, rot = math.cos(ang) * dist, math.sin(ang) * dist, rnd.uniform(-200, 200)
        delay = rnd.uniform(0, .9) + ((tx - R) ** 2 + (ty - R) ** 2) ** .5 / 400
        tl.append(f'<rect class="tile fb" x="{f(x0 + tx)}" y="{f(y0 + ty)}" width="9.4" height="9.4" fill="{col}" '
                  f'style="--dx:{f(dx)}px;--dy:{f(dy)}px;--r:{f(rot)}deg;animation-delay:{f(delay)}s"/>')
    c.add(f'<g clip-path="url(#av)"><circle cx="{cx}" cy="{cy}" r="{R}" fill="#1A1C20"/>{"".join(tl)}'
          f'<image class="photo" href="{photo}" x="{x0}" y="{y0}" width="{2 * R}" height="{2 * R}"/>'
          f'<rect class="scan" x="{x0}" y="{cy - 30}" width="{2 * R}" height="60" fill="url(#scanG)" opacity="0" '
          f'style="opacity:.0"/></g>')
    # scan sweep visible only during its window: separate element with its own fade
    c.css.append("@keyframes scanop{0%,37%{opacity:0}40%,50%{opacity:.9}53%,100%{opacity:0}}"
                 ".scanw{animation:scan 14s ease-in-out infinite both,scanop 14s linear infinite both;opacity:0}")
    c.body[-1] = c.body[-1].replace('class="scan"', 'class="scanw"').replace(' opacity="0" style="opacity:.0"', "")
    # status bubble
    st = "● " + CONFIG["status"]
    sw = tw(st, "m", 12.5) + 24
    c.add(f'<g transform="translate({f(cx - sw / 2)} {cy + R - 2})"><rect width="{f(sw)}" height="26" rx="13" fill="#17191C" '
          f'stroke="{BORDER}"/><circle class="pulse" cx="15" cy="13" r="4.2" fill="{SAGE}"/>'
          f'{c.text(25, 17.5, CONFIG["status"], "m", 12.5, TEXT)}</g>')
    # right column
    X = 440
    c.add(f'<g class="rise">{c.text(X, 78, "~/github", "m", 18, SAGE)}'
          f'{c.text(X + tw("~/github ", "m", 18), 78, "$", "m", 18, TANG)}'
          f'{c.text(X + tw("~/github $ ", "m", 18), 78, "whoami", "m", 18, TEXT)}</g>')
    size = 70
    while tw(d["name"], "b8", size) > W - X - 50:
        size -= 2
    c.add(c.text(X - 3, 150, d["name"], "b8", size, TEXT, extra='letter-spacing="-1"', cls="rise"))
    # typewriter
    roles = CONFIG["roles"][:4]
    seg = 100 / len(roles)
    ty = 196
    tws = []
    for i, role in enumerate(roles):
        rw = tw(role, "m", 24)
        n = len(role)
        a0, a1 = i * seg, (i + 1) * seg
        tA, tB, tC = a0 + seg * .38, a0 + seg * .78, a0 + seg * .96
        c.css.append(
            f"@keyframes rv{i}{{0%,{f(a0)}%{{opacity:0}}{f(a0 + .01)}%,{f(tC)}%{{opacity:1}}{f(tC + .01)}%,100%{{opacity:0}}}}"
            f"@keyframes rt{i}{{0%,{f(a0)}%{{transform:translateX(0)}}{f(tA)}%,{f(tB)}%{{transform:translateX({f(rw)}px)}}"
            f"{f(tC)}%,100%{{transform:translateX(0)}}}}"
            f".rv{i}{{animation:rv{i} 16s linear infinite both}}"
            f".rt{i}{{animation:rt{i} 16s steps({n * 2},end) infinite both}}")
        # a background-coloured cover slides right in steps, revealing the text; the cursor rides its left edge
        tws.append(f'<g class="rv{i}">{c.text(X, ty, role, "m", 24, TEXT)}'
                   f'<g class="rt{i}"><rect x="{X - 2}" y="{ty - 26}" width="{f(rw + 40)}" height="34" fill="{BG}"/>'
                   f'<rect class="blink" x="{X + 1}" y="{ty - 21}" width="13" height="26" fill="{TANG}"/></g></g>')
    first = c.text(X, ty, roles[0], "m", 24, TEXT) + \
        f'<rect x="{f(X + tw(roles[0], "m", 24) + 4)}" y="{ty - 21}" width="13" height="26" fill="{TANG}"/>'
    if STATIC:
        c.add(first)
    else:  # reduced-motion fallback = first role fully typed
        c.add(f'<g class="smil-only">{"".join(tws)}</g><g class="static-only">{first}</g>')
    # info lines with drawn icons
    icons = {
        "pin": f'<path d="M8 1.5a5.5 5.5 0 0 0-5.5 5.5c0 4 5.5 9.5 5.5 9.5s5.5-5.5 5.5-9.5A5.5 5.5 0 0 0 8 1.5z" fill="none" stroke="{TANG}" stroke-width="1.6"/><circle cx="8" cy="7" r="2" fill="{TANG}"/>',
        "cap": f'<path d="M1 6l7-3.5L15 6 8 9.5z" fill="none" stroke="{BUTTER}" stroke-width="1.6" stroke-linejoin="round"/><path d="M4 7.8V11c0 1 1.8 2 4 2s4-1 4-2V7.8M15 6v4" fill="none" stroke="{BUTTER}" stroke-width="1.6"/>',
        "bag": f'<rect x="1.5" y="5" width="13" height="9" rx="2" fill="none" stroke="{SAGE}" stroke-width="1.6"/><path d="M5.5 5V3.5A1.2 1.2 0 0 1 6.7 2.3h2.6a1.2 1.2 0 0 1 1.2 1.2V5" fill="none" stroke="{SAGE}" stroke-width="1.6"/>',
    }
    lines = [("pin", CONFIG["location"]), ("cap", CONFIG["education"]), ("bag", CONFIG["experience"])]
    for k, (ic, s) in enumerate(lines):
        yy = 236 + k * 30
        c.add(f'<g class="rise" style="animation-delay:{.3 + k * .12}s"><g transform="translate({X} {yy - 14})">{icons[ic]}</g>'
              f'{c.text(X + 26, yy, s, "m", 16.5, MUTED)}</g>')
    # stats row
    stats = [(kfmt(d["followers"]), "followers", TANG), (kfmt(d["stars"]), "stars", BUTTER),
             (kfmt(d["repos"]), "repos", SAGE), (kfmt(d["year_total"]), "contributions / yr", BLUSH)]
    sx = X
    for k, (v, lab, col) in enumerate(stats):
        wv = tw(v, "b7", 28)
        wl = tw(lab, "m", 12.5)
        bw = max(wv, wl) + 30
        c.add(f'<g class="rise" style="animation-delay:{.6 + k * .1}s"><rect x="{f(sx)}" y="318" width="{f(bw)}" height="62" rx="12" '
              f'fill="#15171A" stroke="{BORDER}"/><rect x="{f(sx + 15)}" y="330" width="18" height="3" rx="1.5" fill="{col}"/>'
              f'{c.text(sx + 15, 361, v, "b7", 28, TEXT)}{c.text(sx + 15 + wv + 6, 360, lab, "m", 12.5, MUTED)}</g>')
        bw = wv + wl + 36
        c.body[-1] = c.body[-1].replace(f'width="{f(max(wv, wl) + 30)}"', f'width="{f(bw)}"')
        sx += bw + 12
    c.frame()
    c.save("01-header.svg")


# --------------------------------------------------------------------------- #
#  (2) About — chat app
# --------------------------------------------------------------------------- #
def card_about(d: dict):
    msgs = []
    for q, a in CONFIG["chat"][:4]:
        msgs += [("q", q), ("a", a)]
    fs, lh, padx, pady, maxw = 19, 27, 20, 13, 600
    layout = []
    y = 118
    for side, s in msgs:
        lines = wrap(s, "b5", fs, maxw - 2 * padx)
        bw = max(tw(l_, "b5", fs) for l_ in lines) + 2 * padx
        bh = len(lines) * lh + 2 * pady - 4
        layout.append((side, lines, bw, bh, y))
        y += bh + 14
    H = int(y + 26)
    c = Card("About", W, H)
    c.frame()
    # header bar
    c.add(f'<path d="M1 19a18 18 0 0 1 18-18h1242a18 18 0 0 1 18 18v63H1z" fill="#15171A"/><path d="M1 82h1278" stroke="{BORDER}" stroke-width="2"/>')
    c.defs.append('<clipPath id="mini"><circle cx="62" cy="42" r="21"/></clipPath>')
    photo, _ = avatar_tiles(d["avatar"], d["name"], 64, 64)
    c.add(f'<image href="{photo}" x="41" y="21" width="42" height="42" clip-path="url(#mini)"/>'
          f'<circle cx="78" cy="58" r="7" fill="{SAGE}" stroke="#15171A" stroke-width="3"/>'
          f'{c.text(98, 38, d["name"].title() if d["name"].isupper() else d["name"], "b7", 19, TEXT)}'
          f'{c.text(98, 60, "online · usually replies in a commit", "m", 13, SAGE)}'
          f'{c.text(W - 40, 49, "// ABOUT ME", "m", 13, TANG, "end", extra="letter-spacing=\"1.5\"")}')
    n = len(layout)
    T = 22
    c.css.append("@keyframes dot{0%,60%,100%{transform:translateY(0);opacity:.45}30%{transform:translateY(-5px);opacity:1}}"
                 ".dot{animation:dot 1s ease-in-out infinite}")
    for i, (side, lines, bw, bh, yy) in enumerate(layout):
        p0 = 3 + i * (78 / n)  # appear time in %
        typ0 = p0 - 5.5
        c.css.append(
            f"@keyframes m{i}{{0%,{f(p0 + .4)}%{{opacity:0;transform:translateY(12px) scale(.96)}}{f(p0 + 2)}%,93%{{opacity:1;transform:none}}97%,100%{{opacity:0;transform:none}}}}"
            f".m{i}{{animation:m{i} {T}s cubic-bezier(.2,.9,.3,1.2) infinite both}}"
            f"@keyframes t{i}{{0%,{f(max(typ0, 0))}%{{opacity:0}}{f(max(typ0, 0) + .4)}%,{f(p0)}%{{opacity:1}}{f(p0 + .2)}%,100%{{opacity:0}}}}"
            f".t{i}{{animation:t{i} {T}s linear infinite both;opacity:0}}")
        if side == "q":
            x = 40
            fill, txt, tail = "#26292E", TEXT, f'M{x + 2} {yy + bh - 16}q-6 14-12 16q14 0 22-8z'
        else:
            x = W - 40 - bw
            fill, txt, tail = TANG, DARK, f'M{f(x + bw - 2)} {yy + bh - 16}q6 14 12 16q-14 0-22-8z'
        tl_ = "".join(c.text(x + padx, yy + pady + 18 + k * lh, l_, "b5", fs, txt) for k, l_ in enumerate(lines))
        c.add(f'<g class="m{i} fb"><path d="{tail}" fill="{fill}"/><rect x="{f(x)}" y="{yy}" width="{f(bw)}" height="{f(bh)}" rx="18" fill="{fill}"/>{tl_}</g>')
        # typing indicator at the same slot
        tx = 40 if side == "q" else W - 40 - 74
        tcol = "#26292E" if side == "q" else TANG
        dcol = MUTED if side == "q" else DARK
        dots = "".join(f'<circle class="dot fb" cx="{tx + 22 + k * 15}" cy="{yy + 22}" r="4.5" fill="{dcol}" style="animation-delay:{k * .15}s"/>' for k in range(3))
        c.add(f'<g class="t{i}"><rect x="{tx}" y="{yy}" width="74" height="44" rx="18" fill="{tcol}"/>{dots}</g>')
    c.save("02-about.svg")


# --------------------------------------------------------------------------- #
#  (3) Tech stack — three tilted 3D rings
# --------------------------------------------------------------------------- #
def card_tech(d: dict):
    rings = CONFIG["rings"]
    H = 790
    c = Card("Tech Stack", W, H)
    c.frame("// TECH STACK", "Tools I work with")
    ball_defs(c)
    cx = W / 2
    geo = [(215, 470, 46, 28, 30), (420, 520, 54, 28, 38), (632, 560, 60, 28, 46)]  # cy, rx, ry, ball r, period
    N = 36  # samples around the ring
    back_layers, front_layers, rails_back, rails_front, titles, static_back, static_front = [], [], [], [], [], [], []
    for ri, (title, col, items) in enumerate(rings):
        cy, rx, ry, br, period = geo[ri]
        direction = 1 if ri % 2 == 0 else -1
        rails_back.append(f'<path d="M{f(cx - rx)} {cy}A{rx} {ry} 0 0 1 {f(cx + rx)} {cy}" fill="none" stroke="{col}" stroke-opacity=".22" stroke-width="2"/>')
        rails_front.append(f'<path d="M{f(cx - rx)} {cy}A{rx} {ry} 0 0 0 {f(cx + rx)} {cy}" fill="none" stroke="{col}" stroke-opacity=".5" stroke-width="2"/>')
        tl = f"{title} · {len(items)}"
        titles.append(c.text(cx, cy - ry - br - 16, tl, "m", 12.5, col, "middle", extra='letter-spacing="2"'))
        n = len(items)
        for k, slug in enumerate(items):
            c.defs.append(f'<g id="b{ri}_{k}">{ball(slug, br)}</g>')
            phase = k / n
            pts, scales, op_b, op_f = [], [], [], []
            for s in range(N + 1):
                th = 2 * math.pi * (phase + direction * s / N)
                x, y = cx + rx * math.cos(th), cy + ry * math.sin(th)
                depth = math.sin(th)  # +1 front (bottom), -1 back
                pts.append(f"{f(x)},{f(y)}")
                scales.append(f(0.62 + 0.38 * (depth + 1) / 2))
                bright = 0.45 + 0.55 * (depth + 1) / 2
                op_b.append(f(bright if depth < 0 else 0) if abs(depth) > .02 else f(bright))
                op_f.append(f(bright if depth >= 0 else 0) if abs(depth) > .02 else f(bright))
            dur = f"{period}s"
            tr = (f'<animateTransform attributeName="transform" type="translate" values="{";".join(p.replace(",", " ") for p in pts)}" dur="{dur}" repeatCount="indefinite"/>'
                  f'<animateTransform attributeName="transform" type="scale" additive="sum" values="{";".join(scales)}" dur="{dur}" repeatCount="indefinite"/>')
            back_layers.append(f'<g>{tr}<animate attributeName="opacity" values="{";".join(op_b)}" dur="{dur}" repeatCount="indefinite"/><use href="#b{ri}_{k}"/></g>')
            front_layers.append(f'<g>{tr}<animate attributeName="opacity" values="{";".join(op_f)}" dur="{dur}" repeatCount="indefinite"/><use href="#b{ri}_{k}"/></g>')
            # static fallback position
            th = 2 * math.pi * phase
            x, y = cx + rx * math.cos(th), cy + ry * math.sin(th)
            depth = math.sin(th)
            sc = 0.62 + 0.38 * (depth + 1) / 2
            g = f'<use href="#b{ri}_{k}" transform="translate({f(x)} {f(y)}) scale({f(sc)})" opacity="{f(.45 + .55 * (depth + 1) / 2)}"/>'
            (static_front if depth >= 0 else static_back).append(g)
    c.add("".join(rails_back))
    if not STATIC:
        c.add(f'<g class="smil-only">{"".join(back_layers)}</g>')
    c.add(f'<g class="static-only">{"".join(static_back)}</g>' if not STATIC else "".join(static_back))
    c.add("".join(rails_front), "".join(titles))
    if not STATIC:
        c.add(f'<g class="smil-only">{"".join(front_layers)}</g>')
    c.add(f'<g class="static-only">{"".join(static_front)}</g>' if not STATIC else "".join(static_front))
    # skills chips footer
    chips = CONFIG["skills"]
    total = sum(tw(s, "m", 13) + 28 for s in chips) + 10 * (len(chips) - 1)
    x = (W - total) / 2
    for i, s in enumerate(chips):
        wdt = tw(s, "m", 13) + 28
        colr = [TANG, BUTTER, SAGE, BLUSH][i % 4]
        c.add(f'<rect x="{f(x)}" y="{H - 52}" width="{f(wdt)}" height="28" rx="14" fill="none" stroke="{colr}" stroke-opacity=".6"/>'
              f'{c.text(x + wdt / 2, H - 33, s, "m", 13, colr, "middle")}')
        x += wdt + 10
    c.save("03-tech-stack.svg")


# --------------------------------------------------------------------------- #
#  (4a) GitHub stats — isometric bars + rank coin
# --------------------------------------------------------------------------- #
def card_stats(d: dict):
    H = 410
    c = Card("GitHub Stats", HALF, H, d["sample"])
    c.frame("// GITHUB STATS", "By the numbers")
    items = [("Commits", d["commits"], TANG), ("PRs", d["prs"], BUTTER), ("Issues", d["issues"], SAGE),
             ("Stars", d["stars"], BLUSH), ("Contrib.", d["contributed"], SAND)]
    mxv = max(math.log10(v + 1) for _, v, _ in items) or 1
    floor = 342
    bw, dep = 34, 14  # front width, iso depth
    c.css.append("@keyframes grow{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
                 ".grow{animation:grow 1.4s cubic-bezier(.2,.9,.3,1.1) both}"
                 "@keyframes pop{0%{opacity:0;transform:translateY(8px) scale(.6)}100%{opacity:1;transform:none}}"
                 ".pop{animation:pop .5s cubic-bezier(.3,1.6,.5,1) both}")
    # floor
    x0 = 44
    c.add(f'<path d="M{x0 - 10} {floor}h{5 * 62 + 4}l{dep} {-dep}H{x0 - 10 + dep}z" fill="#16181B" stroke="{BORDER}"/>')
    for i, (lab, v, col) in enumerate(items):
        x = x0 + i * 62
        h = 26 + 170 * (math.log10(v + 1) / mxv)
        top = floor - h
        front = f'<rect x="{x}" y="{f(top)}" width="{bw}" height="{f(h)}" fill="{col}"/>'
        side = f'<path d="M{x + bw} {f(top)}l{dep} {-dep}v{f(h)}l{-dep} {dep}z" fill="{mix(col, "#000000", .38)}"/>'
        roof = f'<path d="M{x} {f(top)}l{dep} {-dep}h{bw}l{-dep} {dep}z" fill="{mix(col, "#FFFFFF", .35)}"/>'
        c.add(f'<g class="grow fbb" style="animation-delay:{i * .12}s">{front}{side}{roof}</g>')
        c.add(f'<g class="pop fb" style="animation-delay:{1 + i * .12}s">{c.text(x + bw / 2 + dep / 2, top - dep - 9, kfmt(v), "b7", 17, TEXT, "middle")}</g>')
        c.add(c.text(x + bw / 2 + 2, floor + 22, lab, "m", 11.5, MUTED, "middle"))
    # rank coin
    ccx, ccy, rr = 492, 222, 74
    c.defs.append('<linearGradient id="gold" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFF1B8"/>'
                  '<stop offset=".35" stop-color="#FFD45C"/><stop offset=".7" stop-color="#E0A526"/><stop offset="1" stop-color="#FFE48A"/></linearGradient>'
                  '<linearGradient id="goldE" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#8A5A12"/>'
                  '<stop offset=".5" stop-color="#C98C1E"/><stop offset="1" stop-color="#6E470D"/></linearGradient>')
    c.css.append("@keyframes flip{0%,82%{transform:scaleX(1)}88%{transform:scaleX(-.04)}94%{transform:scaleX(1.0)}96%{transform:scaleX(.98)}100%{transform:scaleX(1)}}"
                 ".coin{animation:flip 6s ease-in-out infinite;transform-box:fill-box;transform-origin:center}"
                 "@keyframes glint{0%,60%{transform:translateX(-160px)}80%,100%{transform:translateX(160px)}}.glint{animation:glint 6s ease-in-out infinite}")
    c.defs.append(f'<clipPath id="coinc"><circle cx="{ccx}" cy="{ccy}" r="{rr}"/></clipPath>')
    rk = d["rank"]
    c.add(f'<ellipse cx="{ccx}" cy="{ccy + rr + 26}" rx="{rr * .8}" ry="10" fill="#000" opacity=".45"/>'
          f'<g class="coin"><circle cx="{ccx + 7}" cy="{ccy + 5}" r="{rr}" fill="url(#goldE)"/>'
          f'<circle cx="{ccx}" cy="{ccy}" r="{rr}" fill="url(#gold)"/>'
          f'<circle cx="{ccx}" cy="{ccy}" r="{rr - 10}" fill="none" stroke="#B5801C" stroke-width="2.5" stroke-dasharray="2 5"/>'
          f'<circle cx="{ccx}" cy="{ccy}" r="{rr - 18}" fill="none" stroke="#FFF4C9" stroke-opacity=".7" stroke-width="1.5"/>'
          f'{c.text(ccx + 2, ccy + 22 + 2, rk, "b8", 64 if len(rk) == 1 else 54, "#9A6614", "middle")}'
          f'{c.text(ccx, ccy + 22, rk, "b8", 64 if len(rk) == 1 else 54, "#5A3A08", "middle")}'
          f'<g clip-path="url(#coinc)"><rect class="glint" x="{ccx - 30}" y="{ccy - rr}" width="26" height="{2 * rr}" fill="#fff" opacity=".45" transform="skewX(-18)"/></g></g>')
    c.add(c.text(ccx, ccy + rr + 60, "RANK", "m", 12, MUTED, "middle", extra='letter-spacing="3"'),
          c.text(ccx, ccy - rr - 14, f"top {max(1, round(d['rank_pct']))}%", "m", 12.5, BUTTER, "middle"))
    c.save("04a-stats.svg")


# --------------------------------------------------------------------------- #
#  (4b) Most used languages — tilted 3D donut
# --------------------------------------------------------------------------- #
def card_langs(d: dict):
    H = 410
    c = Card("Most Used Languages", HALF, H, d["sample"])
    c.frame("// LANGUAGES", "Most used, by bytes")
    langs = sorted(d["languages"].items(), key=lambda kv: -kv[1])
    tot = sum(v for _, v in langs) or 1
    top = langs[:5]
    other = tot - sum(v for _, v in top)
    if other / tot > .005:
        top.append(("Other", other))
    cols = [TANG, BUTTER, SAGE, BLUSH, SAND, TAUPE]
    cx, cy, R, r, tilt, depth = 190, 230, 132, 62, .55, 26
    c.css.append("@keyframes drop{0%{opacity:0;transform:translateY(-70px)}70%{transform:translateY(5px)}100%{opacity:1;transform:none}}"
                 ".drop{animation:drop .9s cubic-bezier(.3,.8,.4,1) both}"
                 "@keyframes lift{0%,55%,100%{transform:translateY(0)}68%,88%{transform:translateY(-14px)}}.lift{animation:lift 6s ease-in-out 1.6s infinite}")

    def P(a, rad, dy=0):
        return cx + rad * math.cos(a), cy + rad * tilt * math.sin(a) + dy

    def arc(a0, a1, rad, dy=0, steps=None):
        steps = steps or max(2, int(abs(a1 - a0) / .05))
        return [P(a0 + (a1 - a0) * s / steps, rad, dy) for s in range(steps + 1)]

    def poly(pts):
        return "M" + "L".join(f"{f(x)} {f(y)}" for x, y in pts) + "Z"

    a = -math.pi / 2
    slices = []
    for i, (name, v) in enumerate(top):
        sweep = 2 * math.pi * v / tot
        slices.append((name, v, a, a + sweep, cols[i % len(cols)]))
        a += sweep
    groups = []
    for i, (name, v, a0, a1, col) in enumerate(slices):
        parts = []
        # inner back wall (visible through the hole): angles where sin<0
        for lo, hi in ((math.pi, 2 * math.pi), (-math.pi, 0), (3 * math.pi, 4 * math.pi)):
            s0, s1 = max(a0, lo), min(a1, hi)
            if s1 > s0:
                parts.append(f'<path d="{poly(arc(s0, s1, r) + arc(s1, s0, r, depth))}" fill="{mix(col, "#000000", .55)}"/>')
        # outer front wall: sin>0
        for lo, hi in ((0, math.pi), (2 * math.pi, 3 * math.pi), (-2 * math.pi, -math.pi)):
            s0, s1 = max(a0, lo), min(a1, hi)
            if s1 > s0:
                parts.append(f'<path d="{poly(arc(s0, s1, R) + arc(s1, s0, R, depth))}" fill="{mix(col, "#000000", .35)}"/>')
        parts.append(f'<path d="{poly(arc(a0, a1, R) + arc(a1, a0, r))}" fill="{col}" stroke="{BG}" stroke-width="1.5"/>')
        cls = "drop" + (" lift" if i == 0 else "")
        inner = "".join(parts)
        if i == 0:
            groups.append((i, f'<g class="drop" style="animation-delay:{i * .15}s"><g class="lift">{inner}</g></g>'))
        else:
            groups.append((i, f'<g class="{cls}" style="animation-delay:{i * .15}s">{inner}</g>'))
    # painter's order: draw slices whose centre is further back first
    order = sorted(groups, key=lambda g: math.sin((slices[g[0]][2] + slices[g[0]][3]) / 2))
    c.add(f'<ellipse cx="{cx}" cy="{cy + depth + 22}" rx="{R + 10}" ry="{(R + 10) * tilt * .55}" fill="#000" opacity=".4"/>')
    c.add("".join(g for _, g in order))
    # legend
    lx, ly = 372, 128
    for i, (name, v, *_ , col) in enumerate(slices):
        y = ly + i * 40
        pct = 100 * v / tot
        c.add(f'<g class="drop" style="animation-delay:{.4 + i * .12}s"><rect x="{lx}" y="{y - 12}" width="14" height="14" rx="4" fill="{col}"/>'
              f'{c.text(lx + 24, y, fit(name, "b5", 16, 140), "b5", 16, TEXT)}{c.text(HALF - 36, y, f"{pct:.1f}%", "m", 14, MUTED, "end")}'
              f'<rect x="{lx + 24}" y="{y + 9}" width="{HALF - 36 - lx - 24}" height="4" rx="2" fill="#1C1E22"/>'
              f'<rect x="{lx + 24}" y="{y + 9}" width="{f((HALF - 36 - lx - 24) * pct / 100)}" height="4" rx="2" fill="{col}"/></g>')
    c.save("04b-languages.svg")


# --------------------------------------------------------------------------- #
#  (5) Streak
# --------------------------------------------------------------------------- #
def card_streak(d: dict):
    s = d["streak"]
    H = 300
    c = Card("Streak", W, H, d["sample"])
    c.frame()
    c.css.append("@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}.rise{animation:rise .8s ease both}"
                 "@keyframes ring{from{stroke-dashoffset:var(--c)}}.prog{animation:ring 1.8s cubic-bezier(.3,.8,.3,1) .3s both}"
                 "@keyframes flick{0%,100%{transform:scale(1,1) skewX(0)}25%{transform:scale(.94,1.08) skewX(3deg)}50%{transform:scale(1.04,.95) skewX(-2deg)}75%{transform:scale(.97,1.05) skewX(2deg)}}"
                 ".flame{animation:flick 1.3s ease-in-out infinite;transform-box:fill-box;transform-origin:50% 100%}"
                 ".flame2{animation:flick .9s ease-in-out infinite reverse;transform-box:fill-box;transform-origin:50% 100%}")
    cols = [(W / 6, "Total contributions", kfmt(s["total"]), f"{fmt_date(s['first'])} – Present", BUTTER),
            (W / 2, "Current streak", f"{s['current']}", f"{fmt_date(s['cur_start'])} – {fmt_date(s['cur_end'])}" if s["current"] else "Start one today", TANG),
            (5 * W / 6, "Longest streak", f"{s['longest']}", f"{fmt_date(s['long_start'])} – {fmt_date(s['long_end'])}", SAGE)]
    c.add(f'<path d="M{W / 3} 60v180M{2 * W / 3} 60v180" stroke="{BORDER}" stroke-width="2"/>')
    for i, (x, lab, val, rng, col) in enumerate(cols):
        if i == 1:
            cy, rr = 128, 62
            circ = 2 * math.pi * rr
            prog = min(1, s["current"] / max(1, s["longest"]))
            c.add(f'<circle cx="{f(x)}" cy="{cy}" r="{rr}" fill="none" stroke="#1F2125" stroke-width="9"/>'
                  f'<circle class="prog" cx="{f(x)}" cy="{cy}" r="{rr}" fill="none" stroke="{TANG}" stroke-width="9" stroke-linecap="round" '
                  f'stroke-dasharray="{f(circ)}" stroke-dashoffset="{f(circ * (1 - prog))}" transform="rotate(-90 {f(x)} {cy})" style="--c:{f(circ)}"/>')
            # flame on top of the ring
            fx, fy = x, cy - rr
            c.add(f'<g transform="translate({f(fx - 16)} {f(fy - 30)})"><circle cx="16" cy="26" r="20" fill="{BG}"/>'
                  f'<path class="flame" d="M16 2C19 10 28 14 28 25a12 12 0 0 1-24 0c0-6 3-9 6-12 0 4 2 6 4 7 0-6 0-12 2-18z" fill="{TANG}"/>'
                  f'<path class="flame2" d="M16 14c2 5 7 7 7 13a7 7 0 0 1-14 0c0-4 3-6 4-9 1 2 2 3 3 3z" fill="{BUTTER}"/></g>')
            c.add(f'<g class="rise" style="animation-delay:.2s">{c.text(x, cy + 17, val, "b8", 48, TEXT, "middle")}</g>'
                  f'{c.text(x, 232, lab, "b7", 19, col, "middle")}{c.text(x, 258, rng, "m", 13, MUTED, "middle")}')
        else:
            c.add(f'<g class="rise" style="animation-delay:{.1 + i * .1}s">{c.text(x, 150, val, "b8", 56, TEXT, "middle")}'
                  f'{c.text(x, 196, lab, "b7", 19, col, "middle")}{c.text(x, 222, rng, "m", 13, MUTED, "middle")}</g>')
    c.save("05-streak.svg")


# --------------------------------------------------------------------------- #
#  (6) Contribution Tetris
# --------------------------------------------------------------------------- #
def card_tetris(d: dict):
    grid, today = d["grid"], d["today"]
    H = 372
    c = Card("Contribution Tetris", W, H, d["sample"])
    c.frame("// CONTRIBUTION TETRIS", f"{d['year_total']} contributions in the last year")
    cell, gap = 15, 4
    step = cell + gap
    gx = (W - 53 * step + gap) / 2 + 18
    gy = 176
    rail_y = 92
    T = 16
    mx = max((v or 0) for col in grid for _, v in col) or 1
    drop_end = 52.0  # % of loop when the last column lands
    clear0 = 76.0
    # crane + rail
    c.add(f'<rect x="{f(gx - 30)}" y="{rail_y - 4}" width="{f(53 * step + 40)}" height="8" rx="4" fill="#24272B"/>'
          + "".join(f'<rect x="{f(gx - 26 + k * 40)}" y="{rail_y - 2}" width="18" height="4" rx="2" fill="{BUTTER}" opacity=".35"/>'
                    for k in range(int((53 * step + 30) / 40))))
    c.add(f'<path d="M{f(gx - 30)} {rail_y}v-12M{f(gx + 53 * step + 10)} {rail_y}v-12" stroke="#3A3D42" stroke-width="6" stroke-linecap="round"/>')
    col_t = [drop_end * k / 52 for k in range(53)]
    # trolley keyframes follow columns linearly, then return home
    c.css.append(
        f"@keyframes trolley{{0%{{transform:translateX(0)}}{f(drop_end)}%{{transform:translateX({f(52 * step)}px)}}"
        f"{f(clear0)}%{{transform:translateX({f(52 * step)}px)}}96%,100%{{transform:translateX(0)}}}}"
        f".trolley{{animation:trolley {T}s linear infinite both}}"
        f"@keyframes held{{0%,{f(drop_end + .5)}%{{opacity:1}}{f(drop_end + 1.5)}%,96%{{opacity:0}}100%{{opacity:1}}}}"
        f".held{{animation:held {T}s linear infinite both}}"
        f"@keyframes cable{{0%,100%{{transform:scaleY(1)}}50%{{transform:scaleY(1.12)}}}}"
        f".cable{{animation:cable {f(T / 53 * 2)}s ease-in-out infinite;transform-box:fill-box;transform-origin:50% 0}}")
    tx = gx + cell / 2
    trolley = (f'<g class="trolley" style="transform:translateX({f(52 * step)}px)">'
               f'<rect x="{f(tx - 20)}" y="{rail_y - 12}" width="40" height="18" rx="5" fill="{BUTTER}"/>'
               f'<rect x="{f(tx - 14)}" y="{rail_y - 8}" width="28" height="4" rx="2" fill="{DARK}" opacity=".35"/>'
               f'<circle cx="{f(tx - 12)}" cy="{rail_y + 7}" r="4" fill="#3A3D42"/><circle cx="{f(tx + 12)}" cy="{rail_y + 7}" r="4" fill="#3A3D42"/>'
               f'<rect class="cable" x="{f(tx - 1)}" y="{rail_y + 6}" width="2" height="30" fill="#8A8580"/>'
               f'<path d="M{f(tx - 11)} {rail_y + 36}h22M{f(tx - 11)} {rail_y + 36}v12l4 4M{f(tx + 11)} {rail_y + 36}v12l-4 4" stroke="#C9C3BB" stroke-width="2.5" fill="none" stroke-linecap="round"/>'
               f'<rect class="held" x="{f(tx - cell / 2)}" y="{rail_y + 39}" width="{cell}" height="{cell}" rx="3.5" fill="{BUTTER}"/></g>')
    # cells
    slots, blocks = [], []
    busiest = None
    for ci, col in enumerate(grid):
        t0 = col_t[ci]
        land = t0 + 1.6
        cl = clear0 + ci * .1
        c.css.append(
            f"@keyframes c{ci}{{0%,{f(t0)}%{{transform:translateY(-110px);opacity:0}}{f(t0 + .3)}%{{opacity:1}}"
            f"{f(land)}%{{transform:translateY(0);animation-timing-function:ease-out}}{f(land + .6)}%{{transform:translateY(-5px)}}"
            f"{f(land + 1.2)}%,{f(cl)}%{{transform:none;opacity:1}}{f(cl + 3)}%{{transform:scale(1.45);opacity:.9}}"
            f"{f(cl + 6)}%,100%{{transform:scale(0);opacity:0}}}}"
            f".c{ci}{{animation:c{ci} {T}s cubic-bezier(.55,0,1,.45) infinite both}}")
        for ri, (day, v) in enumerate(col):
            if v is None:
                continue
            x, y = gx + ci * step, gy + ri * step
            slots.append(f'<rect x="{f(x)}" y="{f(y)}" width="{cell}" height="{cell}" rx="3.5" fill="{HEAT[0]}"/>')
            if v > 0:
                blocks.append(f'<rect class="c{ci} fb" x="{f(x)}" y="{f(y)}" width="{cell}" height="{cell}" rx="3.5" fill="{heat(v, mx)}"/>')
                if not busiest or v > busiest[0]:
                    busiest = (v, day, x, y)
    c.add("".join(slots), "".join(blocks))
    # light sweep through squares via mask
    c.defs.append(f'<mask id="cells">{"".join(s_.replace(HEAT[0], "#fff") for s_ in slots)}</mask>'
                  '<linearGradient id="sweep" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  '<stop offset=".5" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    c.css.append(f"@keyframes sweep{{0%,{f(drop_end + 4)}%{{transform:translateX(-200px)}}{f(clear0 - 2)}%,100%{{transform:translateX({f(53 * step + 200)}px)}}}}"
                 f".sweep{{animation:sweep {T}s ease-in-out infinite both}}")
    c.add(f'<g mask="url(#cells)"><rect class="sweep" x="{f(gx - 160)}" y="{gy - 4}" width="160" height="{7 * step + 8}" fill="url(#sweep)" transform="translate(-200 0)" style="transform:translateX(-400px)"/></g>')
    c.add(trolley)
    # today pulse
    for ci, col in enumerate(grid):
        for ri, (day, v) in enumerate(col):
            if day == today:
                x, y = gx + ci * step, gy + ri * step
                c.css.append("@keyframes tp{0%,100%{opacity:.25;transform:scale(1)}50%{opacity:1;transform:scale(1.25)}}.tp{animation:tp 1.6s ease-in-out infinite}")
                c.add(f'<rect class="tp fb" x="{f(x - 2.5)}" y="{f(y - 2.5)}" width="{cell + 5}" height="{cell + 5}" rx="5" fill="none" stroke="{TEXT}" stroke-width="1.6"/>')
    # busiest tooltip
    if busiest:
        v, day, x, y = busiest
        label = f"busiest day · {day.strftime('%b %-d')} · {v} contributions"
        lw = tw(label, "m", 12) + 22
        lx, ly = gx - 6, gy + 7 * step + 12
        c.css.append(f"@keyframes tip{{0%,{f(drop_end + 3)}%{{opacity:0;transform:translateY(6px)}}{f(drop_end + 6)}%,{f(clear0 - 1)}%{{opacity:1;transform:none}}{f(clear0 + 1)}%,100%{{opacity:0}}}}"
                     f".tip{{animation:tip {T}s ease infinite both}}")
        c.add(f'<g class="tip"><rect x="{f(x - 3)}" y="{f(y - 3)}" width="{cell + 6}" height="{cell + 6}" rx="5.5" fill="none" stroke="{TEXT}" stroke-width="2"/>'
              f'<rect x="{f(lx)}" y="{f(ly)}" width="{f(lw)}" height="26" rx="8" fill="{TEXT}"/>'
              f'<rect x="{f(lx + 10)}" y="{f(ly + 8)}" width="10" height="10" rx="2.5" fill="{heat(v, mx)}"/>'
              f'{c.text(lx + 26, ly + 17.5, label, "m", 12, DARK)}</g>')
    # month + weekday labels
    seen = None
    for ci, col in enumerate(grid):
        m = col[0][0].month
        if m != seen and col[0][0].day <= 7 and ci < 51:
            c.add(c.text(gx + ci * step, gy - 10, col[0][0].strftime("%b"), "m", 11.5, MUTED))
        seen = m if col[0][0].day <= 7 else seen
    for ri, lab in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        c.add(c.text(gx - 12, gy + ri * step + 11.5, lab, "m", 11.5, MUTED, "end"))
    # legend
    lx = gx + 53 * step - gap - (6 * (cell + 4)) - 72
    ly = gy + 7 * step + 18
    leg = c.text(lx, ly + 12, "Less", "m", 11.5, MUTED)
    for k, col_ in enumerate(HEAT):
        leg += f'<rect x="{f(lx + 38 + k * (cell + 4))}" y="{ly}" width="{cell}" height="{cell}" rx="3.5" fill="{col_}"/>'
    leg += c.text(lx + 38 + 6 * (cell + 4) + 4, ly + 12, "More", "m", 11.5, MUTED)
    c.add(leg)
    c.save("06-contribution-tetris.svg")


# --------------------------------------------------------------------------- #
#  (7) Contribution activity — 3D ribbon, last 60 days
# --------------------------------------------------------------------------- #
def card_activity(d: dict):
    pts = d["last60"]
    H = 400
    c = Card("Contribution Activity", W, H, d["sample"])
    total = sum(v for _, v in pts)
    c.frame("// LAST 60 DAYS", f"Contribution activity · {total} contributions")
    mx = max(v for _, v in pts) or 1
    x0, x1, floor = 70, W - 110, 330
    dx, dy = 34, -24  # extrusion
    hmax = 190
    xs = [x0 + (x1 - x0) * i / 59 for i in range(60)]
    ys = [floor - 4 - hmax * (v / mx) for _, v in pts]
    # isometric floor grid
    grid = []
    for k in range(0, 61, 5):
        x = x0 + (x1 - x0) * k / 60
        grid.append(f'M{f(x)} {floor}l{dx} {dy}')
    for k in range(3):
        t = k / 2
        grid.append(f'M{f(x0 + dx * t)} {f(floor + dy * t)}H{f(x1 + dx * t)}')
    c.add(f'<path d="{" ".join(grid)}" stroke="#202327" stroke-width="1.2" fill="none"/>')
    for k in range(1, 4):
        yy = floor - hmax * k / 3
        c.add(f'<path d="M{x0} {f(yy)}H{x1}" stroke="#1A1C20" stroke-dasharray="3 6"/>'
              f'{c.text(x0 - 12, yy + 4, str(round(mx * k / 3)), "m", 11, MUTED, "end")}')
    c.defs.append(f'<linearGradient id="face" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{TANG}" stop-opacity=".95"/>'
                  f'<stop offset="1" stop-color="{TANG}" stop-opacity=".12"/></linearGradient>')
    c.css.append("@keyframes rib{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
                 f".rib{{animation:rib 1.6s cubic-bezier(.2,.9,.3,1) both;transform-origin:0 {floor}px}}"
                 "@keyframes tag{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}.tag{animation:tag .6s ease 1.5s both}")
    roofs = []
    for i in range(59):
        h = (pts[i][1] + pts[i + 1][1]) / 2 / mx
        col = mix(BUTTER, TANG, h)
        roofs.append(f'<path d="M{f(xs[i])} {f(ys[i])}L{f(xs[i + 1])} {f(ys[i + 1])}l{dx} {dy}L{f(xs[i] + dx)} {f(ys[i] + dy)}z" fill="{col}" stroke="{col}" stroke-width=".6"/>')
    back_edge = f'<path d="M{f(xs[-1])} {floor}l{dx} {dy}V{f(ys[-1] + dy)}L{f(xs[-1])} {f(ys[-1])}z" fill="{mix(TANG, "#000000", .45)}"/>'
    front = "M" + f"{x0} {floor}" + "".join(f"L{f(x)} {f(y)}" for x, y in zip(xs, ys)) + f"L{x1} {floor}z"
    c.add(f'<g class="rib">{back_edge}{"".join(roofs)}<path d="{front}" fill="url(#face)"/>'
          f'<path d="{"M" + "L".join(f"{f(x)} {f(y)}" for x, y in zip(xs, ys))}" fill="none" stroke="{BUTTER}" stroke-width="2"/></g>')
    # dot riding the ridge
    ridge = "M" + "L".join(f"{f(x + dx / 2)} {f(y + dy / 2)}" for x, y in zip(xs, ys))
    if not STATIC:
        c.add(f'<g class="smil-only"><circle r="7" fill="{TEXT}" stroke="{TANG}" stroke-width="3">'
              f'<animateMotion path="{ridge}" dur="9s" begin="1.6s" repeatCount="indefinite" calcMode="linear"/></circle></g>')
    # peak tag
    pi_ = max(range(60), key=lambda i: pts[i][1])
    px, py = xs[pi_] + dx / 2, ys[pi_] + dy / 2
    lab = f"peak · {pts[pi_][1]} on {pts[pi_][0].strftime('%b %-d')}"
    lw = tw(lab, "m", 12) + 20
    lx = min(max(px - lw / 2, x0), W - 40 - lw)
    c.add(f'<g class="tag"><path d="M{f(px)} {f(py - 6)}V{f(py - 26)}" stroke="{TEXT}" stroke-width="1.5"/>'
          f'<rect x="{f(lx)}" y="{f(py - 52)}" width="{f(lw)}" height="26" rx="8" fill="{TEXT}"/>'
          f'{c.text(lx + lw / 2, py - 34.5, lab, "m", 12, DARK, "middle")}</g>')
    # x labels
    for i in (0, 15, 30, 45, 59):
        c.add(c.text(xs[i], floor + 24, pts[i][0].strftime("%b %-d"), "m", 11.5, MUTED, "middle"))
    c.save("07-activity.svg")


# --------------------------------------------------------------------------- #
#  (8) Trophy cabinet
# --------------------------------------------------------------------------- #
METALS = {
    "gold": ("#FFF3C4", "#FFD45C", "#C8901E", "#7A5210", "GOLD"),
    "silver": ("#FFFFFF", "#D9D6D2", "#9C9893", "#55524E", "SILVER"),
    "bronze": ("#FFD9B8", "#E3995F", "#A65E2B", "#5C3112", "BRONZE"),
    "none": ("#5A5752", "#3D3B38", "#2C2A28", "#1C1B1A", "LOCKED"),
}


def card_trophies(d: dict):
    specs = [("Commits", d["commits"], (100, 500, 1500)), ("Stars", d["stars"], (10, 50, 250)),
             ("Pull Requests", d["prs"], (10, 50, 200)), ("Repositories", d["repos"], (5, 20, 50)),
             ("Followers", d["followers"], (10, 50, 200)), ("Issues", d["issues"], (10, 50, 200)),
             ("Years on GitHub", d["years"], (1, 3, 6))]
    rows = []
    for name, v, th in specs:
        tier = 3 if v >= th[2] else 2 if v >= th[1] else 1 if v >= th[0] else 0
        nxt = th[tier] if tier < 3 else th[2]
        prev = th[tier - 1] if tier > 0 else 0
        prog = 1 if tier == 3 else (v - prev) / max(1, nxt - prev)
        rows.append((tier, prog, name, v, nxt))
    rows.sort(key=lambda r: (-r[0], -r[1]))
    H = 440
    c = Card("Trophy Cabinet", W, H, d["sample"])
    c.frame("// TROPHY CABINET", "Auto-ranked from my GitHub activity")
    c.css.append("@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-8px)}}.float{animation:float 4s ease-in-out infinite}"
                 "@keyframes turn{0%{transform:translateX(-70px)}100%{transform:translateX(70px)}}.turn{animation:turn 3.2s linear infinite}"
                 "@keyframes shadow{0%,100%{transform:scaleX(1);opacity:.5}50%{transform:scaleX(.82);opacity:.3}}.shd{animation:shadow 4s ease-in-out infinite;transform-box:fill-box;transform-origin:center}"
                 "@keyframes fill{from{transform:scaleX(0)}to{transform:scaleX(1)}}.fillb{animation:fill 1.4s cubic-bezier(.3,.8,.3,1) .4s both;transform-box:fill-box;transform-origin:0 50%}")
    for m, (hi, mid, lo, dk, _) in METALS.items():
        c.defs.append(f'<linearGradient id="cyl_{m}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{dk}"/>'
                      f'<stop offset=".22" stop-color="{mid}"/><stop offset=".42" stop-color="{hi}"/><stop offset=".62" stop-color="{mid}"/>'
                      f'<stop offset=".88" stop-color="{lo}"/><stop offset="1" stop-color="{dk}"/></linearGradient>')
    c.defs.append('<linearGradient id="spot" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFE9C2" stop-opacity=".22"/>'
                  '<stop offset="1" stop-color="#FFE9C2" stop-opacity="0"/></linearGradient>'
                  '<linearGradient id="band" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                  '<stop offset=".5" stop-color="#fff" stop-opacity=".55"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
                  '<linearGradient id="ped" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#1B1D20"/><stop offset=".5" stop-color="#2B2E33"/><stop offset="1" stop-color="#17191B"/></linearGradient>')
    colw = (W - 80) / 7
    for i, (tier, prog, name, v, nxt) in enumerate(rows):
        metal = ["none", "bronze", "silver", "gold"][tier]
        hi, mid, lo, dk, label = METALS[metal]
        cx = 40 + colw * (i + .5)
        base = 330
        # spotlight
        c.add(f'<path d="M{f(cx - 14)} 72L{f(cx + 14)} 72L{f(cx + 70)} {base}L{f(cx - 70)} {base}z" fill="url(#spot)"/>'
              f'<ellipse cx="{f(cx)}" cy="72" rx="16" ry="4" fill="#3A3D42"/>')
        # pedestal
        c.add(f'<rect x="{f(cx - 58)}" y="{base - 6}" width="116" height="36" fill="url(#ped)"/>'
              f'<ellipse cx="{f(cx)}" cy="{base + 30}" rx="58" ry="10" fill="#141518"/>'
              f'<ellipse cx="{f(cx)}" cy="{base - 6}" rx="58" ry="10" fill="#33363B"/>'
              f'<ellipse class="shd" cx="{f(cx)}" cy="{base - 6}" rx="34" ry="5" fill="#000"/>')
        # trophy shape (centred, top at ~118)
        t = cx
        cup = (f'M{f(t - 38)} 120h76c0 40-14 64-32 70v18h12c4 0 6 3 6 6v8h-48v-8c0-3 2-6 6-6h12v-18c-18-6-32-30-32-70z')
        handles = (f'M{f(t - 37)} 130c-20 0-22 30 4 40M{f(t + 37)} 130c20 0 22 30-4 40')
        base_s = f'M{f(t - 30)} 222h60v14h-60z'
        c.defs.append(f'<clipPath id="tc{i}"><path d="{cup}"/><path d="{base_s}"/></clipPath>')
        engraved = ["–", "III", "II", "I"][tier]
        c.add(f'<g transform="translate(0 52)"><g class="float" style="animation-delay:{i * .35}s">'
              f'<path d="{handles}" fill="none" stroke="url(#cyl_{metal})" stroke-width="7" stroke-linecap="round"/>'
              f'<path d="{cup}" fill="url(#cyl_{metal})"/><path d="{base_s}" fill="url(#cyl_{metal})"/>'
              f'<ellipse cx="{f(t)}" cy="120" rx="38" ry="6" fill="{dk}"/><ellipse cx="{f(t)}" cy="119" rx="34" ry="4" fill="{lo}"/>'
              f'<g clip-path="url(#tc{i})"><rect class="turn" x="{f(t - 20)}" y="110" width="40" height="140" fill="url(#band)" style="animation-delay:{i * .4}s"/></g>'
              f'{c.text(t + 1, 166, engraved, "b8", 24, mix(hi, "#FFFFFF", .5), "middle", extra="opacity=\".55\"")}'
              f'{c.text(t, 165, engraved, "b8", 24, dk, "middle")}'
              f'</g></g>')
        c.add(c.text(cx, base + 17, label, "m", 10.5, MUTED if tier == 0 else hi, "middle", extra='letter-spacing="2"'))
        # label + progress
        c.add(c.text(cx, base + 64, name, "b7", 15, TEXT, "middle"),
              c.text(cx, base + 84, f"{kfmt(v)}" + (f" / {kfmt(nxt)}" if tier < 3 else " · maxed"), "m", 12, MUTED, "middle"),
              f'<rect x="{f(cx - 50)}" y="{base + 93}" width="100" height="5" rx="2.5" fill="#1C1E22"/>'
              f'<rect class="fillb" x="{f(cx - 50)}" y="{base + 93}" width="{f(100 * min(1, prog))}" height="5" rx="2.5" fill="{[TAUPE, "#E3995F", "#D9D6D2", BUTTER][tier]}"/>')
    c.save("08-trophies.svg")


# --------------------------------------------------------------------------- #
#  (9) Achievements — hexagon badges with original glyphs
# --------------------------------------------------------------------------- #
ACH_STYLE = {
    "pull shark": (TANG, '<path d="M-14 8c6-2 10-10 12-20 4 8 8 14 16 18-10 0-20 2-28 2z" fill="{c}"/><path d="M-16 12q16 6 32 0" stroke="{c}" stroke-width="3" fill="none" stroke-linecap="round"/>'),
    "quickdraw": (BUTTER, '<path d="M3-17L-9 3h8l-3 14L10-3H2z" fill="{c}"/>'),
    "yolo": (BLUSH, '<circle r="12" fill="none" stroke="{c}" stroke-width="3"/><path d="M-6-2a2 2 0 1 0 0 .1M6-2a2 2 0 1 0 0 .1M-6 5q6 5 12 0" stroke="{c}" stroke-width="3" fill="none" stroke-linecap="round"/>'),
    "starstruck": (BUTTER, '<path d="M0-15l4.4 9 9.9 1.4-7.2 7 1.7 9.8L0 7.6l-8.8 4.6 1.7-9.8-7.2-7 9.9-1.4z" fill="{c}"/>'),
    "pair extraordinaire": (SAGE, '<circle cx="-6" cy="-6" r="5" fill="{c}"/><circle cx="7" cy="-6" r="5" fill="{c}"/><path d="M-15 12c0-8 4-11 9-11s9 3 9 11M-2 12c0-8 4-11 9-11s9 3 9 11" fill="{c}"/>'),
    "galaxy brain": (BLUSH, '<path d="M-6 10h12M-4 15h8" stroke="{c}" stroke-width="3" stroke-linecap="round"/><path d="M0-16a11 11 0 0 0-7 19.5V7h14V3.5A11 11 0 0 0 0-16z" fill="none" stroke="{c}" stroke-width="3"/>'),
    "arctic code vault contributor": (SAGE, '<path d="M0-15v30M-13-7.5l26 15M-13 7.5l26-15" stroke="{c}" stroke-width="3" stroke-linecap="round"/>'),
    "public sponsor": (BLUSH, '<path d="M0 13S-14 4-14-5a7 7 0 0 1 14-2 7 7 0 0 1 14 2c0 9-14 18-14 18z" fill="{c}"/>'),
    "heart on your sleeve": (BLUSH, '<path d="M0 13S-14 4-14-5a7 7 0 0 1 14-2 7 7 0 0 1 14 2c0 9-14 18-14 18z" fill="{c}"/>'),
    "open sourcerer": (TANG, '<circle r="5" fill="{c}"/><circle r="13" fill="none" stroke="{c}" stroke-width="3" stroke-dasharray="6 4"/>'),
}
DEFAULT_ACH = (SAND, '<path d="M-10 0l7 7 13-14" stroke="{c}" stroke-width="4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')


def card_achievements(d: dict):
    achs = d["achievements"][:8] or [("First steps", 1)]
    H = 300
    c = Card("GitHub Achievements", W, H, d["achievements_sample"])
    c.frame("// ACHIEVEMENTS", "GitHub achievements")
    c.css.append("@keyframes spinin{0%{opacity:0;transform:rotate(-200deg) scale(.2)}70%{transform:rotate(12deg) scale(1.08)}100%{opacity:1;transform:none}}"
                 ".spinin{animation:spinin 1.1s cubic-bezier(.3,.9,.4,1) both;transform-box:fill-box;transform-origin:center}"
                 "@keyframes hflip{0%,86%{transform:scaleX(1)}91%{transform:scaleX(-1)}96%,100%{transform:scaleX(1)}}"
                 ".hflip{animation:hflip 9s ease-in-out infinite;transform-box:fill-box;transform-origin:center}")
    n = len(achs)
    gap = (W - 80) / n
    for i, (name, tier) in enumerate(achs):
        col, glyph = ACH_STYLE.get(name.lower(), DEFAULT_ACH)
        cx, cy = 40 + gap * (i + .5), 152
        R = 50
        hexp = "M" + "L".join(f"{f(R * math.cos(math.pi / 6 + k * math.pi / 3))} {f(R * math.sin(math.pi / 6 + k * math.pi / 3))}" for k in range(6)) + "Z"
        hexi = "M" + "L".join(f"{f((R - 8) * math.cos(math.pi / 6 + k * math.pi / 3))} {f((R - 8) * math.sin(math.pi / 6 + k * math.pi / 3))}" for k in range(6)) + "Z"
        chip = ""
        if tier > 1:
            chip = (f'<g transform="translate(26 -40)"><rect x="-17" y="-12" width="34" height="24" rx="12" fill="{TEXT}"/>'
                    f'{c.text(0, 5, f"x{tier}", "b8", 14, DARK, "middle")}</g>')
        c.add(f'<g transform="translate({f(cx)} {cy})"><g class="spinin" style="animation-delay:{i * .15}s">'
              f'<g class="hflip" style="animation-delay:{2 + i * 1.1}s"><path d="{hexp}" transform="translate(4 6)" fill="#000" opacity=".4"/>'
              f'<path d="{hexp}" fill="{mix(col, BG, .55)}" stroke="{col}" stroke-width="2.5"/><path d="{hexi}" fill="{mix(col, BG, .78)}"/>'
              f'<g transform="scale(1.35)">{glyph.format(c=col)}</g></g>{chip}</g></g>')
        c.add(c.text(cx, cy + 80, fit(name, "b7", 14.5, gap - 12), "b7", 14.5, TEXT, "middle"))
    c.save("09-achievements.svg")


# --------------------------------------------------------------------------- #
#  (10) Data toolkit — four solid colour cards
# --------------------------------------------------------------------------- #
def card_toolkit(d: dict):
    H = 300
    c = Card("Data Toolkit", W, H)
    c.frame("// DATA TOOLKIT", "What I analyse with")
    cols = [TANG, BLUSH, SAGE, BUTTER]
    gw = (W - 80 - 3 * 20) / 4
    c.css.append("@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-6px)}}.float{animation:float 5s ease-in-out infinite}"
                 "@keyframes shine{0%,70%{transform:translateX(-120px) skewX(-20deg)}100%{transform:translateX(420px) skewX(-20deg)}}.shine{animation:shine 5s ease-in-out infinite}"
                 "@keyframes fill{from{transform:scaleX(0)}to{transform:scaleX(1)}}.fillb{animation:fill 1.6s cubic-bezier(.3,.8,.3,1) .5s both;transform-box:fill-box;transform-origin:0 50%}")
    for i, (name, slug, sub, lvl) in enumerate(CONFIG["toolkit"][:4]):
        x, y = 40 + i * (gw + 20), 86
        hh = 182
        col = cols[i]
        c.defs.append(f'<clipPath id="k{i}"><rect x="{f(x)}" y="{y}" width="{f(gw)}" height="{hh}" rx="16"/></clipPath>')
        c.add(f'<g class="float" style="animation-delay:{i * .6}s"><g clip-path="url(#k{i})">'
              f'<rect x="{f(x)}" y="{y}" width="{f(gw)}" height="{hh}" fill="{col}"/>'
              f'{icon_svg(slug, x + gw - 46, y + 70, 150, DARK, .1)}'
              f'<rect class="shine" x="{f(x)}" y="{y - 20}" width="50" height="{hh + 40}" fill="#fff" opacity=".22"/></g>'
              f'{icon_svg(slug, x + 38, y + 38, 28, DARK)}'
              f'{c.text(x + 22, y + 96, name, "b8", 26, DARK)}'
              f'{c.text(x + 22, y + 122, fit(sub, "m", 13, gw - 40), "m", 13, DARK, extra="opacity=\".78\"")}'
              f'<rect x="{f(x + 22)}" y="{y + 146}" width="{f(gw - 44)}" height="8" rx="4" fill="{DARK}" opacity=".15"/>'
              f'<rect class="fillb" x="{f(x + 22)}" y="{y + 146}" width="{f((gw - 44) * lvl / 100)}" height="8" rx="4" fill="{DARK}"/>'
              f'{c.text(x + gw - 22, y + 38 + 5, f"{lvl}%", "m", 13, DARK, "end")}</g>')
    c.save("10-toolkit.svg")


# --------------------------------------------------------------------------- #
#  (11) Project cards — one SVG each so every card can be a real link
# --------------------------------------------------------------------------- #
def card_projects(d: dict):
    cols = [TANG, BLUSH, SAGE, BUTTER]
    for i, (name, desc, lang, chips, url) in enumerate(d["projects"][:4]):
        H = 210
        c = Card(f"Project {name}", HALF, H, d["projects_sample"])
        col = cols[i % 4]
        c.css.append("@keyframes rise{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:none}}.rise{animation:rise .7s ease both}"
                     "@keyframes shine{0%,75%{transform:translateX(-140px) skewX(-20deg)}100%{transform:translateX(780px) skewX(-20deg)}}.shine{animation:shine 6s ease-in-out infinite}")
        c.defs.append(f'<clipPath id="pc"><rect x="1" y="1" width="{HALF - 2}" height="{H - 2}" rx="18"/></clipPath>')
        repo_icon = f'<path d="M2 2.5A2.5 2.5 0 0 1 4.5 0h9.25a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5v-1.5h1.75v-2h-8a1 1 0 0 0-.71 1.71.75.75 0 0 1-1.07 1.06A2.49 2.49 0 0 1 2 11.5zm10.5-1h-8a1 1 0 0 0-1 1v6.71A2.5 2.5 0 0 1 4.5 9h8z" fill="{DARK}"/>'
        nm = fit(name, "b8", 24, HALF - 190)
        nw = tw(nm, "b8", 24)
        lines = wrap(desc, "b5", 16.5, HALF - 64)[:2]
        if len(wrap(desc, "b5", 16.5, HALF - 64)) > 2:
            lines[1] = fit(lines[1] + " …", "b5", 16.5, HALF - 64)
        body = (f'<a href="{esc(url)}" target="_blank"><g clip-path="url(#pc)"><rect width="{HALF}" height="{H}" fill="{col}"/>'
                f'<rect class="shine" x="0" y="-20" width="70" height="{H + 40}" fill="#fff" opacity=".2"/></g>'
                f'<g class="rise"><g transform="translate(30 30) scale(1.3)">{repo_icon}</g>'
                f'{c.text(62, 50, nm, "b8", 24, DARK)}'
                f'<rect x="{f(62 + nw + 12)}" y="32" width="58" height="24" rx="12" fill="none" stroke="{DARK}" stroke-opacity=".45"/>'
                f'{c.text(62 + nw + 41, 48.5, "Public", "m", 12, DARK, "middle")}'
                + "".join(c.text(32, 92 + k * 24, l_, "b5", 16.5, DARK, extra='opacity=".85"') for k, l_ in enumerate(lines)) +
                f'</g>')
        lw = tw(lang, "m", 13) + 36
        body += (f'<g class="rise" style="animation-delay:.2s"><rect x="30" y="{H - 52}" width="{f(lw)}" height="28" rx="14" fill="{DARK}"/>'
                 f'<circle cx="46" cy="{H - 38}" r="5" fill="{col}"/>{c.text(57, H - 33.5, lang, "m", 13, TEXT)}')
        x = HALF - 30
        for slug in reversed(chips[:3]):
            x -= 40
            body += (f'<rect x="{f(x)}" y="{H - 54}" width="32" height="32" rx="9" fill="#FFF8EE"/>'
                     f'{icon_svg(slug, x + 16, H - 38, 18, ui_color(icon_info(slug)[1]))}')
        body += "</g></a>"
        c.add(body)
        c.body.insert(0, "")  # frame drawn under the colour fill is hidden; draw border on top
        c.add(f'<rect x="1" y="1" width="{HALF - 2}" height="{H - 2}" rx="18" fill="none" stroke="{DARK}" stroke-opacity=".25" stroke-width="2"/>')
        if c.sample:
            lab = "SAMPLE PROJECT"
            wdt = tw(lab, "m", 10.5) + 18
            c.add(f'<g transform="translate({f(HALF - wdt - 18)} 18)"><rect width="{f(wdt)}" height="20" rx="10" fill="{DARK}" opacity=".85"/>'
                  f'{c.text(wdt / 2, 14, lab, "m", 10.5, col, "middle")}</g>')
        c.save(f"11-project-{i + 1}.svg")


# --------------------------------------------------------------------------- #
#  (12) Link buttons + footer
# --------------------------------------------------------------------------- #
def card_links(d: dict):
    out = []
    for i, (label, slug, url) in enumerate(CONFIG["links"][:7]):
        Wb, Hb = 200, 64
        c = Card(label, Wb, Hb)
        col = [TANG, BUTTER, SAGE, BLUSH, SAND, TANG, BUTTER][i]
        c.css.append("@keyframes glow{0%,100%{opacity:.35;transform:scaleX(.55)}50%{opacity:1;transform:scaleX(1)}}"
                     ".glow{animation:glow 2.6s ease-in-out infinite;transform-box:fill-box;transform-origin:center}")
        c.defs.append(f'<filter id="bl" x="-20%" y="-200%" width="140%" height="500%"><feGaussianBlur stdDeviation="3"/></filter>')
        lw = tw(label, "b7", 19)
        total = 30 + 10 + lw
        x0 = (Wb - total) / 2
        c.add(f'<rect x="1" y="1" width="{Wb - 2}" height="{Hb - 2}" rx="16" fill="{BG}" stroke="{BORDER}" stroke-width="2"/>'
              f'{icon_svg(slug, x0 + 13, Hb / 2 - 2, 24, col)}{c.text(x0 + 36, Hb / 2 + 4.5, label, "b7", 19, TEXT)}'
              f'<rect class="glow" x="{f(x0)}" y="{Hb - 12}" width="{f(total)}" height="3" rx="1.5" fill="{col}" filter="url(#bl)" style="animation-delay:{i * .3}s"/>'
              f'<rect class="glow" x="{f(x0)}" y="{Hb - 12}" width="{f(total)}" height="3" rx="1.5" fill="{col}" style="animation-delay:{i * .3}s"/>')
        fn = f"12-link-{label.lower().replace(' ', '-')}.svg"
        c.save(fn)
        out.append((label, url.format(username=d["user"]), fn))
    # footer typewriter
    msg = CONFIG["footer"]
    c = Card("Footer", W, 90)
    fs = 20
    mw = tw(msg, "m", fs)
    x0 = (W - mw) / 2
    n = len(msg)
    c.css.append(f"@keyframes type{{0%{{transform:translateX(0)}}55%,100%{{transform:translateX({f(mw)}px)}}}}"
                 f".type{{animation:type 7s steps({n},end) infinite both}}"
                 "@keyframes blink{50%{opacity:0}}.blink{animation:blink 1s steps(1) infinite}")
    c.add(c.text(x0, 54, msg, "m", fs, MUTED))
    if not STATIC:
        c.add(f'<g class="smil-only type"><rect x="{f(x0 - 2)}" y="26" width="{f(mw + 30)}" height="40" fill="{BG}"/>'
              f'<rect class="blink" x="{f(x0)}" y="34" width="11" height="24" fill="{TANG}"/></g>')
    c.add(c.text(W / 2, 80, f"cards regenerate daily · last update {d['today'].isoformat()}", "m", 11, "#5C5852", "middle"))
    c.body.insert(0, f'<rect x="1" y="1" width="{W - 2}" height="88" rx="18" fill="{BG}" stroke="{BORDER}" stroke-width="2"/>')
    c.save("13-footer.svg")
    return out


# --------------------------------------------------------------------------- #
#  README
# --------------------------------------------------------------------------- #
def write_readme(d: dict, links):
    u = d["user"]
    p = "profile/cards"
    name = d["name"]
    projects = d["projects"][:4]
    proj_md = []
    for k in range(0, len(projects), 2):
        row = "".join(f'<a href="{esc(projects[j][4])}"><img src="{p}/11-project-{j + 1}.svg" width="49%" alt="{esc(projects[j][0])}"/></a>'
                      + (" " if j == k else "") for j in range(k, min(k + 2, len(projects))))
        proj_md.append(f'<p align="center">\n  {row}\n</p>')
    btns = "\n  ".join(f'<a href="{esc(url)}"><img src="{p}/{fn}" width="13.4%" alt="{esc(lab)}"/></a>' for lab, url, fn in links)
    md = f"""<!-- Generated by profile/render.py — edit CONFIG in that file, not this README. -->
<p align="center">
  <img src="{p}/01-header.svg" width="100%" alt="{esc(name)}, {esc(CONFIG['roles'][0])}"/>
</p>
<p align="center">
  <img src="https://komarev.com/ghpvc/?username={u}&color=FF8A3D&style=flat-square&label=PROFILE+VIEWS" alt="profile views"/>
</p>

<p align="center"><img src="{p}/02-about.svg" width="100%" alt="About me"/></p>
<p align="center"><img src="{p}/03-tech-stack.svg" width="100%" alt="Tech stack: {esc(', '.join(CONFIG['skills']))}"/></p>
<p align="center">
  <img src="{p}/04a-stats.svg" width="49%" alt="GitHub stats"/> <img src="{p}/04b-languages.svg" width="49%" alt="Most used languages"/>
</p>
<p align="center"><img src="{p}/05-streak.svg" width="100%" alt="Contribution streak"/></p>
<p align="center"><img src="{p}/06-contribution-tetris.svg" width="100%" alt="Contribution calendar"/></p>
<p align="center"><img src="{p}/07-activity.svg" width="100%" alt="Contribution activity, last 60 days"/></p>
<p align="center"><img src="{p}/08-trophies.svg" width="100%" alt="Trophy cabinet"/></p>
<p align="center"><img src="{p}/09-achievements.svg" width="100%" alt="GitHub achievements"/></p>
<p align="center"><img src="{p}/10-toolkit.svg" width="100%" alt="Data toolkit"/></p>

{chr(10).join(proj_md)}

<p align="center">
  {btns}
</p>
<p align="center"><img src="{p}/13-footer.svg" width="100%" alt="{esc(CONFIG['footer'])}"/></p>
"""
    (REPO / "README.md").write_text(md, encoding="utf-8")
    print("  README.md")


def main():
    print(f"Rendering cards for {CONFIG['username']} ({'static' if STATIC else 'animated'})")
    ICONS.update(ensure_icons())
    d = load_data()
    print(f"  data: {'SAMPLE' if d['sample'] else 'live'} · avatar: {'placeholder' if d['avatar_sample'] else 'ok'}"
          f" · achievements: {'sample' if d['achievements_sample'] else len(d['achievements'])}")
    card_header(d)
    card_about(d)
    card_tech(d)
    card_stats(d)
    card_langs(d)
    card_streak(d)
    card_tetris(d)
    card_activity(d)
    card_trophies(d)
    card_achievements(d)
    card_toolkit(d)
    card_projects(d)
    links = card_links(d)
    write_readme(d, links)


if __name__ == "__main__":
    sys.exit(main())
