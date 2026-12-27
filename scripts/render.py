#!/usr/bin/env python3
"""Render the SVG cards the profile README shows, in light and dark.

    pip install fonttools
    python scripts/render.py            # everything
    python scripts/render.py --views    # refresh the profile-views pill only

The look matches the portfolio: a dot matrix sign in the pizza bolt's colours,
black, cheese and pepperoni, with Geist for text. dots.json holds the portfolio's
dot alphabet, bolt, slice and avatar. GitHub shows README images through <img>,
which can't load webfonts, so each SVG embeds a subset of the font.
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
DOTS = json.loads((ROOT / "dots.json").read_text(encoding="utf-8"))

USERNAME = "PizzaSpark"
FONT_URLS = {
    "Geist.ttf": "https://github.com/google/fonts/raw/main/ofl/geist/Geist%5Bwght%5D.ttf",
}

# Same tokens as the portfolio's index.css.
THEMES = {
    "light": dict(
        canvas="#F0F0ED", ink="#121211", muted="#32322F", subtle="#50504B",
        unlit="#C2C2BC", hot="#D91F42", outline="#121211",
    ),
    "dark": dict(
        canvas="#0D0D0C", ink="#F4F3EE", muted="#D6D5CD", subtle="#B3B2AA",
        unlit="#383835", hot="#FF4D68", outline=None,
    ),
}
# Panels with a colour of their own, the same in both themes.
CHEESE = dict(canvas="#FFCE2E", ink="#121211", muted="#2A2610", subtle="#453C15",
              unlit="#D1A41A", hot="#A3102D", outline="#121211")
INK = dict(THEMES["dark"], canvas="#121211")
PIZZA = dict(c="#F2B566", y="#FFCE2E", d="#D39A1F", r="#EE3350", k="#A81F38")

# ------------------------------------------------------------------ content

PROFILE = dict(
    location="Philippines",
    name="SEANTI",
    tagline=("Full-stack engineer building", "HR and payroll platforms, CRMs", "and mobile apps, from the", "database to Google Play."),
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
# cards are HALF wide (the README shows them at 400): two fit side by side on a computer and they stack on a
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
    """Bytes of one face: ("G", weight) for Geist."""
    if face not in _static:
        font = instancer.instantiateVariableFont(TTFont(font_file("Geist.ttf")), {"wght": face[1]})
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
    opts.drop_tables += ["meta"]
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(chars)))
    sub.subset(font)
    buf = io.BytesIO()
    font.save(buf)
    data = base64.b64encode(buf.getvalue()).decode()
    return f"@font-face{{font-family:G;font-weight:{face[1]};src:url(data:font/woff;base64,{data}) format('woff')}}"


# -------------------------------------------------------------- svg builder


def esc(s):
    return html.escape(s, quote=True)


class Svg:
    def __init__(self, w, h, theme, title):
        self.w, self.h, self.t, self.title = w, h, dict(THEMES[theme]), title
        self.dark = theme == "dark"
        self.parts, self.css, self.defs = [], [], []
        self.used = defaultdict(set)

    def add(self, *parts):
        self.parts.extend(parts)

    def c(self, key):
        return self.t.get(key, key)

    def text(self, x, y, s, size=14, weight=400, fill="ink", anchor="start",
             tracking=0.0, cls="", extra=""):
        face = ("G", weight)
        self.used[face].update(s)
        ls = f' letter-spacing="{tracking * size:.2f}"' if tracking else ""
        c = f' class="{cls}"' if cls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="G" font-size="{size}" '
                 f'font-weight="{weight}" fill="{self.c(fill)}" text-anchor="{anchor}"{ls}{c}{extra}>{esc(s)}</text>')
        return measure(face, s, size, tracking)

    def field(self, tokens):
        """Colour everything drawn from here on as one of the solid panels."""
        self.t = dict(tokens)
        self.dark = tokens is INK

    def card(self, x, y, w, h, fill="canvas", r=3, stroke=1.5):
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{self.c(fill)}" '
                 f'stroke="{self.c("ink")}" stroke-width="{stroke}"/>')

    def dot_field(self, x, y, w, h, step=11, r=1.1):
        pid = f"dots{len(self.defs)}"
        self.defs.append(
            f'<pattern id="{pid}" x="{x}" y="{y}" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
            f'<circle cx="{step / 2}" cy="{step / 2}" r="{r}" fill="{self.c("unlit")}"/></pattern>')
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="url(#{pid})"/>')

    def dots(self, cells, x, y, pitch, color, size=0.86, cls=""):
        """Round dots at (col, row) cells, as one path of zero-length strokes."""
        d = "".join(f"M{c + 0.5:g} {r + 0.5:g}h0" for c, r in cells)
        c = f' class="{cls}"' if cls else ""
        self.add(f'<path{c} transform="translate({x:.2f} {y:.2f}) scale({pitch:.4g})" d="{d}" fill="none" '
                 f'stroke="{self.c(color)}" stroke-width="{size}" stroke-linecap="round"/>')

    def pizza(self, name, x, y, pitch, cls=""):
        """The portfolio's dot matrix "bolt" or "slice", top-left at (x, y)."""
        by = defaultdict(list)
        for r, row in enumerate(DOTS[name]):
            for c, ch in enumerate(row):
                if ch != ".":
                    by[ch].append((c, r))
        self.add(f'<g class="{cls}">' if cls else "<g>")
        for ch, cells in by.items():
            color = self.t["outline"] if ch == "o" else PIZZA[ch]
            if color:
                self.dots(cells, x, y, pitch, color)
        self.add("</g>")

    def lettering(self, x, y, line, pitch, color="ink"):
        """A line in the portfolio's bold dot alphabet; returns its width."""
        cells, cx = [], 0
        for ch in line.upper():
            rows = DOTS["glyphs"].get(ch, DOTS["glyphs"][" "]).split(" ")
            for r, row in enumerate(rows):
                lit = {2 * i + k for i, bit in enumerate(row) if bit == "1" for k in (0, 1, 2)}
                cells += [(cx + c, 2 * r + k) for c in sorted(lit) for k in (0, 1)]
            cx += 2 * len(rows[0]) + 4
        self.dots(cells, x, y, pitch, color, size=1.04)
        return (cx - 3) * pitch

    def rule(self, x, y, w, color="unlit"):
        """A line made of dots."""
        self.add(f'<line x1="{x}" y1="{y}" x2="{x + w}" y2="{y}" stroke="{self.c(color)}" stroke-width="2.8" '
                 'stroke-linecap="round" stroke-dasharray="0 8"/>')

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


