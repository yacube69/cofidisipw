# Rule-based parser (CIPW-32)

`src/extraction/parser.py` turns the words of the statement pages (text layer or OCR, CIPW-7) into `FinancialStatements` without an LLM. Every value keeps its page, bounding box, OCR confidence and match score.

## How a line is read

1. Words are grouped into lines; the columns come from `detect_columns` (CIPW-9, `docs/extraction_helpers.md`).
2. Each line is split into označení (code), label, row number and values per column.
3. The line is identified against the line dictionary (`config/line_items.yaml`): fuzzy match of the label, confirmed or contradicted by the code and the row number. A line below `ACCEPT` (78) is not used; a value below `REVIEW` (86) is flagged.

## Rules for real-world layouts

Each rule describes how Czech statements are printed, not one file.

| Layout | Rule |
| --- | --- |
| A formula after the name: "PASIVA CELKEM (A.+B.+C.+D.)", "Rezervy (součet B.1. až B.4.)", "(ř. 80 + 84 …" | the label is also scored without the formula, also a formula inside a formula ("(č124+4(127 až 133))", a digit read as a parenthesis; CIPW-64) |
| A ruling of the table read as "\|" before the label or the code | not a code: dropped before a code, and alone it neither confirms nor contradicts a line (it could be the "I." of the income statement) |
| A readable label on a row whose number and code name another line (AKTIVA CELKEM on row 004 of a form numbered three rows further) | row and code alone decide only when the label reads as no line at all |
| The end of a word before the label, from a wrapped or vertical text beside the table ("klné Výsledek hospodaření", "ze* Výsledek") | the label is also scored without it; only one word in small letters before a capital, so "z toho Pohledávky" stays |
| OCR garbles the označení so it stays in the label: "C.m.2.1. — Pohledávky…", "c. Závazky", "AIM. Fondy ze zisku" | the label is also scored without it; the garbled code is still compared with the field's code. A code is short (at most 4 letters) and ends at a space, so "A.V.1 Výsledek…" or "Ostat." are not cut off |
| A garbled code deeper than the field's (B.4.3. for B.II.) | −8: it is a sub-line of that field, not the field |
| A label wrapped over two lines | the line above is joined only when this line carries it on: it starts with a small letter and has no code of its own. The code may sit on the second line, centred with the numbers ("A.V. podílů (+/-)"), when the first line has none. A line starting with a capital or a code is a new line ("Osobní náklady" after an empty "A.3. Služby") |
| A sub-line printed with its own number only ("4. Závazky z obchodních vztahů") | compared with the end of the field's code (C.I.**4.** / C.II.**4.**) |
| The same label twice (trade receivables under long-term C.II.1. and short-term C.II.2.; trade payables C.I.4. / C.II.4.) | the section decides: the field whose parent line was read last; within one section a field not yet filled; with no section line read, the dictionary order (short-term first, as long-term trade lines are rare) |
| A statement over several pages, current year mostly blank on a continuation page | the page keeps the columns of the previous page of the same side when the columns it found sit at the same places |
| OCR boxes much taller or flatter than the text: an označení merged with a table border ("!L." 23 pt high on 9 pt rows), a piece of a ruling ("\|" 0.5 pt), a mark on the page edge | they are placed into a line last and never start one, and a line's span is the one most of its words share (median), so one such box does not join two rows |
| Codes read without dots before the name ("cI Zásoby", "CH — Pohledávky", "CN Krátkodobé závazky"), punctuation in front ("! D.", "; A.III."), specks at the end ("Závazky í í nA") | the label is also scored without them; a number at the end stays (a note reference in annual reports) |
| Numbers printed without a thousands separator ("3310", "6740") | a clean reading, not a segmentation doubt |
| A whole number kept as one word of the text layer, its groups joined by thin or non-breaking spaces ("2 224 679", Albatros Media 2024) | a number like the same groups printed as separate words (Albatros Media: 12 values read before, 151 now) |
| Statements that are not the Czech form: IFRS ("výkaz o finanční pozici", "úplný výsledek") or the bank form of Vyhláška 501/2002 Sb. | not read (scope in `decisions.md`); the `parse` stage says so in a warning, so a near-empty result is never taken for a clean one. It also explains a scan too poor to read (mean OCR confidence below 60) and fewer than 5 lines found |
| Company name in a header table ("Daňový subjekt:", "Účetní jednotka:", "Název účetní jednotky:"), IČO as "IČ / DIČ" | read like "Obchodní firma:" and "IČO:" |

