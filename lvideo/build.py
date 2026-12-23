"""Build a lesson video from a scenes.json: slides and code, AI narration, captions, and an evaluation report.

Usage: python -m lvideo.build examples/13-theme-template [--voice af_heart]
Output goes to <example>/out/: video.mp4, captions.srt, captions.vtt, transcript.md, thumbnail.png, thumbnail-text.md, eval.md, and the scene images and audio.
With --thumbnail-only it renders only thumbnail.png, without narration.
"""
import argparse, base64, html, json, os, re, shutil, subprocess, sys
from pathlib import Path

import numpy as np
import soundfile as sf
from pygments import highlight as pyg_highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_for_filename

W, H, FPS, SR = 1920, 1080, 30, 24000
PAD = 0.6  # seconds of silence after each scene
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"

ASSETS = Path(__file__).resolve().parent.parent / "assets"

# Learn WordPress lesson video style, taken from the Training team's title card template
# (docs.google.com/presentation/d/1MO3waL9tX8DSroif5SD6EtTnlMmv9k6TvqTxXxXa9Wo) and the published
# Beginner WordPress Developer lessons: title card and text slides on blue with a white serif
# (EB Garamond), the W logo and "Learn.WordPress.org" at the bottom. Code is shown in a light
# editor window, as the handbook's Video best practices ask.
BLUE, WHITE, INK, MUTED, HL_BG = "#2334ad", "#ffffff", "#1e1e1e", "#50575e", "#e5f3fa"
# Text/background pairs that must reach WCAG 2.x AA (4.5:1). Checked in the evaluation.
CONTRAST_PAIRS = {"white text on blue slides": (WHITE, BLUE), "code text on white editor": (INK, WHITE),
                  "file label on white": (MUTED, WHITE), "code text on highlighted line": (INK, HL_BG),
                  "draft marker on blue": ("#c9d0f0", BLUE), "draft marker on white": ("#6c7781", WHITE)}


def _font_face(family, filename, fmt):
    f = ASSETS / filename
    return f'@font-face{{font-family:"{family}";src:url("{f.as_uri()}") format("{fmt}");font-weight:100 900}}' if f.exists() else ""


CSS = """
%s%s
*{box-sizing:border-box}html,body{margin:0;width:%dpx;height:%dpx;overflow:hidden}
body{font-family:"EB Garamond",Garamond,Georgia,serif;background:BLUE;color:#fff}
body.codepage{background:#f0f0f1;font-family:Inter,"Helvetica Neue",Arial,sans-serif;color:INK}
.slide{position:relative;width:100%%;height:100%%;padding:110px 190px 190px}
.center{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.kicker{position:absolute;top:70px;left:0;right:0;text-align:center;font-size:58px}
h1{font-size:118px;font-weight:400;margin:0;line-height:1.12}
h2{font-size:84px;font-weight:400;margin:0 0 60px;line-height:1.15}
ul{margin:0;padding-left:60px;font-size:60px;line-height:1.55}li{padding-left:24px;margin-bottom:12px}
.brand{position:absolute;left:0;right:0;bottom:70px;display:flex;justify-content:center;align-items:center;gap:26px;font-size:62px}
.brand img{width:96px;height:96px;filter:brightness(0) invert(1)}
.panel{background:#fff;color:INK;border-radius:18px;padding:40px 64px;display:inline-block}
.tree{font:52px/1.6 Menlo,monospace}
.chain{display:flex;align-items:center;flex-wrap:wrap;gap:30px}
.box{background:#fff;color:INK;border-radius:16px;padding:26px 38px;font:42px Menlo,monospace}
.box.first{outline:6px solid #9fb0ff}.arrow{font-size:64px}
.window{position:absolute;inset:40px 70px 70px;background:#fff;border:1px solid #c3c4c7;border-radius:14px;overflow:hidden;box-shadow:0 6px 30px rgba(0,0,0,.12)}
.titlebar{height:58px;background:#f3f3f3;border-bottom:1px solid #dcdcde;display:flex;align-items:flex-end;padding-left:26px;gap:12px}
.dots{display:flex;gap:12px;align-self:center;margin-right:26px}.dots i{width:18px;height:18px;border-radius:50%%;background:#c3c4c7;display:block}
.tab{background:#fff;border:1px solid #dcdcde;border-bottom:none;border-radius:8px 8px 0 0;padding:10px 26px;font-size:26px;color:INK}
.editor{padding:22px 0}
pre{margin:0;font:30px/1.4 Menlo,monospace;color:INK}
pre .ln{display:inline-block;width:2.4em;color:#6c7781;text-align:right;margin-right:1.2em}
pre .line{display:block;padding:0 14px;border-left:8px solid transparent}
pre.focus .line{opacity:.4}pre.focus .line.hl{opacity:1;background:HL_BG;border-left-color:#0073aa}
.foot{position:absolute;right:40px;top:14px;font:22px Inter,sans-serif;color:#c9d0f0}
.codepage .foot{top:auto;bottom:22px;right:80px;color:#6c7781}
""".replace("BLUE", BLUE).replace("INK", INK).replace("HL_BG", HL_BG) % (
    _font_face("EB Garamond", "EBGaramond.ttf", "truetype"), _font_face("Inter", "Inter-latin.woff2", "woff2"), W, H)


def parse_lines(spec):
    lines = set()
    for item in spec or []:
        a, _, b = str(item).partition("-")
        lines.update(range(int(a), int(b or a) + 1))
    return lines


def code_html(path, hl):
    src = path.read_text()
    lexer = get_lexer_for_filename(path.name, startinline=True)
    body = pyg_highlight(src, lexer, HtmlFormatter(nowrap=True, style="vs"))
    out = []
    for n, line in enumerate(body.split("\n")[: len(src.rstrip("\n").split("\n"))], 1):
        cls = "line hl" if n in hl else "line"
        out.append(f'<span class="{cls}"><span class="ln">{n}</span>{line or " "}</span>')
    style = HtmlFormatter(style="vs").get_style_defs("pre")
    return style, f'<pre class="{"focus" if hl else ""}">{"".join(out)}</pre>'


