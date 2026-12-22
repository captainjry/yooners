"""Film style: freeze and day-card timing, burned-in captions, music tracks.

  python filmstyle.py --selftest

Imported by build_episodes.py, build_subtitles.py and check_cut_list.py, so the picture, the SRT
and the validator place every caption with the same arithmetic. Optional cut-list keys:

  shot  "captions": [{"kind": "speech|comment|place", "in": 12.4, "out": 14.0, "text": "...",
                      "pos": [0.7, 0.3]}]     pos: comment only, centre as a fraction of the screen
        "freeze": {"at": 13.2, "hold": 1.0, "bw": true}
        "grade": "<ffmpeg filters>"           "title": true
  beat  "day_card": {"title": "...", "sub": "..."}

All times are seconds of the source clip. <br> in a text breaks the line. Captions are written as
ASS and drawn by ffmpeg's libass, which shapes Thai; Pillow without raqm misplaces its vowels and
tone marks.
"""
import re
import sys
from pathlib import Path

from PIL import ImageFont

CAPTION_KINDS = ("speech", "comment", "place")
DAY_CARD_HOLD = 1.6
CAPTION_FONTS = {
    "speech": "assets/fonts/IBMPlexSansThai-SemiBold.ttf",
    "comment": "assets/fonts/Mali-Bold.ttf",
    "place": "assets/fonts/Prompt-SemiBold.ttf",
}
LINE_BREAK = re.compile(r"<br\s*/?>|\n")


# --- timing -------------------------------------------------------------------------------

def shot_cut_frames(shot, fps):
    """Frames the shot takes from its clip."""
    return int(round(round(shot["out"] - shot["in"], 6) * fps))


def freeze_frames(shot, fps):
    """(index of the frozen frame inside the shot, frames it is held for), or None."""
    freeze = shot.get("freeze")
    if not freeze:
        return None
    last_frame = shot_cut_frames(shot, fps) - 1
    frozen_frame = min(last_frame, int(round((freeze["at"] - shot["in"]) * fps)))
    held_frames = int(round(freeze["hold"] * fps))
    return frozen_frame, held_frames


def shot_screen_frames(shot, fps):
    """Frames the shot occupies on screen, the freeze included."""
    freeze = freeze_frames(shot, fps)
    held_frames = freeze[1] if freeze else 0
    return shot_cut_frames(shot, fps) + held_frames


def day_card_frames(beat, cfg):
    """Frames the beat's day card takes before its first shot."""
    if not beat.get("day_card"):
        return 0
    return int(round(cfg.get("day_card_hold", DAY_CARD_HOLD) * cfg.get("fps", 25)))


def screen_time(shot, source_time, fps, is_end=False):
    """Seconds from the start of the shot at which `source_time` of the clip is on screen.

    An end that falls exactly on the freeze includes the hold, a start does not.
    """
    elapsed = source_time - shot["in"]
    freeze = freeze_frames(shot, fps)
    if not freeze:
        return elapsed
    freeze_at = shot["freeze"]["at"]
    after_hold = source_time > freeze_at or (is_end and source_time == freeze_at)
    return elapsed + freeze[1] / fps if after_hold else elapsed


def caption_events(shot, shot_start, fps):
    """The shot's captions clipped to the cut, with start/end in seconds on the timeline."""
    events = []
    for caption in shot.get("captions", []):
        first = max(caption["in"], shot["in"])
        last = min(caption["out"], shot["out"])
        event = {
            "kind": caption["kind"],
            "text": caption["text"],
            "pos": caption.get("pos"),
            "start": shot_start + screen_time(shot, first, fps),
            "end": shot_start + screen_time(shot, last, fps, is_end=True),
        }
        events.append(event)
    return events


def style_errors(cut):
    """Every mistake in the film-style keys of one cut list, as printable lines."""
    errors = []
    title_shots = 0
    for beat in cut["beats"]:
        if beat.get("day_card") and not beat["day_card"].get("title"):
            errors.append(f"{beat['card']}: day_card has no title")
        for shot in beat["shots"]:
            where = f"{beat['card']}: {shot['file']} {shot['in']}-{shot['out']}"
            title_shots += bool(shot.get("title"))
            freeze = shot.get("freeze")
            if freeze and not shot["in"] <= freeze["at"] <= shot["out"]:
                errors.append(f"{where}: freeze at {freeze['at']} is outside the shot")
            if freeze and freeze["hold"] <= 0:
                errors.append(f"{where}: freeze hold must be above 0")
            for caption in shot.get("captions", []):
                label = f"{where}: caption {caption.get('text', '')!r}"
                if caption.get("kind") not in CAPTION_KINDS:
                    errors.append(f"{label} kind {caption.get('kind')!r}, not one of {CAPTION_KINDS}")
                if not caption.get("text", "").strip():
                    errors.append(f"{label} is empty")
                pos = caption.get("pos")
                if pos is not None and (caption.get("kind") != "comment" or len(pos) != 2
                                        or not all(0 <= p <= 1 for p in pos)):
                    errors.append(f"{label} pos is for comments: [x, y], each 0 to 1")
                on_freeze = bool(freeze) and caption["in"] == caption["out"] == freeze["at"]
                if caption["in"] >= caption["out"] and not on_freeze:
                    errors.append(f"{label} in {caption['in']} >= out {caption['out']}")
                elif not on_freeze and (caption["out"] <= shot["in"] or caption["in"] >= shot["out"]):
                    errors.append(f"{label} {caption['in']}-{caption['out']} is outside the shot, it would never show")
    if title_shots > 1:
        errors.append(f'{title_shots} shots carry "title": true; one at most')
    return errors


