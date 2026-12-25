"""Steps 8 and 10: look at every shot, cut and caption of a rendered film, and measure what the eye skips.

  python check_draft.py --config series.json 01 <draft or final>.mp4 --out <dir>
  python check_draft.py --config series.json 01 --at 12:43            # which clip and clip time is on screen
  python check_draft.py --selftest

Writes labelled sheets into <dir> and prints the findings to check on them:
  shots-NN.jpg     every shot, one picture each 4 s, nine to a sheet: private details, bad framing
  cuts-NN.jpg      last frame before and first frame after every cut: text or picture left over
  captions-NN.jpg  every caption at its middle: spelling, contrast, faces covered
Findings: a wrong frame count, black, repeated frames, short captions, level jumps between shots,
one stretch of a clip used twice, near-identical views, and a crop, blur or overlay inside a `grade`.
"""
import argparse, json, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from filmstyle import caption_events, day_card_frames, frame_rate, freeze_frames, shot_screen_frames

EVERY = 4.0                     # seconds between pictures of one shot
SHORT_CAPTION = 1.0
LEVEL_JUMP = 7.0                # LU between neighbouring shots
SMALL = (96, 54)                # size every frame is compared at
SAME_VIEW = 0.93                # likeness of two shots' middle frames, 1 = identical
HIDING = re.compile(r"\b(crop|overlay|delogo|drawbox|avgblur|boxblur|gblur|pixelize)\b")


def clock(seconds):
    return f"{int(seconds // 60)}:{seconds % 60:05.2f}"


def timeline(cut, cfg):
    """Every shot with its first frame and length on screen, and every caption with its times."""
    fps = frame_rate(cfg.get("fps", 25))
    shots, captions, at = [], [], 0
    for beat in cut["beats"]:
        at += day_card_frames(beat, cfg)
        for shot in beat["shots"]:
            frames = shot_screen_frames(shot, fps)
            shots.append({"shot": shot, "first": at, "frames": frames, "clip": Path(shot["file"]).stem})
            captions += caption_events(shot, at / fps, fps)
            at += frames
    return fps, shots, captions, at


def cut_list_findings(shots, captions, fps):
    findings = []
    for event in captions:
        shown = event["end"] - event["start"]
        if shown < SHORT_CAPTION:
            findings.append(f"{clock(event['start'])} caption {event['text']!r} shows for only {shown:.1f} s")
    for index, item in enumerate(shots):
        shot, start = item["shot"], clock(item["first"] / fps)
        hiding = HIDING.search(shot.get("grade", ""))
        if hiding:
            findings.append(f"{start} {item['clip']}: `grade` holds a {hiding[1]}, so this shot hides something there, not in `blur`")
        for earlier in shots[:index]:
            other = earlier["shot"]
            shared = min(shot["out"], other["out"]) - max(shot["in"], other["in"])
            if other["file"] == shot["file"] and shared > 0.2:
                findings.append(f"{start} {item['clip']}: {shared:.1f} s already shown at {clock(earlier['first'] / fps)}")
    return findings


def repeats(change):
    """Frames that repeat the one before while the picture around them moves."""
    around = np.array([np.median(change[max(0, i - 6):i + 7]) for i in range(len(change))])
    return (change < 0.2 * around) & (around > 0.6)


def film_frames(video, copy):
    """Every frame, tiny and grey. The same pass writes `copy`, small and with close keyframes: the
    sheets need hundreds of single frames, and each seek in a 4K final decodes seconds of film."""
    width, height = SMALL
    pipe = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-y", "-hwaccel", "auto", "-i", str(video), "-filter_complex",
                             f"[0:v]scale=960:-2:flags=area,format=yuv420p,split[a][b];[b]scale={width}:{height}:flags=area,format=gray[c]",
                             "-map", "[a]", "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-g", "12", str(copy),
                             "-map", "[c]", "-fps_mode", "passthrough", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    frames = []
    while len(data := pipe.stdout.read(width * height)) == width * height:
        frames.append(np.frombuffer(data, np.uint8).reshape(height, width))
    if pipe.wait():
        sys.exit(f"could not read {video}")
    return np.array(frames)