def brand():
    logo_file = ASSETS / "WordPress-logotype-wmark.png"
    logo = f'<img src="{logo_file.as_uri()}" alt="">' if logo_file.exists() else ""
    return f'<div class="brand">{logo}<span>Learn.WordPress.org</span></div>'


def scene_html(scene, base, footer):
    extra_css, inner, body_cls = "", "", ""
    t, esc = scene["type"], html.escape
    kicker = f'<div class="kicker">{esc(scene["kicker"])}</div>' if scene.get("kicker") else ""
    if t in ("intro", "title", "divider"):
        # Title card (intro) and section cards share the Training team's title card layout.
        inner = f'<div class="slide center">{kicker}<h1>{esc(scene["heading"])}</h1>{brand()}</div>'
    elif t == "bullets":
        items = "".join(f"<li>{esc(i)}</li>" for i in scene["items"])
        inner = f'<div class="slide"><h2>{esc(scene["heading"])}</h2><ul>{items}</ul>{brand()}</div>'
    elif t == "code":
        body_cls = "codepage"
        extra_css, pre = code_html(base / scene["file"], parse_lines(scene.get("highlight")))
        inner = (f'<div class="window"><div class="titlebar"><span class="dots"><i></i><i></i><i></i></span>'
                 f'<span class="tab">{esc(scene.get("label", scene["file"]))}</span></div><div class="editor">{pre}</div></div>')
    elif t == "tree":
        items = "".join(f"<div>{esc(i).replace(' ', '&nbsp;')}</div>" for i in scene["items"])
        inner = f'<div class="slide"><h2>{esc(scene["heading"])}</h2><div class="panel tree">{items}</div>{brand()}</div>'
    elif t == "chain":
        parts = []
        for i, item in enumerate(scene["items"]):
            if i:
                parts.append('<span class="arrow">→</span>')
            parts.append(f'<span class="box{" first" if i == 0 else ""}">{esc(item)}</span>')
        inner = f'<div class="slide"><h2>{esc(scene["heading"])}</h2><div class="chain">{"".join(parts)}</div>{brand()}</div>'
    else:
        raise ValueError(f"unknown scene type {t}")
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}{extra_css}</style></head><body class="{body_cls}">{inner}<div class="foot">{esc(footer)}</div></body></html>'


# Thumbnails follow the Components page of the Figma Video thumbnail generator
# (figma.com/community/file/1375107797467980582). Its frames are 1280x720; the HTML is laid out in those
# units and zoomed 1.5x to 1920x1080. No layout shows a face or photo of a person.

# The four colour variants every General component has, with the generator's names:
# (background, title, subtitle, logo and outlines, curves)
THUMB_PALETTES = {
    "pomegranate": ("linear-gradient(135deg,#f4ddd6 0%,#ebe2ee 50%,#dfe2f7 100%)", "#1e1e1e", "#2f2f2f", "#3858e9", "#3858e9"),
    "light": ("linear-gradient(135deg,#ffffff 0%,#f3f4fd 50%,#e7e9fb 100%)", "#1e1e1e", "#2f2f2f", "#3858e9", "#3858e9"),
    "blue": ("linear-gradient(135deg,#3b5bec 0%,#3150dc 100%)", "#ffffff", "#ffffff", "#ffffff", "#ffffff"),
    "dark-blue": ("linear-gradient(135deg,#1b1d3c 0%,#272b5c 100%)", "#ffffff", "#e6e8ff", "#ffffff", "#8f9cff"),
}
# Contrast is checked against both ends of each gradient.
_THUMB_BG_ENDS = {"pomegranate": ("#f4ddd6", "#dfe2f7"), "light": ("#ffffff", "#e7e9fb"),
                  "blue": ("#3b5bec", "#3150dc"), "dark-blue": ("#1b1d3c", "#272b5c")}
for _name, (_bg, _title, _sub, _mark, _curve) in THUMB_PALETTES.items():
    for _end in _THUMB_BG_ENDS[_name]:
        CONTRAST_PAIRS[f"thumbnail title, {_name} ({_end})"] = (_title, _end)

# General layouts (lesson thumbnails), named after the components they follow.
THUMB_LAYOUTS = {
    "text": "Text serif / Text sans serif: title at the top, inserter button, WordPress.org bottom right",
    "block-text": "Block text: title in a selected block with the block toolbar, WordPress.org bottom right",
    "text-editor": "Text + Editor: title above the block editor's top toolbar",
    "text-image": "Text + Image block: title on the left, a tall image on the right with resize handles",
    "image-text": "Text block + Image: a tall image on the left, the title in a selected block on the right",
    "circle-image": "Circle image: title on the left, a round image in dashed circles on the right",
}
# Series kinds have one fixed design each, as in the generator.
THUMB_KINDS = ("lesson", "workshop", "event", "developer-hours", "briefing")

