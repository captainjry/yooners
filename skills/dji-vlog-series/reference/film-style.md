# Film style — defaults, looks, captions, prints, lettered title, blur, music tracks, day card, freeze

Read this at step 5 when writing a film's cut list and at step 7 when dressing it. Every key is
optional and absent means off. All times are seconds of the source clip, so captions and freezes
move with a trim; `scripts/check_cut_list.py` reports one the trim has cut away.

## Defaults for a film

Start from these; each came from a correction by a viewer of a finished draft. The user's own answer wins.

- **The subject is the trip and the people on it.** No invented theme, no film about learning to film.
- **Hold a view until it has been seen.** A pan runs to its end, a walk into a room reaches the window.
  When a line or a view is cut off, make the film longer; a runtime target never justifies it.
- **Show each place once.** Two clips of one view feel like a mistake even when the camera moves
  differently: keep the better one and extend it. The opening preview is the exception.
- **Photos go over the video as small prints**, near the moment they were taken. Full-screen photos in a
  row at the end feel like a slideshow.
- **No date or month on screen.** A day card says "Day 2"; dates belong in the description.
- **One plain caption face, small.** The template's Noto Sans Thai sizes; bigger and playful faces were
  turned down as loud.
- **Approve a new look on a short sample.** Render 30 to 60 s of the scenes that show it (`--beats`),
  before spending a full render on it.

## In the cut list

```json
{"card": "e01-1-preview", "shots": [
   {"file": "A.MP4", "in": 12.0, "out": 16.0, "audio": "keep",
    "captions": [{"kind": "speech", "in": 12.4, "out": 14.0, "text": "ที่นี่สวยมาก"},
                 {"kind": "comment", "in": 14.2, "out": 15.8, "text": "(พูดไปกินไป)", "pos": [0.7, 0.3]}]},
   {"file": "B.MP4", "in": 3.0, "out": 8.0, "audio": "music-only", "title": true}]},
{"card": "e01-2-day-two", "day_card": {"title": "วันที่ 2", "sub": "THE MARKET"}, "shots": [
   {"file": "C.MP4", "in": 5.0, "out": 9.0, "audio": "keep", "grade": "{night}",
    "prints": [{"image": "harbour.png", "in": 5.4, "out": 8.6, "pos": [0.82, 0.46]}],
    "freeze": {"at": 7.0, "hold": 1.0, "bw": true},
    "blur": {"in": 7.5, "out": 9.0, "keys": [{"at": 7.5, "rect": [0.60, 0.50, 0.12, 0.30]},
                                              {"at": 8.4, "rect": [0.72, 0.46, 0.12, 0.30]}]},
    "captions": [{"kind": "place", "in": 5.2, "out": 6.8, "text": "ตลาดเช้า", "sub": "MORNING MARKET"},
                 {"kind": "comment", "in": 7.0, "out": 7.0, "text": "(อุ๊ย)"}]}]}
```

- **`captions`**: `speech` sits at the bottom, `place` at the top left, `comment` is centred on `pos`
  (fractions of the width and height). `<br>` breaks a line; long Thai has no spaces to wrap on, and
  the renderer warns when a line runs off the screen. A `place` takes a smaller second line, `sub`. Keep comments off faces: look at the frame.
- **`freeze`**: holds the frame at `at`, silent under the music, then the shot goes on. `bw` turns
  the held frame black-and-white. A caption whose `in` and `out` both equal `at` shows during the
  hold only.
- **`blur`**: hides a private detail. `rect` is `[x, y, width, height]` in fractions of the screen;
  the box moves in straight lines between the keys, holds before the first and after the last, and
  is as large as the largest `rect`. Inside it the picture is averaged to about six pixels across,
  so text is unreadable. For a hand-held shot add a key wherever the motion changes speed,
  every 0.1 s in a fast pan. Then render that beat, extract **every** frame of the range and look.
  Each shot that uses the clip needs its own `blur`.
- **`prints`**: photo prints laid on the shot, centred on `pos`. Each drops in over 0.4 s and fades out; one whose
  `out` lies past the shot leaves with the cut. See *Photo prints* below.
- **`title`**: the title card plays over this shot instead of the first; the shots before it are the
  opening preview, and stamps start after the title's beat. One shot at most.