def picture_findings(frames, shots, body, fps):
    findings = []
    if len(frames) < body:
        return [f"the file has {len(frames)} frames, the cut list needs at least {body}: not a render of this cut"]
    for first in [i for i in range(1, body) if frames[i].max() < 24 and frames[i - 1].max() >= 24]:
        findings.append(f"{clock(first / fps)} black picture")
    views, repeating = [], []
    for item in shots:
        first, length = item["first"], item["frames"]
        picture = frames[first:first + length].astype(np.float32)
        change = np.abs(np.diff(picture, axis=0)).mean(axis=(1, 2))
        if not freeze_frames(item["shot"], fps) and length > fps:
            count = int(repeats(change).sum())
            if count >= 0.5 * length / fps:
                repeating.append(f"{clock(first / fps)} {item['clip']}: {count} repeated frames in {length / fps:.1f} s, "
                                 "the film rate does not match the clip")
        middle = picture[length // 2]
        views.append((middle - middle.mean()) / (middle.std() + 1e-6))
    if len(repeating) > len(shots) / 2:
        findings.append(f"{len(repeating)} of {len(shots)} shots repeat frames: the film rate is not the camera's. First: {repeating[0]}")
    else:
        findings += repeating
    for index, view in enumerate(views):
        for other in range(index):
            likeness = float((view * views[other]).mean())
            if likeness > SAME_VIEW and shots[index]["clip"] != shots[other]["clip"]:
                findings.append(f"{clock(shots[index]['first'] / fps)} {shots[index]['clip']}: looks like {shots[other]['clip']} "
                                f"at {clock(shots[other]['first'] / fps)} ({likeness:.2f}), the same view twice?")
    return findings


def level_findings(video, shots, fps):
    def level(item):
        log = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-ss", f"{item['first'] / fps:.3f}", "-t", f"{item['frames'] / fps:.3f}",
                              "-i", str(video), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                             capture_output=True, text=True, errors="replace").stderr
        return float(re.findall(r"I:\s+(-?[\d.]+)", log)[-1]), float(re.findall(r"Peak:\s+(-?[\d.]+|-inf)", log)[-1])

    with ThreadPoolExecutor(6) as pool:
        levels = list(pool.map(level, shots))
    findings = []
    for index, (item, (loud, peak)) in enumerate(zip(shots, levels)):
        start = clock(item["first"] / fps)
        if peak > -1:
            findings.append(f"{start} {item['clip']}: true peak {peak:.1f} dB")
        if index and abs(loud - levels[index - 1][0]) > LEVEL_JUMP:
            findings.append(f"{start} {item['clip']}: {loud - levels[index - 1][0]:+.0f} LU against the shot before")
    return findings


