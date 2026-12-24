# QC — step 10

QC an episode as soon as it renders PASS and hand it over clean; the user uploads one at a time,
so a clean episode delivered now beats ten delivered together.

## Per-file block

`sh scripts/qc_episode.sh <final>.mp4 --expect-duration 405.8 --expect-size 3840x2160`

`--expect-duration` is `total_seconds` from the episode's `eNN.chapters.json`, written by the
render.

| Check | Command | Expected |
|---|---|---|
| geometry / duration | `ffprobe -show_entries format=duration:stream=codec_name,width,height` | h264, target size, aac, duration matching the cut list |
| black frames | `blackdetect=d=0.4:pic_th=0.98` | 0 |
| frozen picture | `freezedetect=n=0.001:d=2` | one hit only, at the end card (plus any `freeze` or day card held 2 s or longer) |
| silence | `silencedetect=n=-50dB:d=3` | none, or the end card only |
| loudness | `ebur128=peak=true` | I ≈ −20 LUFS, true peak < −1 dBFS |
| text luminance | `python <social-reel>/scripts/text_luminance.py --video <final> --at <t> --band x0,y0,x1,y1` on one stamped frame | brightest pixel 255 for white type |

A freeze anywhere but the end card, or a black run, is a bad source range rather than an encode
fault: find the shot in the cut list, fix it there, re-render.

For a film, also run `scripts/check_draft.py` on the final and open its sheets (`reference/review.md`). The
draft passed them, but the final is another render, and it is the file people see.

## Look at the contact sheet

```
ffmpeg -i <final>.mp4 -vf "fps=1/20,scale=320:-1,tile=7x3" -frames:v 1 <qc>/E06-sheet.png
```

One pass, one image, then **read it**. This is the only check that catches the failures the
filters miss: a wrong clip in the cut, a sideways shot, a stamp rendered upside down or clipped,
a shot that is black to the eye but not to `blackdetect`. Trailing empty tiles are grid padding
when `duration / 20 < 21`, not missing footage.

## Loudness normalization

Loudness came out inconsistent across the series — −17.7 to −25 LUFS — because the pipeline has no
normalization stage: each episode's level is whatever its shot gains and bed envelope produced.
Normalize as a separate pass:

`sh scripts/normalize_loudness.sh <final>.mp4 --target -20 --tp -1.5 --lra 14`

Two-pass linear `loudnorm` with the measured values from pass 1, `-c:v copy` so the picture is
untouched and the pass takes minutes rather than an hour. The script moves the original to
`qc/<name>.pre-loudnorm.mp4` and keeps it.

A film with long quiet scenes may not reach the target this way without its peaks passing the limit.
Raise it by a fixed gain into a limiter instead, picture copied, and measure again:
`-c:v copy -af "volume=5.5dB,aresample=192000,alimiter=limit=0.80:attack=5:release=80:level=false,aresample=48000"`.
YouTube turns loud videos down and leaves quiet ones quiet, so −20 LUFS plays softer than most; it is
kept for the room it leaves between a quiet view and a laugh.

**Normalize before upload.** Re-normalizing an episode already on YouTube means re-uploading it,
which loses the video's URL, views and comments.

## What to record

Write one `qc/eNN-qc.txt` per episode holding the raw output of each check plus a one-line verdict,
and keep the contact sheet beside it. That file is what a later session reads instead of re-running
an hour of sweeps, and it is the evidence behind the status you report.

Report rendered and uploaded as separate columns. An episode being rendered and QC-clean says
nothing about whether it is live.
