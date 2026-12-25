---
name: dji-vlog-series
description: >
  Turn a folder of raw camera clips (DJI, phone, action cam) into one travel film per trip, or a
  multi-episode vlog series on request, plus its vertical teaser. Use to plan, cut, render, QC, or
  re-render one: footage indexing, cut lists, proxies, ffmpeg renders with colour looks, burned-in
  captions (Thai included), phone-photo prints and several music tracks, shot-by-shot review, loudness QC, and the YouTube upload sheet.
---

# DJI vlog series

Take a card of raw clips to one **film** per trip and one teaser. Split a trip into N episodes only
when the user asks for episodes. A film is a series of one: episode `01` holds every beat, and
`"format": "film"` in `series.json` takes the episode number off the title card, the thumbnail and
the file name. Proven on 168 clips (3.1 h) →
ten 4K episodes + a 39 s short, and on 89 clips (29 min) → two 4K episodes + a 20 s reel, then one
15-minute 4K film.

The toolchain is ffmpeg, ffprobe, Python (Pillow, faster-whisper) and a POSIX shell. The picture is
straight cuts, a title card, place stamps, an end card and music; a film can add colour looks, burned-in
captions, photo prints, day cards and freeze frames (`reference/film-style.md`). Every one of those is an ffmpeg
filter, a PNG drawn by `scripts/textlayers.py`, or an ASS caption. No browser, no compositor.

`scripts/` holds the tools; every path is an argument or lives in `series.json`. Copy
`templates/series.json` into the project root and fill it before step 6.

**Placeholders**: `<project>` = the project dir (config, layers, fonts, music), `<review>` = the
sibling working dir holding indexes and logs, `<media>` = the scratch drive for proxies and
finals, `<source>` = the read-only originals.

## Steps

Work top to bottom. Two human gates (steps 4 and 8) stop the run until the user answers. Where a step
dispatches subagents and you have none, do their work yourself, one unit at a time.

1. **Metadata scan and intake interview.** ffprobe every source file into
   `source-metadata.json`; settle codec, fps, rotation tags, raw seconds per day. Then run the
   interview's rounds 1 and 2: which shoots are this trip, series or film, name and dates,
   audience, delivery, split and runtimes, look, music, teaser, privacy. Rounds 3 and 4 open
   after steps 2 and 3.
   *Done when* every source file appears in the JSON, and the interview's frontier is empty for
   rounds 1 and 2 with each answer in `series.json` or `BRIEF.md`.
   → `reference/intake.md`, `reference/footage-index.md`, `scripts/scan_footage.py`

2. **Visual index and contact sheets.** Extract three frames per clip, tile them into sheets,
   and look at every sheet. Write one `complete-visual-index.json` row per clip: scene, human
   content, priority `anchor|support|omit`, and a `privacy` note for anything on screen that must
   not be published (passwords, plates, documents).
   If you can watch video, watch every clip as well and write `RAW-NOTES.md`. For a long shoot, work out
   disk and usage first.
   *Done when* the index row count equals the clip count and each sheet has been viewed.
   → `reference/footage-index.md`, `scripts/scan_footage.py`

3. **Transcription.** faster-whisper `large-v3` locally, word timestamps, one JSON per clip. If you
   can hear audio, listen to the clips too; if not, tell the user you are working without sound.
   *Done when* `transcripts/_index.json` covers every clip and reports a language per clip.
   → `reference/footage-index.md`, `scripts/transcribe_all.py`

4. **Storyboard beat strip — gate.** One card per **beat** (3–6 beats per episode, or per
   chapter of a film: open on people, middle beats, close), each backed by a real extracted still logged in
   `storyboard-provenance.json`. Propose honest runtimes from raw seconds per day. The strip is
   one self-contained `strip.html`; present it and the cards in the reply, card by card.
   *Done when* the user approves the strip card by card; retired cards move to `retired-cards/`.
   → `reference/storyboard-and-cuts.md`, `scripts/build_storyboard.py`

5. **Cut lists.** Dispatch one subagent per episode (per chapter of a film, merged into
   `e01.json`) with the worker brief; each writes `clip-review/eNN.json` (beats → shots with in/out/why/audio/quote). Validate each with
   `scripts/check_cut_list.py`, then frame-verify the anchor shots.
   *Done when* every episode's list passes the validator and its `flags` list is empty or
   explained.
   → `reference/storyboard-and-cuts.md`, `templates/cut-list-worker.md`

6. **Proxies.** Cut proxies of only the used ranges at the **final** geometry and fps, rotation
   zeroed on wrongly-tagged clips. The proxy exists so every later ffmpeg pass reads one cheap,
   uniform H.264 file instead of seeking into HEVC originals.
   *Done when* every proxy probes at the target geometry and constant fps, and `_ranges.json`
   lists every clip the cut lists use.
   → `reference/build.md`, `scripts/make_proxies.py`

