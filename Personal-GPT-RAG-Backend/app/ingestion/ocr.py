"""
OCR module – extract text from scanned PDF pages using Tesseract.
Supports Urdu, Hindi, and English.
"""

from __future__ import annotations

import io

import pytesseract
from PIL import Image

from app.models.schemas import Language


# Map our Language enum to Tesseract language codes
_LANG_MAP = {
    Language.URDU: "urd",
    Language.HINDI: "hin",
    Language.ENGLISH: "eng",
    Language.ROMAN_URDU: "eng",  # Roman Urdu is Latin script
    Language.UNKNOWN: "eng+urd+hin",
}


def ocr_image(image: Image.Image, language: Language = Language.UNKNOWN) -> str:
    """Run Tesseract OCR on a PIL Image and return extracted text."""
    tess_lang = _LANG_MAP.get(language, "eng+urd+hin")
    text = pytesseract.image_to_string(image, lang=tess_lang, config="--psm 6")
    return text.strip()


def ocr_image_bytes(image_bytes: bytes, language: Language = Language.UNKNOWN) -> str:
    """Run OCR on raw image bytes."""
    image = Image.open(io.BytesIO(image_bytes))
    return ocr_image(image, language)