def hero(theme):
    """Full width, like the portfolio's first screen: the name beside the bolt."""
    p = PROFILE
    w, h = WIDTH, 500
    svg = Svg(w, h, theme, f"{p['name']}, {p['location']}. " + " ".join(p["tagline"]))
    svg.card(1, 1, w - 2, h - 2)
    svg.dot_field(8, 8, w - 16, h - 16, step=12, r=1.3)
    svg.pizza("bolt", 600, 28, 7.35)
    svg.text(35, 200, p["name"], size=152, weight=700, tracking=-0.02)
    for i, line in enumerate(p["tagline"]):
        y = 276 + i * 46
        # The dots stop short of the words, so they stay easy to read.
        lw = measure(("G", 500), line, 36, -0.015)
        svg.add(f'<rect x="38" y="{y - 36}" width="{lw + 10:.1f}" height="46" fill="{svg.c("canvas")}"/>')
        svg.text(42, y, line, size=36, weight=500, tracking=-0.015)
    svg.pizza("slice", 560, 372, 4, cls="bob")
    bob_css(svg)
    return svg


NOW_H = 372


def portrait():
    """The avatar in dots, from the portfolio's About section."""
    svg = Svg(HALF, NOW_H, "light", "Seanti's avatar, drawn in dots")
    svg.field(CHEESE)
    svg.add(f'<rect width="{HALF}" height="{NOW_H}" fill="{svg.c("canvas")}"/>')
    pitch, n = 7.9, 44
    x, y = (HALF - n * pitch) / 2, (NOW_H - n * pitch) / 2
    face = DOTS["portrait"]
    lit = {tuple(cell) for cells in face.values() for cell in cells}
    svg.dots([(c, r) for r in range(n) for c in range(n) if (c, r) not in lit], x, y, pitch, "unlit", size=0.26)
    for color, cells in face.items():
        svg.dots(cells, x, y, pitch, color, size=0.9)
    return svg


def now(theme):
    """What he is up to, on the black panel."""
    rows = PROFILE["now"]
    svg = Svg(HALF, NOW_H, theme, "Now: " + "; ".join(f"{k} {v}" for k, v in rows))
    svg.field(INK)
    svg.add(f'<rect width="{HALF}" height="{NOW_H}" fill="{svg.c("canvas")}"/>')
    svg.lettering(26, 28, "Now", 2.6)
    key_w = max(measure(("G", 400), k, 19) for k, _ in rows) + 20
    size = min(20.5, *((HALF - 48 - key_w) / measure(("G", 500), v, 1) for _, v in rows))
    for i, (k, v) in enumerate(rows):
        y = 114 + i * 46
        svg.text(26, y, k, size=19, fill="subtle")
        svg.text(26 + key_w, y, v, size=round(size, 2), weight=500)
        if i < len(rows) - 1:
            svg.rule(28, y + 17, HALF - 56)
    return svg


