# Lesson video agent

A proof of concept that turns a lesson script into a **draft** lesson video: slides, code with highlighted lines, captions, and AI-generated narration. It then checks its own output, so a human reviewer knows where to listen first.

I built it while drafting lessons for the [Intermediate Plugin Developer learning pathway](https://github.com/WordPress/Learn/issues/2044) on Learn WordPress. It is a draft tool, not an official Training team tool. Training team members [supported AI narration for lesson videos](https://github.com/WordPress/Learn/issues/2044) in December 2026; details such as disclosure are still being agreed.

![A code scene with the WordPress Loop highlighted in a light editor window](docs/code-highlight.png)

## What it does

From a `scenes.json` file (one entry per narration beat, like a production-notes table) it:

1. **Renders each scene** as a 1920×1080 image with headless Chrome, in the Learn WordPress lesson style (see [Style](#style)): title card, section card, bullet slide, code in a light editor window with highlighted lines, file tree, or fallback chain.
2. **Generates narration** for each scene locally with [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (open weights, Apache 2.0). No text is sent to a third-party service. Each scene lasts as long as its narration.
3. **Writes captions** (SRT and VTT) from the script, and embeds them in the video.
4. **Assembles** `video.mp4` with ffmpeg, and writes `transcript.md` (the narration with every code file shown as text, as the Video best practices ask) `thumbnail.png` (a draft thumbnail in the layout of the Figma Video thumbnail generator) and `thumbnail-text.md` (the same title and subtitle, for making or adjusting the thumbnail in Figma).
5. **Evaluates** the result and writes `eval.md`:
   - transcribes each scene's audio back to text with [faster-whisper](https://github.com/SYSTRAN/faster-whisper) and compares it word by word with the script, flagging scenes above 10% word error rate;
   - checks that highlighted lines contain the code the narration talks about (`must_contain`);
   - checks that each scene is between 2 and 30 seconds;
   - checks the Learn WordPress lesson rules: the first scene is a title card, a learning outcome is stated in the first three scenes (with a note when it uses "In this lesson you will learn…", which the handbook asks to vary), and every text and background colour pair reaches WCAG AA contrast.

Every frame carries the line "AI-generated narration (Kokoro-82M) · draft for review".

## What the evaluation caught

In a [test with WordPress terms](examples/pronunciation-probe/scenes.json), the voice pronounced `wp_enqueue_script` as "and q" and `esc_attr` as "adder". A scene can have a separate `say` text for the voice while the captions keep the correct code name, but whether a phonetic fix sounds right still has to be checked by ear. The evaluation narrows down what to listen to; it does not replace listening.

### Pronunciation glossary

`pronunciation.json` lists terms with how they are pronounced and where that comes from. Each entry has:

- `ipa`: the pronunciation a published source gives, in IPA (General American where the source lists several);
- `source`: that source, such as the term's Wiktionary entry, a standard, or the project itself;
- `say`: how the voice is told to say it, in ordinary words, for example `"JSON"` → `"Jason"`.

The build turns `say` into phonemes for Kokoro and compares them with the source's IPA, ignoring stress and length marks. The evaluation report lists every entry with both pronunciations and the source, and fails when they don't match or an entry has no source. For example, Kokoro on its own says "Gutenberg" with a "gyoo" sound; the check flags that against the dictionary's /ˈɡutn̩ˌbɝɡ/. The report also lists technical terms in the narration that have no glossary entry yet, so you know what to listen to.

Only the voice changes: captions and the transcript keep the real term. A lesson can add its own entries with a `"pronunciation"` object in its `scenes.json`. Terms with no published pronunciation, such as most function names, still need a human listening pass. Thanks to laxmariappan (Training team) for suggesting a glossary.

See a [sample evaluation report](docs/sample-eval.md).

## Requirements

- macOS (tested on macOS 27, Apple silicon); Linux should work with `CHROME` set
- Python 3.12, ffmpeg, Google Chrome

```sh
brew install python@3.12 ffmpeg
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
./scripts/fetch-assets.sh   # WordPress logo, EB Garamond and Inter fonts for the slides
```

The first run downloads the Kokoro and Whisper models (about 500 MB in total). The first lesson in another language also downloads Supertonic 3 and the multilingual Whisper model.

## Usage

```sh
.venv/bin/python -m lvideo.build examples/13-theme-template
```

Output goes to `examples/13-theme-template/out/`: `video.mp4`, `captions.srt`, `captions.vtt`, `transcript.md`, `thumbnail.png`, `thumbnail-text.md`, `eval.md`, and each scene's image and audio. The command exits with code 1 when a check fails.

To render only the thumbnail, without narration: `python -m lvideo.build examples/13-theme-template --thumbnail-only`.

Options: `--voice <kokoro voice>` (default `af_heart`), `--skip-eval`. Set `CHROME` to use another Chrome binary.

## scenes.json

```json
{
  "title": "Rendering plugin data: Theme template",
  "voice": "af_heart",
  "thumbnail": { "layout": "block-text", "palette": "light", "font": "serif" },
  "scenes": [
    { "type": "intro", "kicker": "Intermediate Plugin Developer", "heading": "Rendering plugin data", "narration": "…" },
    { "type": "bullets", "heading": "Learning objectives", "items": ["Recognize…", "Choose…"],
      "narration": "By the end of this lesson, you will be able to…" },
    { "type": "code", "file": "single-book.php", "highlight": ["12-18"],
      "must_contain": ["while ( have_posts() )", "endwhile"], "narration": "…" },
    { "type": "tree", "heading": "Your theme", "items": ["theme/", "  single-book.php"], "narration": "…" },
    { "type": "chain", "heading": "Template fallback", "items": ["single-book.php", "single.php", "index.php"], "narration": "…" },
    { "type": "divider", "kicker": "Next", "heading": "Custom templates", "narration": "…", "say": "optional text for the voice only" }
  ]
}
```

### Thumbnails

`thumbnail.png` follows the Components page of the [Figma Video thumbnail generator](https://www.figma.com/community/file/1375107797467980582). Choose it in `scenes.json`:

```json
"thumbnail": { "layout": "block-text", "palette": "light", "font": "serif" }
```

**Lessons** (`"kind": "lesson"`, the default) use one of the General layouts, in any of the generator's four colour variants and with a serif (default) or sans-serif title:

| `layout` | Figma component | Needs `image` |
|---|---|---|
| `text` (default) | Text serif / Text sans serif | no |
| `block-text` | Block text: the title in a selected block with the block toolbar | no |
| `text-editor` | Text + Editor: the title above the editor's top toolbar | no |
| `text-image` | Text + Image block: a tall image on the right | yes |
| `image-text` | Text block + Image: a tall image on the left, the title in a selected block | yes |
| `circle-image` | Circle image: a round image in dashed circles | yes |

`palette`: `pomegranate` (Pomegranate gradient, default), `light` (Light gradient), `blue`, `dark-blue`. `image` is a file next to `scenes.json` (CC0, no recognisable people) or `"scene:N"` to use scene N of the video, for example the code. `title` and `subtitle` default to the intro scene's heading and kicker.

**Series** have one fixed design each, as in the generator: `workshop` (Online Workshop), `event` (WordPress Event; `label` sets the event's name), `developer-hours` (`lines`: up to two monospace sentences) and `briefing` (WP Briefing; `episode`). Only series show a `speaker` name. No thumbnail shows a face or photo of a person, and lesson thumbnails show no instructor name, as the Learn handbook asks.

## Languages

Set `"language"` in `scenes.json` (default `"en"`):

- **English** uses [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache 2.0) and the pronunciation glossary.
- **Chinese** (`"zh"`) also uses Kokoro-82M, with voices such as `zf_xiaoxiao`. English words inside Chinese text, such as "WordPress", are not pronounced well, so check them by ear.
- **30 other languages** use [Supertonic 3](https://huggingface.co/Supertone/supertonic-3) (OpenRAIL), which also runs on your computer: Arabic, Bulgarian, Croatian, Czech, Danish, Dutch, Estonian, Finnish, French, German, Greek, Hindi, Hungarian, Indonesian, Italian, Japanese, Korean, Latvian, Lithuanian, Polish, Portuguese, Romanian, Russian, Slovak, Slovenian, Spanish, Swedish, Turkish, Ukrainian and Vietnamese, with voices `F1`–`F5` and `M1`–`M5`.

The check uses the multilingual Whisper model in the lesson's language, comparing Chinese and Japanese character by character. For English code names, give the voice a phonetic `say` text in the lesson's language (for example "singl buk točka pe ha pe" for `single-book.php` in Croatian); captions keep the real name. [`examples/13-rendering-plugin-data-hr`](examples/13-rendering-plugin-data-hr) is a Croatian trial of the full lesson. Languages other than English are experimental: in the Croatian trial, a native speaker heard pauses in the wrong places and wrong word stress, which the voice gives no way to correct. Fixing that by hand took longer than recording the narration, so for Croatian a human voice is the better choice, and the tool is still useful for the slides, captions and transcript.

That makes 32 languages. WordPress is translated into 139; these two voices cover about a quarter of them. Models that cover more languages (such as OmniVoice or Meta's MMS) are licensed for non-commercial use only, so they are not included.

## Style

The look follows what Learn WordPress lesson videos for developers use, checked on 21 December 2026:

- **Title card and text slides**: blue background (`#2334AD`, sampled from the Training team's [title card template](https://docs.google.com/presentation/d/1MO3waL9tX8DSroif5SD6EtTnlMmv9k6TvqTxXxXa9Wo/edit)), white EB Garamond text, and the W logo with "Learn.WordPress.org" at the bottom, as in the published [Beginner WordPress Developer](https://learn.wordpress.org/course/beginner-wordpress-developer/) lessons. The module goes at the top of the title card, the lesson title in the middle.
- **Code**: a light editor window at 1920×1080, as the [Video best practices](https://make.wordpress.org/training/handbook/guidelines/video-best-practices/) ask.
- **Lesson structure**: a title card, then the learning outcome at the start, as in [Lesson structure](https://make.wordpress.org/training/handbook/lessons/lesson-structure/).

The handbook names no template for slides inside lesson videos, so the slide layout copies the published lessons. If the Training team shares one, it replaces this.

## Limitations

- Still images only: no screen recording of a live site yet.
- Languages other than English have no dictionary-based pronunciation check yet, only the speech recognition check, and need a native speaker's listening pass.
- Captions are timed proportionally to text length within each scene, not word by word.
- Mispronounced function names need a human listening pass.
- No screen recording or real-time typing yet; the handbook prefers code written in real time where possible.
- `thumbnail.png` follows the generator's components but is made in HTML, not Figma, and leaves out the guest faces. The handbook asks for thumbnails from the Figma generator, so treat it as a draft and make the final one in Figma if the Training team asks for it.

## AI use

This tool, and parts of its code, were built with help from Claude (Anthropic), and reviewed and tested by me. The narration it produces is AI-generated and is labelled as such on every frame.

## License

GPL-2.0-or-later. Sample code in `examples/` comes from the Learn WordPress lesson drafts. The WordPress logo and the EB Garamond and Inter fonts are not included; `scripts/fetch-assets.sh` downloads them from WordPress.org.
