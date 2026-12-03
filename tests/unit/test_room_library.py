import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from zeroconnect.guest import library


def scanned_pdf():
    image = Image.new("RGB", (1000, 550), "white")
    draw = ImageDraw.Draw(image)
    draw.text(
        (70, 100), "Research brief\n\nThe report is due on Friday.",
        fill="black", font=ImageFont.load_default(size=45), spacing=14,
    )
    file = io.BytesIO()
    image.save(file, format="PDF", resolution=140)
    return file.getvalue()


def test_library_search_prioritizes_phrase_and_cites_line_ranges():
    text = "Personal notes\n" + "Other content\n" * 23 + "The report is due on Friday.\n"
    entry = library.index_document("Study brief.md", text.encode())
    other = library.index_document("Reference.txt", b"The report is unrelated.")
    results = library.rank_sources(
        [*other.sources, *entry.sources], "due on Friday", include_labels=True, matches_only=True,
    )
    assert results[0].label == "Study brief.md · lines 25–25"
    assert "Friday" in results[0].text
    assert library.rank_sources(list(entry.sources), "anatomy", matches_only=True) == []
    by_name = library.rank_sources(list(entry.sources), "study brief", include_labels=True, matches_only=True)
    assert by_name == list(entry.sources)


def test_library_reports_truncated_excerpt_and_rejects_unsupported_content():
    result = library.index_document("large.txt", b"x" * 13000)
    assert sum(len(source.text) for source in result.sources) == 12000
    assert len(result.warnings) == 1
    with pytest.raises(ValueError, match="UTF-8"):
        library.index_document("invalid.csv", b"\xff\xff")
    with pytest.raises(ValueError, match="8 MiB"):
        library.index_document("large.txt", b"x" * (library.DOCUMENT_BYTES + 1))
    with pytest.raises(ValueError, match="Choose a PDF"):
        library.index_document("slides.pptx", b"binary")


def test_image_pdf_requires_explicit_ocr_and_displays_tool_help(monkeypatch):
    monkeypatch.setattr(library.shutil, "which", lambda name: None)
    pdf = scanned_pdf()
    normal = library.index_document("Scan.pdf", pdf)
    assert normal.sources == ()
    assert "no text layer" in normal.warnings[0]
    requested = library.index_document("Scan.pdf", pdf, use_ocr=True)
    assert requested.sources == ()
    assert "Poppler and Tesseract" in requested.warnings[0]


@pytest.mark.skipif(not library.ocr_available(), reason="Optional offline OCR tools are unavailable")
def test_actual_offline_ocr_recovers_image_pdf_text_and_page_location():
    result = library.index_document("Study brief.pdf", scanned_pdf(), use_ocr=True)
    assert result.recognized_pages == 1, result.warnings
    assert result.sources[0].label == "Study brief.pdf · page 1 (OCR)"
    assert "The report is due on Friday." in result.sources[0].text
