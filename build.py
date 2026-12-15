"""Build the GitHub profile header from localized profile JSON files.

profile.json is the default locale (en); sibling files profile.<locale>.json
(e.g. profile.ru.json) are localized variants sharing layout and CSS.

Reads profile.json (+ profile.<locale>.json) + banner.css (dark) + banner-light.css (light), writes:
  assets/header-<locale>-dark.svg  - dark theme banner (graphite + periwinkle, edges fade to #0d1117)
  assets/header-<locale>-light.svg - light theme banner (edges fade to GitHub white #ffffff)
  README.md                        - default locale (en), <picture> switching both SVGs by prefers-color-scheme
  README.<locale>.md               - localized variants (e.g. README.ru.md)
  preview.html                     - local browser preview of every locale in both themes

GitHub strips <style> and style="" in Markdown, so a live HTML/CSS block cannot
be embedded directly; each SVG carries its own CSS and is rendered by GitHub as
an image. Edges are painted with a gradient to the GitHub page colour, so the
image rectangle melts into the page. Layout is data-driven: adding/removing
blocks, items, links or changing columns re-lays out the grid and recalculates
the SVG height.

Run from the profile project folder:
    python build.py
    python build.py --data profile.json --out-dir .
"""
import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from store import ProfileError, DATA_PATH, load as load_profile

ROOT = Path(__file__).resolve().parent
CSS_PATH = ROOT / "banner.css"
FONT_DIR = Path(r"C:\Windows\Fonts")
S = 2  # measurement scale: logical px -> 2x font px

W = 1000
HEADER_GY = 164
BOTTOM_MARGIN = 42
MARGIN = 56
CONTENT_W = 888
GAP = 12
MIN_TILE_H = 106

FADE_X = 64
FADE_Y = 54

THEMES = {
    "dark": {
        "css": "banner.css",
        "bg_top": "#1a1a1f",
        "bg_bottom": "#111113",
        "page": "#0d1117",
        "glow": "#5f64f4",
        "glow1": (0.13, 0.045),
        "glow2": (0.085, 0.028),
        "grid": ("#747a9c", 0.055),
    },
    "light": {
        "css": "banner-light.css",
        "bg_top": "#e9edf7",
        "bg_bottom": "#dde3f2",
        "page": "#ffffff",
        "glow": "#5f64f4",
        "glow1": (0.10, 0.03),
        "glow2": (0.06, 0.02),
        "grid": ("#7f88a6", 0.06),
    },
}

_font_cache = {}


def font(name, size, variation=None):
    key = (name, size, variation)
    if key not in _font_cache:
        path = FONT_DIR / name
        if not path.exists():
            raise ProfileError(f"font not found: {path}")
        f = ImageFont.truetype(str(path), round(size * S))
        if variation:
            try:
                f.set_variation_by_name(variation)
            except Exception:
                pass
        _font_cache[key] = f
    return _font_cache[key]


