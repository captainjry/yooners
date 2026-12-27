# Render — step 9

One episode per invocation, one ffmpeg graph, straight from the proxies:

```
python scripts/build_episodes.py --config series.json 04          # final 4K
python scripts/build_episodes.py --config series.json 04 --draft  # 1080p proof
```

Every path comes from `series.json`; the only arguments are the episode number and the flags.
`--help` lists them all — the ones that carry a decision:

- **`--draft`** halves the canvas and drops to a fast preset, into `draft_output`. Use it for the
  lock gate (step 8) and for any graph change you want to see before paying for a final.
- **`--force`** rebuilds an existing output. Without it an episode whose final exists is
  skipped, so a relaunch resumes a series where it stopped. A split render reuses every part whose
  graph, captions and sources are unchanged, so after a small edit only the touched parts render. To
  render everything again, delete `<out>/parts/`.
- **`--jobs N`** sets how many parts render at once: 3 for a draft and 2 for a final by default.
  Use 1 when graphics or main memory is short; on a Mac the two are the same memory.
- **`--cpu`** uses `libx264` even when there is a GPU, for when the hardware gives a bad picture or is
  busy. A machine without a GPU does not need the flag.
- **`--beats 2-3`** renders one beat range to its own file, for looking at a fix without the
  episode around it. Not how a final is produced.
- **`--dry-run`** writes `eNN.cmd.txt` and `eNN.filter.txt` and stops — the graph to read when you
  are asking what the renderer will actually do.

## Video hardware

Every script that encodes asks `scripts/hardware.py` which engine works on this machine, so the same
commands and the same `series.json` run anywhere. It encodes one frame to find out, because ffmpeg lists
encoders the machine has no hardware for. The first line of a run names the engine. The quality settings of
each engine are in that file, chosen to look alike; their numbers are different scales and cannot be
compared.

Finish a film on the machine that started its final. The encoder is part of what decides whether a part is
reused, so another machine renders every part again.

## The split

Over `--split` shots (default 10) the picture renders in beat-range parts at **final** settings
into `<out>/parts/`, and the sound is mixed in one pass over the whole episode; the join is
`ffmpeg -f concat -c copy` with the audio muxed in. Automatic, frame-exact, and the bed has no
seam because it was never cut. No user action, no separate join command.

Before each part, the proxies are stream-copied up to just past each cut (`cut-*` folders, removed
afterwards). ffmpeg reads every input to its end, so a clip used in five scenes used to be decoded
five times in full. Never replace this with `-t` on the input: that ends the whole output early.

The split exists because ffmpeg reads ahead on every open input — about 0.5 GB per 4K shot — so a
single graph over a long episode grows past what the machine has.

## How long it takes

Measured on a 15-minute film with captions and the template's looks, RTX 3060 and i5-13500:

| Run | Time |
|---|---|
| 4K final, two parts at once | 1491 s, 0.6× realtime; 7.3 GB of memory, 6.9 GB on the card |
| 4K final again after a change in one beat | 110 s, the other parts reused |
| 1080p draft, three parts at once | 455 s; 226 s with a grade of curves alone |

The card decodes and encodes; the grade runs on the CPU and is the limit, so a fast CPU helps more than a
fast card. An Apple M4 took half as long as that PC on a 120-frame graded 4K clip, but a laptop without a
fan can slow down over a long render. On 100 frames of one 4K clip it took
8.1 s, of which 2.8 s was only the way to RGB and back, and a baked `lut3d` of the same look took 7.4 s, so
a LUT is not worth the trouble. A plainer grade is what buys time. Give the user a time from the
progress lines of the running job, not from this table.

## Reading the run

Progress prints every ~10 s with frames, fps, speed, ETA and peak RSS. Per episode the run writes
`eNN.log` (the ffmpeg stderr) and `eNN.chapters.json` — `[{card, start_seconds, stamp}]` plus
`total_seconds` and `frames` — which is what steps 10 and 11 read for expected duration, expected
frame count and chapter timestamps.

The last line is an ffprobe check of the container's packet count against the frame count the
plan computed:

- **PASS** — frame-exact; hand it to QC.
- **FAIL** — the file is short or long. Read `eNN.log`, fix the cause, re-render with `--force`.
  Do not patch a FAIL file.

A non-zero ffmpeg exit prints the last 12 log lines and stops the run.

## Re-rendering after a lock change

Re-render only the episodes that changed, either with `--force` or by moving the old final into
`<final>/superseded-<date>/` first — keep it until the new one passes QC. Stamp text changes are
picked up automatically: the layer PNGs are redrawn on every run.

## Self-test

The renderer can be proved end to end in under a minute, with no real footage:

```
python scripts/make_fixture.py --out <dir> --fonts <project>/assets/fonts
python scripts/build_episodes.py --config <dir>/series.json --draft
```

It must print PASS. Add `--film` to the first command for a fixture that uses every film-style
feature. `filmstyle.py`, `check_draft.py` and `cover_noises.py` each take `--selftest`, which renders nothing.
Run them after changing the graph, or on a new machine before trusting a first real render.

## Process hygiene

- **Stop a render by PID, never by image name.** The agent itself may run on node or Python, and the
  machine may hold other ffmpeg work. List the render's own processes by command line, then kill the Python driver
  and its ffmpeg child:
  `Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'build_episodes|ffmpeg' } | Select ProcessId, ParentProcessId, Name, CommandLine`
  then `Stop-Process -Id <pid>`; on macOS and Linux, `pgrep -fl 'build_episodes|ffmpeg'` then
  `kill <pid>`. A part that dies half-written has no matching `.key` file, so the next run renders it again.
- **Keep other heavy ffmpeg off the machine while a final renders.** It costs speed, not
  correctness — a QC sweep alongside a render finishes both, slower.

## Known limitation

In split mode a stamp on a beat shorter than `stamp_hold` is clipped at the part boundary. Either
give the beat more shots or accept the shorter stamp.

Parts split on beats only: a beat of many quick shots renders in one graph however many it holds.
Break a 4K beat of more than about 15 shots into two beats.
