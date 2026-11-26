# Edge-case files

Nasty files for `tests/test_edge_cases.py`; each name says what is wrong with the file:

| File | What it is |
|---|---|
| `not_a_pdf.pdf` | a text file with the name of a PDF |
| `word_renamed.pdf` | an Office file (starts like a .docx) with the name of a PDF |
| `empty.pdf` | 0 bytes |
| `truncated.pdf` | a statement PDF cut in half (a download that stopped) |
| `password.pdf` | a statement PDF protected by a password |
| `blank_pages.pdf` | two blank pages: no statements |
| `letter_no_statements.pdf` | a page of text that is not a financial statement |
| `balance_sheet_only.pdf` | a balance sheet and no income statement |
| `statements_in_eur.pdf` | statements printed "v tis. EUR" |
| `ifrs_like.pdf` | statements with the IFRS title "výkaz o finanční pozici" |

They are made by `tests/edge_cases.py` (synthetic, no real company data):

    python -m tests.edge_cases

Try them all by hand, as a batch:

    python -m src.pipeline tests/fixtures/edge_cases --out outputs/edge_check --skip-report