7. **Music, looks, stamps, captions, prints, thumbnails.** Fetch the fonts once; source cleared bed candidates
   per episode, or per mood of a film, and let the user pick; choose a film's look with them from real
   frames, then set its captions and photo prints, and get any new look approved on a 30–60 s sample; write evidence-backed place **stamps**; build subtitle
   sidecars; draw thumbnails with the same text renderer as the video.
   *Done when* each episode has a user-chosen bed, every beat has a stamp or a deliberate `null`,
   the `subtitles` block of `series.json` is filled for this series, each episode has an SRT
   and a thumbnail, and the music credit sits on the end card.
   → `reference/build.md`, `reference/film-style.md`, `scripts/shot_looks.py`, `scripts/draw_prints.py`,
   `scripts/build_subtitles.py`, `scripts/build_thumbnails.py`

8. **Draft, review and lock — gate.** Render every episode as a half-canvas draft (1080p from a 4K
   series, minutes each). Look at every shot, cut and caption of it, then have a reviewer who has not
   seen the edit go over it. Present the lock checklist: the drafts to watch, what the review
   found, the bed per episode, the stamps table, what to listen for, the thumbnails.
   *Done when* every review sheet has been opened, each finding is fixed or put to the user, and the
   user says locked; from here on only encoding changes.
   → `reference/review.md`, `reference/build.md`, `scripts/check_draft.py`, `scripts/build_episodes.py`

9. **Render.** One builder run per episode at final settings from the proxies, straight to the
   finals dir; a long episode splits into beat-range parts and rejoins itself. After lock changes,
   re-render only the episodes that changed.
   *Done when* every final exists at the target geometry and the builder printed PASS for it.
   → `reference/render.md`, `scripts/build_episodes.py`

10. **QC.** Per final: geometry, duration, blackdetect, freezedetect, silencedetect, loudness,
    and a contact sheet you actually look at. Then normalize loudness to −20 LUFS.
    Hand each clean episode over as soon as it is clean — the user uploads one at a time.
    *Done when* the file passes every check and the sheet shows real, upright footage in every tile.
    → `reference/qc.md`, `scripts/qc_episode.sh`, `scripts/normalize_loudness.sh`

11. **Publish sheet.** Write `YOUTUBE.txt`: title, description with chapter timestamps, tags,
    music credit, subtitle and thumbnail paths, per episode. When the user asks you to upload, follow
    its *At the upload* list.
    *Done when* every episode has all three blocks and the chapter times match the rendered file.
    → `reference/publish.md`

12. **Teaser.** Use the `social-reel` skill of this repo with this project as the footage source (it reads the cut
    lists, `human_audio_moments` and the proxies directly) and the audio mode the user wants.
    *Done when* that skill reports the reel rendered and its upload block sits in `YOUTUBE.txt`.

## Optional: timeline review

The user asks to drag cuts by hand and FilmCraft is already installed → `reference/timeline-review.md`.
Every other run takes cut changes as timecodes in chat.

## Standing rules

- Read the originals; write elsewhere. Every derived artefact lands in `<review>` or `<media>`.
- Report **rendered** and **uploaded** as separate columns; the user owns uploading.
- Two single sources: the cut list for timing, `series.json` for everything else about one
  series (design, text, language, place names, ASR fixes, thresholds). To change an output,
  change its source and regenerate.
- The scripts are **generic**: one copy serves every series. When a series needs something a
  script lacks, add a `series.json` key the script reads, defaulting to the old behaviour;
  cover the key in the script's `--selftest`; report the skill change to the user.
- Keep a decision log at the bottom of `BRIEF.md`: one dated line per decision, newest last.
  It is the single source of truth for what happened across sessions.
  → `templates/BRIEF.md`
- Hand unfinished renders to the next session through a handoff file.
  → `templates/HANDOFF.md`
- Optional routing, when the harness offers a choice of model or thinking level: a middle tier at low
  effort for procedural steps (scans, proxies, renders, QC), the best one at high effort for
  judgment (visual index, storyboard, cut lists, the fresh review), and the orchestrator stays in the main session.
- Say what you could not perceive. Levels are not listening and stills are not watching: report
  which one a claim rests on, and ask the user for the rest.

## Known limitations

- `storyboard-plan.json` is authored by hand; `scripts/build_storyboard.py` turns it into stills,
  provenance, cards and the strip.
- Contact-sheet tiles carry no labels: rows map to clips through `sheet-manifest.json`, in order.
- Subtitle cues split on word timestamps can cut a word in two in scripts without spaces; a
  native speaker checks the SRT at the lock.
- `scripts/build_thumbnails.py` draws text with Pillow and takes Latin only; for a Thai thumbnail use
  ImageMagick built with raqm, which shapes it. Thai in the title, stamps, end card,
  captions and day cards is drawn by libass, which shapes it.
- Text layers are drawn with FreeType, so a series first designed in CSS keeps its design but not
  a bit-identical raster. Sizes in `series.json` are canvas pixels tuned at 4K; a 1080p series
  sets `text_scale` 0.5.