def write_sheets(video, out, name, pictures, fps, columns, rows, width):
    """pictures: [(frame number, label)], drawn in order on numbered sheets."""
    def grab(picture):
        seconds = max(0.0, (picture[0] - 0.5) / fps)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{seconds:.4f}", "-i", str(video), "-frames:v", "1",
                              "-vf", f"scale={width}:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "3", "-"],
                             capture_output=True).stdout
        return Image.open(BytesIO(raw)).convert("RGB")

    with ThreadPoolExecutor(6) as pool:
        images = list(pool.map(grab, pictures))
    height = images[0].height
    per_sheet = columns * rows
    for number in range(0, len(images), per_sheet):
        batch = list(zip(images, pictures))[number:number + per_sheet]
        sheet = Image.new("RGB", (columns * width, height * -(-len(batch) // columns)))
        draw = ImageDraw.Draw(sheet)
        for index, (image, (_, label)) in enumerate(batch):
            left, top = index % columns * width, index // columns * height
            sheet.paste(image, (left, top))
            draw.text((left + 8, top + 6), label, fill="white", stroke_width=2, stroke_fill="black", font_size=18)
        sheet.save(out / f"{name}-{number // per_sheet + 1:02d}.jpg", quality=88)
    print(f"{out / name}-*.jpg: {-(-len(images) // per_sheet)} sheets, {len(images)} pictures")


def look(video, out, shots, captions, fps):
    of_shots, of_cuts = [], []
    for item in shots:
        count = max(1, round(item["frames"] / fps / EVERY))
        for part in range(count):
            frame = item["first"] + int(item["frames"] * (part + 0.5) / count)
            of_shots.append((frame, f"{clock(frame / fps)} {item['clip']}"))
        if item["first"]:
            of_cuts.append((item["first"] - 1, f"before {clock(item['first'] / fps)}"))
            of_cuts.append((item["first"], f"after {clock(item['first'] / fps)} {item['clip']}"))
    of_captions = [(int((event["start"] + event["end"]) / 2 * fps), clock(event["start"])) for event in captions]
    write_sheets(video, out, "shots", of_shots, fps, 3, 3, 800)
    write_sheets(video, out, "cuts", of_cuts, fps, 4, 5, 600)
    if of_captions:
        write_sheets(video, out, "captions", of_captions, fps, 3, 4, 800)


def run_selftest():
    cfg = {"fps": 25}
    shots = [{"file": "a.MP4", "in": 0.0, "out": 4.0, "captions": [{"kind": "speech", "in": 1.0, "out": 1.5, "text": "x"}]},
             {"file": "b.MP4", "in": 0.0, "out": 4.0, "grade": "{film},split[p][q];[q]crop=10:10[r];[p][r]overlay"},
             {"file": "a.MP4", "in": 3.0, "out": 6.0}]
    fps, placed, captions, body = timeline({"beats": [{"day_card": {"title": "x"}, "shots": shots}]}, cfg)
    assert [item["first"] for item in placed] == [40, 140, 240] and body == 315
    assert len(cut_list_findings(placed, captions, fps)) == 3
    moving = np.full(100, 5.0)
    moving[::25] = 0.1
    assert repeats(moving).sum() == 4 and repeats(np.full(100, 0.05)).sum() == 0
    random = np.random.default_rng(1)
    frames = random.integers(0, 255, (body, SMALL[1], SMALL[0]), np.uint8)
    frames[190], frames[90], frames[200] = frames[90], frames[90], 0
    kinds = " ".join(picture_findings(frames, placed, body, fps))
    assert "black picture" in kinds and "looks like a" in kinds, kinds
    print("selftest: all assertions passed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config")
    parser.add_argument("episode", nargs="?")
    parser.add_argument("video", nargs="?")
    parser.add_argument("--out")
    parser.add_argument("--at", metavar="M:SS", help="print the shot on screen at this time and stop")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return run_selftest()
    if not args.config or not args.episode or not (args.at or (args.video and args.out)):
        parser.error("give --config and an episode, then --at, or a video and --out")
    cfg = json.load(open(args.config, encoding="utf-8"))
    cuts = (Path(args.config).resolve().parent / cfg["cut_lists"]).resolve()
    fps, shots, captions, body = timeline(json.load(open(cuts / f"e{args.episode}.json", encoding="utf-8")), cfg)
    if args.at:
        minutes, seconds = args.at.split(":")
        frame = (int(minutes) * 60 + float(seconds)) * fps
        for item in shots:
            if item["first"] <= frame < item["first"] + item["frames"]:
                print(f"{item['shot']['file']} at {item['shot']['in'] + (frame - item['first']) / fps:.2f} s"
                      + ("  (after a freeze: take its hold off)" if item["shot"].get("freeze") else ""))
                return
        sys.exit("no shot is on screen then (a day card or the end card)")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    findings = cut_list_findings(shots, captions, fps)
    findings += level_findings(args.video, shots, fps)
    with tempfile.TemporaryDirectory(dir=out) as folder:
        copy = Path(folder) / "small.mp4"
        findings += picture_findings(film_frames(args.video, copy), shots, body, fps)
        look(copy, out, shots, captions, fps)
    print(f"{len(shots)} shots, {len(captions)} captions, {len(findings)} findings")
    for finding in findings:
        print("  " + finding)


if __name__ == "__main__":
    main()
