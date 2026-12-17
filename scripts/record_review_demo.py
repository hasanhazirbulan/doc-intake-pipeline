"""Record docs/media/review-demo.gif: a reviewer fixing a flagged invoice.

Needs a running stack seeded with the demo inbox (EXTRACTOR=stub works) and
`pip install playwright pillow` with Google Chrome installed.

    python scripts/record_review_demo.py http://localhost:8000
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
OUT = Path(__file__).resolve().parent.parent / "docs" / "media" / "review-demo.gif"
WIDTH = 1000

frames: list[tuple[Image.Image, int]] = []


def snap(page, ms: int) -> None:
    img = Image.open(io.BytesIO(page.screenshot())).convert("RGB")
    img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
    frames.append((img, ms))


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1280, "height": 720})
    page.goto(f"{BASE}/review")
    page.wait_for_selector(".card")
    page.evaluate("localStorage.removeItem('reviewer')")
    snap(page, 1800)

    page.click('.card[data-number="DRS-88213"]')
    page.wait_for_timeout(2000)
    snap(page, 3000)

    total = page.locator('input[name="total"]')
    total.click()
    total.fill("")
    snap(page, 500)
    for ch in "325.41":
        total.press_sequentially(ch)
        snap(page, 160)
    snap(page, 900)
    who = page.locator('input[name="reviewer"]')
    who.click()
    for ch in "Sam":
        who.press_sequentially(ch)
        snap(page, 140)
    snap(page, 700)

    page.click("button.approve")
    page.wait_for_timeout(800)
    snap(page, 2600)

    page.click('.card[data-number="BL-55160"]')
    page.wait_for_timeout(2000)
    snap(page, 3500)
    browser.close()

OUT.parent.mkdir(parents=True, exist_ok=True)
imgs = [f.quantize(colors=128, method=Image.Quantize.MEDIANCUT) for f, _ in frames]
imgs[0].save(OUT, save_all=True, append_images=imgs[1:], loop=0,
             duration=[ms for _, ms in frames], optimize=True)
print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB, {len(imgs)} frames)")