| Rows numbered the software's own way (1, 2, 3 … on abbreviated forms and in some annual reports) | the row number counts only on a page whose rows follow the decree, judged on the lines whose label alone names one dictionary line; otherwise "L.2. Daň z příjmů odložená" on row 42 would become I. (row 42 of the form) |
| A sub-line named almost like a line of the dictionary (A.1. "Náklady vynaložené na prodané zboží" vs G. "… na prodané podíly") | the sub-line is in the dictionary too, so it takes its own match, not the line's |
| Lines named alike in two sections (C.I.6. and C.II.6. "Závazky - ovládaná nebo ovládající osoba", C.I.9. and C.II.8. "Závazky ostatní") | the section decides, also when its own line was not read: a sub-line with a name of its own ("Dlouhodobé přijaté zálohy", "Krátkodobé směnky k úhradě") shows the section; the section carries over to the next page of the same side; with a garbled code (below 90) the section decides even if the code tips the score; with no section known, the first field still free |
| An označení without its last dot ("A.3 Služby", "C.II.3 Časové rozlišení") or after a side letter ("A C.II.3 …") | read as the označení; the deeper code in the label wins over a side letter in the code column |

| A balance-sheet page whose PASIVA header is not readable (a stamp over it) | the side is told by its rows: more lines name a liabilities row ("Vlastní kapitál", "Závazky") than an assets row |
| Row numbers of another version of the form (PASIVA CELKEM on row 078 instead of 082) or of the software | each line takes the shift of the two nearest lines whose label alone names one dictionary line, when they agree; a garbled label on its row is then still identified (score 80, flagged for review) |
| A ruling after a number read as a bracket ("0)", "1 234]") | the bracket is dropped; "(1 234)" stays negative |

After the parser, the accounting checks decide which values need review and restore lost minus signs (`src/validation/review.py`, see `docs/validation.md`).

## Results

Field accuracy against the ground truth (`python scripts/evaluate_extraction.py`), and on the 99 collected statements without ground truth (`python scripts/audit_helpers.py`, the accounting checks as the measure). The rules were developed on the ground truth files and then checked on the 99 statements, where they were not tuned.

| | before (2026-10-21) | parser rules (2026-10-22) | + review by the checks | + re-read (CIPW-11) |
| --- | --- | --- | --- | --- |
| ground truth: values correct | 79.0 % | 92.4 % | 92.4 % | **95.5 %** |
| ground truth: wrong and not flagged | 18 (2.9 %) | 12 (1.9 %) | 1 (0.2 %) | **1 (0.2 %)** |
| ground truth: correct but flagged for review | | 132 | 92 | **33** |
| ground truth: not found | 93 | 21 | 21 | **17** |
| 99 statements: values read | 6 691 | 7 394 | 7 597 | |
| 99 statements: values the app asks to review | | 41.0 % | 26.7 % | **18 %** (96 with a PDF) |
| 99 statements: checks failed | 485 | 475 | 470 | **343** (96 with a PDF, 460 before) |
| 99 statements: every check passes | | 33 | 35 | |

These are the steps of the development in October 2026, measured on a developer's computer. **The current numbers are measured in the Docker image** on all 15 ground truth files (1 379 values, 24 Nov 2026): 96.2 % correct, 1 wrong and not flagged (0.1 %), 13 wrong but flagged, 39 not found (`docs/ocr.md`, Versions; CI measures them on every push).

The last column counts values to review as the app shows them: flagged by the parser, OCR confidence below 75 without a confirming check, or part of a failed check.

Per ground truth file: digital 100 %, Skyport 96 %, 09704086 98 %, 27587908 97 %, 28437098 89 %, Mondi (shaded scan) 84 %, ČEPS (IFRS, out of the Czech form) 73 %.

**Known limits**

- Forms that print the numbers above a wrapped label (25083341) assign values one line off; the equity and liabilities checks flag it.
- Notes columns read as gross values in annual reports ("Zásoby 15 …"): the net check flags it.
- Shaded scans (Mondi): misread digits. The re-read of doubted cells (CIPW-11, `docs/validation.md`) corrects most; the rest stay flagged with every reading as a candidate.
