"""Reading policy documents and recognising questions about them (user story F-10.3)."""

from __future__ import annotations

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from src.domain.exceptions.domain_errors import ValidationFailed

MAX_BYTES = 10_000_000
MAX_PAGES = 500
MAX_CHARACTERS = 2_000_000
PASSAGE_CHARACTERS = 900

# "manual report" is a Guard's report, not a manual, so "manual" alone does not count.
_TOPIC = re.compile(
    r"\b(?:polic(?:y|ies)|sops?|(?:standard\s+)?operating\s+procedures?|procedures?|protocols?|guidelines?|handbooks?|"
    r"(?:security|safety|training)\s+manuals?)\b",
    re.IGNORECASE,
)
_CHANGE = re.compile(r"\b(?:upload|attach|import|ingest|add|remove|delete|replace)\b", re.IGNORECASE)
# Words that say "look in the documents" but not what to look for.
_FILLER = re.compile(r"\b(?:documents?|say|says|tell|according|approved|our|the)\b", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Passage:
    page: int
    content: str


def is_policy_question(question: str) -> bool:
    return bool(_TOPIC.search(question)) and not _CHANGE.search(question)


def search_words(question: str) -> str:
    return " ".join(_FILLER.sub(" ", _TOPIC.sub(" ", question)).split())


def _split(text: str) -> list[str]:
    """Passages of at most ``PASSAGE_CHARACTERS``, broken between sentences where possible."""
    parts: list[str] = []
    current = ""
    for sentence in re.split(r"(?<=[.!?:;])\s+|\n{2,}", text):
        sentence = " ".join(sentence.split())
        while sentence:
            room = PASSAGE_CHARACTERS - len(current) - 1
            if len(sentence) <= room:
                current = f"{current} {sentence}".strip()
                break
            if current:
                parts.append(current)
                current = ""
                continue
            cut = sentence.rfind(" ", 0, PASSAGE_CHARACTERS)
            cut = cut if cut > 0 else PASSAGE_CHARACTERS
            parts.append(sentence[:cut])
            sentence = sentence[cut:].strip()
    if current:
        parts.append(current)
    return parts


def _pdf_pages(data: bytes) -> list[str]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValidationFailed("The PDF is password-protected.", code="DOCUMENT_ENCRYPTED")
        if len(reader.pages) > MAX_PAGES:
            raise ValidationFailed(f"The PDF has more than {MAX_PAGES} pages.", code="DOCUMENT_TOO_LONG")
        pages, total = [], 0
        for page in reader.pages:
            pages.append(page.extract_text() or "")
            total += len(pages[-1])
            if total > MAX_CHARACTERS:
                raise ValidationFailed("The document has too much text.", code="DOCUMENT_TOO_LONG")
        return pages
    except ValidationFailed:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        raise ValidationFailed("The PDF cannot be read.", code="DOCUMENT_UNREADABLE") from None


def read_document(file_name: str, data: bytes) -> tuple[int, list[Passage]]:
    """(pages, passages) of a PDF, text or Markdown file."""
    if not data or len(data) > MAX_BYTES:
        raise ValidationFailed("The document must be at most 10 MB and not empty.", code="DOCUMENT_TOO_LARGE")
    if data.startswith(b"%PDF-"):
        pages = _pdf_pages(data)
    elif file_name.lower().endswith((".txt", ".md")):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationFailed("The text file is not UTF-8.", code="DOCUMENT_UNREADABLE") from None
        if len(text) > MAX_CHARACTERS:
            raise ValidationFailed("The document has too much text.", code="DOCUMENT_TOO_LONG")
        pages = [text]
    else:
        raise ValidationFailed("Upload a PDF, .txt or .md file.", code="DOCUMENT_TYPE_NOT_SUPPORTED")
    passages = [
        Passage(number, part) for number, text in enumerate(pages, 1) for part in _split(text.replace("\x00", ""))
    ]
    if not passages:
        raise ValidationFailed(
            "No text was found. A scanned document must be converted to text first.", code="DOCUMENT_HAS_NO_TEXT"
        )
    return len(pages), passages
