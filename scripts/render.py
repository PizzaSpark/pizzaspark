#!/usr/bin/env python3
"""Render the SVG cards the profile README shows, in light and dark.

    pip install fonttools
    python scripts/render.py            # everything
    python scripts/render.py --views    # refresh the profile-views pill only

The look matches the portfolio: cream paper, 2px ink borders with hard offset
shadows, Space Grotesk, a yellow accent, and pizza. GitHub shows README images
through <img>, which can't load webfonts, so each SVG embeds a subset of the
fonts it uses as a data URI.
"""

import base64
import html
import io
import json
import pathlib
import re
import sys
import urllib.request
from collections import defaultdict

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = pathlib.Path(__file__).resolve().parent
OUT = ROOT.parent / "assets"
FONT_DIR = ROOT / ".fonts"
VIEWS = ROOT / "views.json"
LOGOS = json.loads((ROOT / "logos.json").read_text(encoding="utf-8"))

USERNAME = "PizzaSpark"
FONT_URLS = {
    "SpaceGrotesk.ttf": "https://github.com/google/fonts/raw/main/ofl/spacegrotesk/SpaceGrotesk%5Bwght%5D.ttf",
    "SpaceMono-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/spacemono/SpaceMono-Regular.ttf",
}

# Same tokens as the portfolio's index.css.
THEMES = {
    "light": dict(
        paper="#F7F5EE", grid="rgba(22,22,22,0.06)", surface="#FFFFFF",
        band="#E6E4DD", bar="#FACC00", bar_ink="#161616",
        ink="#161616", muted="rgba(22,22,22,0.72)", subtle="rgba(22,22,22,0.5)",
        line="rgba(22,22,22,0.14)", accent="#FACC00", accent_ink="#161616",
        border="#161616", shadow="#161616",
    ),
    "dark": dict(
        paper="#141412", grid="rgba(243,241,234,0.05)", surface="#1E1D1A",
        band="#22211D", bar="#2A2924", bar_ink="#F3F1EA",
        ink="#F3F1EA", muted="rgba(243,241,234,0.74)", subtle="rgba(243,241,234,0.5)",
        line="rgba(243,241,234,0.14)", accent="#FACC00", accent_ink="#161616",
        # Black shadows vanish on a dark page, so dark mode uses the accent.
        border="#F3F1EA", shadow="#FACC00",
    ),
}

# ------------------------------------------------------------------ content

PROFILE = dict(
    location="Philippines",
    name="SEANTI",
    tagline=("Full-stack engineer shipping", "HR platforms, AI-driven CRMs", "and web + mobile apps end to end."),
    # Kept in step with the portfolio (my-portfolio/src/data/portfolio.ts).
    now=[
        ("building", "HR & payroll @ Humanzlab"),
        ("stack", "React · Hono · Postgres"),
        ("mobile", "Flutter · Kotlin · KMP"),
        ("ships on", "Cloudflare · Neon"),
        ("on Play", "Songbook · Eskora · Alapaap"),
        ("into", "cosplay & idols"),
    ],
)

# Selected work and the toolbox mirror the portfolio's highlights and skill groups.
WORK = [
    dict(slug="humanzlab", title="Humanzlab HR & Payroll", tagline="Hiring, HR and payroll, all in one place",
         tags=["React", "TanStack", "Hono", "Better Auth", "Cloudflare", "Railway", "PostgreSQL", "Redis",
               "Prisma", "Kotlin", "Swift"], link=True),
    dict(slug="crm", title="CRM", tagline="A CRM that stays fast when the data gets big",
         tags=["React", "TanStack", "Hono", "Cloudflare Workers", "Neon", "Drizzle", "pgvector"], link=True),
    dict(slug="tasks", title="Realtime Task Management", tagline="One board, and everyone sees it change at once",
         tags=["React", "TanStack", "Hono", "Durable Objects", "Neon", "Drizzle", "Playwright"], link=True),
    dict(slug="songbook", title="Platinum Songbook", tagline="Find any song on your karaoke machine",
         tags=["Flutter", "Dart", "SQLite", "Cloudflare Workers"], link=True),
    dict(slug="neria", title="Neria", tagline="Download, clip and compress, in one portable app",
         tags=["Rust", "Slint", "yt-dlp", "FFmpeg", "mpv"], link=True),
]