def bob_css(svg):
    svg.css.append(".bob{transform-box:fill-box;transform-origin:center;animation:bob 5s ease-in-out infinite}"
                   "@keyframes bob{0%,100%{transform:translateY(0) rotate(-8deg)}50%{transform:translateY(-8px) rotate(4deg)}}")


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
    """Buttons under the hero. kind: 'primary' | 'out' | 'views'."""
    size, pad, h = 16, 17, 42
    tw = measure(("G", 500), label, size)
    w = round(pad * 2 + tw + (18 if kind == "views" else 20))
    svg = Svg(w, h, theme, label)
    svg.card(1, 1, w - 2, h - 2, fill="ink" if kind == "primary" else "canvas")
    color = "canvas" if kind == "primary" else "ink"
    if kind == "views":
        svg.add(f'<circle cx="{pad + 5}" cy="{h / 2}" r="5" fill="{svg.c("hot")}"/>')
        svg.text(pad + 18, h / 2 + 5.7, label, size=size, weight=500)
    else:
        svg.text(pad, h / 2 + 5.7, label, size=size, weight=500, fill=color)
        svg.arrow(pad + tw + 15, h / 2, size=9, color=color, stroke=1.8)
    return svg


def heading(theme, lines):
    pitch = 2.25
    svg = Svg(HALF, round(len(lines) * 20 * pitch + 10), theme, " ".join(lines))
    for i, line in enumerate(lines):
        svg.lettering(2, 4 + i * 20 * pitch, line, pitch)
    return svg


def tagline_size(item):
    """20, or a little less when that keeps the tagline on one line."""
    size = 20
    while size > 18.5 and measure(("G", 500), item["tagline"], size) > HALF - 48:
        size -= 0.25
    return size if measure(("G", 500), item["tagline"], size) <= HALF - 48 else 20


def work_lines(item):
    return (wrap(("G", 500), item["tagline"], tagline_size(item), HALF - 48),
            wrap(("G", 400), ", ".join(item["tags"]), 18, HALF - 52))


def work_height(i):
    """Every card is as tall as its row needs, so neighbours line up."""
    pair = WORK[i - i % 2:i - i % 2 + 2]
    return max(152 + len(a) * 27 + len(b) * 25 for a, b in map(work_lines, pair))


def work_card(theme, i, item):
    h = work_height(i)
    tagline, tags = work_lines(item)
    svg = Svg(HALF, h, theme, f"{i + 1:02d} {item['title']}: {item['tagline']}")
    svg.card(1, 1, HALF - 2, h - 2)
    svg.lettering(24, 26, f"{i + 1:02d}", 2.1, color="hot")
    if item["link"]:
        svg.add(f'<rect x="{HALF - 58}" y="22" width="36" height="36" rx="3" fill="{svg.c("ink")}"/>')
        svg.arrow(HALF - 40, 40, size=12, color="canvas")
    size = 30
    while measure(("G", 700), item["title"], size, -0.025) > HALF - 48:
        size -= 0.5
    svg.text(23, 98, item["title"], size=size, weight=700, tracking=-0.025)
    for j, line in enumerate(tagline):
        svg.text(24, 129 + j * 27, line, size=tagline_size(item), weight=500)
    y = 129 + len(tagline) * 27
    svg.rule(26, y - 8, HALF - 52)
    for j, line in enumerate(tags):
        svg.text(24, y + 20 + j * 25, line, size=18, fill="subtle")
    return svg


def see_all(theme):
    """Fills the last slot beside the fifth card and leads to the full list."""
    h = work_height(len(WORK) - 1)
    svg = Svg(HALF, h, theme, "See every project on my portfolio")
    svg.field(CHEESE)
    svg.add(f'<rect width="{HALF}" height="{h}" rx="3" fill="{svg.c("canvas")}"/>')
    svg.lettering(24, 26, "See them", 2.5)
    svg.lettering(24, 72, "all", 2.5)
    svg.add(f'<rect x="{HALF - 58}" y="22" width="36" height="36" rx="3" fill="{svg.c("ink")}"/>')
    svg.arrow(HALF - 40, 40, size=12, color="canvas")
    svg.text(24, h - 52, "Screenshots, links and the full list,", size=20, weight=500)
    svg.text(24, h - 25, "on my portfolio.", size=20, weight=500)
    return svg


