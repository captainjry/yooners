"""Step 9: render one finished episode per cut list with a single ffmpeg graph.

  python build_episodes.py --config series.json                 # every episode, final 4K
  python build_episodes.py --config series.json 01 --draft      # cheap 1080p proof
  python build_episodes.py --config series.json 01 --beats 2-3  # one beat range
  python build_episodes.py --config series.json --layers-only   # only the text PNGs
  --dry-run writes eNN.cmd.txt / eNN.filter.txt and stops; --force re-renders.
The video hardware is found by hardware.py; --cpu ignores it and uses libx264.
Over --split shots (10) the picture is rendered in beat-range parts and joined with -c copy, with
one pass for the sound: a single 4K graph grows by ~0.5 GB a shot because ffmpeg reads ahead.

Timing is on the frame grid: every shot is nf = round(dur*fps) frames and every beat, stamp and
card start is frames_so_far/fps, so sum(shot frames) + end-card frames == the container's frame
count (checked with ffprobe after the run). Shots are cut from the proxies in <proxies> using the
per-stem `offset` in _ranges.json (proxy time = source time - offset).

Text (title card, place stamps, end card) is drawn by textlayers.py into <project>/layers/eNN
(config `layers` overrides). Each overlay input spans the whole episode with its fades at absolute
times and is parked off-canvas outside its window, because ffmpeg's overlay ends the output at the
shorter input and loses frames when gated with enable=.

The looped music bed is shaped by one piecewise-linear `volume` expression (eval=frame) over the
points the automation lane used - title level over the opening, each shot's bed level with
BED_RAMP ramps, 0 by the end of the end card - and mixed with the shot audio in one amix. A `bed`
that is a list plays several tracks under that one envelope, each with its own fades on top.

Film style (all optional, see filmstyle.py): a colour grade, burned-in captions, photo prints, freeze
frames, day cards, and a title over a later shot than the first.
"""
import argparse, ctypes, hashlib, json, os, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hardware import ENGINES, graph_option, has_filter, video_engine
from textlayers import Design, render_title, render_stamp, render_end, render_day_card
from filmstyle import (BLUR_CELLS, THAI, blur_box, build_ass, caption_events, caption_fonts,
                       day_card_frames, filter_path, frame_rate, freeze_frames, print_windows, resolve_grade,
                       shot_cut_frames, shot_screen_frames, style_errors, track_windows)

AP = argparse.ArgumentParser()
AP.add_argument("--config", required=True, help="series.json (see templates/series.json)")
AP.add_argument("episodes", nargs="*", help='e.g. 04; empty = every episode in the config')
AP.add_argument("--draft", action="store_true", help="half-size, fast preset, into draft_output")
AP.add_argument("--beats", default="", help="inclusive beat range, e.g. 2-4")
AP.add_argument("--layers-only", action="store_true", help="write the text PNGs and stop")
AP.add_argument("--dry-run", action="store_true", help="write the command + filter script only")
AP.add_argument("--force", action="store_true", help="rebuild an existing output; unchanged parts of a split render are reused")
AP.add_argument("--cpu", action="store_true", help="use libx264 even when there is a GPU")
AP.add_argument("--split", type=int, default=10, metavar="SHOTS",
                help="max shots in one ffmpeg run; longer episodes render in beat-range parts "
                     "and are joined (0 = always one pass)")
AP.add_argument("--jobs", type=int, default=0, metavar="N",
                help="parts rendered at once (default 3 for a draft, 2 for a final); 1 if memory is short")
A = AP.parse_args()

CFG = json.load(open(A.config, encoding="utf-8"))
CFGDIR = Path(A.config).resolve().parent


def path(key, default=None):
    v = CFG.get(key, default)
    return None if v is None else (CFGDIR / v).resolve()


PROJ = path("project", ".")
CUTS = path("cut_lists")
STAMPS = json.load(open(path("stamps"), encoding="utf-8"))
PROXIES = path("proxies")
OUTDIR = path("output")
DRAFTDIR = path("draft_output") if CFG.get("draft_output") else OUTDIR / "draft"
LAYERS = path("layers") if CFG.get("layers") else PROJ / "layers"

RATE = str(CFG.get("fps", 25))          # as written, for ffmpeg: "24000/1001" stays exact
FPS = frame_rate(RATE)
CANVAS_W, CANVAS_H = CFG.get("canvas", [1920, 1080])
SLUG = CFG.get("slug", "series")
FORMAT = CFG.get("format", "series")   # "series" = numbered episodes, "film" = one long film
if FORMAT not in ("series", "film"): sys.exit(f'format must be "series" or "film", got {FORMAT!r}')
FILM = FORMAT == "film"
VOL = CFG.get("shot_volume", {"keep": 1.0, "duck": 0.6, "music-only": 0.3})
BED_LEVEL = CFG.get("bed_level", {"keep": 0.10, "duck": 0.20, "music-only": 0.45})
BED = CFG.get("bed", {})
BED_DIR = CFG.get("bed_dir", "assets/bgm")
BED_EXT = CFG.get("bed_ext", ".m4a")
BED_TITLE = CFG.get("bed_title_level", 0.45)
BED_RAMP = CFG.get("bed_ramp", 0.6)
BED_CROSSFADE = CFG.get("bed_crossfade", 3.0)
LOOKS = CFG.get("looks", {})
GRADE = resolve_grade(CFG.get("grade", ""), "", LOOKS)
PRINTS = path("prints") if CFG.get("prints") else PROJ / "assets" / "prints"
FADE = CFG.get("shot_edge_fade", 0.12)
TITLE_HOLD = CFG.get("title_hold", 4.2)
LABEL_HOLD = CFG.get("stamp_hold", 3.2)
END_HOLD = CFG.get("end_hold", 3.0)
EP = CFG["episodes"]
if FILM and len(EP) != 1: sys.exit('format "film" takes exactly one entry in `episodes`')
TEXT = CFG.get("text", {})
SERIES_LINE = TEXT.get("series_line", "SERIES · DATE")
FIRST_SERIES_LINE = TEXT.get("first_series_line", SERIES_LINE)
END_LAST = TEXT.get("end_last", "The end.")
END_LAST_SUB = TEXT.get("end_last_sub", SERIES_LINE + " · THE END")
END_SUB_FMT = TEXT.get("end_sub", "{batch} · " + SERIES_LINE)
TITLE_SUB_FMT = TEXT.get("title_sub", "{batch} · {stamp}" if FILM else "EPISODE {ep:02d} · {batch} · {stamp}")
CREDIT = TEXT.get("credit", "")
HANDLE = CFG.get("handle", 1.0)
END_FRAMES = int(round(END_HOLD * FPS))