def fnum(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


def esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def link_text(url):
    return url.split("://", 1)[-1].rstrip("/")


# ------------------------------------------------------------------ text helpers
def baseline_center(d, cy, f, sample="Mg"):
    bb = d.textbbox((0, 0), sample, font=f, anchor="ls")
    return cy * S - (bb[1] + bb[3]) / 2


def baseline(d, cy, f):
    """Baseline y in logical SVG units for a text line vertically centred at cy."""
    return baseline_center(d, cy, f) / S


def width_tracked(d, s, f, tracking=1.0):
    return sum(d.textlength(ch, font=f) / S + tracking for ch in s) - tracking


def fit_note(d, note, max_w=420):
    for size in [15, 14.5, 14, 13.5, 13, 12.5, 12, 11.5, 11, 10.5, 10, 9.5, 9]:
        f = font("CascadiaMono.ttf", size, "Regular")
        if d.textlength(note, font=f) / S <= max_w:
            return f
    raise ProfileError("profile.note is too long for the header")


def wrap_items(d, items, f, sep, max_w):
    """Wrap ' · '-joined items into balanced lines; returns list of item lists."""
    def line_w(parts):
        return d.textlength(sep.join(parts), font=f) / S

    if line_w(items) <= max_w:
        return [list(items)]
    if len(items) >= 2:
        best = None
        for k in range(1, len(items)):
            left, right = items[:k], items[k:]
            if line_w(left) <= max_w and line_w(right) <= max_w:
                score = max(line_w(left), line_w(right))
                if best is None or score < best[0]:
                    best = (score, [left, right])
        if best:
            return best[1]
    lines, cur = [], []
    for item in items:
        if cur and line_w(cur + [item]) > max_w:
            lines.append(cur)
            cur = [item]
        else:
            cur.append(item)
    if cur:
        lines.append(cur)
    return lines


# ------------------------------------------------------------------ layout
def plan_layout(cfg, d):
    cols = cfg["columns"]
    tw = (CONTENT_W - GAP * (cols - 1)) / cols
    inner_w = tw - 36
    blocks = cfg["blocks"]
    contacts = cfg["contacts"]

    titles = [b["title"] for b in blocks] + ([contacts["title"]] if contacts else [])
    label_font = None
    label_style = None
    for size, tracking in [(12, 1.1), (11.5, 1.0), (11, 0.8), (10.5, 0.6), (10, 0.4)]:
        f = font("CascadiaMono.ttf", size, "SemiBold")
        if all(width_tracked(d, t.upper(), f, tracking) <= inner_w for t in titles):
            label_font, label_style = f, (size, tracking)
            break
    if label_font is None:
        bad = max(titles, key=lambda t: len(t))
        raise ProfileError(f"block title is too long for {cols} columns: {bad!r}")

    value_font = None
    for size in [17.5, 17, 16.5, 16, 15.5, 15, 14.5, 14, 13.5, 13, 12.5, 12, 11.5, 11]:
        f = font("segoeui.ttf", size)
        if all(d.textlength(item, font=f) / S <= inner_w for b in blocks for item in b["items"]):
            value_font = f
            break
    if value_font is None:
        raise ProfileError("an item is too long for one tile; shorten it or reduce columns")

    block_lines = [wrap_items(d, b["items"], value_font, " · ", inner_w) for b in blocks]

    contact_font = None
    contact_lines = []
    if contacts:
        contact_lines = [link_text(url) for url in contacts["links"]]
        for size in [15.5, 15, 14.5, 14, 13.5, 13, 12.5, 12, 11.5, 11, 10.5, 10]:
            f = font("CascadiaMono.ttf", size, "Regular")
            if all(d.textlength(t, font=f) / S <= inner_w for t in contact_lines):
                contact_font = f
                break
        if contact_font is None:
            raise ProfileError(f"contact link is too long for {cols} columns; shorten it")

    def block_needed(nlines):
        return (56 if nlines == 1 else 50 + 24 * (nlines - 1)) + 24

    def contact_needed(nlines):
        return (50 + 26 * (nlines - 1)) + 24

    row_h = max(
        [MIN_TILE_H]
        + [block_needed(len(lines)) for lines in block_lines]
        + ([contact_needed(len(contact_lines))] if contacts else [])
    )

    tiles = [{"kind": "block", "title": b["title"], "lines": lines}
             for b, lines in zip(blocks, block_lines)]
    if contacts:
        tiles.append({"kind": "contacts", "title": contacts["title"], "lines": contact_lines})

    placed = []
    for idx, tile in enumerate(tiles):
        r, c = divmod(idx, cols)
        span = cols - c if tile["kind"] == "contacts" else 1
        placed.append((tile, r, c, span))
    rows = (len(tiles) + cols - 1) // cols
    base_height = HEADER_GY + rows * row_h + (rows - 1) * GAP + BOTTOM_MARGIN
    pad_x = cfg.get("pad_x", 0)
    pad_y = cfg.get("pad_y", 0)

    return {
        "columns": cols, "tw": tw, "inner_w": inner_w, "row_h": row_h, "rows": rows,
        "base_height": base_height, "pad_x": pad_x, "pad_y": pad_y,
        "width": W + 2 * pad_x, "height": base_height + 2 * pad_y, "placed": placed,
        "label_font": label_font, "label_size": label_style[0], "label_tracking": label_style[1],
        "value_font": value_font, "value_size": value_font.size / S,
        "contact_font": contact_font, "contact_size": contact_font.size / S if contact_font else None,
    }


def fit_wordmark(d, profile, max_w=520):
    for size in range(52, 35, -1):
        f = font("bahnschrift.ttf", size, "Bold")
        if d.textlength(profile["name"] + profile["suffix"], font=f) / S <= max_w:
            return f
    raise ProfileError("profile.name + profile.suffix is too long for the header")


def fit_tagline(d, tagline, max_w=CONTENT_W):
    for size in [19, 18.5, 18, 17.5, 17, 16.5, 16, 15.5, 15, 14.5, 14, 13.5, 13, 12.5, 12]:
        f = font("segoeui.ttf", size)
        if d.textlength(tagline, font=f) / S <= max_w:
            return f
    raise ProfileError("profile.tagline is too long for the header")


# ------------------------------------------------------------------ alt / readme
def build_alt(cfg):
    prof = cfg["profile"]
    strings = cfg.get("strings", {})
    word = prof["name"] + prof["suffix"]
    parts = [f"{word} — {prof['tagline']}."]
    skill_parts = [f"{b['title']} — {', '.join(b['items'])}" for b in cfg["blocks"]]
    parts.append(f"{strings.get('skills', 'Stack and skills')}: " + "; ".join(skill_parts) + ".")
    if cfg["contacts"]:
        parts.append(f"{strings.get('contact', 'Contact')}: " +
                     ", ".join(link_text(u) for u in cfg["contacts"]["links"]) + ".")
    if prof.get("note"):
        parts.append(prof["note"])
    return " ".join(parts)


# ------------------------------------------------------------------ SVG
def render_svg(cfg, theme_name, css_text):
    theme = THEMES[theme_name]
    d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    plan = plan_layout(cfg, d)
    H = plan["base_height"]
    canvas_w, canvas_h = plan["width"], plan["height"]
    pad_x, pad_y = plan["pad_x"], plan["pad_y"]
    prof = cfg["profile"]
    alt = build_alt(cfg)

    f_word = fit_wordmark(d, prof)
    f_tag = fit_tagline(d, prof["tagline"])
    note = prof.get("note", "")
    f_note = fit_note(d, note) if note else None
    word_size = f_word.size / S
    tag_size = f_tag.size / S
    page = theme["page"]
    glow = theme["glow"]
    g1a, g1b = theme["glow1"]
    g2a, g2b = theme["glow2"]
    grid_color, grid_opacity = theme["grid"]

    out = []
    out.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{fnum(canvas_w)}" height="{fnum(canvas_h)}" '
               f'viewBox="0 0 {fnum(canvas_w)} {fnum(canvas_h)}" role="img" aria-labelledby="title desc">')
    out.append(f'<title id="title">{esc(prof["name"] + prof["suffix"])} — {esc(prof["tagline"])}</title>')
    out.append(f'<desc id="desc">{esc(alt)}</desc>')
    out.append(f'<style><![CDATA[\n{css_text}\n]]></style>')
    out.append("<defs>")
    out.append(f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
               f'<stop offset="0" stop-color="{theme["bg_top"]}"/>'
               f'<stop offset="1" stop-color="{theme["bg_bottom"]}"/></linearGradient>')
    out.append(f'<radialGradient id="glow1" cx="50%" cy="50%" r="50%">'
               f'<stop offset="0" stop-color="{glow}" stop-opacity="{g1a}"/>'
               f'<stop offset="0.5" stop-color="{glow}" stop-opacity="{g1b}"/>'
               f'<stop offset="1" stop-color="{glow}" stop-opacity="0"/></radialGradient>')
    out.append(f'<radialGradient id="glow2" cx="50%" cy="50%" r="50%">'
               f'<stop offset="0" stop-color="{glow}" stop-opacity="{g2a}"/>'
               f'<stop offset="0.5" stop-color="{glow}" stop-opacity="{g2b}"/>'
               f'<stop offset="1" stop-color="{glow}" stop-opacity="0"/></radialGradient>')
    out.append(f'<pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">'
               f'<path d="M 40 0 L 0 0 0 40" fill="none" stroke="{grid_color}" '
               f'stroke-opacity="{grid_opacity}" stroke-width="1"/></pattern>')
    out.append(f'<linearGradient id="fade-top" x1="0" y1="0" x2="0" y2="1">'
               f'<stop offset="0" stop-color="{page}"/><stop offset="1" stop-color="{page}" stop-opacity="0"/>'
               f'</linearGradient>')
    out.append(f'<linearGradient id="fade-bottom" x1="0" y1="0" x2="0" y2="1">'
               f'<stop offset="0" stop-color="{page}" stop-opacity="0"/><stop offset="1" stop-color="{page}"/>'
               f'</linearGradient>')
    out.append(f'<linearGradient id="fade-left" x1="0" y1="0" x2="1" y2="0">'
               f'<stop offset="0" stop-color="{page}"/><stop offset="1" stop-color="{page}" stop-opacity="0"/>'
               f'</linearGradient>')
    out.append(f'<linearGradient id="fade-right" x1="0" y1="0" x2="1" y2="0">'
               f'<stop offset="0" stop-color="{page}" stop-opacity="0"/><stop offset="1" stop-color="{page}"/>'
               f'</linearGradient>')
    out.append("</defs>")

    # background (full frame, including safe padding)
    out.append(f'<rect width="{fnum(canvas_w)}" height="{fnum(canvas_h)}" fill="url(#bg)"/>')
    out.append(f'<ellipse cx="{fnum(pad_x + 180)}" cy="{fnum(pad_y + 40)}" rx="320" ry="190" fill="url(#glow1)"/>')
    out.append(f'<ellipse cx="{fnum(pad_x + 850)}" cy="{fnum(pad_y + H - 50)}" rx="280" ry="180" fill="url(#glow2)"/>')
    out.append(f'<rect width="{fnum(canvas_w)}" height="{fnum(canvas_h)}" fill="url(#grid)"/>')

    # edges melt into the GitHub page colour
    fx = min(FADE_X, canvas_w / 2)
    fy = min(FADE_Y, canvas_h / 2)
    out.append(f'<rect x="0" y="0" width="{fnum(canvas_w)}" height="{fnum(fy)}" fill="url(#fade-top)"/>')
    out.append(f'<rect x="0" y="{fnum(canvas_h - fy)}" width="{fnum(canvas_w)}" height="{fnum(fy)}" fill="url(#fade-bottom)"/>')
    out.append(f'<rect x="0" y="0" width="{fnum(fx)}" height="{fnum(canvas_h)}" fill="url(#fade-left)"/>')
    out.append(f'<rect x="{fnum(canvas_w - fx)}" y="0" width="{fnum(fx)}" height="{fnum(canvas_h)}" fill="url(#fade-right)"/>')

    # corner ticks sit on the outer frame corners
    m, ln = 22, 9
    ticks = [
        f"M{m} {m} h{ln} M{m} {m} v{ln}",
        f"M{fnum(canvas_w - m)} {m} h{-ln} M{fnum(canvas_w - m)} {m} v{ln}",
        f"M{m} {fnum(canvas_h - m)} h{ln} M{m} {fnum(canvas_h - m)} v{-ln}",
        f"M{fnum(canvas_w - m)} {fnum(canvas_h - m)} h{-ln} M{fnum(canvas_w - m)} {fnum(canvas_h - m)} v{-ln}",
    ]
    out.append(f'<path class="tick" d="{" ".join(ticks)}"/>')

    # content layer shifted by the frame padding
    out.append(f'<g transform="translate({fnum(pad_x)} {fnum(pad_y)})">')

    # header
    by_word = baseline(d, 78, f_word)
    suffix = (f'<tspan class="word-accent">{esc(prof["suffix"])}</tspan>'
              if prof["suffix"] else "")
    out.append(f'<text class="word" x="{MARGIN}" y="{fnum(by_word)}" font-size="{fnum(word_size)}">'
               f'{esc(prof["name"])}{suffix}</text>')
    by_tag = baseline(d, 118, f_tag)
    out.append(f'<text class="tagline" x="{MARGIN}" y="{fnum(by_tag)}" font-size="{fnum(tag_size)}">'
               f'{esc(prof["tagline"])}</text>')
    if note:
        nw = d.textlength(note, font=f_note) / S
        right = W - MARGIN
        out.append(f'<ellipse class="dot" cx="{fnum(right - nw - 10.5)}" cy="75" rx="2.5" ry="2.5"/>')
        out.append(f'<text class="note" x="{right}" y="{fnum(baseline(d, 76, f_note))}" '
                   f'font-size="{fnum(f_note.size / S)}" text-anchor="end">{esc(note)}</text>')
    out.append(f'<line class="divider" x1="{MARGIN}" y1="146" x2="{W - MARGIN}" y2="146"/>')

    # tiles
    tw, row_h = plan["tw"], plan["row_h"]
    f_label, f_val = plan["label_font"], plan["value_font"]
    label_size, tracking = plan["label_size"], plan["label_tracking"]
    value_size = plan["value_size"]
    f_contact, contact_size = plan["contact_font"], plan["contact_size"]

    for tile, r, c, span in plan["placed"]:
        tx0 = MARGIN + c * (tw + GAP)
        tx1 = tx0 + span * tw + (span - 1) * GAP
        ty0 = HEADER_GY + r * (row_h + GAP)
        ty1 = ty0 + row_h
        w = tx1 - tx0
        by_label = baseline(d, ty0 + 18.5, f_label)
        if tile["kind"] == "contacts":
            out.append(f'<rect class="contact" x="{fnum(tx0)}" y="{fnum(ty0)}" '
                       f'width="{fnum(w)}" height="{fnum(row_h)}" rx="14"/>')
            out.append(f'<rect class="dot" x="{fnum(tx0 + 18)}" y="{fnum(ty0 + 16)}" '
                       f'width="5" height="5" rx="1.2"/>')
            out.append(f'<text class="label contact-label" x="{fnum(tx0 + 30)}" y="{fnum(by_label)}" '
                       f'font-size="{fnum(label_size)}" letter-spacing="{fnum(tracking)}">'
                       f'{esc(tile["title"].upper())}</text>')
            lines = tile["lines"]
            for i, line in enumerate(lines):
                cy = ty0 + 56 if len(lines) == 1 else ty0 + 50 + i * 26
                cls = "contact-link" if i == 0 else "contact-link contact-link-muted"
                out.append(f'<text class="{cls}" x="{fnum(tx0 + 18)}" y="{fnum(baseline(d, cy, f_contact))}" '
                           f'font-size="{fnum(contact_size)}">{esc(line)}</text>')
            continue

        out.append(f'<rect class="tile" x="{fnum(tx0)}" y="{fnum(ty0)}" '
                   f'width="{fnum(w)}" height="{fnum(row_h)}" rx="14"/>')
        out.append(f'<line class="tile-hi" x1="{fnum(tx0 + 14)}" y1="{fnum(ty0 + 1)}" '
                   f'x2="{fnum(tx1 - 14)}" y2="{fnum(ty0 + 1)}"/>')
        out.append(f'<rect class="dot" x="{fnum(tx0 + 18)}" y="{fnum(ty0 + 16)}" '
                   f'width="5" height="5" rx="1.2"/>')
        out.append(f'<text class="label" x="{fnum(tx0 + 30)}" y="{fnum(by_label)}" '
                   f'font-size="{fnum(label_size)}" letter-spacing="{fnum(tracking)}">'
                   f'{esc(tile["title"].upper())}</text>')
        by_plus = baseline(d, ty0 + 18.5, font("CascadiaMono.ttf", 17, "SemiBold"))
        out.append(f'<text class="plus" x="{fnum(tx1 - 16)}" y="{fnum(by_plus)}" '
                   f'font-size="17" text-anchor="end">+</text>')
        lines = tile["lines"]
        cys = [ty0 + 56] if len(lines) == 1 else [ty0 + 50 + i * 24 for i in range(len(lines))]
        for items, cyy in zip(lines, cys):
            spans = []
            for j, part in enumerate(items):
                spans.append(f'<tspan>{esc(part)}</tspan>')
                if j < len(items) - 1:
                    spans.append('<tspan class="sep"> · </tspan>')
            out.append(f'<text class="value" x="{fnum(tx0 + 18)}" y="{fnum(baseline(d, cyy, f_val))}" '
                       f'font-size="{fnum(value_size)}">{"".join(spans)}</text>')

    out.append("</g>")
    out.append("</svg>")
    return "\n".join(out) + "\n", plan, alt


