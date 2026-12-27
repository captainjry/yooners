"""Step 6: cut render-ready proxies of only the source ranges the cut lists use (1 s handles).

Read-only on the originals.

  python make_proxies.py --cut-lists <review>/clip-review --frame-index <review>/frame-index.json \
      --source <source> --out <media>/clips-4k-g25 --size 4k \
      --no-autorotate 0035,0064,0134,0141,0143,0146,0156

Output: <out>/<clip-stem>.mp4 plus <out>/_ranges.json mapping each clip to its proxy offset, so a
render's source time = proxy_time + offset. One proxy per source file spanning
min(in)-handle .. max(out)+handle across EVERY use in the series, so a clip shared by two episodes
stays one file. Re-runs skip proxies that already cover their range.

Encode notes that matter (see reference/build.md): the proxy exists to normalise geometry, fps
and rotation, and to make the HEVC originals cheap to seek.
  --no-autorotate      -> clip numbers whose rotation tag is wrong for landscape content.
  scale+pad+setsar     -> the proxy is already the render geometry.
"""
import argparse, json, os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hardware import ENGINES, video_engine

AP = argparse.ArgumentParser()
AP.add_argument("--cut-lists", required=True, help="dir of eNN.json cut lists")
AP.add_argument("--frame-index", required=True)
AP.add_argument("--source", required=True)
AP.add_argument("--out", required=True)
AP.add_argument("--size", default="4k", choices=["4k", "1080p", "custom"])
AP.add_argument("--width", type=int, default=0)
AP.add_argument("--height", type=int, default=0)
AP.add_argument("--fps", default="25", help="a number or an exact ratio such as 24000/1001; match the camera, or motion stutters")
AP.add_argument("--gop", type=int, default=0, help="keyframe interval; default 2*fps")
AP.add_argument("--handle", type=float, default=1.0, help="seconds of padding each side; 9999 keeps whole clips, so a later trim needs no new proxy")
AP.add_argument("--jobs", type=int, default=3, help="clips encoded at once")
AP.add_argument("--no-autorotate", default="", help="comma-separated clip numbers with a wrong rotation tag")
AP.add_argument("--ffmpeg", default="ffmpeg")
AP.add_argument("--clip-number-field", type=int, default=2,
                help="index of the clip number when the filename is split on '_' (DJI_<date>_<NNNN>_D)")
A = AP.parse_args()
A.gop = A.gop or 2 * round(Fraction(A.fps))

W, H = ({"4k": (3840, 2160), "1080p": (1920, 1080)}.get(A.size) or (A.width, A.height))
MAXRATE, BUF = ("60M", "120M") if W >= 3000 else ("16M", "32M")
SRC, OUT = Path(A.source), Path(A.out)
OUT.mkdir(parents=True, exist_ok=True)
ENGINE = video_engine(A.ffmpeg)
NOROT = {s.strip() for s in A.no_autorotate.split(",") if s.strip()}

fi = {e["file"]: e for e in json.load(open(A.frame_index, encoding="utf-8"))}
used = {}
for p in sorted(Path(A.cut_lists).glob("e*.json")):
    if p.stem.endswith("-clips"): continue
    for b in json.load(open(p, encoding="utf-8"))["beats"]:
        for s in b["shots"]:
            lo, hi = used.get(s["file"], (1e9, 0))
            used[s["file"]] = (min(lo, s["in"]), max(hi, s["out"]))

ranges = {}
if (OUT / "_ranges.json").exists():
    ranges = json.load(open(OUT / "_ranges.json", encoding="utf-8"))
t0 = time.time()
todo = []
for f, (lo, hi) in sorted(used.items()):
    dur = fi[f]["duration"]
    start = max(0.0, lo - A.handle); end = min(dur, hi + A.handle)
    stem = Path(f).stem
    if (OUT / f"{stem}.mp4").exists() and stem in ranges and abs(ranges[stem]["offset"] - start) < 0.01 \
       and ranges[stem]["end"] >= end - 0.01:
        continue
    todo.append((f, start, end))


def cut(job):
    f, start, end = job
    dst = OUT / f"{Path(f).stem}.mp4"
    parts = f.split("_")
    clipno = parts[A.clip_number_field] if len(parts) > A.clip_number_field else ""
    rotate = ["-noautorotate", "-display_rotation", "0"] if clipno in NOROT else []
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
          f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    common = ["-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(SRC / f),
              "-map", "0:v:0", "-map", "0:a:0", "-vf", vf, "-r", A.fps]
    tail = ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", str(dst)]
    keyframes = ["-g", str(A.gop)]
    cap = ["-maxrate", MAXRATE, "-bufsize", BUF] if ENGINE == "nvidia" else []
    ffmpeg = [A.ffmpeg, "-hide_banner", "-loglevel", "error", "-y"] + rotate
    error = ""
    for engine in dict.fromkeys([ENGINE, "cpu"]):                 # a few clips reject the GPU
        encode = ENGINES[engine]["proxy"] + keyframes + (cap if engine == ENGINE else [])
        done = subprocess.run(ffmpeg + ENGINES[engine]["decode"] + common + encode + tail, capture_output=True, text=True)
        if done.returncode == 0:
            return job, ""
        error = done.stderr[-400:]
    return job, error


with ThreadPoolExecutor(A.jobs) as pool:
    for i, ((f, start, end), error) in enumerate(pool.map(cut, todo), 1):
        if error:
            print("FAILED", f, error, flush=True); continue
        stem = Path(f).stem
        ranges[stem] = {"file": f, "offset": round(start, 3), "end": round(end, 3),
                        "size": f"{W}x{H}"}
        json.dump(ranges, open(OUT / "_ranges.json", "w", encoding="utf-8"), indent=1)
        print(f"[{i}/{len(todo)}] {f} {start:.1f}-{end:.1f}s {os.path.getsize(OUT / f'{stem}.mp4')/1e6:.0f}MB "
              f"elapsed={time.time()-t0:.0f}s", flush=True)
print("DONE", len(ranges))
