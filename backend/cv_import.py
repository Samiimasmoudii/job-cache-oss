"""Turn an uploaded CV file into the plain text job cache works with.

The CV is stored as text (cv/cv.md): ranking pulls skills out of it and every
AI route puts it in the prompt. Most people have their CV as a PDF, so this
pulls the text out of one, on this computer, with pypdf. Nothing is saved
here: the text goes back to the page for the user to check, because PDF
layouts (columns, sidebars, icons) don't always come out in reading order.

The PDF is an untrusted file. It's read with limits: a size cap (in access.py),
at most MAX_PAGES pages, and at most MAX_TEXT characters of output.
"""
from __future__ import annotations

import io
import re
import unicodedata
from typing import List, Tuple

MAX_PDF_BYTES = 10_000_000
MAX_PAGES = 30
MAX_TEXT = 60_000


class CVImportError(Exception):
    """A problem worth showing the user as is."""


_BULLETS = re.compile(r"^[ \t]*[•●▪■◦‣∙·•●▪◦‣-][ \t]+", re.M)


# Typographic ligatures (U+FB00-FB06: ff fi fl ffi ffl and the two st forms)
# that PDF fonts emit as one character. "Air<fl>ow" must read "Airflow" or the
# skill never matches. Only this block is folded: accents stay as written.
_LIGATURES = re.compile("[ﬀ-ﬆ]")


def tidy_text(text: str) -> str:
    """Light, safe clean-up of extracted text: unfold ligatures, unify bullets,
    re-join lines that broke after a hyphen (keeping the hyphen: "data-quality",
    URLs), drop page-number lines, squeeze blank lines."""
    t = _LIGATURES.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), text)
    t = t.replace("­", "")  # soft hyphens: invisible break hints, never content
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    t = "".join(c for c in t if c == "\n" or c == "\t" or ord(c) >= 32)  # control characters
    t = _BULLETS.sub("- ", t)
    t = re.sub(r"(\w)-\n(\w)", r"\1-\2", t)  # "data-\nquality" -> "data-quality"
    lines = [ln.rstrip() for ln in t.split("\n")]
    lines = [ln for ln in lines if not re.fullmatch(r"\s*(page\s*)?\d{1,3}(\s*(/|of)\s*\d{1,3})?\s*", ln, re.I)]
    t = "\n".join(lines)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def pdf_to_text(data: bytes) -> Tuple[str, List[str]]:
    """(text, notes) from a PDF's bytes. Raises CVImportError for files that
    aren't usable PDFs, are locked, or have no text layer (scans)."""
    if len(data) > MAX_PDF_BYTES:
        raise CVImportError("That PDF is over 10 MB. Export a smaller one, or paste the text.")
    if not data.lstrip()[:5] == b"%PDF-":
        raise CVImportError("That file isn't a PDF.")
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError:
        raise CVImportError("PDF support isn't installed yet. Restart job cache (run.sh, run.bat or run.ps1) "
                            "so it can install it, or paste the text.")
    notes: List[str] = []
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            # Many CV PDFs are "encrypted" only to stop editing, with an empty password.
            try:
                if not reader.decrypt(""):
                    raise CVImportError("That PDF is password-protected. Save an unlocked copy, or paste the text.")
            except CVImportError:
                raise
            except Exception:  # noqa: BLE001 - unsupported encryption
                raise CVImportError("That PDF is password-protected. Save an unlocked copy, or paste the text.")
        pages = reader.pages
        count = len(pages)
        if count > MAX_PAGES:
            notes.append(f"Only the first {MAX_PAGES} of {count} pages were read.")
        parts = []
        for page in list(pages)[:MAX_PAGES]:
            parts.append(page.extract_text() or "")
            if sum(len(p) for p in parts) > MAX_TEXT * 2:
                break
    except CVImportError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, IndexError, AttributeError,
            RecursionError, OverflowError, ZeroDivisionError):
        raise CVImportError("Couldn't read that PDF. Try exporting it again, or paste the text.")
    except Exception:  # noqa: BLE001 - a malformed file must never take the request down
        raise CVImportError("Couldn't read that PDF. Try exporting it again, or paste the text.")
    text = tidy_text("\n\n".join(parts))
    if len(re.sub(r"\s", "", text)) < 40:
        raise CVImportError("No text found in that PDF: it's probably a scan or an image. "
                            "Export it from your editor as a PDF with text, or paste the text.")
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT]
        notes.append("The text was very long, so it was cut.")
    notes.append("Check the text below: PDF layouts (columns, sidebars) don't always come out in order.")
    return text, notes