# --- music --------------------------------------------------------------------------------

def track_windows(tracks, beat_spans, crossfade):
    """Place each track of a `bed` list on the timeline.

    beat_spans: [(card, start, end)] in seconds. Every change is centred on the cut, so a track
    ending where the next begins gives a crossfade, and a skipped beat gives natural sound only.
    fade_in / fade_out are start times or None; "from" and "to" default to the first and last beat.
    """
    cards = [card for card, _, _ in beat_spans]
    windows = []
    previous_last = -1
    for track in tracks:
        first_card = track.get("from", cards[0])
        last_card = track.get("to", cards[-1])
        for card in (first_card, last_card):
            if card not in cards:
                raise SystemExit(f"bed {track['track']}: no beat {card!r} in the cut list")
        first, last = cards.index(first_card), cards.index(last_card)
        if first > last:
            raise SystemExit(f"bed {track['track']}: starts at {first_card} but ends earlier, at {last_card}")
        if first <= previous_last:
            raise SystemExit(f"bed {track['track']}: starts at {first_card}, where the previous track still plays")
        previous_last = last
        fade_in = max(0.0, beat_spans[first][1] - crossfade / 2) if first > 0 else None
        fade_out = beat_spans[last][2] - crossfade / 2 if last < len(cards) - 1 else None
        window = {
            "track": track["track"],
            "start": fade_in or 0.0,
            "fade_in": fade_in,
            "fade_out": fade_out,
        }
        windows.append(window)
    return windows


# --- captions as ASS ----------------------------------------------------------------------

def caption_fonts(cfg, project):
    """{kind: font file}, all in the one directory libass is pointed at."""
    chosen = cfg.get("design", {}).get("fonts") or {}
    fonts = {kind: (project / chosen.get(kind, default)).resolve() for kind, default in CAPTION_FONTS.items()}
    for path in fonts.values():
        if not path.exists():
            raise SystemExit(f"caption font missing: {path}  (run scripts/fetch_fonts.py or set design.fonts)")
    if len({path.parent for path in fonts.values()}) > 1:
        raise SystemExit("design.fonts speech, comment and place must sit in one directory")
    return fonts


def ass_colour(hexstr):
    red, green, blue = hexstr[1:3], hexstr[3:5], hexstr[5:7]
    return f"&H00{blue}{green}{red}"


