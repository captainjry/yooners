"""Film style: freeze and day-card timing, captions, lettered title, blur, photo prints, looks, music tracks.

  python filmstyle.py --selftest

Imported by build_episodes.py, build_subtitles.py and check_cut_list.py, so the picture, the SRT
and the validator place every caption with the same arithmetic. Optional cut-list keys:

  shot  "captions": [{"kind": "speech|comment|place", "in": 12.4, "out": 14.0, "text": "...",
                      "pos": [0.7, 0.3]}]     pos: comment only, centre as a fraction of the screen;
                                              "sub": place only, a smaller second line
        "blur": {"in": 9.5, "out": 11.0, "keys": [{"at": 9.5, "rect": [x, y, w, h]}, ...]}
                                              rect in fractions of the screen, moving between keys
        "prints": [{"image": "harbour.png", "in": 9.5, "out": 14.0, "pos": [0.82, 0.46]}]
                                              pos: centre as a fraction of the screen
        "freeze": {"at": 13.2, "hold": 1.0, "bw": true}
        "grade": "<ffmpeg filters>"           "title": true
  beat  "day_card": {"title": "...", "sub": "..."}

All times are seconds of the source clip. <br> in a text breaks the line. Captions, and any
title, stamp or end card with Thai in it, are written as ASS and drawn by ffmpeg's libass, which
shapes Thai; Pillow without raqm misplaces its vowels and tone marks.
"""
import math
import re
import sys
from fractions import Fraction
from pathlib import Path

from PIL import ImageFont

CAPTION_KINDS = ("speech", "comment", "place")
DAY_CARD_HOLD = 1.6
CAPTION_FONTS = {
    "speech": "assets/fonts/IBMPlexSansThai-SemiBold.ttf",
    "comment": "assets/fonts/Mali-Bold.ttf",
    "place": "assets/fonts/Prompt-SemiBold.ttf",
    "title": "assets/fonts/Pattaya-Regular.ttf",
}
THAI = re.compile("[\u0e00-\u0e7f]")
BLUR_CELLS = 6                    # the short side of a blurred box is averaged down to this many pixels
LINE_BREAK = re.compile(r"<br\s*/?>|\n")
LOOK_NAME = re.compile(r"\{(\w+)\}")


# --- timing -------------------------------------------------------------------------------

def frame_rate(value):
    """Frames per second as a number, from 25 or from an exact ratio such as "24000/1001"."""
    return float(Fraction(str(value)))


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
    return int(round(cfg.get("day_card_hold", DAY_CARD_HOLD) * frame_rate(cfg.get("fps", 25))))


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
    shot_seconds = shot_screen_frames(shot, fps) / fps
    for caption in shot.get("captions", []):
        first = max(caption["in"], shot["in"])
        last = min(caption["out"], shot["out"])
        end = min(screen_time(shot, last, fps, is_end=True), shot_seconds)
        if caption["out"] >= shot["out"]:           # the cut is rounded to whole frames, so end with it
            end = shot_seconds
        event = {
            "kind": caption["kind"],
            "text": caption["text"],
            "pos": caption.get("pos"),
            "sub": caption.get("sub", ""),
            "start": shot_start + screen_time(shot, first, fps),
            "end": shot_start + end,
        }
        events.append(event)
    return events


def blur_errors(blur):
    """Mistakes in one shot's blur, or an empty list."""
    if not blur:
        return []
    if not blur.get("keys") or blur["in"] >= blur["out"]:
        return ["needs in < out and at least one key"]
    problems = []
    times = [key["at"] for key in blur["keys"]]
    if times != sorted(set(times)):
        problems.append("keys must be in time order")
    for key in blur["keys"]:
        if len(key["rect"]) != 4 or not (0 < key["rect"][2] <= 1 and 0 < key["rect"][3] <= 1):
            problems.append(f"rect {key['rect']} is not [x, y, width, height] in fractions of the screen")
    return problems