- **`day_card`**: a full-screen card before the beat's first shot, `day_card_hold` seconds (1.6).
- **`gain`**: this shot's own sound level, in place of its `shot_volume` (1.0 = as recorded, 2.0 = +6 dB).
  Clips are recorded at very different levels: even out the jumps `scripts/check_draft.py` reports,
  keeping each true peak under about -3 dBFS.
- **`grade`**: replaces the film grade for this shot; `{film}` inserts it, `{night}` the look of that name,
  `""` turns it off. Never hide a private detail in here: nobody will find it again.

`beat_seconds` and `episode_seconds` stay sums of the shots; freezes and day cards add to them.

## In `series.json`

- **`grade`**, **`looks`**, **`look_limits`**: see *Colour* below.
- **`prints`**: the folder of the print PNGs, `assets/prints` in the project by default. `print_tone`
  replaces the colour the photos are toned with.
- **`bed`**: a list per episode plays several tracks, in order. `from` and `to` are beat cards, both
  inclusive, defaulting to the first and last beat. Adjacent tracks crossfade over `bed_crossfade`
  seconds (3.0) centred on the cut; a beat between two tracks plays with natural sound only. Every
  track follows the one ducking envelope. Name each in `text.credit`, lines split by `<br>`.
- **`episodes.01.title_sub`**: turns the title into the lettered one: large tilted letters that write
  on over the picture, a brush stroke, and this small second line (`""` for none). A title in Thai
  is always lettered. Place it over a calm shot; `design.lettering_pos` moves its centre.
- **`stamps.json`**: a value may be `{"text": "ตลาดเช้า", "sub": "MORNING MARKET"}`. Such a stamp, or
  one with Thai in it, is drawn like a `place` caption; without a `sub` the second line is the time
  of day.
- **`text.end_last`, `end_last_sub`, `credit`**: with Thai in any of them the end card uses the title
  lettering, with `end_last_sub` as the smaller second line.
- **`stamp_hold`: 0** turns beat stamps off, for a film that uses `place` captions.
- **`design`**: `speech_*`, `comment_*`, `place_*`, `day_*`, `lettering_*`, `caption_*` sizes and colours, defaults
  in `scripts/textlayers.py`; `design.fonts` `speech`, `comment`, `place`, `title` are files in one directory.

## Colour

A look is an ffmpeg filter chain run in 10-bit RGB. The template's softens contrast, rolls the
highlights down to a warm paper white, and takes a good part of the saturation out of greens and cyans
only, so foliage stops shouting while skin keeps its colour.

One curve does not fit every light. The template holds the same colour part with four curves, chosen by the
mean brightness (0 to 255) of the clip, limits in `look_limits`:

| Look | Brightness | Why |
|---|---|---|
| `day` | from 115 | bright sky and leaves: middle pulled down |
| `grade`, the film's own | 95 to 115 | ordinary light |
| `night` | under 95 | middle kept, so faces stay visible |
| `dark` | by hand | shadows lifted, for a dim room or deep shade where a face is lost. Not for a night sky: that is meant to be black, and lifting it shows the noise |

1. `python scripts/shot_looks.py --config series.json 01 --compare <dir>` measures every shot and writes
   sheets of real frames, ungraded beside graded.
2. Look at faces, sky and the darkest shot, then show the user the sheets and let them pick. Offer the
   template's look against one gentler or stronger version, not five.
3. `--write` puts the chosen look on each shot that has no `grade` yet. Brightness is taken per clip, so
   two shots of one clip never differ. Move a shot by hand where the number misleads, such as a face
   against a window, or one dark shot in a bright clip.

These looks are for footage recorded in a normal colour profile, which already has its contrast. A log
recording (DJI D-Log M) looks flat and grey and needs the maker's conversion first, as a `lut3d` at the
front of each look; that path has not been proven here.

## Photo prints

`scripts/draw_prints.py` turns phone photos into prints with a zigzag paper edge, a safety pin and a short
label, listed in `<project>/prints.json` (format in its docstring). `width` is on a 4K canvas; 640 to
1000 leaves room for the video.

- Place a print over sky, wall or foliage, off faces and captions, and near the moment it shows. Look at a frame of the draft.
- Leave it up 5 to 10 s, and have it gone before a comment caption appears. Two at once is the most a shot carries.
- The label is two or three words in the couple's own voice; they approve the words.

`reference/intake.md` says how to take photos from the phone without harming them.

## Subtitles

Speech captions feed `scripts/build_subtitles.py`: with any in the cut list, the SRT is exactly
those. Machine-transcribed speech is a draft until someone who speaks the language checks it by ear.