DESIGN = Design(CFG, PROJ)


def r(x):
    return round(x, 3)


def f6(x):
    return f"{x:.6f}"


def time_of_day(fname):
    """Hour from a camera filename like PREFIX_YYYYMMDDhhmmss_NNNN_D.MP4."""
    m = re.search(r"\d{8}(\d{2})\d{4}", fname)
    h = int(m.group(1)) if m else 12
    return ("morning" if h < 11 else "midday" if h < 14 else
            "afternoon" if h < 17 else "evening" if h < 20 else "night")


def bed_file(stem):
    """<bed_dir>/<stem><bed_ext>, resolved against the config dir then the project dir."""
    if not stem:
        return None
    for base in (CFGDIR, PROJ):
        p = (base / BED_DIR / (stem + BED_EXT)).resolve()
        if p.exists():
            return p
    print(f"  ! bed {stem}{BED_EXT} not found under {BED_DIR}; rendering without a bed")
    return None


def bed_tracks(ep, beat_spans):
    """The episode's music as placed tracks: one bed from the start, or the entries of a list."""
    bed = BED.get(ep)
    if not isinstance(bed, list):
        file = bed_file(bed)
        return [{"file": file, "start": 0.0, "fade_in": None, "fade_out": None}] if file else []
    tracks = []
    for window in track_windows(bed, beat_spans, BED_CROSSFADE):
        file = bed_file(window["track"])
        if file:
            tracks.append(dict(window, file=file))
    return tracks


def shot_sounds(shot, proxy_start, fps):
    """The stretches of clip sound a shot plays; a freeze is silent and splits it in two."""
    cut_seconds = shot_cut_frames(shot, fps) / fps
    freeze = freeze_frames(shot, fps)
    if not freeze:
        return [{"ss": proxy_start, "at": 0.0, "seconds": cut_seconds}]
    frozen_frame, held_frames = freeze
    before = (frozen_frame + 1) / fps
    sounds = [{"ss": proxy_start, "at": 0.0, "seconds": before}]
    if cut_seconds > before:
        sounds.append({"ss": proxy_start + before, "at": before + held_frames / fps,
                       "seconds": cut_seconds - before})
    return sounds


# proxy offsets: _ranges.json from make_proxies.py, else the same min(in) - handle rule
def proxy_offsets():
    off = {}
    rng = PROXIES / "_ranges.json" if PROXIES else None
    if rng and rng.exists():
        for stem, v in json.load(open(rng, encoding="utf-8")).items():
            off[stem] = float(v.get("offset", 0.0))
    lowest = {}                     # fallback: make_proxies' own rule, over the whole series
    for p in sorted(CUTS.glob("e*.json")):
        if p.stem.endswith("-clips"):
            continue
        for b in json.load(open(p, encoding="utf-8"))["beats"]:
            for s in b["shots"]:
                stem = Path(s["file"]).stem
                lowest[stem] = min(lowest.get(stem, 1e9), s["in"])
    for stem, lo in lowest.items():
        off.setdefault(stem, max(0.0, lo - HANDLE))
    return off


PROXY_OFFSET = proxy_offsets()


def env_value(pts, x):
    """Linear value of the music-bed envelope at absolute time x."""
    if x <= pts[0]["t"]: return pts[0]["v"]
    if x >= pts[-1]["t"]: return pts[-1]["v"]
    for i in range(1, len(pts)):
        if pts[i]["t"] >= x:
            t0, v0 = pts[i - 1]["t"], pts[i - 1]["v"]; t1, v1 = pts[i]["t"], pts[i]["v"]
            return v1 if t1 == t0 else v0 + (v1 - v0) * (x - t0) / (t1 - t0)
    return pts[-1]["v"]


def slice_env(pts, a, b):
    """The whole-episode envelope restricted to [a, b], rebased to 0, with interpolated edges."""
    out = [{"t": 0.0, "v": r(env_value(pts, a))}]
    out += [{"t": r(p["t"] - a), "v": p["v"]} for p in pts if a < p["t"] < b]
    out.append({"t": r(b - a), "v": r(env_value(pts, b))})
    ded = []
    for p in out:
        if ded and abs(p["t"] - ded[-1]["t"]) < 1e-9: ded[-1] = p
        else: ded.append(p)
    return ded


def env_expr(pts):
    """Piecewise-linear envelope as one flat volume expression, evaluated per frame."""
    terms = []
    for i in range(len(pts) - 1):
        t0, v0 = pts[i]["t"], pts[i]["v"]; t1, v1 = pts[i + 1]["t"], pts[i + 1]["v"]
        if t1 - t0 < 1e-6:
            continue
        if abs(v1 - v0) < 1e-9:
            body = f"{v0:.4f}"
        else:                        # never emit "+-": ffmpeg's expression parser returns NaN
            body = (f"({v0:.4f}{'+' if v1 >= v0 else '-'}{abs(v1 - v0):.4f}"
                    f"*(t-{t0:.3f})/{t1 - t0:.3f})")
        terms.append(f"gte(t,{t0:.3f})*lt(t,{t1:.3f})*{body}")
    terms.append(f"gte(t,{pts[-1]['t']:.3f})*{pts[-1]['v']:.4f}")
    return "+".join(terms)