# A few from the portfolio's "See all" list, shown as compact rows. `kind` is
# the small label on the right.
MORE = [
    dict(slug="eskora", title="Eskora", tagline="Your school week, organized", kind="Google Play"),
    dict(slug="alapaap", title="Alapaap", tagline="Philippine weather at a glance", kind="Google Play"),
    dict(slug="gphotos-freer", title="gphotos-freer", tagline="Stop Google Photos eating your storage", kind="Windows + Android"),
    dict(slug="patched-apps", title="Patched Android Apps", tagline="Patched apps that rebuild themselves", kind="Android"),
    dict(slug="osu-skin-studio", title="osu! skin studio", tagline="Mix and recolor osu! skins in the browser", kind="Web app"),
    dict(slug="anvil-order", title="Anvil Order", tagline="Cheapest anvil order for Minecraft enchants", kind="Web + mod"),
    dict(slug="villager-trade-finder", title="Villager Trade Finder", tagline="Get the trade you want from any villager", kind="Minecraft mod"),
    dict(slug="brew-planner", title="Brew Planner", tagline="Any potion, step by step at the stand", kind="Minecraft mod"),
    dict(slug="resume-builder", title="Resume Builder", tagline="ATS-friendly resumes, edited in place", kind="Web app"),
    dict(slug="pomodoro", title="Pomodoro", tagline="A full-screen timer that doesn’t drift", kind="Web app"),
]

# Two cards share a row, so groups of a similar size sit next to each other.
STACK = [
    ("Languages", ["TypeScript", "JavaScript", "Python", "C#", "Dart"]),
    ("Testing & tooling", ["Vitest", "Playwright", "Turborepo", "pnpm", "Biome"]),
    ("Frameworks", ["React", "Vite", "Tailwind CSS", "shadcn/ui", "TanStack", "Zustand", "HonoJS", "ElysiaJS", "Express",
        ".NET", "Better Auth", "Zod", "GraphQL", "discord.js"]),
    ("Cloud & DevOps", ["Cloudflare", "Cloudflare Workers", "Durable Objects", "AWS", "Azure", "Docker", "Vercel", "Railway",
        "GitHub Actions", "Git", "GitHub", "Sentry", "Resend"]),
    ("Databases", ["PostgreSQL", "Neon", "MySQL", "MongoDB", "SQLite", "Redis", "pgvector", "Prisma", "Drizzle"]),
    ("Mobile", ["Kotlin", "Swift", "Flutter", "KMP", "Jetpack Compose", "Ktor", "Expo", "React Native", "Gemini Nano"]),
]

COUNT_WORD = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"][len(WORK)]

# GitHub shows the README 846px wide on a computer and about 308px on a phone, and
# its theme script breaks max-width sources (it serves them on every screen). So
# cards are HALF wide: two fit side by side on a computer and they stack on a
# phone, where they only shrink to about three quarters. Keep body text at 17+.
HALF = 418
WIDTH = 880

# -------------------------------------------------------------------- fonts


def font_file(name):
    path = FONT_DIR / name
    if not path.exists():
        FONT_DIR.mkdir(exist_ok=True)
        urllib.request.urlretrieve(FONT_URLS[name], path)
    return path


_static = {}


def static_font(face):
    """Bytes of one face: ("G", weight) for Space Grotesk, ("M", 400) for Space Mono."""
    if face not in _static:
        family, weight = face
        if family == "G":
            font = instancer.instantiateVariableFont(TTFont(font_file("SpaceGrotesk.ttf")), {"wght": weight})
        else:
            font = TTFont(font_file("SpaceMono-Regular.ttf"))
        buf = io.BytesIO()
        font.save(buf)
        _static[face] = buf.getvalue()
    return _static[face]


