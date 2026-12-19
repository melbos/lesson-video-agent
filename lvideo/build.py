"""Build a lesson video from a scenes.json: slides and code, AI narration, captions, and an evaluation report.

Usage: python -m lvideo.build examples/13-theme-template [--voice af_heart]
Output goes to <example>/out/: video.mp4, captions.srt, captions.vtt, eval.md, and the scene images and audio.
"""
import argparse, html, json, os, re, shutil, subprocess, sys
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

# Learn WordPress / Training team palette: WordPress Blue #0073AA, Dark Blue #00669B,
# white background, charcoal #1E1E1E text, light gray #F6F7F7, font Inter.
CSS = """
%s
*{box-sizing:border-box}html,body{margin:0;width:%dpx;height:%dpx;overflow:hidden}
body{font-family:Inter,"Helvetica Neue",Arial,sans-serif;background:#fff;color:#1e1e1e}
.slide{width:100%%;height:100%%;display:flex;flex-direction:column;justify-content:center;padding:0 160px}
.kicker{font-size:40px;font-weight:600;color:#0073aa;margin-bottom:24px}
h1{font-size:104px;font-weight:700;margin:0;line-height:1.08;letter-spacing:-.01em}
h2{font-size:60px;font-weight:700;margin:0 0 56px;color:#0073aa}
.intro .logo{width:150px;height:150px;margin-bottom:64px}
.intro .sub{font-size:36px;color:#50575e;margin-top:36px}
.divider{background:#00669b;color:#fff}.divider .kicker{color:#cfe6f2}
.code{padding:30px 110px 0;height:100%%}
.codepage .foot{bottom:14px}
.file{font:600 30px Inter,sans-serif;color:#50575e;margin-bottom:18px}
.editor{background:#fff;border:2px solid #dcdcde;border-radius:12px;padding:20px 0}
pre{margin:0;font:30px/1.38 Menlo,monospace;color:#1e1e1e}
pre .ln{display:inline-block;width:2.4em;color:#a7aaad;text-align:right;margin-right:1.2em}
pre .line{display:block;padding:0 14px;border-left:8px solid transparent}
pre.focus .line{opacity:.35}pre.focus .line.hl{opacity:1;background:#e5f3fa;border-left-color:#0073aa}
.tree{font:54px/1.6 Menlo,monospace;background:#f6f7f7;border-radius:16px;padding:40px 60px;align-self:flex-start}
.chain{display:flex;align-items:center;gap:36px;font:46px Menlo,monospace}
.box{background:#f6f7f7;border:3px solid #c3c4c7;border-radius:16px;padding:28px 40px}
.box.first{border-color:#0073aa;background:#e5f3fa}.arrow{font-size:60px;color:#50575e}
.foot{position:absolute;left:160px;bottom:44px;font-size:24px;color:#8c8f94}
.divider .foot{color:#cfe6f2}
""" % ((f'@font-face{{font-family:Inter;src:url("{(ASSETS / "Inter-latin.woff2").as_uri()}") format("woff2");font-weight:100 900}}'
       if (ASSETS / "Inter-latin.woff2").exists() else ""), W, H)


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


def scene_html(scene, base, footer):
    extra_css, inner = "", ""
    t = scene["type"]
    body_cls = ""
    if t == "intro":
        logo_file = ASSETS / "WordPress-logotype-wmark.png"
        logo = f'<img class="logo" src="{logo_file.as_uri()}" alt="">' if logo_file.exists() else ""
        sub = f'<div class="sub">{html.escape(scene["sub"])}</div>' if scene.get("sub") else ""
        inner = f'<div class="slide intro">{logo}<div class="kicker">{html.escape(scene.get("kicker",""))}</div><h1>{html.escape(scene["heading"])}</h1>{sub}</div>'
    elif t in ("title", "divider"):
        body_cls = "divider"
        inner = f'<div class="slide"><div class="kicker">{html.escape(scene.get("kicker",""))}</div><h1>{html.escape(scene["heading"])}</h1></div>'
    elif t == "code":
        body_cls = "codepage"
        extra_css, pre = code_html(base / scene["file"], parse_lines(scene.get("highlight")))
        inner = f'<div class="code"><div class="file">{html.escape(scene["file"])}</div><div class="editor">{pre}</div></div>'
    elif t == "tree":
        items = "".join(f"<div>{html.escape(i).replace(' ', '&nbsp;')}</div>" for i in scene["items"])
        inner = f'<div class="slide"><h2>{html.escape(scene["heading"])}</h2><div class="tree">{items}</div></div>'
    elif t == "chain":
        parts = []
        for i, item in enumerate(scene["items"]):
            if i:
                parts.append('<span class="arrow">→</span>')
            parts.append(f'<span class="box{" first" if i == 0 else ""}">{html.escape(item)}</span>')
        inner = f'<div class="slide"><h2>{html.escape(scene["heading"])}</h2><div class="chain">{"".join(parts)}</div></div>'
    else:
        raise ValueError(f"unknown scene type {t}")
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}{extra_css}</style></head><body class="{body_cls}">{inner}<div class="foot">{html.escape(footer)}</div></body></html>'


