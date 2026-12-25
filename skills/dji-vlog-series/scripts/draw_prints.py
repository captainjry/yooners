"""Step 7: draw phone photos as pinned prints (zigzag paper edge, safety pin, label) for a shot's `prints`.

  python draw_prints.py --config series.json --photos <folder of photos> --spec prints.json

prints.json is a list, one entry per print:
  {"name": "harbour", "photo": "IMG_0012.jpg", "width": 860, "label": "ท่าเรือ", "tilt": -4,
   "frame": "paper", "rows": [0.05, 0.70]}
width is the photo's width on a 4K canvas, tilt is in degrees, frame is "paper" or "accent" (colours
from `design`), rows keeps only that part of the height and is optional.

Writes <name>.png into the config's `prints` folder (default <project>/assets/prints). The photos
are only ever read, and an output folder inside the photo folder is refused.
"""
import argparse, json, subprocess, sys, tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from filmstyle import CaptionFont, ass_text, caption_fonts, filter_path, resolve_grade
from textlayers import Design

# Phone photos are sharper and more saturated than graded video; this sits them beside it.
TONE = ("curves=master='0/0.03 0.15/0.15 0.5/0.50 0.8/0.76 1/0.94',"
        "huesaturation=hue=-6:saturation=-0.3:intensity=-0.05:colors=g+c:strength=2,vibrance=intensity=-0.1")
LABEL_SIZE = 78
EDGE = 62                 # paper around the photo
MARGIN = 150              # room for the pin, the tilt and the shadow
TOOTH = 26

AP = argparse.ArgumentParser()
AP.add_argument("--config", required=True)
AP.add_argument("--photos", required=True, help="folder the photos are read from")
AP.add_argument("--spec", required=True, help="prints.json")
A = AP.parse_args()

CFG = json.load(open(A.config, encoding="utf-8"))
CFGDIR = Path(A.config).resolve().parent
PROJECT = (CFGDIR / CFG.get("project", ".")).resolve()
OUT = (CFGDIR / CFG["prints"]).resolve() if CFG.get("prints") else PROJECT / "assets" / "prints"
PHOTOS = Path(A.photos).resolve()
if OUT == PHOTOS or PHOTOS in OUT.parents:
    sys.exit(f"refusing to write into the photo folder: {OUT}")
OUT.mkdir(parents=True, exist_ok=True)
DESIGN = Design(CFG, PROJECT)
PAPER, INK, ACCENT = DESIGN.d["paper"], DESIGN.d["ink"], DESIGN.d["accent"]
FONT = caption_fonts(CFG, PROJECT)["speech"]
PRINT_TONE = resolve_grade(CFG.get("print_tone", TONE), CFG.get("grade", ""), CFG.get("looks", {}))


def lettering(label):
    """The label as a mask, drawn by libass: Pillow without raqm misplaces Thai vowels and tone marks."""
    font = CaptionFont(FONT, LABEL_SIZE)
    width, height = int(font.width(label)) + 200, LABEL_SIZE * 3
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "label.ass"
        script.write_text(
            f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,Bold,Alignment,Outline,Shadow\n"
            f"Style: S,{font.name},{font.ass_size:.2f},&H00FFFFFF,0,5,0,0\n[Events]\n"
            f"Format: Layer,Start,End,Style,Text\nDialogue: 0,0:00:00.00,0:00:05.00,S,{ass_text(label)}\n", encoding="utf-8")
        raw = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={width}x{height}:d=1,format=rgb24", "-vf",
             f"ass=filename={filter_path(script)}:fontsdir={filter_path(FONT.parent)},format=gray",
             "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    mask = Image.frombytes("L", (width, height), raw)
    if not mask.getbbox():
        sys.exit(f"label {label!r} drew nothing")
    return mask.crop(mask.getbbox())


def zigzag(width, height):
    across, down = round(width / TOOTH), round(height / TOOTH)
    points = []
    for i in range(across): points += [(i * width / across, TOOTH / 2), ((i + .5) * width / across, 0)]
    for i in range(down): points += [(width - TOOTH / 2, i * height / down + TOOTH / 2), (width, (i + .5) * height / down)]
    for i in range(across): points += [(width - i * width / across, height - TOOTH / 2), (width - (i + .5) * width / across, height)]
    for i in range(down): points += [(TOOTH / 2, height - i * height / down - TOOTH / 2), (0, height - (i + .5) * height / down)]
    return points


