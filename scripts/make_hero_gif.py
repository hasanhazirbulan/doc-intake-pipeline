"""Draw docs/media/pipeline-replay.gif from a real run's results.

Reads documents, invoices and metrics from a running API (seeded with the demo
inbox), so the animation shows what the pipeline actually did. Needs Pillow and the
Arial fonts that ship with macOS (set FONT_DIR elsewhere).

    python scripts/make_hero_gif.py http://localhost:8000
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
OUT = Path(__file__).resolve().parent.parent / "docs" / "media" / "pipeline-replay.gif"
FONT_DIR = Path(os.environ.get("FONT_DIR", "/System/Library/Fonts/Supplemental"))

S = 2  # draw at 2x, downsample for smooth edges
W, H = 1000, 420
BG, PANEL, TILE = "#0c1424", "#172235", "#24324a"
MINT, BLUE, AMBER, GREY = "#5eead4", "#93c5fd", "#fbbf24", "#475569"
WHITE, MUTE, DIM = "#f1f5f9", "#94a3b8", "#334155"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / ("Arial Bold.ttf" if bold else "Arial.ttf")), size * S)


def get(path: str):
    with urllib.request.urlopen(BASE + path) as r:
        return json.load(r)


docs = sorted(get("/documents"), key=lambda d: d["id"])
invoices = get("/invoices")
metrics = get("/metrics")

tiles = []
for d in docs:
    invs = [i for i in invoices if i["document_id"] == d["id"]]
    codes = [c["code"] for i in invs for c in i["issues"]]
    kind = "SCAN" if "scan" in d["filename"] else {
        "pdf": "PDF", "email": "EMAIL", "sheet": "XLSX" if d["filename"].endswith("xlsx") else "CSV",
    }.get(d["source_type"], d["source_type"].upper())
    if d["status"] == "ignored":
        state, label = "skip", "not an invoice"
    elif codes:
        state, label = "flag", codes[0].replace("_", " ")
    else:
        state, label = "ok", f"{len(invs)} invoices" if len(invs) > 1 else "auto-approved"
    tiles.append({"kind": kind, "state": state, "label": label, "n": len(invs)})

n_inv = metrics["invoices"]["extracted"]
n_auto = metrics["invoices"]["auto_approved"]
n_flag = metrics["invoices"]["sent_to_review"]
n_exported = sum(i["status"] == "exported" for i in invoices)
n_skip = metrics["documents"]["not_invoices"]
by_type = metrics["documents"]["by_type"]

STEPS = ["Ingest", "Check", "Export"]


def frame(step: int, title: str, shown: int, colored: int, stats: list[tuple[str, str, str]],
          caption: str, export: bool = False) -> Image.Image:
    im = Image.new("RGB", (W * S, H * S), BG)
    dr = ImageDraw.Draw(im)
    p = lambda *xy: [v * S for v in xy]  # noqa: E731

    dr.text(p(38, 30), "INTAKE   /   PIPELINE REPLAY", font=font(14, True), fill=MINT)
    for i, name in enumerate(STEPS):
        x = 520 + i * 155
        active = i == step
        dr.text(p(x, 30), f"0{i + 1}", font=font(14), fill=WHITE if active else MUTE)
        dr.text(p(x + 30, 30), name, font=font(14, True), fill=WHITE if active else MUTE)
        dr.rounded_rectangle(p(x, 56, x + 135, 59), radius=2 * S, fill=MINT if active else DIM)
    dr.text(p(38, 82), title, font=font(31, True), fill=WHITE)

    dr.rounded_rectangle(p(38, 140, 562, 352), radius=12 * S, fill=PANEL)
    for i, t in enumerate(tiles):
        if i >= shown:
            continue
        col, row = i % 4, i // 4
        x, y = 54 + col * 126, 156 + row * 64
        fill, ink, sub = TILE, BLUE, MUTE
        if i < colored:
            if t["state"] == "ok":
                fill, ink, sub = "#134e4a", MINT, "#99f6e4"
            elif t["state"] == "flag":
                fill, ink, sub = "#422c06", AMBER, "#fde68a"
            else:
                fill, ink, sub = "#1e293b", GREY, GREY
            if export and t["state"] == "ok":
                fill = "#0f3d3a"
        dr.rounded_rectangle(p(x, y, x + 114, y + 54), radius=7 * S, fill=fill)
        dr.text(p(x + 10, y + 9), t["kind"], font=font(13, True), fill=ink)
        if i < colored:
            label = t["label"]
            if export and t["state"] == "ok":
                label = "→ bills CSV"
            elif export and t["state"] == "flag":
                label = "→ review queue"
            dr.text(p(x + 10, y + 30), label, font=font(11), fill=sub)

    for j, (num, text, color) in enumerate(stats):
        y = 150 + j * 66
        dr.text(p(600, y), num, font=font(38, True), fill=color)
        dr.text(p(700, y + 12), text, font=font(18, True), fill=WHITE)
    dr.text(p(38, 378), caption, font=font(15), fill=MUTE)
    return im.resize((W, H), Image.LANCZOS)


frames: list[tuple[Image.Image, int]] = []
types = " · ".join(f"{v} {k}" for k, v in by_type.items())
for shown in (3, 6, 9, 12):
    frames.append((frame(0, "12 messy documents arrive", shown, 0,
                         [(str(shown), "documents in", BLUE)],
                         "PDFs, a crooked phone scan, emails and supplier spreadsheets."), 300))
frames.append((frame(0, "12 messy documents arrive", 12, 0,
                     [("12", "documents in", BLUE), (str(len(by_type)), "kinds of file", BLUE)],
                     f"{types}. Same file twice is stored once."), 2200))

for colored in range(1, 13):
    seen = tiles[:colored]
    frames.append((frame(1, "Claude reads, code checks", 12, colored,
                         [(str(sum(t["n"] for t in seen)), "invoices extracted", BLUE),
                          (str(sum(t["n"] for t in seen if t["state"] == "ok")), "clean", MINT),
                          (str(sum(t["n"] for t in seen if t["state"] == "flag")), "flagged", AMBER)],
                         "Maths, dates, duplicates, known suppliers and an amount limit."), 170))
frames.append((frame(1, "Claude reads, code checks", 12, 12,
                     [(str(n_inv), "invoices extracted", BLUE), (str(n_auto), "clean", MINT),
                      (str(n_flag), "flagged with a reason", AMBER)],
                     "A re-sent duplicate, a wrong total, an unknown supplier, a line-math typo"
                     " and a large amount."), 3200))

frames.append((frame(2, "Clean records go to the books", 12, 12,
                     [(str(n_exported), "invoices to the bills CSV", MINT),
                      (str(n_flag), "waiting for a person", AMBER),
                      (str(n_skip), "newsletter skipped", GREY)],
                     "Nothing flagged reaches QuickBooks until a reviewer approves it.",
                     export=True), 3800))

OUT.parent.mkdir(parents=True, exist_ok=True)
imgs = [f.quantize(colors=96, method=Image.Quantize.MEDIANCUT) for f, _ in frames]
imgs[0].save(OUT, save_all=True, append_images=imgs[1:], loop=0,
             duration=[ms for _, ms in frames], optimize=True)
print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB, {len(imgs)} frames)")