def blur_box(shot, width, height):
    """The blur on a width x height picture, in shot time: a box of one size that covers every key.

    Returns its even pixel size and the points of its left and top edge, kept inside the picture.
    """
    keys = shot["blur"]["keys"]
    box_width = min(width, 2 * math.ceil(max(key["rect"][2] for key in keys) * width / 2))
    box_height = min(height, 2 * math.ceil(max(key["rect"][3] for key in keys) * height / 2))
    left_points, top_points = [], []
    for key in keys:
        x, y, w, h = key["rect"]
        left = (x + w / 2) * width - box_width / 2
        top = (y + h / 2) * height - box_height / 2
        at = key["at"] - shot["in"]
        left_points.append({"t": at, "v": round(min(max(left, 0), width - box_width), 1)})
        top_points.append({"t": at, "v": round(min(max(top, 0), height - box_height), 1)})
    return box_width, box_height, left_points, top_points


def print_errors(shot):
    """Mistakes in one shot's photo prints, or an empty list."""
    problems = []
    for photo in shot.get("prints", []):
        label = f"print {photo.get('image')!r}"
        missing = [key for key in ("image", "in", "out", "pos") if key not in photo]
        if missing:
            problems.append(f"{label} has no {', '.join(missing)}")
            continue
        if len(photo["pos"]) != 2 or not all(0 <= p <= 1 for p in photo["pos"]):
            problems.append(f"{label} pos must be [x, y], each 0 to 1")
        if photo["in"] >= photo["out"]:
            problems.append(f"{label} in {photo['in']} >= out {photo['out']}")
        elif photo["out"] <= shot["in"] or photo["in"] >= shot["out"]:
            problems.append(f"{label} {photo['in']}-{photo['out']} is outside the shot, it would never show")
    return problems


def print_windows(shot):
    """The shot's prints in seconds of the cut. One that outlasts the shot leaves with the cut, unfaded."""
    windows = []
    for photo in shot.get("prints", []):
        window = {
            "image": photo["image"],
            "pos": photo["pos"],
            "appears": max(photo["in"], shot["in"]) - shot["in"],
            "leaves": None if photo["out"] >= shot["out"] else photo["out"] - shot["in"],
        }
        windows.append(window)
    return windows


def resolve_grade(grade, film_grade, looks):
    """`grade` with {film} and every {name} from the config's `looks` written out."""
    named = dict(looks, film=film_grade)

    def look(match):
        if match[1] not in named:
            raise SystemExit(f"grade {grade!r}: no look named {match[1]!r} in series.json")
        return named[match[1]]
    return LOOK_NAME.sub(look, grade)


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
            errors += [f"{where}: blur {problem}" for problem in blur_errors(shot.get("blur"))]
            errors += [f"{where}: {problem}" for problem in print_errors(shot)]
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
                if caption.get("sub") and caption.get("kind") != "place":
                    errors.append(f"{label} sub is for place captions")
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
        raise SystemExit("design.fonts speech, comment, place and title must sit in one directory")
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