LANGUAGE_NAMES = {"en": "English", "ru": "Русский"}


def switch_parts(locale, locales):
    """Inline HTML language links: current locale bold, others link to their README."""
    parts = []
    for loc in locales:
        name = LANGUAGE_NAMES.get(loc, loc.upper())
        if loc == locale:
            parts.append(f"<strong>{esc(name)}</strong>")
        else:
            href = "README.md" if loc == locales[0] else f"README.{loc}.md"
            parts.append(f'<a href="{href}">{esc(name)}</a>')
    return " · ".join(parts)


def render_readme(cfg, alt, locales):
    locale = cfg["locale"]
    switch = ""
    if len(locales) > 1:
        switch = f"<p align=\"center\"><sub>{switch_parts(locale, locales)}</sub></p>\n"
    return (
        "<!-- Generated by build.py from profile.json (locale files profile.<locale>.json). "
        "Edit data (or use manage.py) and run: python build.py -->\n"
        "<picture>\n"
        f"  <source media=\"(prefers-color-scheme: dark)\" srcset=\"assets/header-{locale}-dark.svg\">\n"
        f"  <source media=\"(prefers-color-scheme: light)\" srcset=\"assets/header-{locale}-light.svg\">\n"
        f"  <img alt=\"{esc(alt)}\" src=\"assets/header-{locale}-dark.svg\">\n"
        "</picture>\n" + switch
    )


