"""Build a portable room summary from host-selected material."""

import io
import json
import shutil
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime, timezone
from html import escape
from typing import BinaryIO
from zipfile import ZIP_DEFLATED, ZipFile

ATTACHMENT_LIMIT = 32 * 1024 * 1024


def build_pack(notes: list[dict], files: list[dict], transcript: list[dict] | None, *,
               attachment: Callable[[str], AbstractContextManager[BinaryIO]] | None = None) -> bytes:
    if attachment and sum(row["size"] for row in files) > ATTACHMENT_LIMIT:
        raise ValueError("The study pack can include up to 32 MiB of files. Export the summary or download files separately.")
    body = ["<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>",
            "<title>ZeroConnect study pack</title><body><main><h1>Study pack</h1>",
            "<h2>Tasks</h2>"]
    tasks = [row for row in notes if row["kind"] == "task"]
    if not tasks:
        body.append("<p>No tasks.</p>")
    for row in tasks:
        heading = escape(row["title"])
        assignee = escape(row["assigned_to"] or "Unassigned")
        date = escape(row.get("due_date") or "No due date")
        state = "Done" if row["done"] else "Open"
        body.append(f"<article><h3>{heading}</h3><p>{state} · {assignee} · {date}</p>"
                    f"<p>{escape(row['body']).replace(chr(10), '<br>')}</p></article>")
    body.append("<h2>Notes</h2>")
    for row in notes:
        if row["kind"] == "note":
            header = f"{'Pinned · ' if row['pinned'] else ''}{escape(row['title'])}"
            body.append(f"<article><h3>{header}</h3><p>{escape(row['body']).replace(chr(10), '<br>')}</p></article>")
    body.append("<h2>Room files</h2><ul>")
    archive_bytes = io.BytesIO()
    with ZipFile(archive_bytes, "w", compression=ZIP_DEFLATED) as archive:
        manifest = []
        for i, row in enumerate(files, start=1):
            label = escape(row["name"])
            if attachment:
                path = f"files/{i:02d}-{row['name']}"
                with attachment(row["id"]) as source, archive.open(path, "w") as destination:
                    shutil.copyfileobj(source, destination, length=128 * 1024)
                label = f'<a href="{escape(path)}">{label}</a>'
            body.append(f"<li>{label} · {row['size']:,} bytes · SHA-256 <code>{escape(row['sha256'])}</code></li>")
            manifest.append({key: row[key] for key in ("name", "size", "sha256", "created")})
            if attachment:
                manifest[-1]["attachment"] = path
        body.append("</ul>")
        if transcript is not None:
            body.append("<h2>Recent conversation</h2>")
            for row in transcript:
                when = datetime.fromtimestamp(row["time"], timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                body.append(f"<p><b>{escape(row['author'])}</b> · {when}<br>{escape(row['text'])}</p>")
            archive.writestr("transcript.json", json.dumps(transcript, indent=2))
        body.append("</main></body></html>")
        archive.writestr("index.html", "\n".join(body))
        archive.writestr("notes-and-tasks.json", json.dumps(notes, indent=2))
        archive.writestr("file-manifest.json", json.dumps(manifest, indent=2))
    return archive_bytes.getvalue()