def title_lines(event, design, canvas, fonts):
    """The lettered film title over live picture: big tilted letters that write on from the left, a
    brush stroke under them, and a small spaced second line."""
    width, height = canvas
    look = design.d
    letters = CaptionFont(fonts["title"], design.px("lettering_size"))
    widest = max(letters.width(line) for line in LINE_BREAK.split(event["text"]))
    fit = min(1.0, 0.86 * width / widest)
    letter_height = letters.em_px * fit
    size = letters.ass_size * fit
    text_width = widest * fit
    centre, middle = look["lettering_pos"][0] * width, look["lettering_pos"][1] * height
    rows = len(LINE_BREAK.split(event["text"]))
    tilt = look["lettering_tilt"]
    stroke_width = text_width * 0.62
    stroke_height = letter_height * 0.12
    stroke_y = middle + letter_height * (0.52 + 0.62 * (rows - 1))
    sub_y = stroke_y + letter_height * 0.26
    text = ass_text(event["text"])
    begin, end = ass_time(event["start"]), ass_time(event["end"])

    def write_on(delay, duration):
        left, right = centre - text_width * 0.6, centre + text_width * 0.6
        return (f"\\clip({left:.0f},0,{left:.0f},{height})"
                f"\\t({delay},{delay + duration},\\clip({left:.0f},0,{right:.0f},{height}))")

    drop = letter_height * 0.035
    soft = letter_height * 0.035
    shadow = (f"{{\\pos({centre:.0f},{middle + drop:.0f})\\frz{tilt}\\fs{size:.1f}\\1c&H000000&\\1a&H28&"
              f"\\blur{soft:.1f}\\fad(0,500){write_on(0, 900)}}}{text}")
    face = (f"{{\\pos({centre:.0f},{middle:.0f})\\frz{tilt}\\fs{size:.1f}\\fad(0,500){write_on(0, 900)}}}{text}")
    w, h = stroke_width, stroke_height
    path = (f"m 0 {h:.0f} b {w * .30:.0f} {h * .10:.0f} {w * .70:.0f} {-h * .05:.0f} {w:.0f} {h * .25:.0f} "
            f"b {w * .72:.0f} {h * .45:.0f} {w * .34:.0f} {h * .62:.0f} 0 {h:.0f}")
    stroke = (f"{{\\pos({centre:.0f},{stroke_y:.0f})\\frz{tilt}\\1c{ass_colour(look['comment_color'])}&"
              f"\\fad(0,500){write_on(700, 500)}\\p1}}{path}")
    lines = [f"Dialogue: 0,{begin},{end},title,,0,0,0,,{shadow}",
             f"Dialogue: 1,{begin},{end},title,,0,0,0,,{face}",
             f"Dialogue: 1,{begin},{end},title,,0,0,0,,{stroke}"]
    if event["sub"]:
        sub = CaptionFont(fonts["place"], design.px("lettering_sub_size"))
        spacing = sub.em_px * 0.14
        small = (f"\\pos({centre:.0f},{sub_y:.0f})\\frz{tilt}\\fn{sub.name}\\fs{sub.ass_size:.1f}\\fsp{spacing:.1f}")
        late = "\\alpha&HFF&\\t(900,1300,\\alpha&H00&)\\t({out},{end},\\alpha&HFF&)"
        length = int((event["end"] - event["start"]) * 1000)
        late = late.replace("{out}", str(length - 500)).replace("{end}", str(length))
        lines.append(f"Dialogue: 1,{begin},{end},title,,0,0,0,,{{{small}\\bord{sub.em_px * .03:.1f}"
                     f"\\3c{ass_colour(look['caption_outline'])}&\\blur{sub.em_px * .03:.1f}{late}}}{ass_text(event['sub'])}")
    return lines


