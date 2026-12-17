"""Arabic normalisation for keyword matching.

Gulf and Egyptian comments arrive with the same keyword spelled five ways:
"السعر", "سعر؟", "بكام", "كم سعرها", "price". Normalising first means the
campaign only has to list the keyword once.
"""

from __future__ import annotations

import re
import unicodedata

ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
_DIGITS = {ord(c): str(i) for i, c in enumerate(ARABIC_INDIC)}
_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_LETTERS = str.maketrans({
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
    "ى": "ي", "ئ": "ي", "ؤ": "و",
    "ة": "ه",
})

# Emoji and punctuation are stripped, but the emoji-only comment "🔥" must not
# match a keyword by accident, so we keep the fact that something was removed.
_EMOJI = re.compile(
    "[" "\U0001F300-\U0001FAFF" "\U00002600-\U000027BF" "\U0001F1E6-\U0001F1FF" "\uFE0F\u200d" "]"
)


def to_western_digits(text: str) -> str:
    return (text or "").translate(_DIGITS)


def normalize(text: str) -> str:
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", to_western_digits(text))
    text = _EMOJI.sub(" ", text)
    text = _DIACRITICS.sub("", text).replace("\u0640", "")
    text = text.translate(_LETTERS)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def matches_keyword(normalized_comment: str, keyword: str) -> bool:
    """Whole-word match that tolerates the Arabic definite article.

    "سعر" matches "السعر" and "سعرها" (prefix "ال" and the possessive suffix
    are handled), but "كام" must not match inside "كامل".
    """
    needle = normalize(keyword)
    if not needle:
        return False
    haystack = f" {normalized_comment} "
    if f" {needle} " in haystack or f" ال{needle} " in haystack:
        return True
    # Arabic attaches pronouns and prepositions: سعرها، بسعر، والسعر
    for prefix in ("ب", "و", "ف", "ل", "وال", "بال"):
        if f" {prefix}{needle} " in haystack:
            return True
    # "سعرها" / "سعره" - keyword plus a two-letter possessive
    return bool(re.search(rf"(?:^|\s)(?:ال|ب|و|ل)?{re.escape(needle)}(?:ها|ه|هم|ك|ي|نا)?(?=\s|$)", haystack))
