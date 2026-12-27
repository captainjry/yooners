# dji-vlog-series

An agent skill that turns a folder of raw camera clips (DJI, phone, action cam) into one travel film
per trip, or an episode series when you ask for one, plus a vertical teaser: footage indexing,
storyboard, cut lists, 4K proxies, rendering with colour looks, captions, photo prints and music, a shot-by-shot review, QC, loudness normalization and a YouTube upload sheet.

Proven on 168 clips (3.1 h) → ten 4K episodes + a 39 s short, and on 89 clips (29 min) → two 4K
episodes + a 20 s reel, then one 15-minute 4K film.

Everything renders with ffmpeg; the title card, place stamps, end card and thumbnails are PNGs
drawn with Pillow, and captions are drawn by ffmpeg's libass. No browser, no compositor, no Node.

The agent follows `SKILL.md` step by step. You stay in charge of two gates: approving the
storyboard, and locking the cut before the final renders. Uploading stays with you.

## Contents

```
SKILL.md       the workflow: 12 steps, each with a completion criterion
reference/     detail for each stage (intake interview, footage index, storyboard & cuts, build, film style, review, render, QC, publish)
scripts/       the tools (Python and POSIX sh); run any with --help or read its header
templates/     BRIEF.md, HANDOFF.md, cut-list worker brief, series.json config
```

## Requirements

- **ffmpeg / ffprobe** on `PATH`, built with libass if the film has captions. Homebrew's plain `ffmpeg`
  has no libass: install `ffmpeg-full` and put its `bin` first on `PATH`. No GPU is needed; the scripts
  use an NVIDIA card or Apple's video engine when there is one (`reference/render.md`, "Video hardware")
- **Python 3.10+** with `Pillow` (text layers, prints and thumbnails), `numpy` (draft check, covering
  noises), `faster-whisper` (transcription; much quicker on an NVIDIA card, and it cannot use a Mac's GPU) and `librosa` (teaser tempo measurement)
- A POSIX shell for the `.sh` scripts (Git Bash works on Windows)

That is the whole toolchain. One optional extra: with
[FilmCraft](https://github.com/storytold/filmcraft) 0.7.2+ installed and `FILMCRAFT_CLI` pointing
at its `filmcraft-cli`, you can drag cuts on a timeline (`reference/timeline-review.md`).

## Self-test

Prove the render toolchain on any machine in a minute or two, with no footage:

```sh
python scripts/hardware.py        # what this machine will render with, and whether it can draw captions
python scripts/fetch_fonts.py --out /tmp/fixture/fonts
python scripts/make_fixture.py --out /tmp/fixture --fonts /tmp/fixture/fonts
python scripts/build_episodes.py --config /tmp/fixture/series.json --draft   # must print PASS
```

## Install

Claude Code, as a plugin (brings `social-reel` with it):

```
/plugin marketplace add captainjry/yooners
/plugin install vlog@yooners
```

Other agents:

```sh
npx skills add captainjry/yooners --skill dji-vlog-series -g -a <agent>
```

`<agent>` is `codex`, `cursor`, `gemini-cli`, `github-copilot`, `opencode`, `windsurf`, or any
other agent the CLI supports; list several to install for each. Omit `-g` to scope it to the
current project. See the [root README](../../README.md#install) for skills folders and a manual
install without Node.

Then ask your agent to "turn this footage folder into a vlog series". In Claude Code you can also type
`/vlog:dji-vlog-series`.

### Agents other than Claude Code

`SKILL.md` uses the open Agent Skills format (YAML frontmatter plus markdown), so any agent that loads
skills runs it; an agent without skills support can read `SKILL.md` as plain instructions. A few parts
assume Claude Code:

| Part | Claude Code | Elsewhere |
|---|---|---|
| Step 5, one subagent per episode | Subagents | Run the worker brief once per episode, sequentially |
| Step 8, a reviewer who has not seen the edit | A subagent | A new session with the draft and `reference/review.md` |
| Step 7, sourcing music | A media skill, if installed | Pick cleared beds yourself and record the credit line |
| Step 12, teaser via `/social-reel` | Reel skill | Cut the teaser by hand from the cut lists |

## Platform notes

The workflow was built on Windows, and the renderer's self-test also passes on an Apple silicon Mac. The
memory figure in the progress lines is measured on Windows only and reads 0 elsewhere.

## License

MIT — see [LICENSE](../../LICENSE).