_metrics = {}


def measure(face, s, size, tracking=0.0):
    """Rendered width of s in px from the font's advance widths."""
    if face not in _metrics:
        font = TTFont(io.BytesIO(static_font(face)))
        _metrics[face] = (font.getBestCmap(), font["hmtx"], font["head"].unitsPerEm)
    cmap, hmtx, upm = _metrics[face]
    units = sum(hmtx[cmap.get(ord(ch), ".notdef")][0] for ch in s)
    return units / upm * size + tracking * size * len(s)


def font_face_css(face, chars):
    font = TTFont(io.BytesIO(static_font(face)))
    opts = subset.Options()
    opts.flavor = "woff"
    opts.layout_features = ["kern"]
    opts.name_IDs = []
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(chars)))
    sub.subset(font)
    buf = io.BytesIO()
    font.save(buf)
    data = base64.b64encode(buf.getvalue()).decode()
    family = "G" if face[0] == "G" else "M"
    return f"@font-face{{font-family:{family};font-weight:{face[1]};src:url(data:font/woff;base64,{data}) format('woff')}}"


# -------------------------------------------------------------- svg builder


def esc(s):
    return html.escape(s, quote=True)


class Svg:
    def __init__(self, w, h, theme, title):
        self.w, self.h, self.t, self.title = w, h, THEMES[theme], title
        self.dark = theme == "dark"
        self.parts, self.css, self.defs = [], [], []
        self.used = defaultdict(set)

    def add(self, *parts):
        self.parts.extend(parts)

    def c(self, key):
        return self.t.get(key, key)

    def text(self, x, y, s, size=14, weight=400, mono=False, fill="ink", anchor="start",
             tracking=0.0, cls="", extra=""):
        face = ("M", 400) if mono else ("G", weight)
        self.used[face].update(s)
        family = "M" if mono else "G"
        ls = f' letter-spacing="{tracking * size:.2f}"' if tracking else ""
        c = f' class="{cls}"' if cls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" '
                 f'font-weight="{weight}" fill="{self.c(fill)}" text-anchor="{anchor}"{ls}{c}{extra}>{esc(s)}</text>')
        return measure(face, s, size, tracking)

    def card(self, x, y, w, h, fill="surface", r=14, shadow=6, stroke=2.5):
        if shadow:
            self.add(f'<rect x="{x + shadow}" y="{y + shadow}" width="{w}" height="{h}" rx="{r}" fill="{self.c("shadow")}"/>')
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{self.c(fill)}" '
                 f'stroke="{self.c("border")}" stroke-width="{stroke}"/>')

    def grid_paper(self, x, y, w, h, r=14, step=28):
        pid = f"grid{len(self.defs)}"
        cid = f"clip{len(self.defs)}"
        self.defs.append(
            f'<pattern id="{pid}" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
            f'<path d="M {step} 0 L 0 0 0 {step}" fill="none" stroke="{self.c("grid")}" stroke-width="1"/></pattern>'
            f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/></clipPath>')
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#{pid})" clip-path="url(#{cid})"/>')

    def eyebrow(self, x, y, label, line_to, size=12):
        w = self.text(x, y, label.upper(), size=size, weight=500, fill="muted", tracking=0.14)
        self.add(f'<line x1="{x + w + 12:.1f}" y1="{y - 4}" x2="{line_to}" y2="{y - 4}" '
                 f'stroke="{self.c("line")}" stroke-width="1.5"/>')

    def pizza(self, x, y, size, cls=""):
        """The portfolio's outlined slice, top-left at (x, y)."""
        s = size / 64
        ink = self.c("border")
        c = f' class="{cls}"' if cls else ""
        self.add(
            f'<g{c}><g transform="translate({x} {y}) scale({s:.3f})" stroke="{ink}" stroke-linejoin="round">'
            '<path d="M7 17 L57 17 L32 66 Z" fill="#FFD84D" stroke-width="2.5"/>'
            '<path d="M4 17 Q32 1 60 17 Q60 23 55 23 Q32 11 9 23 Q4 23 4 17 Z" fill="#E7A04B" stroke-width="2.5"/>'
            '<circle cx="24" cy="31" r="4.6" fill="#E2483D" stroke-width="2"/>'
            '<circle cx="40" cy="33" r="4" fill="#E2483D" stroke-width="2"/>'
            '<circle cx="32" cy="47" r="3.6" fill="#E2483D" stroke-width="2"/>'
            '<path d="M44 23 q4 -1 5 3 q-4 1 -5 -3 Z" fill="#3F9A4B" stroke-width="1.5"/>'
            '</g></g>')

    def arrow(self, cx, cy, size=12, color="ink", diagonal=True, stroke=2):
        """A drawn arrow (→ or ↗), so it doesn't depend on font glyphs."""
        h = size / 2
        col = self.c(color)
        if diagonal:
            d = f"M{cx - h} {cy + h} L{cx + h} {cy - h} M{cx - h * 0.3} {cy - h} L{cx + h} {cy - h} L{cx + h} {cy + h * 0.3}"
        else:
            d = f"M{cx - h} {cy} L{cx + h} {cy} M{cx + h * 0.2} {cy - h * 0.75} L{cx + h} {cy} L{cx + h * 0.2} {cy + h * 0.75}"
        self.add(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{stroke}" '
                 'stroke-linecap="round" stroke-linejoin="round"/>')

    def logo(self, name, x, y, size=16):
        logo = LOGOS.get(name)
        if logo and self.dark and name in DIM_ON_DARK:
            logo = {k: re.sub(r"#[0-9a-fA-F]{6}\b", lambda m: lighten(m[0]), v) if isinstance(v, str) else v
                    for k, v in logo.items()}
        s = size / 24
        if not logo:
            self.text(x + size / 2, y + size * 0.75, name[0], size=size * 0.8, weight=700, anchor="middle")
            return
        if logo["kind"] == "path":
            fill = logo["hex"]
            if luminance(fill) < 0.2 or luminance(fill) > 0.85:
                fill = self.c("ink")
            self.add(f'<path transform="translate({x} {y}) scale({s:.4f})" d="{logo["d"]}" fill="{fill}"/>')
        elif logo["kind"] == "svg":
            # A full multi-colour mark with its own viewBox.
            self.add(f'<g transform="translate({x} {y}) scale({size / logo["viewBox"]:.4f})">{logo["inner"]}</g>')
        else:
            self.add(f'<g transform="translate({x} {y}) scale({s:.4f})" fill="none" stroke="{logo["hex"]}" '
                     f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{logo["inner"]}</g>')

    def render(self):
        fonts = "".join(font_face_css(face, chars) for face, chars in sorted(self.used.items()))
        css = fonts + "".join(self.css) + "@media (prefers-reduced-motion: reduce){*{animation:none!important}}"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
                f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{esc(self.title)}">'
                f'<title>{esc(self.title)}</title><style>{css}</style><defs>{"".join(self.defs)}</defs>'
                + "".join(self.parts) + "</svg>")


# Brand marks too dark to see on the dark theme's chips; drawn lighter there.
DIM_ON_DARK = {"C#", ".NET", "Prisma", "Sentry", "MySQL", "PostgreSQL", "pgvector", "Flutter"}


def lighten(hex_color, amount=0.55):
    """Mix a dark colour towards white; light colours stay as they are."""
    if luminance(hex_color) > 0.5:
        return hex_color
    n = int(hex_color.lstrip("#"), 16)
    return "#" + "".join(f"{round(v + (255 - v) * amount):02X}" for v in ((n >> 16) & 255, (n >> 8) & 255, n & 255))


def luminance(hex_color):
    n = int(hex_color.lstrip("#"), 16)
    r, g, b = (n >> 16) & 255, (n >> 8) & 255, n & 255
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


# ------------------------------------------------------------------- cards


HERO_H = 324


def hero(theme):
    p = PROFILE
    svg = Svg(HALF, HERO_H + 10, theme, f"{p['name']}, {p['location']}. " + " ".join(p["tagline"]))
    svg.card(4, 4, HALF - 14, HERO_H, fill="paper", shadow=6)
    svg.grid_paper(4, 4, HALF - 14, HERO_H)
    x = 26
    svg.eyebrow(x, 50, p["location"], 290, size=17)
    svg.text(x - 4, 156, p["name"], size=98, weight=700, tracking=-0.045)
    y, size = 214, 20.5
    svg.text(x, y, p["tagline"][0], size=size, weight=500)
    w = measure(("G", 700), p["tagline"][1], size)
    svg.add(f'<rect x="{x}" y="{y + 36}" width="{w:.1f}" height="5" rx="1" fill="{svg.c("accent")}" class="mark"/>')
    svg.text(x, y + 32, p["tagline"][1], size=size, weight=700)
    svg.text(x, y + 64, p["tagline"][2], size=size, weight=500)
    mark_css(svg)
    svg.pizza(HALF - 88, 18, 60, cls="bob")
    bob_css(svg)
    return svg


def now(theme):
    """The now.txt terminal window, the hero's other half."""
    svg = Svg(HALF, HERO_H + 10, theme, "now.txt: " + "; ".join(f"{k} {v}" for k, v in PROFILE["now"]))
    now_window(svg, 4, 4, HALF - 14, HERO_H)
    return svg


def now_window(svg, wx, wy, ww, wh, bar=44, size=18):
    rows = PROFILE["now"]
    # One size for every row: the biggest that keeps the longest value inside.
    longest_k = max(measure(("M", 400), k, 1) for k, _ in rows)
    longest_v = max(measure(("M", 400), v, 1) for _, v in rows)
    size = min(size, (ww - 22 - 14 - 16) / (longest_k + longest_v))
    key_w = max(measure(("M", 400), k, size) for k, _ in rows) + 14
    svg.card(wx, wy, ww, wh, fill="surface", shadow=6, r=14)
    svg.add(f'<path d="M{wx + 14} {wy + 1.25} H{wx + ww - 14} A12.75 12.75 0 0 1 {wx + ww - 1.25} {wy + 14} V{wy + bar} '
            f'H{wx + 1.25} V{wy + 14} A12.75 12.75 0 0 1 {wx + 14} {wy + 1.25} Z" fill="{svg.c("bar")}"/>')
    svg.add(f'<path d="M{wx} {wy + bar} H{wx + ww}" stroke="{svg.c("border")}" stroke-width="2.5"/>')
    for i in range(3):
        svg.add(f'<circle cx="{wx + 24 + i * 19}" cy="{wy + bar / 2}" r="5.5" fill="none" stroke="{svg.c("bar_ink")}" stroke-width="2"/>')
    svg.text(wx + 90, wy + bar / 2 + 5, "now.txt", size=17, mono=True, fill="bar_ink")
    y, step = wy + bar + 40, 37
    for k, v in rows:
        svg.text(wx + 22, y, k, size=round(size, 2), mono=True, fill="muted")
        svg.text(wx + 22 + key_w, y, v, size=round(size, 2), mono=True)
        y += step
    svg.add(f'<rect x="{wx + 22}" y="{y - 14}" width="9" height="17" fill="{svg.c("ink")}" class="caret"/>')
    svg.css.append(".caret{animation:blink 1.1s steps(1) infinite}@keyframes blink{50%{opacity:0}}")


def bob_css(svg):
    svg.css.append(".bob{transform-box:fill-box;transform-origin:center;animation:bob 5s ease-in-out infinite}"
                   "@keyframes bob{0%,100%{transform:translateY(0) rotate(-8deg)}50%{transform:translateY(-8px) rotate(4deg)}}")


def mark_css(svg):
    svg.css.append(".mark{transform-box:fill-box;transform-origin:left;animation:mark 1.2s cubic-bezier(.16,1,.3,1) .3s both}"
                   "@keyframes mark{from{transform:scaleX(0)}to{transform:scaleX(1)}}")


def wrap(face, s, size, max_w, tracking=0.0, sep=" "):
    """Greedy line wrap by measured width."""
    lines, cur = [], ""
    for word in s.split(sep):
        trial = f"{cur}{sep}{word}" if cur else word
        if cur and measure(face, trial, size, tracking) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur]


