"""
PDF and text extraction – handles both digital and scanned PDFs.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image

from app.ingestion.language_detector import detect_language
from app.ingestion.ocr import ocr_image
from app.models.schemas import Language

import structlog

logger = structlog.get_logger(__name__)


class PageContent:
    """Represents extracted content from a single page."""

    def __init__(self, page_number: int, text: str, language: Language):
        self.page_number = page_number
        self.text = text
        self.language = language


def _is_scanned_page(page: fitz.Page, min_text_length: int = 30) -> bool:
    """Heuristic: if a page has very little text but has images, it's likely scanned."""
    text = page.get_text("text").strip()
    images = page.get_images(full=True)
    return len(text) < min_text_length and len(images) > 0


def _extract_page_image(page: fitz.Page) -> Image.Image | None:
    """Convert a PDF page to a PIL Image for OCR."""
    pix = page.get_pixmap(dpi=300)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    return img


def extract_pdf(
    file_path: Path,
    hint_language: Language | None = None,
) -> list[PageContent]:
    """
    Extract text from a PDF file.
    - Digital text: extracted directly via PyMuPDF
    - Scanned pages: OCR via Tesseract
    """
    pages: list[PageContent] = []
    doc = fitz.open(str(file_path))

    for page_num in range(len(doc)):
        page = doc[page_num]

        if _is_scanned_page(page):
            logger.info("ocr_page", page=page_num + 1, file=file_path.name)
            img = _extract_page_image(page)
            if img is None:
                continue
            text = ocr_image(img, language=hint_language or Language.UNKNOWN)
        else:
            text = page.get_text("text").strip()

        if not text:
            continue

        lang = hint_language or detect_language(text[:500])
        pages.append(PageContent(page_number=page_num + 1, text=text, language=lang))

    doc.close()
    return pages


def extract_text_file(file_path: Path) -> list[PageContent]:
    """Extract content from a plain text file."""
    text = file_path.read_text(encoding="utf-8", errors="replace")
    if not text.strip():
        return []
    lang = detect_language(text[:500])
    return [PageContent(page_number=1, text=text, language=lang)]


def extract_epub(file_path: Path, hint_language: Language | None = None) -> list[PageContent]:
    """Extract text from an EPUB file using ebooklib + BeautifulSoup."""
    import ebooklib
    from ebooklib import epub
    from bs4 import BeautifulSoup

    book = epub.read_epub(str(file_path))
    pages: list[PageContent] = []
    page_num = 0

    for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
        content = item.get_content()
        soup = BeautifulSoup(content, "html.parser")
        text = soup.get_text(separator="\n").strip()

        if not text or len(text) < 20:
            continue

        page_num += 1
        lang = hint_language or detect_language(text[:500])
        pages.append(PageContent(page_number=page_num, text=text, language=lang))

    return pages


def extract_mobi(file_path: Path, hint_language: Language | None = None) -> list[PageContent]:
    """Extract text from a MOBI file using mobi + BeautifulSoup."""
    import mobi
    from bs4 import BeautifulSoup

    # mobi.extract returns (tempdir, filepath) to the extracted HTML
    tempdir, extracted_path = mobi.extract(str(file_path))
    pages: list[PageContent] = []

    extracted = Path(extracted_path)
    if extracted.exists():
        content = extracted.read_text(encoding="utf-8", errors="replace")
        soup = BeautifulSoup(content, "html.parser")

        # Split by major HTML sections
        sections = soup.find_all(["h1", "h2", "h3", "div", "p"])
        current_text = []
        page_num = 0

        for section in sections:
            text = section.get_text(separator="\n").strip()
            if text:
                current_text.append(text)

            # Create a page every ~5000 chars to keep chunks manageable
            combined = "\n".join(current_text)
            if len(combined) > 5000:
                page_num += 1
                lang = hint_language or detect_language(combined[:500])
                pages.append(PageContent(page_number=page_num, text=combined, language=lang))
                current_text = []

        # Remaining text
        if current_text:
            combined = "\n".join(current_text)
            if combined.strip():
                page_num += 1
                lang = hint_language or detect_language(combined[:500])
                pages.append(PageContent(page_number=page_num, text=combined, language=lang))

    # Cleanup temp dir
    import shutil
    shutil.rmtree(tempdir, ignore_errors=True)

    return pages


def extract_docx(file_path: Path, hint_language: Language | None = None) -> list[PageContent]:
    """Extract text from a DOCX file using python-docx."""
    from docx import Document

    doc = Document(str(file_path))
    pages: list[PageContent] = []
    current_text = []
    page_num = 0

    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            current_text.append(text)

        # Split into pages every ~3000 chars
        combined = "\n".join(current_text)
        if len(combined) > 3000:
            page_num += 1
            lang = hint_language or detect_language(combined[:500])
            pages.append(PageContent(page_number=page_num, text=combined, language=lang))
            current_text = []

    # Remaining
    if current_text:
        combined = "\n".join(current_text)
        if combined.strip():
            page_num += 1
            lang = hint_language or detect_language(combined[:500])
            pages.append(PageContent(page_number=page_num, text=combined, language=lang))

    return pages


def extract_file(file_path: Path, hint_language: Language | None = None) -> list[PageContent]:
    """Universal file extractor – routes by extension."""
    ext = file_path.suffix.lower()

    if ext == ".pdf":
        return extract_pdf(file_path, hint_language=hint_language)
    elif ext == ".txt":
        return extract_text_file(file_path)
    elif ext == ".epub":
        return extract_epub(file_path, hint_language=hint_language)
    elif ext == ".mobi":
        return extract_mobi(file_path, hint_language=hint_language)
    elif ext in (".doc", ".docx"):
        return extract_docx(file_path, hint_language=hint_language)
    else:
        raise ValueError(f"Unsupported file type: {ext}")


def generate_document_id(file_path: Path) -> str:
    """Generate a deterministic document ID from file content hash."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for block in iter(lambda: f.read(8192), b""):
            h.update(block)
    return h.hexdigest()[:16]
