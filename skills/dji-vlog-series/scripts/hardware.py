"""Find the video hardware this machine really has, so the render scripts run anywhere unchanged.

  python hardware.py            # prints the engine the scripts will use here

The first engine that encodes a real frame wins: an NVIDIA card, then Apple's video engine, then
libx264 on the CPU. A frame is encoded because ffmpeg lists encoders it was built with, whether or
not the hardware is there. To add an engine, add one entry to ENGINES, placed by preference.
"""
import functools
import subprocess

ENGINES = {
    "nvidia": {
        "decode": ["-threads", "1", "-hwaccel", "cuda"],
        "final": ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0",
                  "-maxrate", "80M", "-bufsize", "160M", "-profile:v", "high"],
        "draft": ["-c:v", "h264_nvenc", "-preset", "p1", "-tune", "hq", "-rc", "vbr", "-cq", "28", "-b:v", "0",
                  "-maxrate", "80M", "-bufsize", "160M", "-profile:v", "high"],
        "proxy": ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0"],
    },
    "apple": {
        "decode": ["-hwaccel", "videotoolbox"],
        "final": ["-c:v", "h264_videotoolbox", "-q:v", "70", "-profile:v", "high"],
        "draft": ["-c:v", "h264_videotoolbox", "-q:v", "50", "-profile:v", "high"],
        "proxy": ["-c:v", "h264_videotoolbox", "-q:v", "70", "-profile:v", "high"],
    },
    "cpu": {
        "decode": [],
        "final": ["-c:v", "libx264", "-preset", "slow", "-crf", "18"],
        "draft": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "25"],
        "proxy": ["-c:v", "libx264", "-preset", "fast", "-crf", "20"],
    },
}


def encodes(engine, ffmpeg="ffmpeg"):
    """True when this machine encodes one frame with the engine's own final settings."""
    one_frame = [ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=s=640x360", "-frames:v", "1"]
    to_nowhere = ["-pix_fmt", "yuv420p", "-f", "null", "-"]
    tried = subprocess.run(one_frame + ENGINES[engine]["final"] + to_nowhere, capture_output=True)
    return tried.returncode == 0


@functools.cache
def video_engine(ffmpeg="ffmpeg"):
    """Name of the first engine in ENGINES that works here."""
    for engine in ENGINES:
        if encodes(engine, ffmpeg):
            return engine
    raise SystemExit("ffmpeg cannot encode H.264 here: install a build with libx264")


@functools.cache
def has_filter(name):
    listed = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    return any(line.split()[1:2] == [name] for line in listed.splitlines())


@functools.cache
def graph_option():
    """The option that reads a filter graph from a file: ffmpeg 9 dropped the only one ffmpeg 6 knows."""
    known = subprocess.run(["ffmpeg", "-hide_banner", "-h", "full"], capture_output=True, text=True, errors="replace").stdout
    return "-filter_complex_script" if "-filter_complex_script" in known else "-/filter_complex"


if __name__ == "__main__":
    print(f"video engine: {video_engine()}")
    print(f"captions (libass): {'yes' if has_filter('ass') else 'no, this ffmpeg cannot draw them'}")
    print(f"graph option: {graph_option()}")
