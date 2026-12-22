# Film style — grade, burned-in captions, music tracks, day card, freeze, late title

Read this at step 5 when writing a film's cut list and at step 7 when dressing it. Every key is
optional and absent means off. All times are seconds of the source clip, so captions and freezes
move with a trim; `scripts/check_cut_list.py` reports one the trim has cut away.

## In the cut list

```json
{"card": "e01-1-preview", "shots": [
   {"file": "A.MP4", "in": 12.0, "out": 16.0, "audio": "keep",
    "captions": [{"kind": "speech", "in": 12.4, "out": 14.0, "text": "ที่นี่สวยมาก"},
                 {"kind": "comment", "in": 14.2, "out": 15.8, "text": "(พูดไปกินไป)", "pos": [0.7, 0.3]}]},
   {"file": "B.MP4", "in": 3.0, "out": 8.0, "audio": "music-only", "title": true}]},
{"card": "e01-2-day-two", "day_card": {"title": "วันที่ 2", "sub": "7 SEP"}, "shots": [
   {"file": "C.MP4", "in": 5.0, "out": 9.0, "audio": "keep", "grade": "{film},curves=master='0/0 0.5/0.58 1/1'",
    "freeze": {"at": 7.0, "hold": 1.0, "bw": true},
    "captions": [{"kind": "place", "in": 5.2, "out": 6.8, "text": "ตลาดเช้า"},
                 {"kind": "comment", "in": 7.0, "out": 7.0, "text": "(อุ๊ย)"}]}]}
```

- **`captions`**: `speech` sits at the bottom, `place` at the top left, `comment` is centred on `pos`
  (fractions of the width and height). `<br>` breaks a line; long Thai has no spaces to wrap on, and
  the renderer warns when a line runs off the screen. Keep comments off faces: look at the frame.
- **`freeze`**: holds the frame at `at`, silent under the music, then the shot goes on. `bw` turns
  the held frame black-and-white. A caption whose `in` and `out` both equal `at` shows during the
  hold only.
- **`title`**: the title card plays over this shot instead of the first; the shots before it are the
  opening preview, and stamps start after the title's beat. One shot at most.
- **`day_card`**: a full-screen card before the beat's first shot, `day_card_hold` seconds (1.6).
- **`grade`**: replaces the film grade for this shot; `{film}` inserts it, `""` turns it off.

`beat_seconds` and `episode_seconds` stay sums of the shots; freezes and day cards add to them.

## In `series.json`

- **`grade`**: an ffmpeg filter chain run in 10-bit RGB. The template's lifts the blacks, rolls off
  the highlights and eases saturation. Compare a few real frames, faces included, before the draft.
- **`bed`**: a list per episode plays several tracks, in order. `from` and `to` are beat cards, both
  inclusive, defaulting to the first and last beat. Adjacent tracks crossfade over `bed_crossfade`
  seconds (3.0) centred on the cut; a beat between two tracks plays with natural sound only. Every
  track follows the one ducking envelope. Name each in `text.credit`, lines split by `<br>`.
- **`stamp_hold`: 0** turns beat stamps off, for a film that uses `place` captions.
- **`design`**: `speech_*`, `comment_*`, `place_*`, `day_*`, `caption_*` sizes and colours, defaults
  in `scripts/textlayers.py`; `design.fonts` `speech`, `comment`, `place` are files in one directory.

Speech captions feed `scripts/build_subtitles.py`: with any in the cut list, the SRT is exactly
those. Machine-transcribed speech is a draft until someone who speaks the language checks it by ear.
