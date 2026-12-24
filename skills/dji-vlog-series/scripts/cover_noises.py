"""Cover short noises near the microphone (lip smacks, tongue clicks) with background sound of the same clip.

  python cover_noises.py --source <source> --find DJI_x.MP4 41.0 43.5       # list the sharp sounds in that stretch
  python cover_noises.py --source <source> --proxies <proxies> --list noises.json
  python cover_noises.py --selftest

noises.json: {"DJI_x.MP4": [[41.62, 41.85], [55.10, 55.31]]}, in seconds of the source clip.
The new sound is always made from the source clip and written into the proxy, picture untouched, so
the list can be edited and the script rerun without covering a cover. Run it again after make_proxies.py.

It cannot tell a noise from a consonant: whatever is listed is covered, words included.
"""
import argparse, json, subprocess, sys
from pathlib import Path

import numpy as np

RATE = 48000
STEP = RATE // 200                        # the level is read every 5 ms
FADE = int(0.02 * RATE)
LONGEST = 1.2                             # a longer patch is heard as a hole in the background
SEARCH = 6.0                              # seconds each side of the noise to take background from


def load(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "2", "-ar", str(RATE),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def sharpness(sound):
    """Level between 2.5 and 11 kHz, where these noises stand out from talk and wind."""
    size = RATE // 100
    mono = np.pad(sound.mean(axis=1), size // 2)
    frames = np.lib.stride_tricks.sliding_window_view(mono, size)[::STEP]
    spectrum = np.abs(np.fft.rfft(frames * np.hanning(size), axis=1))
    return np.sqrt((spectrum[:, 25:110] ** 2).mean(axis=1))


def find(sound, start, end):
    """[(from, to, how many times above the background)] for each sharp sound in the stretch."""
    level = sharpness(sound)
    first, last = int(start * 200), min(len(level), int(end * 200))
    background = np.median(level[max(0, first - 200):last + 200])
    loud = level[first:last] > 3 * background
    found, begun = [], None
    for at, is_loud in enumerate(np.append(loud, [False] * 6)):
        if is_loud:
            begun = at if begun is None else begun
            latest = at
        elif begun is not None and at - latest > 5:
            peak = level[first + begun:first + latest + 1].max()
            found.append(((first + begun) / 200 - 0.02, (first + latest) / 200 + 0.025, peak / background))
            begun = None
    return found


def cover(sound, noises):
    """A copy of the sound with every noise replaced; also the noises no clean background was found for."""
    clean, level, left = sound.copy(), sharpness(sound), []
    for start, end in noises:
        first, last = max(0, int(start * RATE) - FADE), min(len(sound), int(end * RATE) + FADE)
        size = last - first
        best = None
        for at in range(max(0, first - int(SEARCH * RATE)), min(len(sound) - size, last + int(SEARCH * RATE)), RATE // 50):
            if any(at / RATE < b and (at + size) / RATE > a for a, b in noises):
                continue
            piece = level[at // STEP:(at + size) // STEP + 1]
            score = piece.max() + piece.mean()
            if best is None or score < best[0]:
                best = (score, at)
        if best is None:
            left.append((start, end))
            continue
        weight = np.ones((size, 1), np.float32)
        weight[:FADE, 0] = np.linspace(0, 1, FADE)
        weight[-FADE:, 0] = np.linspace(1, 0, FADE)
        patch = sound[best[1]:best[1] + size]
        clean[first:last] = clean[first:last] * np.sqrt(1 - weight) + patch * np.sqrt(weight)
    return clean, left


def write_proxy(proxy, sound, offset, seconds):
    first = int(round(offset * RATE))
    part = sound[first:first + int(round(seconds * RATE))]
    temporary = proxy.with_suffix(".covered.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(proxy), "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-",
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                    "-movflags", "+faststart", str(temporary)], input=part.tobytes(), check=True)
    temporary.replace(proxy)


def run_selftest():
    random = np.random.default_rng(1)
    sound = (random.normal(0, 0.01, (RATE * 8, 2))).astype(np.float32)
    click = slice(int(4.00 * RATE), int(4.08 * RATE))
    sound[click] += random.normal(0, 0.3, (click.stop - click.start, 2)).astype(np.float32)
    found = find(sound, 3.0, 5.0)
    assert len(found) == 1 and abs(found[0][0] - 4.0) < 0.05 and abs(found[0][1] - 4.08) < 0.05, found
    clean, left = cover(sound, [found[0][:2]])
    assert not left and find(clean, 3.0, 5.0) == []
    assert np.array_equal(clean[:RATE * 3], sound[:RATE * 3]) and np.array_equal(clean[RATE * 5:], sound[RATE * 5:])
    assert cover(sound[:RATE], [(0.0, 1.0)])[1] == [(0.0, 1.0)]
    print("selftest: all assertions passed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", help="folder of the original clips, only read")
    parser.add_argument("--proxies", help="folder with the proxies and _ranges.json")
    parser.add_argument("--list", help="noises.json")
    parser.add_argument("--find", nargs=3, metavar=("CLIP", "FROM", "TO"))
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return run_selftest()
    if not args.source or not (args.find or (args.list and args.proxies)):
        parser.error("give --source with --find, or with --proxies and --list")
    source = Path(args.source)
    if args.find:
        clip, start, end = args.find
        for a, b, ratio in find(load(source / clip), float(start), float(end)):
            print(f"{clip} [{a:.2f}, {b:.2f}]  {ratio:.0f}x the background")
        return
    proxies = Path(args.proxies)
    if proxies.resolve() == source.resolve():
        sys.exit("the proxies folder is the source folder; the originals are never written")
    ranges = json.load(open(proxies / "_ranges.json", encoding="utf-8"))
    for clip, noises in json.load(open(args.list, encoding="utf-8")).items():
        too_long = [noise for noise in noises if not 0 < noise[1] - noise[0] <= LONGEST]
        if too_long:
            sys.exit(f"{clip}: {too_long} not between 0 and {LONGEST} s long")
        stem = Path(clip).stem
        clean, left = cover(load(source / clip), noises)
        write_proxy(proxies / f"{stem}.mp4", clean, ranges[stem]["offset"], ranges[stem]["end"] - ranges[stem]["offset"])
        print(f"{clip}: {len(noises) - len(left)} covered" + (f", no clean background near {left}" if left else ""))


if __name__ == "__main__":
    main()