def more_row(theme, item):
    """A compact row: title, small label, tagline and an arrow."""
    h = 112
    svg = Svg(HALF, h, theme, f"{item['title']}: {item['tagline']} ({item['kind']})")
    # No panel here, so the text sits on GitHub's own page colour.
    svg.text(3, 26, item["kind"], size=17, weight=500, fill="hot")
    svg.text(2, 58, item["title"], size=25, weight=700, tracking=-0.025)
    size = 20
    while measure(("G", 400), item["tagline"], size) > HALF - 10:
        size -= 0.25
    svg.text(3, 87, item["tagline"], size=size, fill="muted")
    svg.arrow(HALF - 18, 48, size=13, stroke=2)
    svg.rule(4, h - 3, HALF - 12)
    return svg


def stack_rows(skills, x0=24, size=19):
    lines, cur, cx = [], [], x0
    for s in skills:
        cw = 29 + measure(("G", 500), s, size)
        if cur and cx + cw > HALF - 22:
            lines.append(cur)
            cur, cx = [], x0
        cur.append((s, cx))
        cx += cw + 20
    return lines + [cur]


def stack(theme, i):
    """One card per skill group; STACK is ordered so neighbours are alike in size."""
    label, skills = STACK[i]
    n = max(len(stack_rows(sk)) for _, sk in STACK[i - i % 2:i - i % 2 + 2])
    h = 84 + n * 38
    svg = Svg(HALF, h, theme, f"{label}: {', '.join(skills)}")
    svg.field(INK)
    svg.add(f'<rect width="{HALF}" height="{h}" rx="3" fill="{svg.c("canvas")}"/>')
    svg.text(24, 42, label, size=23, weight=700, tracking=-0.02)
    svg.rule(26, 60, HALF - 52)
    for j, line in enumerate(stack_rows(skills)):
        y = 78 + j * 38
        for s, cx in line:
            svg.logo(s, cx, y, 21)
            svg.text(cx + 29, y + 17, s, size=19, weight=500, fill="muted")
    return svg


def footer(theme):
    # Full width at every size, so the type is big enough to survive a phone.
    top, h = 84, 520
    svg = Svg(WIDTH, h, theme, "Let's build something. Open to roles, freelance builds and interesting problems; email is fastest.")
    svg.field(CHEESE)
    # The panel comes up out of a halftone, as it does on the portfolio.
    step, rows = 14, 6
    for r in range(rows):
        size = 0.2 + 1.25 * ((r + 1) / rows) ** 1.4
        svg.dots([(c, r) for c in range(WIDTH // step + 1)], 0, 0, step, "canvas", size=round(size, 2))
    svg.add(f'<rect y="{top - 7}" width="{WIDTH}" height="{h - top + 7}" fill="{svg.c("canvas")}"/>')
    svg.lettering(42, 122, "Let’s build", 5)
    svg.lettering(42, 212, "something.", 5)
    svg.text(42, 344, "Open to roles, freelance builds and", size=38, weight=500, tracking=-0.015)
    svg.text(42, 392, "interesting problems. Email is fastest.", size=38, weight=500, tracking=-0.015)
    svg.rule(44, 498, WIDTH - 88, color="ink")
    svg.pizza("slice", 44, 418, 3.1, cls="walk")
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
    write("portrait.svg", portrait())
    for theme in THEMES:
        write(f"hero-{theme}.svg", hero(theme))
        write(f"now-{theme}.svg", now(theme))
        write(f"btn-site-{theme}.svg", button(theme, "Portfolio", "primary"))
        write(f"btn-linkedin-{theme}.svg", button(theme, "LinkedIn", "out"))
        write(f"btn-email-{theme}.svg", button(theme, "Email", "out"))
        write(f"work-head-{theme}.svg", heading(theme, [f"{COUNT_WORD} things", "worth opening"]))
        for i, item in enumerate(WORK):
            write(f"work-{item['slug']}-{theme}.svg", work_card(theme, i, item))
        write(f"work-all-{theme}.svg", see_all(theme))
        write(f"more-head-{theme}.svg", heading(theme, ["And a few", "more"]))
        for item in MORE:
            write(f"more-{item['slug']}-{theme}.svg", more_row(theme, item))
        write(f"stack-head-{theme}.svg", heading(theme, ["What I", "build with"]))
        for i, (label, _) in enumerate(STACK):
            write(f"stack-{label.split()[0].lower()}-{theme}.svg", stack(theme, i))
        write(f"footer-{theme}.svg", footer(theme))
    render_views(read_views())


if __name__ == "__main__":
    main()