def ass_time(seconds):
    centiseconds = int(round(seconds * 100))
    minutes, centiseconds = divmod(centiseconds, 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{centiseconds // 100:02d}.{centiseconds % 100:02d}"


def ass_text(text):
    escaped = text.replace("\\", "/").replace("{", "\\{").replace("}", "\\}")
    return LINE_BREAK.sub(r"\\N", escaped)


class CaptionFont:
    """One TTF at a design size. ASS sizes a font by its line height, the design block by its em."""
    def __init__(self, path, em_px):
        self.face = ImageFont.truetype(str(path), 1000)
        family, style = self.face.getname()
        self.name = family if style == "Regular" else f"{family} {style}"
        self.em_px = em_px
        self.ass_size = em_px * sum(self.face.getmetrics()) / 1000

    def width(self, line):
        return self.face.getlength(line) * self.em_px / 1000


def build_ass(events, design, canvas, fonts):
    """(ASS document, warnings) for events on one timeline; day-card events have kind "day"."""
    width, height = canvas
    look = design.d
    speech = CaptionFont(fonts["speech"], design.px("speech_size"))
    comment = CaptionFont(fonts["comment"], design.px("comment_size"))
    place = CaptionFont(fonts["place"], design.px("place_size"))
    day = CaptionFont(fonts["place"], design.px("day_size"))
    day_sub = CaptionFont(fonts["place"], design.px("day_sub_size"))
    outline = ass_colour(look["caption_outline"])

    def style(name, font, colour, border, shadow, align, side=0.0, bottom_or_top=0.0):
        return (f"Style: {name},{font.name},{font.ass_size:.2f},{ass_colour(colour)},&H00000000,{outline},"
                f"&H80000000,0,0,0,0,100,100,0,0,1,{border:.2f},{shadow:.2f},{align},"
                f"{side:.0f},{side:.0f},{bottom_or_top:.0f},1")

    border = design.px("caption_border")
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        style("speech", speech, look["speech_color"], border, 0, 2, 0, design.px("speech_bottom")),
        style("comment", comment, look["comment_color"], border * 1.4, 0, 5),
        style("place", place, look["paper"], border * 0.5, border * 0.7, 7, design.px("place_left"), design.px("place_top")),
        style("day", day, look["ink"], 0, 0, 5),
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    warnings = []
    for event in events:
        kind = event["kind"]
        text = ass_text(event["text"])
        if kind == "speech":
            font, tags, centre = speech, "", 0.5
        elif kind == "comment":
            centre, middle = event["pos"] or look["comment_pos"]
            font = comment
            tags = f"{{\\pos({centre * width:.0f},{middle * height:.0f})\\fad(120,120)}}"
        elif kind == "place":
            font, tags, centre = place, "{\\fad(350,350)}", None
        else:
            font, tags, centre = day, "{\\fad(200,0)}", 0.5
            if event["sub"]:
                text += (f"\\N{{\\fs{day_sub.ass_size:.2f}\\c{ass_colour(look['accent'])}&}}"
                         f"{ass_text(event['sub'])}")
        widest = max(font.width(line) for line in LINE_BREAK.split(event["text"]))
        left = design.px("place_left") if centre is None else centre * width - widest / 2
        if left < 0 or left + widest > width:
            warnings.append(f"{kind} {event['text']!r} runs off the screen: break it with <br> or move it")
        lines.append(f"Dialogue: 0,{ass_time(event['start'])},{ass_time(event['end'])},{kind},,0,0,0,,{tags}{text}")
    return "\n".join(lines) + "\n", warnings


def filter_path(path):
    """A file path quoted for an option value inside a filter script."""
    escaped = Path(path).as_posix().replace(":", "\\:").replace("'", "'\\\\\\''")
    return f"'{escaped}'"


def run_selftest():
    fps = 25
    plain = {"file": "a.MP4", "in": 1.0, "out": 5.0}
    assert shot_screen_frames(plain, fps) == 100
    assert screen_time(plain, 3.0, fps) == 2.0

    frozen = dict(plain, freeze={"at": 3.0, "hold": 1.0, "bw": True}, captions=[
        {"kind": "speech", "in": 0.0, "out": 2.0, "text": "clipped at the in-point"},
        {"kind": "comment", "in": 3.0, "out": 3.0, "text": "only while frozen", "pos": [0.5, 0.2]},
        {"kind": "speech", "in": 3.5, "out": 9.0, "text": "after the freeze, clipped at the out-point"}])
    assert shot_screen_frames(frozen, fps) == 125
    assert freeze_frames(frozen, fps) == (50, 25)
    spans = [(e["start"], e["end"]) for e in caption_events(frozen, 10.0, fps)]
    assert spans == [(10.0, 11.0), (12.0, 13.0), (13.5, 15.0)], spans
    at_the_end = dict(plain, freeze={"at": 5.0, "hold": 0.4})
    assert freeze_frames(at_the_end, fps) == (99, 10)
    assert style_errors({"beats": [{"card": "one", "shots": [frozen, at_the_end]}]}) == []

    bad = dict(plain, title=True, freeze={"at": 9.0, "hold": 0}, captions=[
        {"kind": "shout", "in": 2.0, "out": 3.0, "text": "x"},
        {"kind": "speech", "in": 2.0, "out": 3.0, "text": "x", "pos": [0.5, 0.5]},
        {"kind": "comment", "in": 2.0, "out": 3.0, "text": "x", "pos": [900, 0.5]},
        {"kind": "speech", "in": 6.0, "out": 7.0, "text": "x"},
        {"kind": "speech", "in": 3.0, "out": 3.0, "text": "x"}])
    errors = style_errors({"beats": [{"card": "one", "day_card": {"sub": "x"}, "shots": [bad, bad]}]})
    assert len(errors) == 1 + 2 * 7 + 1, errors

    beat = {"day_card": {"title": "Day 2"}}
    assert day_card_frames(beat, {"fps": 25, "day_card_hold": 2.0}) == 50
    assert day_card_frames({}, {}) == 0

    beats = [("a", 0.0, 10.0), ("b", 10.0, 30.0), ("c", 30.0, 40.0), ("d", 40.0, 60.0)]
    windows = track_windows([{"track": "x", "to": "a"}, {"track": "y", "from": "b", "to": "b"},
                             {"track": "z", "from": "d"}], beats, 3.0)
    assert [(w["start"], w["fade_in"], w["fade_out"]) for w in windows] == [
        (0.0, None, 8.5), (8.5, 8.5, 28.5), (38.5, 38.5, None)], windows
    for tracks in ([{"track": "x"}, {"track": "y", "from": "b"}], [{"track": "x", "from": "nowhere"}],
                   [{"track": "x", "from": "c", "to": "b"}]):
        try:
            track_windows(tracks, beats, 3.0)
        except SystemExit:
            continue
        raise AssertionError(f"accepted {tracks}")

    assert ass_time(3725.456) == "1:02:05.46"
    assert ass_text("a{b}<br>c") == "a\\{b\\}\\Nc"
    assert ass_colour("#FFE45C") == "&H005CE4FF"
    print("selftest: all assertions passed")


if __name__ == "__main__":
    if sys.argv[1:] != ["--selftest"]:
        raise SystemExit("usage: python filmstyle.py --selftest")
    run_selftest()
