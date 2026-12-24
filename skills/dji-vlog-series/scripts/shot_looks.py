"""Step 7: pick a colour look for each shot by its brightness, and show looks side by side.

  python shot_looks.py --config series.json 01                       # brightness and suggested look per shot
  python shot_looks.py --config series.json 01 --compare <dir>       # ungraded | graded sheets to choose from
  python shot_looks.py --config series.json 01 --write               # set "grade" on every shot that has none

series.json: `grade` is the look of ordinary light and `looks` names the others. `look_limits` says
which one a shot takes, by the mean brightness (0-255) of its clip in this cut, first match wins:
  "look_limits": [["night", 95], ["", 115], ["day", 256]]      "" = the film grade
Levels are per clip, not per shot, so two shots of one clip never change colour between them.
"""
import argparse, json, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from statistics import mean

from PIL import Image, ImageDraw, ImageStat

from filmstyle import resolve_grade

AP = argparse.ArgumentParser()
AP.add_argument("--config", required=True)
AP.add_argument("episode")
AP.add_argument("--compare", metavar="DIR", help="write before/after sheets, one row per look and light")
AP.add_argument("--write", action="store_true")
A = AP.parse_args()

CFG = json.load(open(A.config, encoding="utf-8"))
CFGDIR = Path(A.config).resolve().parent
PROXIES = (CFGDIR / CFG["proxies"]).resolve()
CUT = (CFGDIR / CFG["cut_lists"]).resolve() / f"e{A.episode}.json"
FILM_GRADE = CFG.get("grade", "")
LOOKS = CFG.get("looks", {})
LIMITS = CFG.get("look_limits", [["", 256]])
OFFSETS = {stem: entry["offset"] for stem, entry in json.load(open(PROXIES / "_ranges.json", encoding="utf-8")).items()}


def frame(shot, at, grade="", width=640):
    """One picture of the shot, `at` 0 to 1 through it."""
    stem = Path(shot["file"]).stem
    seconds = shot["in"] + (shot["out"] - shot["in"]) * at - OFFSETS[stem]
    colour = f"scale=in_color_matrix=bt709,format=gbrp10le,{grade}," if grade else "scale=in_color_matrix=bt709,"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{seconds:.3f}", "-i", str(PROXIES / f"{stem}.mp4"), "-frames:v", "1",
                          "-vf", f"scale={width}:-2,{colour}format=rgb24", "-f", "image2pipe", "-c:v", "ppm", "-"],
                         capture_output=True, check=True).stdout
    return Image.open(BytesIO(raw)).convert("RGB")


def brightness(shot):
    return mean(ImageStat.Stat(frame(shot, at, width=160).convert("L")).mean[0] for at in (0.2, 0.5, 0.8))


def look_for(level):
    return next(name for name, limit in LIMITS if level < limit)


cut = json.load(open(CUT, encoding="utf-8"))
shots = [shot for beat in cut["beats"] for shot in beat["shots"]]
with ThreadPoolExecutor(4) as pool:
    levels = list(pool.map(brightness, shots))
by_clip = {}
for shot, level in zip(shots, levels):
    by_clip.setdefault(shot["file"], []).append(level)
chosen = {clip: look_for(mean(values)) for clip, values in by_clip.items()}
for name in set(chosen.values()):
    resolve_grade(f"{{{name}}}" if name else "", FILM_GRADE, LOOKS)

for shot in shots:
    own = " (has its own grade)" if "grade" in shot else ""
    print(f"{shot['file']} {shot['in']}-{shot['out']}  {mean(by_clip[shot['file']]):5.0f}  {chosen[shot['file']] or 'film'}{own}")

if A.compare:
    out = Path(A.compare)
    out.mkdir(parents=True, exist_ok=True)
    for name in dict.fromkeys(chosen.values()):
        members = list({shot["file"]: shot for shot in shots if chosen[shot["file"]] == name}.values())
        picked = members[::max(1, len(members) // 4)][:4]              # spread over the film, four rows stay readable
        grade = resolve_grade(f"{{{name}}}", FILM_GRADE, LOOKS) if name else FILM_GRADE
        rows = [(frame(shot, 0.5, width=960), frame(shot, 0.5, grade, width=960)) for shot in picked]
        height = rows[0][0].height
        sheet = Image.new("RGB", (1920, height * len(rows)))
        for row, (before, after) in enumerate(rows):
            sheet.paste(before, (0, row * height)); sheet.paste(after, (960, row * height))
        ImageDraw.Draw(sheet).text((20, 20), f"{name or 'film'}: ungraded | graded", fill="white", stroke_width=2, stroke_fill="black", font_size=36)
        sheet.save(out / f"look-{name or 'film'}.jpg", quality=90)
        print("wrote", out / f"look-{name or 'film'}.jpg")

if A.write:
    changed = 0
    for shot in shots:
        if "grade" not in shot and chosen[shot["file"]]:
            shot["grade"] = f"{{{chosen[shot['file']]}}}"
            changed += 1
    CUT.write_text(json.dumps(cut, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{changed} shots given a look")