def button(theme, label, kind):
    """Pill buttons under the hero. kind: 'primary' | 'out' | 'views'."""
    size = 15
    tw = measure(("G", 500), label, size)
    pad = 18
    if kind == "primary":
        w = pad + tw + 10 + 28 + 6
    elif kind == "out":
        w = pad + tw + 8 + 12 + pad
    else:
        w = pad + 10 + 8 + tw + pad
    w, h = round(w), 40
    svg = Svg(w + 5, h + 5, theme, label)
    svg.card(1.5, 1.5, w - 3, h - 3, fill="surface", r=(h - 3) / 2, shadow=3, stroke=2)
    if kind == "views":
        svg.add(f'<circle cx="{pad + 5}" cy="{h / 2}" r="5" fill="{svg.c("accent")}" stroke="{svg.c("border")}" stroke-width="1.5"/>')
        svg.text(pad + 18, h / 2 + 5.5, label, size=size, weight=500)
    else:
        svg.text(pad, h / 2 + 5.5, label, size=size, weight=500)
        if kind == "primary":
            cx = pad + tw + 10 + 14
            svg.add(f'<circle cx="{cx}" cy="{h / 2}" r="14" fill="{svg.c("accent")}"/>')
            svg.arrow(cx, h / 2, size=11, color="accent_ink", diagonal=False)
        else:
            svg.arrow(pad + tw + 8 + 6, h / 2, size=9, diagonal=True, stroke=1.8)
    return svg