def render_preview(entries):
    """entries: list of (locale, cfg, alt)."""
    title = entries[0][1]["profile"]["name"] + entries[0][1]["profile"]["suffix"]
    locales = [e[0] for e in entries]
    panels = []
    for locale, cfg, alt in entries:
        a = esc(alt)
        switch = f"<p class=\"switch\"><sub>{switch_parts(locale, locales)}</sub></p>" if len(locales) > 1 else ""
        panels.append(
            f"<div class=\"panel dark\"><div class=\"caption\">{esc(locale.upper())} · GitHub dark theme · page #0d1117</div>"
            f"<div class=\"box\"><img src=\"assets/header-{locale}-dark.svg\" alt=\"{a}\">{switch}</div></div>"
        )
        panels.append(
            f"<div class=\"panel light\"><div class=\"caption\">{esc(locale.upper())} · GitHub light theme · page #ffffff</div>"
            f"<div class=\"box\"><img src=\"assets/header-{locale}-light.svg\" alt=\"{a}\">{switch}</div></div>"
        )
    return (
        "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<title>{esc(title)} — profile header preview</title>\n"
        "<style>\n"
        "html,body{margin:0;background:#0d0d0f;font-family:'Segoe UI',Arial,sans-serif}\n"
        ".panel{padding:22px 24px 30px}\n"
        ".panel.dark{background:#0d1117;color:#8b949e}\n"
        ".panel.light{background:#ffffff;color:#57606a}\n"
        ".caption{max-width:1200px;margin:0 auto 10px;font-size:12px;letter-spacing:.08em;text-transform:uppercase}\n"
        ".box{max-width:1200px;margin:0 auto;border-radius:6px;padding:16px;box-sizing:border-box}\n"
        ".dark .box{background:#0d1117;border:1px solid #3d444d}\n"
        ".light .box{background:#ffffff;border:1px solid #d0d7de}\n"
        "img{display:block;width:100%;height:auto}\n"
        ".switch{text-align:center;margin:2px 0 0;font-size:12px}\n"
        ".switch strong{font-weight:600}\n"
        ".switch a{text-decoration:none}\n"
        ".dark .switch{color:#f0f6fc}.light .switch{color:#1f2328}\n"
        ".dark .switch a{color:#4493f8}.light .switch a{color:#0969da}\n"
        "</style>\n</head>\n<body>\n"
        + "\n".join(panels) +
        "\n</body>\n</html>\n"
    )


