"""Turn a raw file (PDF, image, email, spreadsheet) into parts Claude can read.

Every loader returns a list of `Part`s. A PDF becomes one part; an email becomes its
body text plus one part per useful attachment; a spreadsheet becomes CSV text.
"""

from __future__ import annotations

import csv
import email
import io
from dataclasses import dataclass
from email import policy
from pathlib import Path

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


@dataclass
class Part:
    kind: str  # "pdf" | "image" | "text"
    label: str  # where it came from, shown to the model and to reviewers
    data: bytes = b""
    text: str = ""
    media_type: str = ""


class UnsupportedFile(ValueError):
    pass


def source_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in IMAGE_TYPES:
        return "image"
    if ext == ".eml":
        return "email"
    if ext in {".csv", ".xlsx", ".xlsm"}:
        return "sheet"
    if ext == ".txt":
        return "text"
    raise UnsupportedFile(f"Don't know how to read {filename!r}")


def load(filename: str, data: bytes) -> list[Part]:
    kind = source_type(filename)
    if kind == "pdf":
        return [Part("pdf", filename, data=data, media_type="application/pdf")]
    if kind == "image":
        media = IMAGE_TYPES[Path(filename).suffix.lower()]
        return [Part("image", filename, data=data, media_type=media)]
    if kind == "email":
        return load_email(filename, data)
    if kind == "sheet":
        return [Part("text", filename, text=sheet_to_csv(filename, data))]
    return [Part("text", filename, text=data.decode("utf-8", errors="replace"))]


def load_email(filename: str, data: bytes) -> list[Part]:
    msg = email.message_from_bytes(data, policy=policy.default)
    header = (
        f"From: {msg.get('From', '')}\n"
        f"Subject: {msg.get('Subject', '')}\n"
        f"Date: {msg.get('Date', '')}\n\n"
    )
    body = msg.get_body(preferencelist=("plain", "html"))
    body_text = body.get_content() if body is not None else ""
    parts = [Part("text", f"{filename} (email body)", text=header + body_text)]

    for att in msg.iter_attachments():
        att_name = att.get_filename() or "attachment"
        payload = att.get_payload(decode=True) or b""
        try:
            parts.extend(load(att_name, payload))
        except UnsupportedFile:
            # Signatures, calendar invites, etc. Note it so a reviewer knows it was there.
            parts[0].text += f"\n[skipped attachment: {att_name}]"
    return parts


def sheet_to_csv(filename: str, data: bytes) -> str:
    if Path(filename).suffix.lower() == ".csv":
        return data.decode("utf-8-sig", errors="replace")

    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    out = io.StringIO()
    writer = csv.writer(out)
    for ws in wb.worksheets:
        out.write(f"# sheet: {ws.title}\n")
        for row in ws.iter_rows(values_only=True):
            if any(cell is not None for cell in row):
                writer.writerow(["" if c is None else c for c in row])
    return out.getvalue()