# --- plan ---------------------------------------------------------------------------------

def plan(ep, lo=None, hi=None):
    """Everything the graph needs: shots on the frame grid, beat rows, layer texts, bed points."""
    d = json.load(open(CUTS / f"e{ep}.json", encoding="utf-8"))
    beats = d["beats"]; nbeats = len(beats)
    errors = style_errors(d)
    if errors:
        sys.exit(f"e{ep}: the cut list has mistakes\n  - " + "\n  - ".join(errors))
    lo = lo or 1; hi = hi or nbeats
    if not (1 <= lo <= hi <= nbeats):
        sys.exit(f"e{ep}: --beats {lo}-{hi} outside 1-{nbeats}")
    frames = 0                      # absolute frames since the start of the episode
    off_frames = None               # frames before the selected range
    sel_end = 0
    shots, rows, env = [], [], []
    segments, events, beat_spans = [], [], []
    marked = [bi for bi, beat in enumerate(beats, 1) if any(s.get("title") for s in beat["shots"])]
    title_beat = marked[0] if marked else 1
    title_at = title_shot_len = None
    title_stamp = ""
    for bi, beat in enumerate(beats, 1):
        beat_frames = frames
        inrange = lo <= bi <= hi
        if inrange and off_frames is None:
            off_frames = beat_frames
        card_frames = day_card_frames(beat, CFG)
        if card_frames:
            env.append((frames / FPS, BED_LEVEL.get("music-only", 0.10)))
            if inrange:
                card_start = (frames - off_frames) / FPS
                segments.append({"day_card": card_frames})
                events.append({"kind": "day", "text": beat["day_card"]["title"],
                               "sub": beat["day_card"].get("sub", ""),
                               "start": card_start, "end": card_start + card_frames / FPS})
            frames += card_frames
        for si, s in enumerate(beat["shots"]):
            stem = Path(s["file"]).stem
            dur = round(s["out"] - s["in"], 6)
            nf = shot_cut_frames(s, FPS)
            mode = s.get("audio", "keep")
            env.append((frames / FPS, BED_LEVEL.get(mode, 0.10)))
            if inrange:
                start = (frames - off_frames) / FPS
                if s.get("title") or (not marked and bi == 1 and si == 0):
                    title_at, title_shot_len = start, dur
                ss = max(0.0, round(s["in"] - PROXY_OFFSET.get(stem, 0.0), 6))
                bw = bool(s.get("freeze", {}).get("bw"))
                shots.append({
                    "src": str(PROXIES / f"{stem}.mp4"), "ss": ss, "dur": dur, "nf": nf, "start": start,
                    "gain": s.get("gain", VOL.get(mode, 1.0)), "fade": min(FADE, dur / 3), "mode": mode,
                    "grade": resolve_grade(s.get("grade", GRADE), GRADE, LOOKS),
                    "prints": print_windows(s),
                    "source": s,
                    "freeze": freeze_frames(s, FPS), "bw": bw, "sounds": shot_sounds(s, ss, FPS),
                })
                segments.append({"shot": len(shots) - 1})
                events += caption_events(s, start, FPS)
            frames += shot_screen_frames(s, FPS)
        beat_spans.append((beat["card"], beat_frames / FPS, frames / FPS))
        if inrange:
            sel_end = frames
        place, place_sub = stamp_label(STAMPS.get(beat["card"]))
        tod = time_of_day(beat["shots"][0]["file"])
        text = f"{place} · {tod}" if place else tod.capitalize()
        if bi == title_beat:
            title_stamp = text
        if inrange:
            rows.append({"beat": bi, "card": beat["card"], "stamp": text,
                         "start": (beat_frames - off_frames) / FPS,
                         "stamp_at": (beat_frames + card_frames - off_frames) / FPS,
                         "show": bi > title_beat and LABEL_HOLD > 0})
            if rows[-1]["show"] and place and (place_sub or THAI.search(place)):
                rows[-1]["show"] = False                  # libass draws it, as a place caption
                stamp_at = rows[-1]["stamp_at"]
                events.append({"kind": "place", "text": place, "sub": place_sub or tod, "pos": None,
                               "start": stamp_at, "end": stamp_at + LABEL_HOLD})
    body_end = frames / FPS                                   # whole episode, for the envelope
    show_end = hi == nbeats
    body_frames = sel_end - off_frames
    total_frames = body_frames + (END_FRAMES if show_end else 0)

    # bed envelope: title level, per-shot levels with short ramps, fading over the end card
    pts = [{"t": 0, "v": BED_TITLE}]
    last = BED_TITLE
    for (st, lv) in env:
        if abs(lv - last) < 1e-6: continue
        if st > 0: pts.append({"t": r(max(0, st - BED_RAMP / 2)), "v": last})
        pts.append({"t": r(st + BED_RAMP / 2), "v": lv}); last = lv
    pts.append({"t": r(body_end), "v": last})
    pts.append({"t": r(body_end + END_HOLD - 0.2), "v": 0.0})
    pts = [p for i, p in enumerate(pts) if i == 0 or p["t"] >= pts[i - 1]["t"]]

    bed_from = off_frames / FPS
    total = total_frames / FPS
    partial = lo > 1 or not show_end
    meta = EP[ep]
    order = sorted(EP)
    series_line = FIRST_SERIES_LINE if ep == order[0] else SERIES_LINE
    is_last = ep == order[-1]
    hold = r(min(TITLE_HOLD, max(2.5, (title_shot_len or TITLE_HOLD) - 0.3)))
    lettered = "title_sub" in meta or bool(THAI.search(meta["title"]))
    if lettered and title_at is not None:
        events.append({"kind": "title", "text": meta["title"], "sub": meta.get("title_sub", ""),
                       "start": title_at, "end": title_at + hold})
    end_card = {"big": END_LAST if is_last else f"Episode {int(ep):02d}",
                "small": END_LAST_SUB if is_last else END_SUB_FMT.format(batch=meta.get("batch", ""), ep=int(ep)),
                "credit": CREDIT}
    end_by_libass = any(THAI.search(text) for text in end_card.values())
    if end_by_libass and show_end:
        events.append({"kind": "end", "text": end_card["big"], "sub": end_card["small"], "credit": CREDIT,
                       "start": body_frames / FPS, "end": total})
    return {
        "ep": ep, "lo": lo, "hi": hi, "nbeats": nbeats, "shots": shots, "rows": rows,
        "segments": segments, "events": events,
        "title_at": title_at, "show_end": show_end,
        "hold": hold, "lettered": lettered, "end_by_libass": end_by_libass,
        "body_frames": body_frames, "total_frames": total_frames, "total": total,
        "bed": bed_tracks(ep, beat_spans), "bed_from": bed_from,
        "bed_pts": slice_env(pts, bed_from, bed_from + total) if partial else pts,
        "title": {"eyebrow": series_line, "title": meta["title"],
                  "sub": TITLE_SUB_FMT.format(ep=int(ep), batch=meta.get("batch", ""), stamp=title_stamp.upper())},
        "end": end_card,
    }