# ------------------------------------------------------------------ build
def profile_files(default_path):
    """Default profile.json plus sibling profile.<locale>.json files."""
    default_path = Path(default_path)
    files = [default_path]
    if default_path.name == "profile.json":
        for sibling in sorted(default_path.parent.glob("profile.*.json")):
            if sibling != default_path:
                files.append(sibling)
    return files


def _cfg_from_data(data):
    return {
        "locale": data["locale"],
        "strings": data.get("strings", {}),
        "profile": data["profile"],
        "columns": data["layout"]["columns"],
        "pad_x": data["layout"].get("pad_x", 0),
        "pad_y": data["layout"].get("pad_y", 0),
        "blocks": data["blocks"],
        "contacts": data.get("contacts"),
    }


def build(data_path=DATA_PATH, out_dir=ROOT, css_path=CSS_PATH):
    data_path = Path(data_path)
    out_dir = Path(out_dir)
    css_dark = Path(css_path).read_text(encoding="utf-8")
    css_light = Path(css_path).with_name("banner-light.css").read_text(encoding="utf-8")
    css_texts = {"dark": css_dark, "light": css_light}

    entries = []
    svgs_by_locale = {}
    default_locale = None
    default_cfg = None
    default_plan = None
    readme_path = out_dir / "README.md"
    for index, path in enumerate(profile_files(data_path)):
        data = load_profile(path)
        locale = data["locale"]
        if locale in svgs_by_locale:
            raise ProfileError(f"duplicate locale {locale!r} in {path.name}")
        cfg = _cfg_from_data(data)
        plan = None
        alt = None
        svgs = {}
        for theme_name in THEMES:
            svg_text, plan, alt = render_svg(cfg, theme_name, css_texts[theme_name])
            root = ET.fromstring(svg_text)  # self-check: valid XML
            assert root.tag.endswith("svg")
            assert root.attrib["width"] == fnum(plan["width"])
            assert root.attrib["height"] == fnum(plan["height"])
            assert plan["rows"] * plan["columns"] >= len(cfg["blocks"]) + (1 if cfg["contacts"] else 0)
            for _, r, c, span in plan["placed"]:
                assert 0 <= c and c + span <= plan["columns"]
                assert HEADER_GY + (r + 1) * plan["row_h"] + r * GAP <= plan["base_height"] - BOTTOM_MARGIN
            theme_path = out_dir / "assets" / f"header-{locale}-{theme_name}.svg"
            theme_path.parent.mkdir(parents=True, exist_ok=True)
            theme_path.write_text(svg_text, encoding="utf-8")
            svgs[theme_name] = theme_path
        svgs_by_locale[locale] = svgs
        entries.append((locale, cfg, alt))
        if index == 0:
            default_locale = locale
            default_cfg = cfg
            default_plan = plan

    locales = [e[0] for e in entries]
    for index, (locale, cfg, alt) in enumerate(entries):
        readme_text = render_readme(cfg, alt, locales)
        target = readme_path if index == 0 else out_dir / f"README.{locale}.md"
        target.write_text(readme_text, encoding="utf-8")

    preview_path = out_dir / "preview.html"
    preview_path.write_text(render_preview(entries), encoding="utf-8")
    info = {
        "svg": svgs_by_locale[default_locale]["dark"], "svgs": svgs_by_locale, "locales": locales,
        "readme": readme_path, "preview": preview_path,
        "width": default_plan["width"], "height": default_plan["height"],
        "rows": default_plan["rows"], "columns": default_plan["columns"],
        "blocks": len(default_cfg["blocks"]), "contacts": bool(default_cfg["contacts"]),
    }
    readme_names = ["README.md"] + [f"README.{entry[0]}.md" for entry in entries[1:]]
    print(f"build: {data_path.name} [{', '.join(locales)}] -> assets/header-{{locale}}-{{dark,light}}.svg "
          f"{fnum(default_plan['width'])}x{fnum(default_plan['height'])} "
          f"(content {W}x{fnum(default_plan['base_height'])}, pad {default_plan['pad_x']}/{default_plan['pad_y']}; "
          f"{len(default_cfg['blocks'])} blocks + {'contacts' if default_cfg['contacts'] else 'no contacts'}, "
          f"{default_plan['columns']} cols, {default_plan['rows']} rows); {', '.join(readme_names)}, "
          f"{preview_path.name} updated")
    return info


def main():
    ap = argparse.ArgumentParser(description="Build GitHub profile README header from profile.json")
    ap.add_argument("--data", default=str(DATA_PATH))
    ap.add_argument("--out-dir", default=str(ROOT))
    args = ap.parse_args()
    try:
        build(Path(args.data), Path(args.out_dir))
    except ProfileError as exc:
        print(f"profile error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
