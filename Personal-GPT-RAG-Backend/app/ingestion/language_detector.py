"""
Language detection for multilingual content (Urdu, Hindi, English, Roman Urdu).
"""

from __future__ import annotations

import re

from langdetect import detect, DetectorFactory

from app.models.schemas import Language

# Make langdetect deterministic
DetectorFactory.seed = 0

# Roman Urdu patterns – common words/patterns that appear in Roman Urdu text
_ROMAN_URDU_MARKERS = {
    "hai", "hain", "ka", "ki", "ke", "ko", "se", "ne", "mein", "par",
    "aur", "ya", "nahi", "nahin", "kya", "yeh", "woh", "tha", "thi",
    "the", "hoga", "hogi", "kuch", "sab", "bahut", "lekin", "magar",
    "agar", "jab", "tab", "phir", "abhi", "wala", "wali", "wale",
    "allah", "rasool", "nabi", "hazrat", "mehdi", "imam", "quran",
    "deen", "iman", "namaz", "roza", "zakat", "hajj", "sunnat",
    "hadees", "ayat", "surah", "bismillah", "alhamdulillah",
    "inshallah", "mashallah", "subhanallah", "astaghfirullah",
}

# Urdu Unicode range
_URDU_PATTERN = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
# Devanagari (Hindi) Unicode range
_HINDI_PATTERN = re.compile(r"[\u0900-\u097F]")


def detect_language(text: str) -> Language:
    """Detect the language of a text string."""
    if not text or not text.strip():
        return Language.UNKNOWN

    text_stripped = text.strip()

    # Check for Urdu script characters
    urdu_chars = len(_URDU_PATTERN.findall(text_stripped))
    total_alpha = sum(1 for c in text_stripped if c.isalpha())

    if total_alpha == 0:
        return Language.UNKNOWN

    urdu_ratio = urdu_chars / total_alpha
    if urdu_ratio > 0.3:
        return Language.URDU

    # Check for Hindi script characters
    hindi_chars = len(_HINDI_PATTERN.findall(text_stripped))
    hindi_ratio = hindi_chars / total_alpha
    if hindi_ratio > 0.3:
        return Language.HINDI

    # Check for Roman Urdu (Latin script but Urdu words)
    words = set(text_stripped.lower().split())
    roman_urdu_overlap = words & _ROMAN_URDU_MARKERS
    if len(roman_urdu_overlap) >= 3 or (len(words) > 0 and len(roman_urdu_overlap) / len(words) > 0.15):
        return Language.ROMAN_URDU

    # Fallback to langdetect for English vs other
    try:
        detected = detect(text_stripped)
        if detected == "ur":
            return Language.URDU
        elif detected == "hi":
            return Language.HINDI
        else:
            return Language.ENGLISH
    except Exception:
        return Language.ENGLISH
