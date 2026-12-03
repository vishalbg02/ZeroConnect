"""Bounded local document extraction and search for the host's room library."""

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

DOCUMENT_SUFFIXES = frozenset({".pdf", ".txt", ".md", ".csv"})
DOCUMENT_BYTES = 8 * 1024 * 1024
EXCERPT_CHARS = 1400
MAX_DOCUMENTS = 12
_MAX_PDF_PAGES = 30
_MAX_OCR_PAGES = 6
_MAX_PAGE_CHARS = 12_000
_MAX_EXCERPTS = 160
_MAX_TEXT_LINES = 2400
_WORDS = re.compile(r"[^\W_]{2,}", re.UNICODE)
_STOP_WORDS = frozenset({
    "about", "and", "are", "can", "did", "does", "for", "from", "has", "how",
    "into", "of", "the", "this", "was", "what", "when", "where", "which", "will", "with",
})


@dataclass(frozen=True)
class Source:
    label: str
    text: str


@dataclass(frozen=True)
class IndexedDocument:
    name: str
    sources: tuple[Source, ...]
    warnings: tuple[str, ...] = ()
    recognized_pages: int = 0


def ocr_available() -> bool:
    """OCR works with local Poppler and Tesseract executables, without a model server."""
    return all(shutil.which(tool) for tool in ("pdftoppm", "tesseract"))


def _scan_pages(data: bytes, pages: list[int]) -> tuple[dict[int, str], str]:
    renderer, recognizer = shutil.which("pdftoppm"), shutil.which("tesseract")
    if not renderer or not recognizer:
        return {}, "Install Poppler and Tesseract with English language data to read scanned pages."
    results: dict[int, str] = {}
    failures = 0
    deadline = time.monotonic() + 35
    with tempfile.TemporaryDirectory(prefix="zc-room-ocr-") as directory:
        source = Path(directory) / "source.pdf"
        source.write_bytes(data)
        output = Path(directory) / "page"
        image = output.with_suffix(".png")
        for page in pages[:_MAX_OCR_PAGES]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                subprocess.run(
                    [renderer, "-f", str(page), "-l", str(page), "-scale-to", "1800",
                     "-png", "-singlefile", str(source), str(output)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    check=True, timeout=min(12, remaining),
                )
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                reply = subprocess.run(
                    [recognizer, str(image), "stdout", "-l", "eng"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    check=True, timeout=min(12, remaining), encoding="utf-8", errors="replace",
                )
                if text := reply.stdout.strip():
                    results[page] = text
            except (OSError, subprocess.SubprocessError):
                failures += 1
            finally:
                image.unlink(missing_ok=True)
    if failures:
        return results, "Some pages could not be processed. Check Poppler and Tesseract's English language data."
    if len(pages) > _MAX_OCR_PAGES or time.monotonic() >= deadline:
        return results, f"OCR is limited to the first {_MAX_OCR_PAGES} unsearchable pages and 35 seconds per PDF."
    return results, ""


def _read_pdf(data: bytes, use_ocr: bool) -> tuple[list[tuple[str, str]], list[str], int]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("Unlock the PDF before adding it to the library.")
        pages = [page.extract_text() or "" for page in reader.pages[:_MAX_PDF_PAGES]]
        truncated = len(reader.pages) > _MAX_PDF_PAGES
    except (PyPdfError, RecursionError, OSError) as error:
        raise ValueError("This PDF could not be read.") from error
    warnings = [f"Indexed the first {_MAX_PDF_PAGES} PDF pages."] if truncated else []
    empty = [number for number, text in enumerate(pages, 1) if not text.strip()]
    ocr_text: dict[int, str] = {}
    if empty and use_ocr:
        ocr_text, warning = _scan_pages(data, empty)
        if warning:
            warnings.append(warning)
        if len(ocr_text) < len(empty):
            warnings.append("Some pages still have no searchable text.")
    elif empty:
        warnings.append("Some pages have no text layer. Reindex with OCR to read scanned pages.")
    sections = [
        (f"page {number}" + (" (OCR)" if number in ocr_text else ""), ocr_text.get(number, text))
        for number, text in enumerate(pages, 1)
    ]
    return sections, warnings, len(ocr_text)


def _read_text(data: bytes) -> tuple[list[tuple[str, str]], list[str]]:
    try:
        rows = data.decode("utf-8-sig").splitlines()
    except UnicodeError as error:
        raise ValueError("Save the document as UTF-8 text before adding it to the library.") from error
    count = min(len(rows), _MAX_TEXT_LINES)
    sections = [(f"lines {i + 1}–{min(i + 24, count)}", "\n".join(rows[i:min(i + 24, count)]))
                for i in range(0, count, 24)]
    warnings = [f"Indexed the first {_MAX_TEXT_LINES} lines."] if len(rows) > count else []
    return sections, warnings


def index_document(name: str, data: bytes, *, use_ocr: bool = False) -> IndexedDocument:
    if len(data) > DOCUMENT_BYTES:
        raise ValueError("Select a document no larger than 8 MiB.")
    suffix = Path(name).suffix.lower()
    recognized = 0
    if suffix == ".pdf":
        sections, warnings, recognized = _read_pdf(data, use_ocr)
    elif suffix in DOCUMENT_SUFFIXES:
        sections, warnings = _read_text(data)
    else:
        raise ValueError("Choose a PDF, TXT, Markdown, or CSV document.")
    sources = []
    for location, value in sections:
        value = value.strip()
        if not value:
            continue
        label = f"{name} · {location}"
        if len(value) > _MAX_PAGE_CHARS:
            warnings.append(f"Indexed the first {_MAX_PAGE_CHARS:,} characters of {location}.")
        for offset in range(0, min(len(value), _MAX_PAGE_CHARS), EXCERPT_CHARS):
            number = offset // EXCERPT_CHARS + 1
            title = f"{label} · excerpt {number}" if len(value) > EXCERPT_CHARS else label
            sources.append(Source(title, value[offset:min(offset + EXCERPT_CHARS, _MAX_PAGE_CHARS)]))
    if len(sources) > _MAX_EXCERPTS:
        warnings.append(f"Indexed the first {_MAX_EXCERPTS} excerpts.")
    return IndexedDocument(name, tuple(sources[:_MAX_EXCERPTS]), tuple(warnings), recognized)


def rank_sources(sources: list[Source], query: str, *, include_labels: bool = False,
                 matches_only: bool = False, limit: int = 8) -> list[Source]:
    query = " ".join(query.casefold().split())
    words = set(_WORDS.findall(query))
    terms = words - _STOP_WORDS or words

    def score(source: Source) -> tuple[bool, int]:
        text = source.text.casefold()
        if include_labels:
            text = f"{source.label.casefold()}\n{text}"
        return bool(query and query in " ".join(text.split())), len(terms & set(_WORDS.findall(text)))

    ranked = sorted(((score(source), source) for source in sources), key=lambda item: item[0], reverse=True)
    return [source for relevance, source in ranked if not matches_only or any(relevance)][:limit]