_ICON = {
    "drag": '<svg viewBox="0 0 24 24"><circle cx="9" cy="6" r="1.6"/><circle cx="15" cy="6" r="1.6"/><circle cx="9" cy="12" r="1.6"/><circle cx="15" cy="12" r="1.6"/><circle cx="9" cy="18" r="1.6"/><circle cx="15" cy="18" r="1.6"/></svg>',
    "updown": '<svg viewBox="0 0 24 24"><path d="M12 4l5 5-1.4 1.4L12 6.8 8.4 10.4 7 9zm0 16l-5-5 1.4-1.4 3.6 3.6 3.6-3.6L17 15z"/></svg>',
    "bookmark": '<svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-5-6 5z"/></svg>',
    "para": '<svg viewBox="0 0 24 24"><path d="M10 4h8v2h-2v14h-2V6h-2v14h-2v-8a4 4 0 0 1 0-8z"/></svg>',
    "alignwide": '<svg viewBox="0 0 24 24"><path d="M4 5h16v2H4zm0 4h16v6H4zm0 8h16v2H4z"/></svg>',
    "align": '<svg viewBox="0 0 24 24"><path d="M4 6h16v2H4zM4 11h10v2H4zM4 16h16v2H4z"/></svg>',
    "bold": '<svg viewBox="0 0 24 24"><path d="M7 4h6a4 4 0 0 1 2.7 7A4.5 4.5 0 0 1 13.5 20H7zm3 3v4h3a2 2 0 0 0 0-4zm0 7v3h3.5a1.5 1.5 0 0 0 0-3z"/></svg>',
    "italic": '<svg viewBox="0 0 24 24"><path d="M10 4h8v2h-3l-3 12h3v2H7v-2h3l3-12h-3z"/></svg>',
    "link": '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1 1.4 1.4 1-1a2 2 0 0 1 2.9 2.9l-3 3a2 2 0 0 1-2.9 0zM14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1-1.4-1.4-1 1a2 2 0 0 1-2.9-2.9l3-3a2 2 0 0 1 2.9 0z"/></svg>',
    "more": '<svg viewBox="0 0 24 24"><circle cx="12" cy="6" r="1.8"/><circle cx="12" cy="12" r="1.8"/><circle cx="12" cy="18" r="1.8"/></svg>',
    "plus": '<svg viewBox="0 0 24 24"><path d="M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6z"/></svg>',
    "pencil": '<svg viewBox="0 0 24 24"><path d="M15 4l5 5L9 20H4v-5zm0 2.8L6 15.8V18h2.2l9-9z"/></svg>',
    "undo": '<svg viewBox="0 0 24 24"><path d="M9 7V4L4 9l5 5v-3h5a4 4 0 0 1 0 8h-3v2h3a6 6 0 0 0 0-12z"/></svg>',
    "redo": '<svg viewBox="0 0 24 24"><path d="M15 7V4l5 5-5 5v-3h-5a4 4 0 0 0 0 8h3v2h-3a6 6 0 0 1 0-12z"/></svg>',
    "list": '<svg viewBox="0 0 24 24"><path d="M4 6h2v2H4zm4 0h12v2H8zM4 11h2v2H4zm4 0h12v2H8zm-4 5h2v2H4zm4 0h12v2H8z"/></svg>',
}


def _toolbar(*names):
    return '<div class="tb">' + "".join('<span class="sep"></span>' if n == "|" else
                                        '<b class="h1">H1</b>' if n == "H1" else f'<span class="ic">{_ICON[n]}</span>'
                                        for n in names) + "</div>"