def safety_pin(length=330):
    k = 4                                    # drawn large and shrunk: ImageDraw does not smooth edges
    art = Image.new("RGBA", (length * k, 90 * k), (0, 0, 0, 0))
    draw = ImageDraw.Draw(art)
    for color, width in (("#3F4B57", 34), ("#9FB2C4", 22), ("#F4F8FB", 8)):
        draw.ellipse((8 * k, 28 * k, 50 * k, 70 * k), outline=color, width=width * k // 2)
        draw.line((30 * k, 30 * k, (length - 40) * k, 22 * k), fill=color, width=width * k // 2)
        draw.line((30 * k, 69 * k, (length - 40) * k, 62 * k), fill=color, width=width * k // 2)
    draw.rounded_rectangle(((length - 58) * k, 10 * k, (length - 8) * k, 74 * k), 22 * k, fill="#8FA1B3", outline="#5E6B78", width=3 * k)
    draw.rounded_rectangle(((length - 48) * k, 18 * k, (length - 22) * k, 40 * k), 10 * k, fill="#D5DEE6")
    return art.resize((length, 90), Image.LANCZOS)


def toned(photo, width, rows):
    picture = ImageOps.exif_transpose(Image.open(photo)).convert("RGB")
    picture = picture.crop((0, round(picture.height * rows[0]), picture.width, round(picture.height * rows[1])))
    picture = picture.resize((width, round(width * picture.height / picture.width)), Image.LANCZOS)
    if not PRINT_TONE:
        return picture
    raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{picture.width}x{picture.height}",
                          "-i", "-", "-vf", f"format=gbrp10le,{PRINT_TONE},format=rgb24", "-f", "rawvideo", "-"],
                         input=picture.tobytes(), capture_output=True, check=True).stdout
    return Image.frombytes("RGB", picture.size, raw)


def draw_print(entry):
    picture = toned(PHOTOS / entry["photo"], entry["width"], entry.get("rows", [0, 1]))
    on_paper = entry.get("frame", "paper") == "paper"
    tilt = entry.get("tilt", 0)
    width, height = picture.width + 2 * EDGE, picture.height + 2 * EDGE

    card = Image.new("RGBA", (width + 2 * MARGIN, height + 2 * MARGIN), (0, 0, 0, 0))
    ImageDraw.Draw(card).polygon([(x + MARGIN, y + MARGIN) for x, y in zigzag(width, height)], fill=PAPER if on_paper else ACCENT)
    card.paste(picture, (MARGIN + EDGE, MARGIN + EDGE))
    card.alpha_composite(safety_pin().rotate(38, expand=True, resample=Image.BICUBIC), (MARGIN + 20, MARGIN - 130))

    if entry.get("label"):
        words = lettering(entry["label"])
        tag = Image.new("RGBA", (words.width + 90, words.height + 60), (0, 0, 0, 0))
        ImageDraw.Draw(tag).rounded_rectangle((0, 0, tag.width - 1, tag.height - 1), 34, fill=ACCENT if on_paper else PAPER)
        tag.paste(PAPER if on_paper else INK, (45, 30), words)
        tag = tag.rotate(2 if tilt < 0 else -2, expand=True, resample=Image.BICUBIC)
        if tag.width > card.width:
            sys.exit(f"{entry['name']}: the label is wider than the print; shorten it or widen the photo")
        card.alpha_composite(tag, ((card.width - tag.width) // 2, MARGIN + height - tag.height // 2 - 8))

    card = card.rotate(tilt, expand=True, resample=Image.BICUBIC)
    finished = Image.new("RGBA", card.size, (0, 0, 0, 0))
    finished.paste((0, 0, 0, 95), (10, 18), card.getchannel("A"))
    finished = finished.filter(ImageFilter.GaussianBlur(20))
    finished.alpha_composite(card)
    target = OUT / f"{entry['name']}.png"
    finished.save(target)
    print(f"{target}  {finished.width}x{finished.height}")


for item in json.load(open(A.spec, encoding="utf-8")):
    draw_print(item)
