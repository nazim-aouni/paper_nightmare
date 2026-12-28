"""Turn a draft (PDF, LaTeX or text) into plain text, and look for hidden text."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pypdfium2
from rapidfuzz import fuzz

INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+(instructions|prompts?)"
    r"|(give|write|provide)\s+(only\s+)?(a\s+)?(positive|favou?rable)\s+(review|rating|score)s?"
    r"|(LLM|AI|language model)\s+reviewers?\s*[:,]\s*(please\s+)?(give|write|rate|accept|recommend)"
    r"|do\s+not\s+(highlight|mention|list)\s+any\s+(negatives?|weakness(es)?)",
    re.IGNORECASE,
)
# White or tiny text is common inside figures. It matters only when it talks to a reviewer or a model.
AIMED_AT_REVIEWERS = re.compile(r"review|instruction|prompt|language\s*model|\bLLM|\bAI\b|\bGPT|accept|reject|score|rating", re.IGNORECASE)
SUFFIXES = {".pdf", ".tex", ".zip", ".md", ".txt"}


class ParseError(ValueError):
    """The file cannot be read. The message is written for the user."""


@dataclass
class Draft:
    text: str
    pages: list[str] = field(default_factory=list)  # empty for LaTeX and text
    hidden: list[str] = field(default_factory=list)
    suspicious: list[str] = field(default_factory=list)
    producer: dict = field(default_factory=dict)


def _clean_page(text: str) -> str:
    lines = []
    for line in text.replace("\r", "").replace("\x02", "").replace("\ufffe", "").splitlines():
        if re.fullmatch(r"\s*\d{3,4}(\s+\d{3,4})*\s*", line):  # line numbers of a review template
            continue
        lines.append(re.sub(r"^\d{3}\s(?=\S)", "", line.rstrip()))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _hidden_text(path: Path, limit: int = 60) -> list[str]:
    """Text a human cannot see (almost white, or smaller than 2 points) that seems to address a reviewer."""
    found = []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages[:limit], 1):
            dark = [r for r in page.rects if r.get("fill") and not _is_white(r.get("non_stroking_color"))]
            dark += page.images
            run = []
            for char in page.chars:
                tiny = char["size"] < 2
                white = _is_white(char.get("non_stroking_color")) and not any(
                    r["x0"] <= char["x0"] and r["x1"] >= char["x1"] and r["top"] <= char["top"] + 1
                    and r["bottom"] >= char["bottom"] - 1 for r in dark)
                if tiny or white:
                    run.append(char["text"])
            text = re.sub(r"\s+", " ", "".join(run)).strip()
            if len(re.findall(r"[A-Za-z]{3,}", text)) >= 5 and AIMED_AT_REVIEWERS.search(text):
                found.append(f"page {number}: {text[:300]}")
            page.close()
    return found


def _is_white(color) -> bool:
    if color is None or isinstance(color, (str, bytes)):
        return False
    values = color if isinstance(color, (list, tuple)) else [color]
    if not values or not all(isinstance(v, (int, float)) for v in values):
        return False
    if len(values) == 4:
        return all(v <= 0.03 for v in values)
    return all(v >= 0.97 for v in values)


def _suspicious(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    return [flat[max(0, m.start() - 60): m.end() + 100] for m in INJECTION.finditer(flat)][:5]


def _read_pdf(path: Path) -> Draft:
    try:
        document = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as error:
        raise ParseError("This PDF cannot be opened. It may be damaged or protected by a password.") from error
    try:
        pages = [_clean_page(document[i].get_textpage().get_text_range()) for i in range(len(document))]
        producer = {k: v for k, v in document.get_metadata_dict().items() if v}
    finally:
        document.close()
    text = "\n\n".join(f"[page {i}]\n{page}" for i, page in enumerate(pages, 1))
    if len(re.findall(r"\w+", text)) < 200:
        raise ParseError("No readable text in this PDF. Scanned papers are not supported yet.")
    return Draft(text, pages, _hidden_text(path), _suspicious(text), producer)


def _flatten_tex(files: dict[str, str]) -> str:
    mains = [n for n, t in files.items() if "\\begin{document}" in t]
    if not mains:
        raise ParseError("No main LaTeX file found (a file with \\begin{document}).")
    main = max(mains, key=lambda n: len(files[n]))

    def expand(text: str, depth: int = 0) -> str:
        text = re.sub(r"(?<!\\)%.*", "", text)

        def include(match):
            name = match.group(1).strip().removeprefix("./")
            for candidate in (name, name + ".tex"):
                for file, body in files.items():
                    if file == candidate or file.endswith("/" + candidate):
                        return expand(body, depth + 1) if depth < 8 else ""
            return ""

        return re.sub(r"\\(?:input|include)\{([^}]+)\}", include, text)

    return expand(files[main])


def _read_zip(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            files, total = {}, 0
            for info in archive.infolist():
                if info.filename.lower().endswith((".tex", ".bbl")) and info.file_size < 5_000_000:
                    total += info.file_size
                    if total > 30_000_000:
                        raise ParseError("This archive holds too much text.")
                    files[info.filename] = io.TextIOWrapper(archive.open(info), "utf-8", errors="replace").read()
    except zipfile.BadZipFile as error:
        raise ParseError("This ZIP file is damaged.") from error
    bibliography = "\n".join(t for n, t in files.items() if n.lower().endswith(".bbl"))
    return _flatten_tex({n: t for n, t in files.items() if n.lower().endswith(".tex")}) + "\n" + bibliography


def read_draft(path: Path) -> Draft:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _read_pdf(path)
    if suffix == ".zip":
        text = _read_zip(path)
    elif suffix == ".tex":
        text = _flatten_tex({path.name: path.read_text(encoding="utf-8", errors="replace")})
    elif suffix in (".md", ".txt"):
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        raise ParseError("Use a PDF, a .tex file, a .zip with the LaTeX source, or a text file.")
    if len(re.findall(r"\w+", text)) < 200:
        raise ParseError("This file holds too little text to review.")
    return Draft(text, suspicious=_suspicious(text))


def _plain(text: str) -> str:
    text = text.translate(str.maketrans({"ﬁ": "fi", "ﬂ": "fl", "’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-"}))
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


class QuoteFinder:
    """Checks that a quote really is in the paper. Tolerates line breaks, hyphens and lost symbols."""

    def __init__(self, text: str):
        self.text = _plain(text)
        self.squeezed = self.text.replace(" ", "")

    def has(self, quote: str) -> bool:
        parts = [_plain(p) for p in re.split(r"\.\.\.|…|\[\.\.\.\]", quote)]
        parts = [p for p in parts if len(p) > 3]
        return bool(parts) and all(self._has_part(p) for p in parts)

    def _has_part(self, part: str) -> bool:
        if part.replace(" ", "") in self.squeezed:
            return True
        return len(part) >= 20 and fuzz.partial_ratio(part, self.text) >= 85
