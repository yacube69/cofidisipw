"""The company of a statement, as printed on its pages: the IČO and the name (CIPW-73).

A real file does not carry the IČO in its name, as the training files do (`26161516_2025_statement.pdf`), so the
statement has to give it. Statements print the two in a few ways:

- after a label on the same line: "IČO: 26161516", "Identifikační číslo: 14706725", "IČ 084 97 222" (in groups);
- in the header of the official form, below its label: "IČ", and on the next line "25 49 70 06";
- with a label OCR did not read: an 8-digit number alone in the header ("26915758");
- the name after a label with a colon: "Firma: Draslovka Holding a.s." (`detect_company`);
- the name below the label of the form, in its column: "Obchodní firma nebo jiný název účetní jednotky",
  "Název a sídlo účetní jednotky", "Název účetní jednotky";
- the name with its legal form at the head of the page: "Siemens, s.r.o. k 30.9.2025", "Power Reality s.r.o.".

    company_identity(page_words)   # -> (name or None, IČO or None)

An IČO with a valid check digit wins wherever it was found. A number in the header without a label counts only
with a valid check digit, written as one number or in the groups of the form (2-2-2-2, 3-2-3), and not as a date.
A name below a label or at the head of the page counts only with its legal form: there the other texts are
addresses ("Česká republika") and dotted lines. OCR words read with a confidence below MIN_CONF are left out of a
name ("Nobilis ě Tilia vpsny s.r.o" -> "Nobilis Tilia s.r.o"). No name is better than a garbled one: a wrong
printed name would hide the registered one and warn of a misread IČO (src/result.py, `display_name`). Measured on
the stored results of the full run in docs/ares.md.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from src.extraction.layout import Line, group_lines
from src.extraction.numbers import detect_company, detect_ico
from src.extraction.types import PageWords, Word
from src.integrations.ares import valid_ico

HEADER_LINES = 16  # the header of a statement page is above its table, within its first lines
MIN_CONF = 60.0  # OCR words below this confidence are not part of a name ("Šár'o" at 50 is noise)
COLUMN_GAP = 18.0  # points between two words of different columns
RUN_GAP = 10.0  # points between the groups of one number ("25 49 70 06")
SINGLE_LETTERS = set("aiksouvzAIKSOUVZ&+")  # one-letter words a Czech company name can have ("spol. s r.o.")


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


# the first line of the table ends the header: "Označení", "označ.", "Brutto", "Korekce", "Netto"
_TABLE_START = re.compile(r"^\|?(?:oznac|brutto|korekce|netto)")
# the label of the IČO as one word: "IČ", "IČO", "IČ:", OCR "IC", "1Č", "IČC", "lČO"
_ICO_LABEL = re.compile(r"^[i1l]c{1,2}o?[:.;]?$")
# the label of the name in the form, without a colon
_NAME_LABEL = re.compile(
    r"firma\W+(?:nebo|a\W+sidlo)|obchodni\W+firma|nazev\W+(?:a\W+sidlo\W+)?ucetni|nazev\W+a\W+sidlo"
    r"|a\W+sidlo\W+ucetni\W+jednotky"
)
_LABEL_REST = re.compile(r"^(?:\W*(?:nazev|ucetni|jednotky|jiny|nebo)\b\W*)+$")  # the label's second line
_NEXT_LABEL = re.compile(r"^\W*(?:sidlo|bydliste|misto|ic\b|ico\b|pravni|predmet|rok\b|mesic\b)")
# words that are part of the form, not of a company name
_FORM_WORDS = re.compile(
    r"firma|nazev|jednotk|sidlo|rozvaha|bilance|vykaz|zisku|ztrat|priloh|statutarni|vyhlask|predpis|rozsah"
    r"|ucetni|obdobi|celkem|tisic"
)
_LEGAL_FORM = re.compile(
    r"(?<![\w.])(?:spol\.\s?s\s?r\.\s?[o0]|s\.\s?r\.\s?[o0]|a\.\s?s|v\.\s?o\.\s?s|k\.\s?s|z\.\s?s|s\.\s?p)\.?(?!\w)"
    r"|(?<![\w.])(?:(?-i:SE)|družstvo|druzstvo)(?!\w)",
    re.IGNORECASE,
)
_AFTER_NAME = re.compile(r"^\W*(?:k|ke(?:\s+dni)?:?)\s+\d|^\W*$", re.IGNORECASE)


@dataclass
class Segment:
    """The words of one line in one column."""

    words: list[Word]

    @property
    def x0(self) -> float:
        return self.words[0].x0

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


def segments(line: Line, gap: float = COLUMN_GAP) -> list[Segment]:
    out: list[Segment] = []
    for w in line.words:
        if out and w.x0 - out[-1].words[-1].x1 <= gap:
            out[-1].words.append(w)
        else:
            out.append(Segment([w]))
    return out


def header(pw: PageWords) -> list[Line]:
    """The lines above the table of a statement page."""
    lines = group_lines(pw.words)[:HEADER_LINES]
    for i, line in enumerate(lines):
        if any(_TABLE_START.match(_plain(w.text)) for w in line.words):
            return lines[:i]
    return lines


# ------------------------------------------------------------------------------------------------------- IČO


def _digits(word: Word) -> str | None:
    """The digits of a word that is a number, also one OCR read with the boxes of the form ("|6|5|0|7|2")."""
    text = word.text.strip("|:;,._-—'\"!()")
    if not text or not any(c.isdigit() for c in text):
        return None
    if not re.fullmatch(r"[\d|,_ ]*\d[\d|,_A-Za-z ]*", text) or sum(c.isalpha() for c in text) > 1:
        return None
    return "".join(c for c in text if c.isdigit())


def _runs(words: list[Word]) -> list[list[Word]]:
    """Neighbouring numbers of one line: the groups of one IČO ("25 49 70 06") stand closer than other numbers."""
    runs: list[list[Word]] = []
    for w in words:
        if _digits(w) is None:
            runs.append([])
            continue
        if runs and runs[-1] and w.x0 - runs[-1][-1].x1 <= RUN_GAP:
            runs[-1].append(w)
        else:
            runs.append([w])
    return [r for r in runs if r]


def _is_date(digits: str) -> bool:
    day, month, year = int(digits[:2]), int(digits[2:4]), int(digits[4:])
    return 1 <= day <= 31 and 1 <= month <= 12 and 1900 <= year <= 2100


def _labelled(lines: list[Line]) -> list[str]:
    """IČOs below or right of their label in the header ("IČ" above "25 49 70 06")."""
    found: list[str] = []
    for i, line in enumerate(lines):
        for label in (w for w in line.words if _ICO_LABEL.match(_plain(w.text))):
            right = [w for w in line.words if label.x1 < w.x0 <= label.x1 + 40]
            below = [w for ln in lines[i + 1 : i + 3] for w in ln.words]
            for run in _runs(right) + _runs(sorted(below, key=lambda w: (round(w.cy), w.x0))):
                if run[-1].x1 < label.x0 - 45 or run[0].x0 > label.x1 + 75:
                    continue
                digits = "".join(_digits(w) or "" for w in run)
                if len(digits) == 8:
                    found.append(digits)
    return found


def _unlabelled(lines: list[Line]) -> list[str]:
    """8-digit numbers alone in the header: one word, or the groups of the form (2-2-2-2, 3-2-3), pure digits."""
    found: list[str] = []
    for line in lines:
        for run in _runs(line.words):
            groups = [w.text for w in run]
            if not all(g.isdigit() for g in groups):
                continue
            shape = [len(g) for g in groups]
            if shape in ([8], [2, 2, 2, 2], [3, 2, 3]):
                digits = "".join(groups)
                if valid_ico(digits) and not _is_date(digits):
                    found.append(digits)
    return found


def find_ico(page_words: list[PageWords]) -> str | None:
    """The IČO of the statement. A valid one after a label in the text, below its label in the header, or alone in
    the header, in this order; else one with a wrong check digit after a label (the company stage warns)."""
    text = "\n".join(pw.text for pw in page_words)
    in_text = _after_label(text)
    headers = [header(pw) for pw in page_words]
    labelled = [ico for lines in headers for ico in _labelled(lines)]
    unlabelled = [ico for lines in headers for ico in _unlabelled(lines)]
    for found in (in_text, labelled, unlabelled):
        valid = [ico for ico in found if valid_ico(ico)]
        if valid:
            return max(valid, key=valid.count)  # the one most pages print, the first of equals
    return in_text[0] if in_text else None


_LABEL_TEXT = r"(?:\b[i1l]c{1,2}\s*o?\b(?:\s*/\s*d[i1l]c\b)?|\bi\w{4,12}\s+c\w{3,5})\W{0,5}"


def _after_label(text: str) -> list[str]:
    """IČOs right after their label: "IČO: 26161516", "IČ 084 97 222", "Identifikační číslo 14706725"."""
    plain = _plain(text)
    found = [m.group(1) for m in re.finditer(_LABEL_TEXT + r"(\d{8})\b", plain)]
    for m in re.finditer(_LABEL_TEXT + r"(\d{2,3}(?: \d{2,3}){2,3})(?! ?\d)", plain):
        digits = m.group(1).replace(" ", "")
        if len(digits) == 8:
            found.append(digits)
    first = detect_ico(text)  # the reading of 1.0, first among equals
    return ([first] if first else []) + [ico for ico in found if ico != first]


# ------------------------------------------------------------------------------------------------------ name


def _kept(words: list[Word]) -> str:
    """The words OCR read surely enough to be part of a name (all of the text layer)."""
    return " ".join(
        w.text
        for w in words
        if (w.conf is None or w.conf >= MIN_CONF) and (len(w.text) > 1 or w.text in SINGLE_LETTERS)
    )


def _name(text: str) -> str | None:
    """The company name in this text, cut after its legal form; None without a legal form, or when the text is
    not a name (an address "Česká republika", a label, OCR noise)."""
    text = text.strip(" .,:;|—–-_„“\"'")
    form = _LEGAL_FORM.search(text)
    if not form or not _AFTER_NAME.match(text[form.end() :]):
        return None
    text = text[: form.end()].strip(" .,:;|—–-_„“\"'")
    words = text.split()
    if len(words) > 10 or not any(
        len(w) >= 2 and (w[0].isupper() or w[0].isdigit()) and sum(c.isalpha() for c in w) >= 2 for w in words
    ):
        return None
    signs = [c for c in text if not c.isspace()]
    if sum(c.isalnum() for c in signs) < 0.75 * len(signs) or _FORM_WORDS.search(_plain(text)):
        return None
    return text


def _bare_form(text: str) -> bool:
    """The text is a legal form alone ("s.r.o." on the line below "Workswell")."""
    form = _LEGAL_FORM.search(text)
    return bool(form) and not re.search(r"\w", text[: form.start()] + text[form.end() :])


def _below_label(lines: list[Line], i: int, label: Segment) -> str | None:
    """The name below the label of the form, in its column: the first line of it OCR read surely, with its legal
    form when that stands on the next line."""
    column = [
        seg for line in lines[i + 1 : i + 5] for seg in segments(line) if label.x0 - 15 <= seg.x0 <= label.x0 + 40
    ]
    for k, seg in enumerate(column):
        plain = _plain(seg.text)
        if _NEXT_LABEL.match(plain):
            return None
        if _LABEL_REST.match(plain):
            continue
        text = _kept(seg.words)
        if not text.strip(" .,:;|—–-_„“\"'"):
            continue  # a dotted line, a stamp: nothing read surely
        if not _LEGAL_FORM.search(text) and k + 1 < len(column) and _bare_form(rest := _kept(column[k + 1].words)):
            text = f"{text} {rest}"
        return _name(text)
    return None


@dataclass
class Candidate:
    name: str
    rank: int  # 0: below the label of the form, 1: with its legal form at the head of the page
    conf: float

    @property
    def key(self) -> tuple[int, float]:
        return (self.rank, -self.conf)


def find_name(page_words: list[PageWords]) -> str | None:
    """The company name: after a label with a colon, below the label of the form, or at the head of the page, in
    this order; among names of the same kind the surest read. Below the label and at the head of the page only a
    name with its legal form counts: there the other texts are addresses and OCR noise ("Česká republika")."""
    first_lines = "\n".join(
        " ".join(w.text for w in ln.words) for pw in page_words for ln in group_lines(pw.words)[:12]
    )
    if name := detect_company(first_lines):
        return name
    candidates: list[Candidate] = []
    for pw in page_words:
        lines = header(pw)
        for i, line in enumerate(lines):
            for seg in segments(line):
                if _NAME_LABEL.search(_plain(seg.text)):
                    if name := _below_label(lines, i, seg):
                        candidates.append(Candidate(name, 0, _conf(pw, name)))
                elif _LEGAL_FORM.search(seg.text) and (name := _name(_kept(seg.words))):
                    candidates.append(Candidate(name, 1, _conf(pw, name)))
    return min(candidates, key=lambda c: c.key).name if candidates else None


def _conf(pw: PageWords, name: str) -> float:
    """How surely OCR read the words of this name on the page (100 for the text layer)."""
    parts = set(name.split())
    confs = [w.conf for w in pw.words if w.text in parts and w.conf is not None]
    return sum(confs) / len(confs) if confs else 100.0


def company_identity(page_words: list[PageWords]) -> tuple[str | None, str | None]:
    """(name, IČO) as the statement pages print them; None where they do not."""
    return find_name(page_words), find_ico(page_words)


# ------------------------------------------------------------------------------------ the rest of the PDF (CIPW-75)

# an IČO after its label in the text of any page: an annual report prints the company's own on its first pages or
# in the notes, but also those of its parent, subsidiaries, auditor and ministries; which is the company's own only
# ARES can tell (the company stage, `src/pipeline.py`)
_DOCUMENT_ICO = re.compile(
    r"(?<!\w)(?:i[čc]o?|identifika[čc]n[íi]\s+[čc][íi]slo(?:\s+osoby)?|identification\s+(?:no|number)|company\s+id"
    r"(?:\s+no)?|id\s+no)\s*[:.]?\s*((?:\d\s?){8})(?!\d)",
    re.IGNORECASE,
)


def document_icos(texts: list[str], limit: int = 8) -> list[tuple[str, int]]:
    """(IČO, the first page that prints it) of the valid IČOs after their label in these page texts, the most
    frequent first, then the earliest; at most `limit`."""
    count: dict[str, int] = {}
    first: dict[str, int] = {}
    for page, text in enumerate(texts, 1):
        for m in _DOCUMENT_ICO.finditer(text):
            ico = re.sub(r"\s", "", m.group(1))
            if valid_ico(ico):
                count[ico] = count.get(ico, 0) + 1
                first.setdefault(ico, page)
    ranked = sorted(count, key=lambda ico: (-count[ico], first[ico]))
    return [(ico, first[ico]) for ico in ranked[:limit]]


def has_legal_form(name: str | None) -> bool:
    """The name has the legal form of a company ("ČEZ, a. s.", "Česká pošta, s.p."); a person or a ministry has
    none."""
    return bool(name and _LEGAL_FORM.search(name))