def heading(theme, eyebrow, title):
    svg = Svg(HALF, 92, theme, f"{eyebrow}: {title}")
    svg.eyebrow(4, 26, eyebrow, 320, size=17)
    svg.text(2, 70, title, size=30, weight=700, tracking=-0.02)
    return svg


def tagline_size(item):
    """20, or a little less when that keeps the tagline on one line."""
    size = 20
    while size > 18.5 and measure(("G", 400), item["tagline"], size) > HALF - 54:
        size -= 0.25
    return size if measure(("G", 400), item["tagline"], size) <= HALF - 54 else 20


def work_lines(item):
    return (wrap(("G", 400), item["tagline"], tagline_size(item), HALF - 54),
            wrap(("M", 400), " · ".join(item["tags"]), 16.5, HALF - 54, sep=" · "))


def work_card(theme, i, item):
    # Every card is as tall as its row needs, so neighbours line up.
    pair = WORK[i - i % 2:i - i % 2 + 2]
    h = max(118 + len(a) * 26 + 14 + len(b) * 25 + 12 for a, b in map(work_lines, pair))
    tagline, tags = work_lines(item)
    svg = Svg(HALF, h + 10, theme, f"{i + 1:02d} {item['title']}: {item['tagline']}")
    svg.card(4, 4, HALF - 14, h, fill="surface", shadow=5)
    num = f"{i + 1:02d}"
    svg.add(f'<text x="24" y="58" font-family="G" font-size="40" font-weight="700" fill="none" '
            f'stroke="{svg.c("ink")}" stroke-width="1.4" letter-spacing="-1.5">{num}</text>')
    svg.used[("G", 700)].update(num)
    if item["link"]:
        svg.add(f'<circle cx="{HALF - 48}" cy="44" r="18" fill="{svg.c("accent")}" stroke="{svg.c("border")}" stroke-width="2"/>')
        svg.arrow(HALF - 48, 44, size=12, color="accent_ink")
    size = 29
    while measure(("G", 700), item["title"], size, -0.02) > HALF - 56:
        size -= 0.5
    svg.text(24, 98, item["title"], size=size, weight=700, tracking=-0.02)
    for j, line in enumerate(tagline):
        svg.text(24, 128 + j * 26, line, size=tagline_size(item), fill="muted")
    for j, line in enumerate(tags):
        svg.text(24, 118 + len(tagline) * 26 + 24 + j * 25, line, size=16.5, mono=True, fill="muted")
    return svg


