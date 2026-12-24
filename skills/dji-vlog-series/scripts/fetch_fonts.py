"""Download the OFL fonts the design uses, plus their OFL.txt licences.

Montserrat and IBM Plex Mono are for the cards and stamps; the others hold Thai and Latin and
are drawn by libass. Noto Sans Thai is what the template uses for all of them; IBM Plex Sans Thai
(speech), Mali (comment), Prompt (place, day card) and Pattaya (film title) are the older, louder set.

  python fetch_fonts.py [--out <project>/assets/fonts]

Skips any file that already exists. Uses urllib only (no requests dependency).
"""
import argparse, urllib.request
from pathlib import Path

FILES = {
    "Montserrat[wght].ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf",
    "IBMPlexMono-Regular.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexmono/IBMPlexMono-Regular.ttf",
    "NotoSansThai-SemiBold.ttf": "https://raw.githubusercontent.com/notofonts/notofonts.github.io/main/fonts/NotoSansThai/hinted/ttf/NotoSansThai-SemiBold.ttf",
    "NotoSansThai-Bold.ttf": "https://raw.githubusercontent.com/notofonts/notofonts.github.io/main/fonts/NotoSansThai/hinted/ttf/NotoSansThai-Bold.ttf",
    "IBMPlexSansThai-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansthai/IBMPlexSansThai-SemiBold.ttf",
    "Mali-Bold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/mali/Mali-Bold.ttf",
    "Prompt-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/prompt/Prompt-SemiBold.ttf",
    "Pattaya-Regular.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/pattaya/Pattaya-Regular.ttf",
    "OFL-Montserrat.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/OFL.txt",
    "OFL-IBMPlexMono.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexmono/OFL.txt",
    "OFL-NotoSansThai.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/notosansthai/OFL.txt",
    "OFL-IBMPlexSansThai.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansthai/OFL.txt",
    "OFL-Mali.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/mali/OFL.txt",
    "OFL-Prompt.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/prompt/OFL.txt",
    "OFL-Pattaya.txt": "https://raw.githubusercontent.com/google/fonts/main/ofl/pattaya/OFL.txt",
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