def render_png(html_path, png_path):
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                    f"--screenshot={png_path}", html_path.as_uri()], check=True, capture_output=True)


def tts(pipeline, text, voice):
    return np.concatenate([a for _, _, a in pipeline(text, voice=voice)]).astype("float32")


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
    text = text.lower().replace(".php", " php").replace("-", " ").replace("'", "")
    return re.findall(r"[a-z0-9]+", text)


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
    args = ap.parse_args()
    base = Path(args.example).resolve()
    spec = json.loads((base / "scenes.json").read_text())
    voice = args.voice or spec.get("voice", "af_heart")
    out = base / "out"; out.mkdir(exist_ok=True)

    from kokoro import KPipeline
    pipeline = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")

    footer = "AI-generated narration (Kokoro-82M) · draft for review"
    clips, srt, vtt, t0, problems = [], [], ["WEBVTT", ""], 0.0, []
    for i, scene in enumerate(spec["scenes"], 1):
        h = out / f"scene{i:02}.html"; h.write_text(scene_html(scene, base, footer))
        render_png(h, out / f"scene{i:02}.png")
        spoken = scene.get("say", scene["narration"])
        audio = tts(pipeline, spoken, voice)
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

    # draft thumbnail 1280x720 from the intro scene (official ones are made in the Figma Video Thumbnail Generator)
    subprocess.run([FFMPEG, "-nostdin", "-y", "-loglevel", "error", "-i", str(out / "scene01.png"), "-vf", "scale=1280:720", str(out / "thumbnail.png")], check=True)
    (out / "captions.srt").write_text("\n".join(srt)); (out / "captions.vtt").write_text("\n".join(vtt))
    wav = np.concatenate([sf.read(out / f"scene{i:02}.wav", dtype="float32")[0] for i, _ in clips])
    sf.write(out / "narration.wav", wav, SR)
    concat = out / "scenes.txt"
    concat.write_text("".join(f"file 'scene{i:02}.png'\nduration {d:.3f}\n" for i, d in clips) + f"file 'scene{clips[-1][0]:02}.png'\n")
    subprocess.run([FFMPEG, "-nostdin", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat),
                    "-i", str(out / "narration.wav"), "-i", str(out / "captions.srt"),
                    "-map", "0:v", "-map", "1:a", "-map", "2:s", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(FPS),
                    "-tune", "stillimage", "-c:a", "aac", "-b:a", "160k", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
                    "-t", f"{t0:.3f}", str(out / "video.mp4")], check=True)

    report = [f"# Evaluation: {spec['title']}", "", f"Voice: Kokoro-82M `{voice}` · length {t0:.1f} s · {len(clips)} scenes", ""]
    if not args.skip_eval:
        from faster_whisper import WhisperModel
        model = WhisperModel("small.en", device="cpu", compute_type="int8")
        report += ["## Pronunciation check (speech recognised back to text)", "", "| Scene | Word error rate | Differences |", "|---|---|---|"]
        for i, _ in clips:
            a, _sr = sf.read(out / f"scene{i:02}.wav", dtype="float32")
            x = np.interp(np.arange(0, len(a), SR / 16000), np.arange(len(a)), a).astype("float32")
            heard = " ".join(s.text.strip() for s in model.transcribe(x, language="en")[0])
            scene = spec["scenes"][i - 1]
            wer, diffs = word_diff(scene.get("say", scene["narration"]), heard)
            report.append(f"| {i} | {wer:.0%} | {'; '.join(diffs) or 'none'} |")
            if wer > 0.10:
                problems.append(f"Scene {i}: word error rate {wer:.0%}, listen to it")
        report.append("")
    report += ["## Checks", ""] + ([f"- ❌ {p}" for p in problems] or ["- ✅ Highlighted lines match, scene lengths are within 2–30 s, pronunciation within 10% word error rate"])
    report += ["", "A human still has to watch and listen before this is used anywhere."]
    (out / "eval.md").write_text("\n".join(report) + "\n")
    print("\n".join(report))
    print(f"\nvideo: {out / 'video.mp4'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