def see_all(theme):
    """Fills the last slot beside the fifth card and leads to the full list."""
    tagline, tags = work_lines(WORK[-1])
    h = 118 + len(tagline) * 26 + 14 + len(tags) * 25 + 12
    svg = Svg(HALF, h + 10, theme, "See every project on my portfolio")
    svg.card(4, 4, HALF - 14, h, fill="accent", shadow=5)
    svg.arrow(HALF - 48, 44, size=20, color="accent_ink", stroke=3)
    svg.text(24, 98, "See every project", size=30, weight=700, tracking=-0.02, fill="accent_ink")
    svg.text(24, 130, "Screenshots, links and the full list,", size=20, fill="accent_ink")
    svg.text(24, 157, "on my portfolio.", size=20, fill="accent_ink")
    return svg


def more_row(theme, item):
    """A compact card: title, small label, tagline and an arrow."""
    h = 116
    svg = Svg(HALF, h, theme, f"{item['title']}: {item['tagline']} ({item['kind']})")
    svg.text(4, 28, item["kind"], size=17, mono=True, fill="muted")
    svg.text(3, 61, item["title"], size=25, weight=700, tracking=-0.02)
    size = 20
    while measure(("G", 400), item["tagline"], size) > HALF - 8:
        size -= 0.25
    svg.text(4, 91, item["tagline"], size=size, fill="muted")
    svg.arrow(HALF - 22, 46, size=13, stroke=2.2)
    svg.add(f'<line x1="2" y1="{h - 2}" x2="{HALF - 6}" y2="{h - 2}" stroke="{svg.c("line")}" stroke-width="1.5"/>')
    return svg