def thumbnail_html(spec, image_uri=None, img_pos="center"):
    """A thumbnail after a component of the Figma Video thumbnail generator. Lessons use one of the General
    layouts in one of its four colour variants; series kinds (workshop, event, developer-hours, briefing)
    have their own fixed design. Speaker names appear only on series kinds; no kind shows a face."""
    intro, t = spec["scenes"][0], spec.get("thumbnail", {})
    kind = t.get("kind", "lesson")
    if kind not in THUMB_KINDS:
        raise ValueError(f"unknown thumbnail kind {kind}; use one of {', '.join(THUMB_KINDS)}")
    layout, palette = t.get("layout", "text"), t.get("palette", "pomegranate")
    if layout not in THUMB_LAYOUTS:
        raise ValueError(f"unknown thumbnail layout {layout}; use one of {', '.join(THUMB_LAYOUTS)}")
    if palette not in THUMB_PALETTES:
        raise ValueError(f"unknown thumbnail palette {palette}; use one of {', '.join(THUMB_PALETTES)}")
    if kind == "lesson" and ("image" in layout) and not image_uri:
        raise ValueError(f'thumbnail layout {layout} needs "image": a file next to scenes.json, or "scene:N" for a scene of the video')
    if kind == "lesson" and t.get("speaker"):
        print("thumbnail: speaker left out, a lesson thumbnail shows no instructor name", flush=True)
    esc = html.escape
    title = esc(t.get("title", intro["heading"]))
    subtitle = esc(t.get("subtitle", intro.get("kicker", "")))
    speaker = esc(t.get("speaker", "")) if kind != "lesson" else ""
    serif = t.get("font", "serif") == "serif"
    logo_file = ASSETS / "WordPress-logotype-wmark.png"
    mask = f"url(data:image/png;base64,{base64.b64encode(logo_file.read_bytes()).decode()})" if logo_file.exists() else "none"
    W_ = lambda cls="": f'<span class="w {cls}"></span>'
    plus = f'<span class="plus">{_ICON["plus"]}</span>'
    n = len(intro["heading"]) if "title" not in t else len(t["title"])

    if kind == "lesson":
        bg, ink, sub, mark, curve = THUMB_PALETTES[palette]
        sel = "#3858e9" if palette in ("pomegranate", "light") else "rgba(255,255,255,.85)"
        decor = (f'<svg class="curves" viewBox="0 0 1280 720" fill="none" stroke="{curve}" stroke-opacity=".28" stroke-width="1.5" '
                 'stroke-dasharray="6 8"><path d="M760 0 C 760 160, 1000 120, 1000 300 S 1280 420, 1280 420"/>'
                 '<path d="M0 560 C 180 520, 300 640, 520 600 S 760 720, 760 720"/><path d="M1080 720 C 1080 600, 1180 560, 1280 560"/></svg>')
        org = f'<div class="org">{W_("sm")}<span>WordPress.org</span></div>'
        size = 84 if n <= 28 else 68 if n <= 48 else 54
        sub_html = f'<p class="sub">{subtitle}</p>' if subtitle else ""
        if layout == "text":
            body = f'<div class="t top"><h1>{title}</h1>{sub_html}</div><div class="plus-r">{plus}</div>{org}'
        elif layout == "block-text":
            body = (f'<div class="mid"><div class="sel">{_toolbar("drag", "updown", "|", "align", "|", "bold", "italic", "link", "|", "more")}'
                    f'<h1>{title}</h1>{plus}</div>{sub_html}</div>{org}')
        elif layout == "text-editor":
            body = (f'<div class="t top" style="right:120px"><h1>{title}</h1>{sub_html}</div>'
                    f'<div class="ed"><span class="edw">{W_()}</span><span class="edplus">{_ICON["plus"]}</span>'
                    + "".join(f'<span class="ic">{_ICON[k]}</span>' for k in ("pencil", "undo", "redo", "list")) + "</div>")
        elif layout == "text-image":
            size = int(size * .9)
            body = (f'<div class="t top" style="right:520px"><h1>{title}</h1>{sub_html}</div>{W_("big bl")}'
                    f'<div class="img vert r"><img src="{image_uri}" alt=""><i class="hd hl"></i><i class="hd hb"></i></div>')
        elif layout == "image-text":
            size = int(size * .82)
            body = (f'<div class="img vert l"><img src="{image_uri}" alt=""></div>'
                    f'<div class="t" style="left:600px;right:64px;top:64px"><div class="sel">'
                    f'<h1>{title}</h1>{plus}</div>{sub_html}</div>{W_("big br")}')
        else:  # circle-image
            size = int(size * .9)
            body = (f'{W_("tl")}<div class="t" style="right:640px;top:50%;transform:translateY(-50%)"><h1>{title}</h1>{sub_html}</div>'
                    f'<svg class="rings" viewBox="0 0 1280 720" fill="none" stroke="{curve}" stroke-opacity=".3" stroke-width="1.5" stroke-dasharray="5 7">'
                    '<circle cx="940" cy="360" r="215"/><circle cx="940" cy="360" r="290"/><circle cx="940" cy="360" r="370"/></svg>'
                    f'<div class="img circ"><img src="{image_uri}" alt=""></div>'
                    f'<span class="chip-ic" style="left:690px;top:300px">{_ICON["pencil"]}</span>'
                    f'<span class="chip-ic" style="left:1100px;top:150px">{_ICON["list"]}</span><div class="plus-r" style="top:560px">{plus}</div>')
        title_font = '"EB Garamond",Garamond,Georgia,serif' if serif else "Inter,sans-serif"
        css = (f"body{{background:{bg};color:{ink}}}h1{{font-family:{title_font};font-weight:{400 if serif else 500};font-size:{size}px;"
               f"letter-spacing:{'0' if serif else '-.01em'}}}.w{{background:{mark}}}.org{{color:{mark}}}.sub{{color:{sub}}}"
               f".sel{{outline-color:{sel}}}.plus{{{'background:#1e1e1e;color:#fff' if palette in ('pomegranate', 'light') else 'border:1.5px solid #fff;color:#fff'}}}"
               f".img.vert.r{{outline-color:{sel}}}")
    else:
        dots = "#3858e9" if kind in ("workshop", "event") else "#ffffff"
        decor = (f'<svg class="curves" viewBox="0 0 1280 720"><defs><pattern id="d" width="28" height="28" patternUnits="userSpaceOnUse">'
                 f'<circle cx="2" cy="2" r="1.6" fill="{dots}"/></pattern><radialGradient id="f" cx="1" cy="1" r="1.1">'
                 '<stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset="1" stop-color="#fff" stop-opacity=".12"/></radialGradient>'
                 '<mask id="m"><rect width="1280" height="720" fill="url(#f)"/></mask></defs>'
                 f'<rect width="1280" height="720" fill="url(#d)" mask="url(#m)" opacity="{.55 if kind in ("workshop", "event") else .22}"/></svg>')
        who = f'<p class="who">{speaker}</p>' if speaker else ""
        if kind == "workshop":
            css = "body{background:#eef1fe;color:#1e1e1e}.w{background:#3858e9}.sel{outline-color:#3858e9}.plus{background:#1e1e1e;color:#fff}"
            body = (f'<div class="head">{W_()}<span class="lab">{esc(t.get("label", "Online Workshop"))}</span></div>'
                    f'<div class="tbr">{_toolbar("bookmark", "drag", "updown", "|", "alignwide", "H1", "align")}</div>'
                    f'<div class="t" style="top:205px"><div class="sel wide"><h1 style="font-size:{72 if n <= 32 else 60 if n <= 50 else 50}px">{title}</h1>{plus}</div></div>'
                    f'<div class="foot">{who}</div>')
        elif kind == "event":
            css = "body{background:linear-gradient(135deg,#ffffff,#eef0fb);color:#1e1e1e}.w{background:#3858e9}"
            body = (f'<p class="evname">{esc(t.get("label", "WordPress Event"))}</p>'
                    f'<div class="t" style="top:255px"><h1 style="font-size:{72 if n <= 32 else 58 if n <= 50 else 46}px">{title}</h1></div>'
                    f'<div class="foot">{who}</div>{W_("big br")}')
        elif kind == "developer-hours":
            lines = t.get("lines") or ([subtitle] if subtitle else [])
            css = "body{background:#1e1e1e;color:#fff}.w{background:#3fd47a}"
            body = (f'<div class="head">{W_()}<span class="lab mono">{esc(t.get("label", "Developer Hours"))}</span></div>'
                    f'<div class="t" style="top:255px"><h1 style="font-size:{72 if n <= 32 else 58 if n <= 50 else 46}px">{title}</h1>'
                    + "".join(f'<p class="mono-l">{esc(x)}</p>' for x in lines[:2]) + "</div>")
        else:  # briefing
            css = "body{background:linear-gradient(135deg,#3b5bec,#3150dc);color:#fff}.w{background:#fff}"
            ep = esc(t.get("episode", ""))
            body = (f'<div class="head">{W_()}<span class="chip">{esc(t.get("label", "WP Briefing"))}</span>'
                    f'{f"<span class=ep>{ep}</span>" if ep else ""}</div>'
                    f'<div class="t" style="top:235px;right:420px"><h1 class="serif" style="font-size:{80 if n <= 32 else 62 if n <= 50 else 50}px">{title}</h1>'
                    f'{f"<p class=who>with {speaker}</p>" if speaker else ""}</div>')
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
{_font_face("EB Garamond", "EBGaramond.ttf", "truetype")}{_font_face("Inter", "Inter-latin.woff2", "woff2")}
*{{box-sizing:border-box;margin:0}}html{{width:{W}px;height:{H}px;overflow:hidden}}
body{{width:1280px;height:720px;zoom:{W / 1280};position:relative;overflow:hidden;font-family:Inter,"Helvetica Neue",Arial,sans-serif}}
svg.curves,svg.rings{{position:absolute;inset:0;width:1280px;height:720px}}
.w{{display:block;width:56px;height:56px;-webkit-mask:{mask} center/contain no-repeat;flex:none}}
.w.sm{{width:30px;height:30px}}.w.big{{position:absolute;width:76px;height:76px}}.w.br{{right:64px;bottom:56px}}.w.bl{{left:64px;bottom:56px}}
.w.tl{{position:absolute;left:64px;top:56px}}
h1{{line-height:1.12;margin:0}}h1.serif{{font-family:"EB Garamond",Garamond,Georgia,serif;font-weight:400}}
.t{{position:absolute;left:64px;right:180px}}.t.top{{top:64px}}
.sub{{font-family:"EB Garamond",Garamond,Georgia,serif;font-style:italic;font-size:34px;margin-top:22px}}
.org{{position:absolute;right:64px;bottom:56px;display:flex;align-items:center;gap:10px;font-size:22px;font-weight:500}}
.plus{{width:40px;height:40px;border-radius:3px;display:grid;place-items:center}}.plus svg{{width:28px;height:28px;fill:currentColor}}
.plus-r{{position:absolute;right:64px;top:250px}}
.sel{{position:relative;display:inline-block;outline:2px solid;outline-offset:14px;border-radius:2px;margin-top:6px}}
.sel .plus{{position:absolute;right:-34px;bottom:-34px}}.sel.wide{{display:block;padding-right:40px}}
.mid{{position:absolute;left:64px;right:64px;top:50%;transform:translateY(-38%);text-align:center}}.mid .sel{{text-align:center}}
.mid .sel .tb{{position:absolute;left:-12px;top:-96px}}
.tb{{display:inline-flex;align-items:center;background:#fff;border:1.5px solid #1e1e1e;border-radius:4px;height:56px;padding:0 6px;text-align:left}}
.tb .ic{{width:42px;height:42px;display:grid;place-items:center}}.tb svg,.ed svg,.chip-ic svg{{width:26px;height:26px;fill:#1e1e1e}}
.tb .sep{{width:1.5px;height:56px;background:#1e1e1e;margin:0 6px}}.tb .h1{{font-size:20px;padding:0 8px;color:#1e1e1e}}
.ed{{position:absolute;left:64px;right:-8px;top:430px;bottom:-8px;background:#fff;border-radius:8px 0 0 0;display:flex;align-items:flex-start;gap:18px;
    border:1.5px solid rgba(0,0,0,.1)}}
.edw{{width:84px;height:84px;background:#1e1e1e;display:grid;place-items:center;border-radius:8px 0 0 0}}.edw .w{{background:#fff;width:48px;height:48px}}
.edplus{{width:40px;height:40px;background:#3858e9;border-radius:3px;display:grid;place-items:center;margin:22px 0 0 16px}}.edplus svg{{fill:#fff}}
.ed .ic{{margin-top:28px}}
.img{{position:absolute}}.img img{{width:100%;height:100%;object-fit:cover;object-position:{img_pos};display:block}}
.img.vert{{top:64px;width:400px;height:500px}}.img.vert.r{{right:64px;outline:2px solid;outline-offset:0}}.img.vert.l{{left:64px}}.img.vert.l img{{border-radius:6px}}
.hd{{position:absolute;width:14px;height:14px;background:#fff;border:2px solid #3858e9;border-radius:50%}}.hl{{left:-8px;top:50%}}.hb{{bottom:-8px;left:50%}}
.img.circ{{left:760px;top:180px;width:360px;height:360px}}.img.circ img{{border-radius:50%}}
.chip-ic{{position:absolute;width:44px;height:44px;background:#fff;border-radius:4px;display:grid;place-items:center;box-shadow:0 1px 3px rgba(0,0,0,.2)}}
.head{{position:absolute;left:64px;top:60px;display:flex;align-items:center;gap:26px}}
.lab{{font-size:36px;font-weight:600}}.lab.mono{{font-family:Menlo,monospace;font-weight:400;letter-spacing:.02em}}
.tbr{{position:absolute;right:64px;top:56px}}
.foot{{position:absolute;left:64px;bottom:64px}}
.who{{font-family:"EB Garamond",Garamond,Georgia,serif;font-style:italic;font-size:38px;margin-top:22px}}
.evname{{position:absolute;left:64px;top:64px;font-family:"EB Garamond",Garamond,Georgia,serif;font-size:42px}}
.mono-l{{font-family:Menlo,monospace;font-size:28px;color:#cfcfcf;margin-top:18px}}
.chip{{background:#fff;color:#3150dc;border-radius:6px;padding:6px 16px;font-size:24px;font-weight:600}}
.ep{{font-family:Menlo,monospace;font-size:22px;letter-spacing:.12em;text-transform:uppercase}}
{css}
</style></head><body>{decor}{body}</body></html>"""


def contrast(fg, bg):
    """WCAG 2.x contrast ratio between two #rrggbb colours."""
    def lum(c):
        ch = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        ch = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in ch]
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]
    a, b = sorted((lum(fg), lum(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


OUTCOME = re.compile(r"\b(you('ll| will) (learn|be able|know|see|explore|discover)|by the end of this lesson|in this lesson"
                     r"|na kraju ove lekcije|u ovoj lekciji|moći ćete|naučit ćete)\b", re.I)

# Languages: English (with the sourced glossary) and Chinese use Kokoro-82M; the others use Supertonic 3 (on-device).
KOKORO_LANGS = {"en": ("a", "af_heart"), "zh": ("z", "zf_xiaoxiao")}
FOOTER = {"en": "AI-generated narration ({engine}) · draft for review",
          "hr": "Naraciju je izradila umjetna inteligencija ({engine}) · nacrt za pregled"}
SUBTITLE_LANG = {"en": "eng", "hr": "hrv", "zh": "zho"}


def style_checks(spec):
    """Checks from the Training team handbook (Lesson structure, Video best practices, Creating a lesson)."""
    scenes, problems, notes = spec["scenes"], [], []
    if scenes[0]["type"] != "intro":
        problems.append("Scene 1 is not a title card (type intro); every lesson starts with one")
    first = " ".join(s["narration"] for s in scenes[:3])
    if not OUTCOME.search(first):
        problems.append("No learning outcome in the first three scenes (e.g. \"By the end of this lesson, you'll be able to…\")")
    if re.search(r"in this lesson,? you('ll| will) learn", first, re.I):
        notes.append("The outcome uses \"In this lesson you will learn…\"; the handbook asks to vary this phrase across lessons")
    for name, (fg, bg) in CONTRAST_PAIRS.items():
        r = contrast(fg, bg)
        if r < 4.5:
            problems.append(f"Contrast {name} is {r:.1f}:1, below WCAG AA 4.5:1")
    return problems, notes


def transcript(spec, base):
    """Narration as text, with each code file shown in full the first time it appears (Video best practices: include code as text)."""
    out, shown = [f"# {spec['title']}", "", "Transcript of the lesson video. Code shown in the video is included as text.", ""], set()
    for s in spec["scenes"]:
        if s["type"] in ("intro", "divider", "title"):
            out += [f"## {s['heading']}", ""]
        out += [s["narration"], ""]
        if s["type"] == "code" and s["file"] not in shown:
            shown.add(s["file"])
            lang = {"php": "php", "json": "json", "html": "html", "js": "js", "css": "css"}.get(s["file"].rsplit(".", 1)[-1], "")
            out += [f"`{s.get('label', s['file'])}`", "", f"```{lang}", (base / s["file"]).read_text().rstrip("\n"), "```", ""]
    return "\n".join(out)


def render_png(html_path, png_path):
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                    f"--screenshot={png_path}", html_path.as_uri()], check=True, capture_output=True)


def tts(pipeline, text, voice):
    return np.concatenate([a for _, _, a in pipeline(text, voice=voice)]).astype("float32")


def load_glossary(spec):
    """The repo's pronunciation.json, with the lesson's own "pronunciation" entries on top. Returns {term: entry}."""
    path = Path(__file__).resolve().parent.parent / "pronunciation.json"
    english = spec.get("language", "en") == "en" and path.exists()
    terms = json.loads(path.read_text()).get("terms", {}) if english else {}
    terms.update(spec.get("pronunciation", {}))
    return terms


# Kokoro (misaki) writes some sounds with its own letters; map them to IPA so they can be compared with a dictionary.
MISAKI_TO_IPA = [("ʤ", "dʒ"), ("ʧ", "tʃ"), ("A", "eɪ"), ("I", "aɪ"), ("O", "oʊ"), ("W", "aʊ"), ("Y", "ɔɪ"),
                 ("ᵊ", "ə"), ("T", "t"), ("ɝ", "ɜɹ"), ("ɚ", "əɹ")]


def ipa_key(s):
    """Reduce a pronunciation to its sounds: no stress, length, syllable or tie marks, one spelling per sound."""
    for a, b in [("d͡ʒ", "dʒ"), ("t͡ʃ", "tʃ"), ("n̩", "n"), ("l̩", "l"), ("ɝ", "ɜɹ"), ("ɚ", "əɹ"), ("r", "ɹ"), ("ɒ", "ɑ"), ("ɾ", "t")]:
        s = s.replace(a, b)
    return re.sub(r"[ˈˌ.ː/\s\-͡]", "", s)


def glossary_checks(glossary, pipeline):
    """Check each entry has a source, and that what the voice is told to say matches the source's IPA."""
    rows, problems = [], []
    for term, e in sorted(glossary.items()):
        if not e.get("source") or not e.get("ipa"):
            problems.append(f"Glossary: '{term}' has no source or IPA; add a dictionary or official source")
            continue
        phon = pipeline.g2p(e["say"])[0]
        voice = phon
        for a, b in MISAKI_TO_IPA:
            voice = voice.replace(a, b)
        ok = ipa_key(voice) in {ipa_key(x) for x in e["ipa"]}
        rows.append(f"| {term} | /{e['ipa'][0].strip('/')}/ | /{voice}/ | {'✅' if ok else '❌'} | {e['source']} |")
        if not ok:
            problems.append(f"Glossary: the voice says '{term}' as /{voice}/, the source gives /{e['ipa'][0]}/")
    return rows, problems


TECH_TERM = re.compile(r"\b(?:[A-Z]{2,}[a-z]*|[a-z]+_[a-z_]+|[\w-]+\.(?:json|php|js|css|html))\b")


def unchecked_terms(spec, glossary):
    """Technical-looking words the voice reads that the glossary does not cover."""
    found = set()
    for scene in spec["scenes"]:
        found.update(TECH_TERM.findall(scene.get("say", scene["narration"])))
    return sorted(t for t in found if t not in glossary)


def term_pattern(term):
    return re.compile(r"(?<![\w.-])" + re.escape(term) + r"(?![\w-])")


def apply_glossary(text, glossary, pipeline=None):
    """Replace glossary terms in the voice text. With a pipeline, each term becomes Kokoro's [term](/phonemes/)
    markup, so the voice says it right; without one, it becomes the plain respelling, which is what the
    speech recogniser is expected to hear."""
    for term in sorted(glossary, key=len, reverse=True):
        sound = glossary[term]["say"]
        rep = sound if pipeline is None else f"[{term}](/{pipeline.g2p(sound)[0]}/)"
        text = term_pattern(term).sub(lambda m, r=rep: r, text)
    return text


def caption_chunks(text, limit=84):
    """Split narration into caption lines of similar length, each at most `limit` characters where possible."""
    words = text.split()
    n = max(1, -(-len(text) // limit))
    target = len(text) / n
    chunks, cur = [], ""
    for w in words:
        if cur and (len(cur) + 1 + len(w) > limit or (len(cur) >= target and len(chunks) < n - 1)):
            chunks.append(cur); cur = w
        else:
            cur = f"{cur} {w}".strip()
    return chunks + ([cur] if cur else [])


def ts(sec, sep=","):
    h, rem = divmod(sec, 3600); m, s = divmod(rem, 60)
    return f"{int(h):02}:{int(m):02}:{int(s):02}{sep}{int(round((s % 1) * 1000)) % 1000:03}"


def norm_words(text):
    text = re.sub(r"(\w)\.(\w)", r"\1 dot \2", text.lower()).replace("-", " ").replace("'", "")
    text = re.sub(r"([\u3040-\u30ff\u3400-\u9fff])", r" \1 ", text)  # Chinese and Japanese: compare character by character
    words = " ".join(re.findall(r"[^\W_]+", text))
    words = re.sub(r"\bp h p\b", "php", words)
    return words.split()


def word_diff(expected, heard):
    import difflib
    a, b = norm_words(expected), norm_words(heard)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    # "plugin" written as "plug in" is the recogniser's spelling, not a wrong pronunciation
    ops = [o for o in sm.get_opcodes() if o[0] != "equal" and "".join(a[o[1]:o[2]]) != "".join(b[o[3]:o[4]])]
    errors = sum(max(i2 - i1, j2 - j1) for _, i1, i2, j1, j2 in ops)
    diffs = [f'"{" ".join(a[i1:i2])}" heard as "{" ".join(b[j1:j2])}"' for _, i1, i2, j1, j2 in ops]
    return errors / max(len(a), 1), diffs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("example"); ap.add_argument("--voice")
    ap.add_argument("--skip-eval", action="store_true")
    ap.add_argument("--thumbnail-only", action="store_true", help="render only thumbnail.png")
    args = ap.parse_args()
    base = Path(args.example).resolve()
    spec = json.loads((base / "scenes.json").read_text())
    lang = spec.get("language", "en")
    out = base / "out"; out.mkdir(exist_ok=True)
    image = spec.get("thumbnail", {}).get("image")
    image_uri = None
    if image and image.startswith("scene:"):
        # a scene of the video as the image, e.g. the code: rendered here so --thumbnail-only works too
        n = int(image.split(":", 1)[1])
        (out / "thumbnail-scene.html").write_text(scene_html(spec["scenes"][n - 1], base, ""))
        render_png(out / "thumbnail-scene.html", out / "thumbnail-scene.png")
        image_uri = (out / "thumbnail-scene.png").as_uri()
    elif image:
        image_uri = (base / image).resolve().as_uri()
    # a scene (code, a diagram) is cropped from its top left corner, where its content starts; a photo from its centre
    (out / "thumbnail.html").write_text(thumbnail_html(spec, image_uri, "left top" if image and image.startswith("scene:") else "center"))
    render_png(out / "thumbnail.html", out / "thumbnail.png")
    if args.thumbnail_only:
        print(f"thumbnail: {out / 'thumbnail.png'}")
        return 0
    glossary = load_glossary(spec)

    if lang in KOKORO_LANGS:
        from kokoro import KPipeline
        code, default_voice = KOKORO_LANGS[lang]
        engine, voice = "Kokoro-82M", args.voice or spec.get("voice", default_voice)
        kokoro = KPipeline(lang_code=code, repo_id="hexgrad/Kokoro-82M")
        pipeline = kokoro if lang == "en" else None  # the IPA glossary check is English only
        speak = lambda text: tts(kokoro, apply_glossary(text, glossary, pipeline), voice)
    else:
        from supertonic import TTS
        engine, voice, pipeline = "Supertonic 3", args.voice or spec.get("voice", "F1"), None
        st = TTS(auto_download=True)
        style = st.get_voice_style(voice_name=voice)

        def speak(text):
            wav, _ = st.synthesize(apply_glossary(text, glossary), voice_style=style, lang=lang)
            a = np.asarray(wav, dtype="float32").reshape(-1)
            return np.interp(np.arange(0, len(a), st.sample_rate / SR), np.arange(len(a)), a).astype("float32")

    footer = FOOTER.get(lang, FOOTER["en"]).format(engine=engine)
    clips, srt, vtt, t0, problems = [], [], ["WEBVTT", ""], 0.0, []
    for i, scene in enumerate(spec["scenes"], 1):
        h = out / f"scene{i:02}.html"; h.write_text(scene_html(scene, base, footer))
        render_png(h, out / f"scene{i:02}.png")
        spoken = scene.get("say", scene["narration"])
        audio = speak(spoken)
        audio = np.concatenate([audio, np.zeros(int(PAD * SR), dtype="float32")])
        sf.write(out / f"scene{i:02}.wav", audio, SR)
        dur = len(audio) / SR
        clips.append((i, dur))
        chunks = caption_chunks(scene["narration"])
        total = sum(len(c) for c in chunks); start = t0; speech = dur - PAD
        for c in chunks:
            end = start + speech * len(c) / total
            n = len(srt) // 4 + 1
            srt += [str(n), f"{ts(start)} --> {ts(end)}", c, ""]
            vtt += [f"{ts(start, '.')} --> {ts(end, '.')}", c, ""]
            start = end
        t0 += dur
        if scene["type"] == "code":
            lines = (base / scene["file"]).read_text().split("\n")
            hl = parse_lines(scene.get("highlight"))
            bad = [n for n in hl if n > len(lines)]
            text = "\n".join(lines[n - 1] for n in sorted(hl) if n <= len(lines))
            missing = [m for m in scene.get("must_contain", []) if m not in text]
            if bad or missing:
                problems.append(f"Scene {i}: highlighted lines {sorted(hl)} do not contain {missing or bad}")
        if not 2 <= dur <= 30:
            problems.append(f"Scene {i}: {dur:.1f} s is outside 2–30 s")
        print(f"scene {i}: {dur:.1f} s", flush=True)

    # thumbnail.png (made above) follows the Figma Video thumbnail generator's layout, as a draft to review.
    # This file holds the same text, for making or adjusting the thumbnail in Figma itself.
    intro, th = spec["scenes"][0], spec.get("thumbnail", {})
    (out / "thumbnail-text.md").write_text(
        "# Text for the Figma thumbnail generator\n\n"
        "thumbnail.png is a draft in the layout of the Figma thumbnail generator. To make or adjust it in Figma: "
        "https://www.figma.com/community/file/1375107797467980582\n"
        "Guide: https://make.wordpress.org/design/handbook/resources/figma-thumbnail-generator/\n\n"
        f"- Title (sentence case): {th.get('title', intro['heading'])}\n- Subtitle: {th.get('subtitle', intro.get('kicker', ''))}\n"
        f"- Kind: {th.get('kind', 'lesson')} · layout: {th.get('layout', 'text')} · palette: {th.get('palette', 'pomegranate')}\n"
        "- No face or instructor name; vary the template and colour from the previous lesson.\n")
    (out / "transcript.md").write_text(transcript(spec, base))
    (out / "captions.srt").write_text("\n".join(srt)); (out / "captions.vtt").write_text("\n".join(vtt))
    wav = np.concatenate([sf.read(out / f"scene{i:02}.wav", dtype="float32")[0] for i, _ in clips])
    sf.write(out / "narration.wav", wav, SR)
    concat = out / "scenes.txt"
    concat.write_text("".join(f"file 'scene{i:02}.png'\nduration {d:.3f}\n" for i, d in clips) + f"file 'scene{clips[-1][0]:02}.png'\n")
    subprocess.run([FFMPEG, "-nostdin", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat),
                    "-i", str(out / "narration.wav"), "-i", str(out / "captions.srt"),
                    "-map", "0:v", "-map", "1:a", "-map", "2:s", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
                    "-tune", "stillimage", "-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text", "-metadata:s:s:0", f"language={SUBTITLE_LANG.get(lang, lang)}",
                    "-t", f"{t0:.3f}", str(out / "video.mp4")], check=True)

    report = [f"# Evaluation: {spec['title']}", "", f"Language: `{lang}` · voice: {engine} `{voice}` · length {t0:.1f} s · {len(clips)} scenes", ""]
    if not args.skip_eval:
        from faster_whisper import WhisperModel
        model = WhisperModel("small.en" if lang == "en" else "small", device="cpu", compute_type="int8")
        report += ["## Pronunciation check (speech recognised back to text)", "", "| Scene | Word error rate | Differences |", "|---|---|---|"]
        for i, _ in clips:
            a, _sr = sf.read(out / f"scene{i:02}.wav", dtype="float32")
            x = np.interp(np.arange(0, len(a), SR / 16000), np.arange(len(a)), a).astype("float32")
            heard = " ".join(s.text.strip() for s in model.transcribe(x, language=lang)[0])
            scene = spec["scenes"][i - 1]
            spoken = scene.get("say", scene["narration"])
            # the recogniser may write either the term or its respelling ("JSON" or "Jason"), so take the closer one
            # also compare with the written narration: the recogniser may write "php" for a phonetic "pe ha pe"
            wer, diffs = min(word_diff(spoken, heard), word_diff(apply_glossary(spoken, glossary), heard),
                             word_diff(scene["narration"], heard), key=lambda r: r[0])
            report.append(f"| {i} | {wer:.0%} | {'; '.join(diffs) or 'none'} |")
            if wer > 0.10:
                problems.append(f"Scene {i}: word error rate {wer:.0%}, listen to it")
        report.append("")
    if pipeline is not None:
        g_rows, g_problems = glossary_checks(glossary, pipeline)
        problems += g_problems
        report += ["## Pronunciation glossary (checked against its sources)", "",
                   "| Term | Source IPA | Voice says | Match | Source |", "|---|---|---|---|---|"] + g_rows + [""]
    else:
        report += ["## Pronunciation glossary", "", f"The phoneme check against dictionary IPA is only available for English so far; "
                   f"for `{lang}`, listen to the terms below and rely on the speech recognition check.", ""]
    missing = unchecked_terms(spec, glossary)
    if missing:
        report += ["Technical terms in the narration with no glossary entry (listen to these, or add a sourced entry): "
                   + ", ".join(f"`{t}`" for t in missing), ""]
    style_problems, style_notes = style_checks(spec)
    problems += style_problems
    report += ["## Learn WordPress style", "", "| Text / background | Contrast (AA needs 4.5:1) |", "|---|---|"]
    report += [f"| {n} | {contrast(fg, bg):.1f}:1 |" for n, (fg, bg) in CONTRAST_PAIRS.items()]
    report += [""] + [f"- ℹ️ {n}" for n in style_notes] + ([""] if style_notes else [])
    report += ["## Checks", ""] + ([f"- ❌ {p}" for p in problems] or ["- ✅ Title card first, learning outcome at the start, contrast AA, highlighted lines match, scene lengths 2–30 s, pronunciation within 10% word error rate"])
    report += ["", "A human still has to watch and listen before this is used anywhere."]
    (out / "eval.md").write_text("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"\nvideo: {out / 'video.mp4'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