# --- text layers --------------------------------------------------------------------------

DEPS = max(os.path.getmtime(p) for p in
           (A.config, path("stamps"), Path(__file__).resolve().parent / "textlayers.py"))


def fresh(dst, *extra):
    if A.force or not dst.exists():
        return False
    return os.path.getmtime(dst) >= max([DEPS] + [os.path.getmtime(e) for e in extra])


def layers(P):
    """Write title.png / stamp-<beat>.png / end.png for the whole episode; return the directory."""
    ep = P["ep"]
    d = LAYERS / f"e{ep}"; d.mkdir(parents=True, exist_ok=True)
    canvas = (CANVAS_W, CANVAS_H)
    cut = CUTS / f"e{ep}.json"
    if not P["lettered"] and not fresh(d / "title.png", cut):
        render_title(DESIGN, canvas, P["title"]["eyebrow"], P["title"]["title"], P["title"]["sub"]).save(d / "title.png")
    if not fresh(d / "end.png", cut):
        end_card = (render_day_card(DESIGN, canvas) if P["end_by_libass"] else
                    render_end(DESIGN, canvas, P["end"]["big"], P["end"]["small"], P["end"]["credit"]))
        end_card.save(d / "end.png")
    whole = plan(ep)
    if any("day_card" in segment for segment in whole["segments"]) and not fresh(d / "day-card.png", cut):
        render_day_card(DESIGN, canvas).save(d / "day-card.png")
    for row in whole["rows"]:
        if not row["show"]:
            continue
        dst = d / f"stamp-{row['beat']}.png"
        if not fresh(dst, cut):
            render_stamp(DESIGN, canvas, row["stamp"]).save(dst)
    return d


# --- ffmpeg graph -------------------------------------------------------------------------