def stack_rows(skills, x0=24, size=18.5):
    lines, cur, cx = [], [], x0
    for s in skills:
        cw = 10 + 20 + 8 + measure(("G", 500), s, size) + 12
        if cur and cx + cw > HALF - 26:
            lines.append(cur)
            cur, cx = [], x0
        cur.append((s, cx, cw))
        cx += cw + 9
    return lines + [cur]


def stack(theme, i):
    """One card per skill group; STACK is ordered so neighbours are alike in size."""
    label, skills = STACK[i]
    n = max(len(stack_rows(sk)) for _, sk in STACK[i - i % 2:i - i % 2 + 2])
    h = 66 + n * 47 + 12
    svg = Svg(HALF, h + 10, theme, f"{label}: {', '.join(skills)}")
    svg.card(4, 4, HALF - 14, h, fill="paper", shadow=5)
    svg.grid_paper(4, 4, HALF - 14, h)
    svg.text(24, 44, label, size=22, weight=700, tracking=-0.02)
    for j, line in enumerate(stack_rows(skills)):
        y = 64 + j * 47
        for s, cx, cw in line:
            svg.card(cx, y, cw, 36, fill="surface", r=8, shadow=2, stroke=1.6)
            svg.logo(s, cx + 10, y + 8, 20)
            svg.text(cx + 38, y + 24.5, s, size=18.5, weight=500)
    return svg