def build_ass(events, design, canvas, fonts, fps):
    """(ASS document, warnings) for events on one timeline.

    Besides the caption kinds: "day" (day-card text), "title" (lettered title), "end" (end card).
    ASS times are whole centiseconds, so a text ending on a cut could still show on the next shot's
    first frame. Every time is therefore moved half a frame early, between two frames.
    """
    half_frame = 0.5 / fps
    events = [dict(event, start=max(0.0, event["start"] - half_frame), end=event["end"] - half_frame)
              for event in events]
    width, height = canvas
    look = design.d
    speech = CaptionFont(fonts["speech"], design.px("speech_size"))
    comment = CaptionFont(fonts["comment"], design.px("comment_size"))
    place = CaptionFont(fonts["place"], design.px("place_size"))
    day = CaptionFont(fonts["place"], design.px("day_size"))
    day_sub = CaptionFont(fonts["place"], design.px("day_sub_size"))
    place_sub = CaptionFont(fonts["place"], design.px("place_sub_size"))
    end = CaptionFont(fonts["title"], design.px("day_size"))
    end_sub = CaptionFont(fonts["place"], design.px("place_sub_size"))
    end_credit = CaptionFont(fonts["place"], design.px("end_credit_size"))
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
        style("title", CaptionFont(fonts["title"], design.px("lettering_size")), look["paper"], 0, 0, 5),
        style("end", end, look["ink"], 0, 0, 5),
        style("day", day, look["ink"], 0, 0, 5),
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    warnings = []
    for event in events:
        kind = event["kind"]
        if kind == "title":
            lines += title_lines(event, design, canvas, fonts)
            continue
        text = ass_text(event["text"])
        if kind == "speech":
            font, tags, centre = speech, "", 0.5
        elif kind == "comment":
            centre, middle = event["pos"] or look["comment_pos"]
            font = comment
            tags = f"{{\\pos({centre * width:.0f},{middle * height:.0f})\\fad(120,120)}}"
        elif kind == "place":
            font, tags, centre = place, "{\\fad(350,350)}", None
            if event["sub"]:
                text += f"\\N{{\\fs{place_sub.ass_size:.2f}\\fsp{place_sub.em_px * .08:.1f}}}{ass_text(event['sub'])}"
        elif kind == "end":
            font, tags, centre = end, "{\\fad(800,0)}", 0.5
            if event["sub"]:
                text += (f"\\N{{\\fn{end_sub.name}\\fs{end_sub.ass_size:.2f}\\c{ass_colour(look['accent'])}&}}"
                         f"{ass_text(event['sub'])}")
            if event["credit"]:
                credit_bottom = height - design.px("end_credit_bottom")
                lines.append(f"Dialogue: 0,{ass_time(event['start'])},{ass_time(event['end'])},end,,0,0,0,,"
                             f"{{\\an2\\pos({width / 2:.0f},{credit_bottom:.0f})\\fn{end_credit.name}\\fs{end_credit.ass_size:.2f}"
                             f"\\c{ass_colour(look['accent'])}&\\fad(800,0)}}{ass_text(event['credit'])}")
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

    moving = dict(plain, blur={"in": 1.5, "out": 4.0, "keys": [
        {"at": 2.0, "rect": [0.1, 0.1, 0.2, 0.2]}, {"at": 3.0, "rect": [0.9, 0.1, 0.1, 0.4]}]})
    assert blur_box(moving, 1000, 500) == (200, 200, [{"t": 1.0, "v": 100.0}, {"t": 2.0, "v": 800}],
                                           [{"t": 1.0, "v": 0}, {"t": 2.0, "v": 50.0}]), blur_box(moving, 1000, 500)
    assert blur_errors(moving["blur"]) == []
    assert len(blur_errors({"in": 1, "out": 2, "keys": [{"at": 2, "rect": [0, 0, 9, 9]}, {"at": 1, "rect": [0]}]})) == 3

    good_print = {"image": "a.png", "in": 0.5, "out": 3.0, "pos": [0.8, 0.4]}
    assert print_errors(dict(plain, prints=[good_print])) == []
    assert print_windows(dict(plain, prints=[good_print, dict(good_print, **{"in": 2.0, "out": 9.0})])) == [
        {"image": "a.png", "pos": [0.8, 0.4], "appears": 0.0, "leaves": 2.0},
        {"image": "a.png", "pos": [0.8, 0.4], "appears": 1.0, "leaves": None}]
    assert len(print_errors(dict(plain, prints=[
        {"image": "a.png"}, dict(good_print, pos=[1570, 500]), dict(good_print, out=0.2), dict(good_print, out=0.9)]))) == 4

    assert resolve_grade("{night},{film}", "eq=gamma=1", {"night": "hue=s=0"}) == "hue=s=0,eq=gamma=1"
    try:
        resolve_grade("{dusk}", "", {})
    except SystemExit:
        pass
    else:
        raise AssertionError("accepted an unknown look")

    beat = {"day_card": {"title": "Day 2"}}
    assert day_card_frames(beat, {"fps": 25, "day_card_hold": 2.0}) == 50
    assert day_card_frames({}, {}) == 0

    film_rate = frame_rate("24000/1001")
    assert day_card_frames(beat, {"fps": "24000/1001", "day_card_hold": 2.0}) == 48
    for hundredths in range(100, 400):              # no text on the first frame of the next shot
        shot = {"in": 0.0, "out": hundredths / 100, "captions": [{"kind": "speech", "in": 0, "out": 9, "text": "x"}]}
        event = caption_events(shot, 7 / film_rate, film_rate)[0]
        next_shot = (7 + shot_screen_frames(shot, film_rate)) / film_rate
        shown_until = round((event["end"] - 0.5 / film_rate) * 100) / 100
        assert next_shot - 1 / film_rate < shown_until < next_shot, shot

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
