"""Download the OFL fonts the design uses, plus their OFL.txt licences.

Montserrat and IBM Plex Mono are for the cards and stamps; the other three hold Thai and Latin and
are for burned-in captions: IBM Plex Sans Thai (speech), Mali (comment), Prompt (place, day card).

  python fetch_fonts.py [--out <project>/assets/fonts]

Skips any file that already exists. Uses urllib only (no requests dependency).
"""
import argparse, urllib.request
from pathlib import Path

FILES = {
    "Montserrat[wght].ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf",
    "IBMPlexMono-Regular.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexmono/IBMPlexMono-Regular.ttf",
    "IBMPlexSansThai-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansthai/IBMPlexSansThai-SemiBold.ttf",
    "Mali-Bold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/mali/Mali-Bold.ttf",
    "Prompt-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/prompt/Prompt-SemiBold.ttf",
    "OFL-Montserrat.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/OFL.txt",
    "OFL-IBMPlexMono.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexmono/OFL.txt",
    "OFL-IBMPlexSansThai.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansthai/OFL.txt",
    "OFL-Mali.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/mali/OFL.txt",
    "OFL-Prompt.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/prompt/OFL.txt",
}

AP = argparse.ArgumentParser()
AP.add_argument("--out", default="assets/fonts")
A = AP.parse_args()

OUT = Path(A.out)
OUT.mkdir(parents=True, exist_ok=True)

for name, url in FILES.items():
    dst = OUT / name
    if dst.exists():
        print("skip (exists):", dst)
        continue
    urllib.request.urlretrieve(url, dst)
    print("fetched:", dst)