def graded(grade):
    """The grade runs in 10-bit RGB (8-bit in a draft, a third faster); the matrix is named both ways, or ffmpeg assumes bt601 and shifts hues."""
    if not grade:
        return ""
    return (f"scale=in_color_matrix=bt709,format={'gbrp' if A.draft else 'gbrp10le'},{grade},"
            f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,")


def frozen(shot):
    if not shot["freeze"]:
        return ""
    frame, held = shot["freeze"]
    hold = f",loop=loop={held}:size=1:start={frame},settb=1/({RATE}),setpts=N"
    grey = f",hue=s=0:enable='between(n,{frame + 1},{frame + held})'" if shot["bw"] else ""
    return hold + grey


def printed(shot, i, first_input, width, height):
    """(input args, filters) that lay the shot's photo prints on it: each drops in from above and fades out.

    The PNGs are drawn for a 4K canvas; text_scale brings them to the canvas like every other size.
    """
    ins, chain = [], ""
    scale = DESIGN.scale * width / CANVAS_W
    drop = height * 70 / 1080
    for k, photo in enumerate(shot["prints"]):
        image = PRINTS / photo["image"]
        if not image.exists():
            sys.exit(f"print missing: {image}  (scripts/draw_prints.py draws it)")
        ins += ["-i", str(image)]
        appears, leaves = photo["appears"], photo["leaves"]
        fade_out = "" if leaves is None else f",fade=t=out:st={f6(max(appears, leaves - 0.3))}:d=0.3:alpha=1"
        left = f"{photo['pos'][0] * width:.0f}-w/2"
        top = f"{photo['pos'][1] * height:.0f}-h/2-{drop:.1f}*pow(1-clip((t-{f6(appears)})/0.4,0,1),3)"
        chain += (f"[u{i}_{k}];[{first_input + k}:v]format=rgba,scale=iw*{scale:.4f}:-1:flags=lanczos:out_color_matrix=bt709:out_range=tv,"
                  f"format=yuva420p,loop=loop={shot['nf'] + round(FPS)}:size=1:start=0,settb=1/({RATE}),setpts=N,"
                  f"fade=t=in:st={f6(appears)}:d=0.25:alpha=1{fade_out}[w{i}_{k}];"
                  f"[u{i}_{k}][w{i}_{k}]overlay=eof_action=pass:eval=frame:x='{left}':y='{top}',format=yuv420p")
    return ins, chain


def stamp_label(value):
    """(place, second line) of a stamps.json entry: a name, or {"text": ..., "sub": ...}."""
    if isinstance(value, dict):
        return value["text"], value.get("sub", "")
    return value, ""


def blurred(shot, i, width, height):
    """Filters that average the shot's private box down to a few pixels and lay it back in place."""
    if not shot.get("blur"):
        return ""
    box_width, box_height, left_points, top_points = blur_box(shot, width, height)
    seconds = shot["out"] - shot["in"] + 1
    left = f"2*trunc(({env_expr(slice_env(left_points, 0, seconds))})/2)"
    top = f"2*trunc(({env_expr(slice_env(top_points, 0, seconds))})/2)"
    cell = min(box_width, box_height) / BLUR_CELLS
    small = f"{max(2, round(box_width / cell))}:{max(2, round(box_height / cell))}"
    frame = 1 / FPS                             # one frame early and late: a private detail must not flash
    begin = shot["blur"]["in"] - shot["in"] - frame
    end = shot["blur"]["out"] - shot["in"] + frame
    return (f"split[p{i}][q{i}];[q{i}]crop={box_width}:{box_height}:x='{left}':y='{top}',"
            f"scale={small}:flags=area,scale={box_width}:{box_height}:flags=bicubic[r{i}];"
            f"[p{i}][r{i}]overlay=eval=frame:x='if(between(t,{f6(begin)},{f6(end)}),{left},{width})':y='{top}',"
            f"format=yuv420p,")


def bed_inputs(P, n):
    """(input args, filter lines, labels) for the music under [bed_from, bed_from + total]."""
    ins, fl, labels = [], [], []
    for track in P["bed"]:
        starts_in = track["start"] - P["bed_from"]
        fade_in = None if track["fade_in"] is None else track["fade_in"] - P["bed_from"]
        fade_out = None if track["fade_out"] is None else track["fade_out"] - P["bed_from"]
        if starts_in >= P["total"] or (fade_out is not None and fade_out + BED_CROSSFADE <= 0):
            continue
        label = "bed" if len(P["bed"]) == 1 else f"bed{len(labels)}"
        ins += ["-stream_loop", "-1", "-ss", f6(max(0.0, -starts_in)), "-i", str(track["file"])]
        delay = f"adelay={f6(starts_in * 1000)}:all=1," if starts_in > 0 else ""
        fades = ""
        if fade_in is not None and fade_in + BED_CROSSFADE > 0:
            fades += f",afade=t=in:st={f6(max(0.0, fade_in))}:d={f6(BED_CROSSFADE)}:curve=qsin"
        if fade_out is not None:
            fades += f",afade=t=out:st={f6(max(0.0, fade_out))}:d={f6(BED_CROSSFADE)}:curve=qsin"
        fl.append(f"[{n + len(labels)}:a]asetpts=PTS-STARTPTS,aresample=48000,"
                  f"aformat=sample_fmts=fltp:channel_layouts=stereo,{delay}"
                  f"volume='{env_expr(P['bed_pts'])}':eval=frame{fades}[{label}];")
        labels.append(f"[{label}]")
    return ins, fl, labels


def mixdown(P, labels):
    """The final amix. It takes timestamps from its first input, and a delayed shot has none while it
    pads, so when a day card opens the range the spine goes first."""
    if P["shots"][0]["start"] > 0:
        labels = ["[spine]"] + [label for label in labels if label != "[spine]"]
    return f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0[aout]"


# A GPU decodes to the same pixels as the CPU. An NVIDIA card also halves a draft, with a scaler that
# differs slightly from swscale; a final never scales there.
ENGINE = "cpu" if A.cpu else video_engine()
HALVED_ON_CARD = ENGINE == "nvidia" and A.draft and has_filter("scale_cuda")
DECODE = ENGINES[ENGINE]["decode"] + (["-hwaccel_output_format", "cuda"] if HALVED_ON_CARD else [])


def gpu_scale(width, height):
    if not HALVED_ON_CARD:
        return ""
    return (f"scale_cuda={width}:{height}:force_original_aspect_ratio=decrease:format=yuv420p,"
            f"hwdownload,format=yuv420p,")


def graph(P, ldir, ow, oh, mode="both", ass_file=None):
    """Build (input args, picture graph, sound graph, [vlabel, alabel]) for one render.

    mode: "both" (picture and sound), "video" (a part of a split render), "audio" (the whole
    episode's sound in one pass, so a split render has no seam in the music).

    Picture and sound are always separate graphs, even in one ffmpeg run. Two outputs of one graph
    share its end: when the sound reaches its last sample first, ffmpeg closes the graph and drops the
    picture still to come, so a run came out short whenever the sound was mixed ahead of the picture.

    No branch of a graph may end before its input does: ffmpeg cuts the whole output at the
    first filter that reports EOF, so a trim/atrim after the cut silently truncates the episode
    (a 5 min episode came out 6 s long). Every cut is therefore made by dropping, not by ending -
    `select` on the video, a `volume` gate on the audio - and the input runs to its own EOF.
    For the same reason the shot audio is placed with adelay+amix instead of concat, which would
    need every segment to end exactly.
    """
    ins, fl, sound_fl = [], [], []
    geo = (f"scale={ow}:{oh}:force_original_aspect_ratio=decrease,pad={ow}:{oh}:-1:-1,setsar=1")
    n = 0
    mix = []
    for i, s in enumerate(P["shots"]):
        # Picture and sound come from two inputs of the same proxy: with one input feeding both
        # branches ffmpeg decodes a shot's video as soon as amix asks for its audio, and 55
        # buffered 4K shots is tens of GB. No -t on a shot input either - an input that ends
        # because of -t ends the whole output, so the concat plays its first segment and stops.
        # run_short() hands ffmpeg copies that really end just after the cut.
        if mode != "audio":
            ins += DECODE + ["-ss", f6(s["ss"]), "-i", s["src"]]
            # The select sits before the scaling and the grade, so frames past the cut cost nothing there.
            fl.append(f"[{n}:v]setpts=PTS-STARTPTS,fps={RATE},select='lt(n\\,{s['nf']})',"
                      f"{gpu_scale(ow, oh)}{geo},format=yuv420p,"
                      f"{blurred(s['source'], i, ow, oh)}{graded(s['grade'])}"
                      f"setpts=PTS-STARTPTS")
            n += 1
            print_ins, print_chain = printed(s, i, n, ow, oh)
            ins += print_ins; n += len(s["prints"])
            fl[-1] += f"{print_chain}{frozen(s)}[v{i}];"
        if mode == "video":
            continue
        for k, sound in enumerate(s["sounds"]):
            ins += ["-ss", f6(sound["ss"]), "-i", s["src"]]
            end, at = sound["seconds"], s["start"] + sound["at"]
            fd = min(s["fade"], end / 3)
            label = f"a{i}" + ("" if k == 0 else f"_{k}")
            delay = f",adelay={f6(at * 1000)}:all=1" if at > 0 else ""
            sound_fl.append(f"[{n}:a]asetpts=PTS-STARTPTS,aresample=48000,"
                            f"aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={f6(end)},"
                            f"volume='{s['gain']}*lt(t\\,{f6(end)})':eval=frame,"
                            f"afade=t=in:st=0:d={f6(fd)},afade=t=out:st={f6(end - fd)}:d={f6(fd)}"
                            f"{delay}[{label}];")
            mix.append(f"[{label}]")
            n += 1
    # A still is read once and repeated by the loop filter: -loop 1 -t N ends the input with -t,
    # which loses the frames still in flight, and decoding a 4K PNG per frame is far too slow.
    def still(frames):
        return f"loop=loop={frames - 1}:size=1:start=0,settb=1/({RATE}),setpts=N"
    if mode != "video":                 # a silent spine keeps the track as long as the picture
        sound_fl.append(f"anullsrc=r=48000:cl=stereo:d={f6(P['total'] + 0.5)},"
                        f"aformat=sample_fmts=fltp:channel_layouts=stereo[spine];")
        mix.append("[spine]")
        bed_ins, bed_fl, bed_labels = bed_inputs(P, n)
        ins += bed_ins; sound_fl += bed_fl; mix += bed_labels; n += len(bed_labels)
        sound_fl.append(mixdown(P, mix))
    sound = "\n".join(sound_fl)
    if mode == "audio":
        return ins, "", sound, [None, "aout"]
    segs, nseg = "", len(P["segments"])
    for ci, segment in enumerate(P["segments"]):
        if "shot" in segment:
            segs += f"[v{segment['shot']}]"
            continue
        ins += ["-i", str(ldir / "day-card.png")]
        fl.append(f"[{n}:v]format=rgb24,{geo},{still(segment['day_card'])},format=yuv420p[vd{ci}];")
        segs += f"[vd{ci}]"; n += 1
    if P["show_end"]:
        ins += ["-i", str(ldir / "end.png")]
        fl.append(f"[{n}:v]format=rgb24,{geo},{still(END_FRAMES)},"
                  f"format=yuv420p,fade=t=in:d=0.8[ve];")
        segs += "[ve]"; nseg += 1; n += 1
    fl.append(f"{segs}concat=n={nseg}:v=1:a=0[bodyv];")

    # Text layers. Each layer input runs the WHOLE timeline (plus a margin) and carries its fades
    # at absolute times: overlay ends the output at the shorter input, so a layer that stops early
    # truncates the episode. One PNG decode per second (-framerate 1 + fps) keeps that cheap, and
    # the blend is parked off-canvas (x = width) outside its window - overlay's enable= drops
    # frames in this ffmpeg build, moving x does not.
    v = "bodyv"
    span = P["total_frames"] + round(FPS)
    for kind, src, st, hold, fin, fout in (
            [("title", ldir / "title.png", P["title_at"], P["hold"], 0.7, 0.6)]
             if P["title_at"] is not None and not P["lettered"] else []) + [
            (f"s{row['beat']}", ldir / f"stamp-{row['beat']}.png", row["stamp_at"], LABEL_HOLD, 0.5, 0.5)
            for row in P["rows"] if row["show"]]:
        ins += ["-i", str(src)]
        fl.append(f"[{n}:v]format=rgba,scale={ow}:{oh},format=yuva420p,{still(span)},"
                  f"fade=t=in:st={f6(st)}:d={fin}:alpha=1,"
                  f"fade=t=out:st={f6(st + hold - fout)}:d={fout}:alpha=1[l{kind}];")
        fl.append(f"[{v}][l{kind}]overlay=eof_action=pass:eval=frame:"
                  f"x='if(between(t,{f6(st)},{f6(st + hold)}),0,{ow})'[v{kind}];")
        v = f"v{kind}"; n += 1
    if ass_file:
        fl.append(f"[{v}]ass=filename={filter_path(ass_file)}:"
                  f"fontsdir={filter_path(caption_fonts(CFG, PROJ)['speech'].parent)}[vcap];")
        v = "vcap"

    return ins, "\n".join(fl).rstrip(";"), sound, [v, "aout" if mode == "both" else None]


def command(P, ldir, outfile, fscript, mode="both"):
    ow, oh = (CANVAS_W // 2, CANVAS_H // 2) if A.draft else (CANVAS_W, CANVAS_H)
    ass_file = None
    if P["events"] and mode != "audio":
        if not has_filter("ass"):
            sys.exit("this ffmpeg has no libass, so it cannot draw captions: see Requirements in README.md")
        ass_file = Path(str(fscript).replace(".filter.txt", ".ass"))
        document, warnings = build_ass(P["events"], DESIGN, (CANVAS_W, CANVAS_H), caption_fonts(CFG, PROJ), FPS)
        ass_file.write_text(document, encoding="utf-8")
        for warning in warnings:
            print(f"  ! {warning}")
    ins, picture, sound, (v, a) = graph(P, ldir, ow, oh, mode, ass_file)
    fscript.write_text(sound if mode == "audio" else picture, encoding="utf-8")
    scripts = [graph_option(), str(fscript)]
    if mode == "both":
        sound_script = Path(str(fscript).replace(".filter.txt", ".audio.filter.txt"))
        sound_script.write_text(sound, encoding="utf-8")
        scripts += [graph_option(), str(sound_script)]
    aud = ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    if mode == "audio":
        return (["ffmpeg", "-hide_banner", "-y", "-nostdin"] + ins +
                scripts + ["-map", "[aout]", "-vn",
                 "-t", f6(P["total"])] + aud + ["-progress", "pipe:1", "-nostats", str(outfile)])
    enc = ENGINES[ENGINE]["draft" if A.draft else "final"] + ["-pix_fmt", "yuv420p"]
    maps = ["-map", f"[{v}]"] + (["-map", f"[{a}]"] + aud if a else ["-an"])
    return (["ffmpeg", "-hide_banner", "-y", "-nostdin"] + ins +
            scripts + maps +
            ["-fps_mode", "cfr", "-r", RATE, "-frames:v", str(P["total_frames"]),
             "-t", f6(P["total"])] + enc +
            ["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(outfile)])


# --- run ------------------------------------------------------------------------------------

def peak_rss(pid):
    """Windows peak working set of one process, MB (0 elsewhere / on failure)."""
    try:
        class C(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_uint32), ("PageFaultCount", ctypes.c_uint32),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
        h = ctypes.windll.kernel32.OpenProcess(0x1010, False, pid)
        c = C(); c.cb = ctypes.sizeof(C)
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(h, ctypes.byref(c), c.cb)
        ctypes.windll.kernel32.CloseHandle(h)
        return c.PeakWorkingSetSize / 1e6 if ok else 0.0
    except Exception:
        return 0.0


def run(cmd, log, expect_frames):
    """Run ffmpeg, printing a progress line every ~10 s; return (seconds, peak MB)."""
    t0 = time.time(); last = 0.0; peak = 0.0
    with open(log, "wb") as err:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True, bufsize=1)
        cur = {}
        for line in p.stdout:
            k, _, val = line.strip().partition("=")
            cur[k] = val
            if k == "progress":
                peak = max(peak, peak_rss(p.pid))
                if time.time() - last > 10 or val == "end":
                    el = time.time() - t0
                    fr = int(cur.get("frame", 0) or 0)
                    eta = (expect_frames - fr) / max(1e-6, fr / el) if fr else 0
                    print(f"    {fr}/{expect_frames} frames  fps={cur.get('fps','?')}  "
                          f"speed={cur.get('speed','?')}  {el:.0f}s elapsed  eta {eta:.0f}s  "
                          f"rss {peak:.0f}MB", flush=True)
                    last = time.time()
        p.wait()
    if p.returncode != 0:
        print(f"    FAILED (exit {p.returncode}) - see {log}")
        for ln in open(log, encoding="utf-8", errors="replace").read().splitlines()[-12:]:
            print("      " + ln)
        return None, peak
    return time.time() - t0, peak


def seconds_read(P, mode):
    """Seconds each proxy input is needed for, in the order graph() opens them."""
    needed = []
    for shot in P["shots"]:
        if mode != "audio":
            needed.append(shot["nf"] / FPS)
        if mode != "video":
            needed += [sound["seconds"] for sound in shot["sounds"]]
    return needed


def run_short(cmd, log, P, mode="both"):
    """run(), reading copies of the proxies that end just after each cut.

    A proxy spans every use of its clip and ffmpeg reads each input to its end, so a clip used in
    several scenes was decoded in full for each one. Only the tail is dropped, by stream copy: the
    start and its timestamps stay, so the output is the same to the bit.
    """
    needed = seconds_read(P, mode)
    streams = ["-map", "0:a:0"] if mode == "audio" else ["-map", "0:v:0", "-map", "0:a:0?"]
    with tempfile.TemporaryDirectory(prefix="cut-", dir=Path(log).parent) as folder:
        short = list(cmd)
        starts = [at for at, word in enumerate(cmd) if word == "-ss" and cmd[at + 2] == "-i"][:len(needed)]
        copies = []
        for number, (at, seconds) in enumerate(zip(starts, needed)):
            copy = str(Path(folder) / f"{number}.mp4")
            copies.append(["ffmpeg", "-v", "error", "-y", "-nostdin", "-t", f6(float(cmd[at + 1]) + seconds + 0.5),
                           "-i", cmd[at + 3]] + streams + ["-c", "copy", copy])
            short[at + 3] = copy
        with ThreadPoolExecutor(4) as pool:
            for copied in pool.map(lambda c: subprocess.run(c, capture_output=True, text=True), copies):
                if copied.returncode:
                    sys.exit(f"could not copy a proxy: {copied.stderr.strip()[-300:]}")
        return run(short, log, P["total_frames"])


def fingerprint(cmd):
    """Changes whenever the command, its scripts, its captions or any file it reads changes."""
    digest = hashlib.sha256("\n".join(cmd).encode())
    for at, word in enumerate(cmd):
        if word == graph_option():
            script = Path(cmd[at + 1])
            digest.update(script.read_bytes())
            ass = Path(str(script).replace(".filter.txt", ".ass"))
            if ass.exists():
                digest.update(ass.read_bytes())
        elif word == "-i":
            source = Path(cmd[at + 1])
            if source.suffix == ".png":
                digest.update(source.read_bytes())
            else:
                digest.update(f"{source.stat().st_size} {source.stat().st_mtime_ns}".encode())
    return digest.hexdigest()


def probe(f):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                          "-show_entries", "stream=nb_read_packets:format=duration",
                          "-of", "json", str(f)], capture_output=True, text=True).stdout
    j = json.loads(out)
    return int(j["streams"][0]["nb_read_packets"]), float(j["format"]["duration"])


def write_cmd(cmd, stem, suffix=""):
    Path(f"{stem}{suffix}.cmd.txt").write_text(
        " ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n", encoding="utf-8")


def parts_of(P, ep, lo, hi, limit):
    """Beat ranges holding at most `limit` shots each, so one ffmpeg run stays small."""
    out, a, count = [], lo, 0
    for bi in range(lo, hi + 1):
        n = len(plan(ep, bi, bi)["shots"])
        if count and count + n > limit:
            out.append((a, bi - 1)); a, count = bi, 0
        count += n
    out.append((a, hi))
    return out


def split_render(P, ep, ldir, outfile, stem):
    """Render each beat range's picture on its own, then join and add one continuous sound track.

    A single graph over a whole 4K episode grows by roughly half a gigabyte per shot - ffmpeg
    reads ahead on every input it has not finished - so long episodes are rendered in parts.
    The parts are joined with -c copy (bit identical, frame exact) and the sound is one pass over
    the whole episode, so the music bed has no seam at a part boundary.
    """
    pdir = outfile.parent / "parts"; pdir.mkdir(exist_ok=True)
    ranges = parts_of(P, ep, P["lo"], P["hi"], A.split)
    print(f"  split into {len(ranges)} parts: " + ", ".join(f"{a}-{b}" for a, b in ranges))
    peak = 0.0
    files, frames, jobs = [], 0, []
    for a, b in ranges:
        Q = plan(ep, a, b)
        f = pdir / f"{stem.name}-p{a}-{b}.mp4"
        cmd = command(Q, ldir, f, Path(f"{f}.filter.txt"), "video")
        write_cmd(cmd, f)
        jobs.append((f, cmd, Q, "video"))
        files.append(f); frames += Q["total_frames"]
    au = pdir / f"{stem.name}-audio.m4a"
    cmd = command(P, ldir, au, Path(f"{au}.filter.txt"), "audio")
    write_cmd(cmd, au)
    jobs.append((au, cmd, P, "audio"))
    if A.dry_run:
        print(f"  dry run: {pdir}/*.cmd.txt")
        return None, 0.0

    def render(job):
        file, cmd, Q, mode = job
        key, made_from = Path(f"{file}.key"), fingerprint(cmd)
        if file.exists() and key.exists() and key.read_text() == made_from:
            print(f"    {file.name}: unchanged, reused", flush=True)
            return 0.0, 0.0
        key.unlink(missing_ok=True)
        took, rss = run_short(cmd, Path(f"{file}.log"), Q, mode)
        if took is not None:
            key.write_text(made_from)
        return took, rss

    t0 = time.time()
    with ThreadPoolExecutor(A.jobs or (3 if A.draft else 2)) as pool:
        results = list(pool.map(render, reversed(jobs)))        # the sound is one long job: start it first
    if any(took is None for took, _ in results):
        sys.exit(1)
    secs, peak = time.time() - t0, max(rss for _, rss in results)
    lst = pdir / f"{stem.name}-parts.txt"
    lst.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
    join = ["ffmpeg", "-hide_banner", "-y", "-nostdin", "-f", "concat", "-safe", "0", "-i", str(lst),
            "-i", str(au), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy",
            "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(outfile)]
    write_cmd(join, stem, ".join")
    t, _ = run(join, Path(f"{stem}.join.log"), frames)
    return (secs + t if t is not None else None), peak


def episode(ep):
    lo, hi = (None, None)
    if A.beats:
        a, _, b = A.beats.partition("-")
        lo, hi = int(a), int(b or a)
    P = plan(ep, lo, hi)
    ldir = layers(P)
    print(f"e{ep}: {len(P['shots'])} shots, beats {P['lo']}-{P['hi']}, "
          f"{P['total_frames']} frames = {P['total']:.2f}s ({P['total']/60:.2f} min), "
          f"bed {'yes' if P['bed'] else 'no'}, layers {ldir}")
    if A.layers_only:
        return
    outdir = DRAFTDIR if A.draft else OUTDIR
    outdir.mkdir(parents=True, exist_ok=True)
    tag = f"-b{P['lo']}-{P['hi']}" if A.beats else ""
    name = f"{SLUG}{'' if FILM else '-E' + ep}{tag}{'-draft' if A.draft else ''}.mp4"
    outfile = outdir / name
    stem = outdir / f"e{ep}{tag}{'-draft' if A.draft else ''}"
    chapters = {"episode": ep, "beats": [{"card": r_["card"], "start_seconds": round(r_["start"], 3),
                                          "stamp": r_["stamp"]} for r_ in P["rows"]],
                "total_seconds": round(P["total"], 3), "frames": P["total_frames"]}
    Path(str(stem) + ".chapters.json").write_text(json.dumps(chapters, indent=1, ensure_ascii=False), encoding="utf-8")
    split = A.split and len(P["shots"]) > A.split
    if not split:
        cmd = command(P, ldir, outfile, Path(str(stem) + ".filter.txt"))
        write_cmd(cmd, stem)
    if A.dry_run and not split:
        print(f"  dry run: {stem}.cmd.txt, {stem}.filter.txt")
        return
    if outfile.exists() and not A.force and not A.dry_run:
        print(f"  exists, skipping (use --force): {outfile}")
        return
    if split:
        secs, peak = split_render(P, ep, ldir, outfile, stem)
        if secs is None:
            return
    else:
        secs, peak = run_short(cmd, Path(str(stem) + ".log"), P)
    if secs is None:
        sys.exit(1)
    frames, dur = probe(outfile)
    ok = frames == P["total_frames"]
    print(f"  {'PASS' if ok else 'FAIL'}  {outfile.name}  {frames} frames "
          f"(expected {P['total_frames']}), {dur:.2f}s, {outfile.stat().st_size/1e6:.0f}MB")
    print(f"  {secs:.0f}s wall = {P['total_frames']/secs:.1f} fps = {P['total']/secs:.2f}x realtime, "
          f"peak rss {peak:.0f}MB")


print(f"video engine: {ENGINE}")
for ep in [e for e in sorted(EP) if not A.episodes or e in set(A.episodes)]:
    episode(ep)