def footer(theme):
    # Full width at every size, so the type is big enough to survive a phone.
    h = 330
    svg = Svg(WIDTH, h + 10, theme, "Let's build something. Open to roles, freelance builds and interesting problems; email is fastest.")
    svg.card(4, 4, WIDTH - 14, h, fill="band", shadow=6)
    svg.add(f'<circle cx="80" cy="40" r="180" fill="{svg.c("accent")}" opacity="0.18" clip-path="url(#fclip)"/>')
    svg.defs.append(f'<clipPath id="fclip"><rect x="4" y="4" width="{WIDTH - 14}" height="{h}" rx="14"/></clipPath>')
    svg.text(42, 100, "Let’s build something.", size=74, weight=700, tracking=-0.035)
    svg.text(46, 162, "Open to roles, freelance builds and", size=38, fill="muted")
    svg.text(46, 210, "interesting problems. Email is fastest.", size=38, fill="muted")
    svg.add(f'<line x1="44" y1="304" x2="{WIDTH - 50}" y2="304" stroke="{svg.c("subtle")}" stroke-width="2" stroke-dasharray="4 6"/>')
    svg.pizza(44, 240, 58, cls="walk")
    svg.css.append(
        # The slice trots to the far end, turns around and trots back.
        ".walk{transform-box:fill-box;transform-origin:center;animation:walk 14s linear infinite}"
        "@keyframes walk{0%{transform:translateX(0)}45%{transform:translateX(728px)}"
        "50%{transform:translateX(728px) scaleX(-1)}95%{transform:translateX(0) scaleX(-1)}100%{transform:translateX(0)}}")
    return svg


# ------------------------------------------------------------------- views


def read_views():
    """The stored count label, e.g. "1.6K" (older files hold a plain int)."""
    try:
        views = json.loads(VIEWS.read_text())["views"]
    except (FileNotFoundError, KeyError, ValueError):
        return "0"
    return f"{views:,}" if isinstance(views, int) else str(views)


def fetch_views():
    """Current count from komarev (the invisible counter image in the README).

    komarev abbreviates large counts ("1.6K") even with abbreviated=false, and
    only sends the rounded figure, so the label is kept as komarev prints it.
    """
    url = f"https://komarev.com/ghpvc/?username={USERNAME}&abbreviated=false"
    req = urllib.request.Request(url, headers={"User-Agent": "profile-readme-render"})
    svg = urllib.request.urlopen(req, timeout=20).read().decode()
    labels = re.findall(r">\s*(\d[\d,.]*[KMB]?)\s*<", svg)
    return labels[-1] if labels else read_views()


# -------------------------------------------------------------------- main


def write(name, svg):
    OUT.mkdir(exist_ok=True)
    (OUT / name).write_text(svg.render(), encoding="utf-8")


def render_views(views):
    for theme in THEMES:
        write(f"btn-views-{theme}.svg", button(theme, f"{views} profile views", "views"))


def main():
    if "--views" in sys.argv:
        views = fetch_views()
        # Font subsetting isn't byte-stable, so redrawing an unchanged count
        # would still produce a commit.
        if views == read_views() and all((OUT / f"btn-views-{t}.svg").exists() for t in THEMES):
            print(f"views unchanged ({views})")
            return
        VIEWS.write_text(json.dumps({"views": views}, indent=2) + "\n")
        render_views(views)
        return
    for theme in THEMES:
        write(f"hero-{theme}.svg", hero(theme))
        write(f"now-{theme}.svg", now(theme))
        write(f"btn-site-{theme}.svg", button(theme, "Portfolio", "primary"))
        write(f"btn-linkedin-{theme}.svg", button(theme, "LinkedIn", "out"))
        write(f"btn-email-{theme}.svg", button(theme, "Email", "out"))
        write(f"work-head-{theme}.svg", heading(theme, "Selected work", f"{COUNT_WORD.capitalize()} things worth opening"))
        for i, item in enumerate(WORK):
            write(f"work-{item['slug']}-{theme}.svg", work_card(theme, i, item))
        write(f"work-all-{theme}.svg", see_all(theme))
        write(f"more-head-{theme}.svg", heading(theme, "More projects", "And a few more"))
        for item in MORE:
            write(f"more-{item['slug']}-{theme}.svg", more_row(theme, item))
        write(f"stack-head-{theme}.svg", heading(theme, "Toolbox", "What I build with"))
        for i, (label, _) in enumerate(STACK):
            write(f"stack-{label.split()[0].lower()}-{theme}.svg", stack(theme, i))
        write(f"footer-{theme}.svg", footer(theme))
    render_views(read_views())


if __name__ == "__main__":
    main()
