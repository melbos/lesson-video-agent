# Lesson video agent

A proof of concept that turns a lesson script into a **draft** lesson video: slides, code with highlighted lines, captions, and AI-generated narration. It then checks its own output, so a human reviewer knows where to listen first.

I built it while drafting lessons for the [Intermediate Plugin Developer learning pathway](https://github.com/WordPress/Learn/issues/2044) on Learn WordPress. It is a draft tool, not an official Training team tool, and AI narration on Learn WordPress is still [an open question for the team](https://github.com/WordPress/Learn/issues/2044#issuecomment-7866338676).

![A code scene with the WordPress Loop highlighted](docs/code-highlight.png)

## What it does

From a `scenes.json` file (one entry per narration beat, like a production-notes table) it:

1. **Renders each scene** as a 1920×1080 image with headless Chrome: intro slide, title divider, code with highlighted lines, file tree, or fallback chain. Code uses a light theme, following the Training team's [Video best practices](https://make.wordpress.org/training/handbook/guidelines/video-best-practices/).
2. **Generates narration** for each scene locally with [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (open weights, Apache 2.0). No text is sent to a third-party service. Each scene lasts as long as its narration.
3. **Writes captions** (SRT and VTT) from the script, and embeds them in the video.
4. **Assembles** `video.mp4` with ffmpeg, plus a draft thumbnail.
5. **Evaluates** the result and writes `eval.md`:
   - transcribes each scene's audio back to text with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and compares it word by word with the script, flagging scenes above 10% word error rate;
   - checks that highlighted lines contain the code the narration talks about (`must_contain`);
   - checks that each scene is between 2 and 30 seconds.

Every frame carries the line "AI-generated narration (Kokoro-82M) · draft for review".

## What the evaluation caught

In a [test with WordPress terms](examples/pronunciation-probe/scenes.json), the voice pronounced `wp_enqueue_script` as "and q" and `esc_attr` as "adder". A scene can have a separate `say` text for the voice while the captions keep the correct code name, but whether a phonetic fix sounds right still has to be checked by ear. The evaluation narrows down what to listen to; it does not replace listening.

See a [sample evaluation report](docs/sample-eval.md).

## Requirements

- macOS (tested on macOS 27, Apple silicon); Linux should work with `CHROME` set
- Python 3.12, ffmpeg, Google Chrome

```sh
brew install python@3.12 ffmpeg
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
./scripts/fetch-assets.sh   # optional: WordPress logo and Inter font for the slides
```

The first run downloads the Kokoro and Whisper models (about 500 MB in total).

## Usage

```sh
.venv/bin/python -m lvideo.build examples/13-theme-template
```

Output goes to `examples/13-theme-template/out/`: `video.mp4`, `captions.srt`, `captions.vtt`, `thumbnail.png`, `eval.md`, and each scene's image and audio. The command exits with code 1 when a check fails.

Options: `--voice <kokoro voice>` (default `af_heart`), `--skip-eval`. Set `CHROME` to use another Chrome binary.

## scenes.json

```json
{
  "title": "Rendering plugin data: Theme template",
  "voice": "af_heart",
  "scenes": [
    { "type": "intro", "kicker": "Rendering plugin data", "heading": "Theme templates",
      "sub": "Intermediate Plugin Developer pathway", "narration": "…" },
    { "type": "code", "file": "single-book.php", "highlight": ["12-18"],
      "must_contain": ["while ( have_posts() )", "endwhile"], "narration": "…" },
    { "type": "tree", "heading": "Your theme", "items": ["theme/", "  single-book.php"], "narration": "…" },
    { "type": "chain", "heading": "Template fallback", "items": ["single-book.php", "single.php", "index.php"], "narration": "…" },
    { "type": "divider", "kicker": "Next", "heading": "Custom templates", "narration": "…", "say": "optional text for the voice only" }
  ]
}
```

## Limitations

- Still images only: no screen recording of a live site yet.
- English voices only for now; Kokoro covers a few other languages.
- Captions are timed proportionally to text length within each scene, not word by word.
- Mispronounced function names need a human listening pass.
- Learn WordPress has no official template for lesson slides; the palette (WordPress Blue `#0073AA`, Dark Blue `#00669B`, Inter) follows the Training team's facilitator slides plugin. Official thumbnails are made with the [Figma Video Thumbnail Generator](https://www.figma.com/community/file/1375107797467980582).

## AI use

This tool, and parts of its code, were built with help from Claude (Anthropic), and reviewed and tested by me. The narration it produces is AI-generated and is labelled as such on every frame.

## License

GPL-2.0-or-later. Sample code in `examples/` comes from the Learn WordPress lesson drafts. The WordPress logo and the Inter font are not included; `scripts/fetch-assets.sh` downloads them from WordPress.org.
