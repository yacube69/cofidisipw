# Company data from ARES (CIPW-44)

Fides looks the company up by the IČO of the statement in **ARES**, the public register of economic subjects of the Ministry of Finance. It gets the name, legal form, registered address, date of foundation, the predominant activity (**CZ-NACE**, needed for the industry benchmarks of CIPW-14) and the employee band. The `company` stage of the pipeline writes them to `Result.company`. The app shows the name and industry in the result header and everything else in *About this result*.

## Where the IČO and the printed name come from (CIPW-73)

The parser reads both from the statement pages (`src/extraction/identity.py`). When the statement pages give no IČO, the company stage looks in the rest of the PDF (CIPW-75, below). Only last does it take an 8-digit number at the start of the file name, as in the files of our dataset (`26161516_2025_statement.pdf`). A real file is named anything (`vyrocni zprava ... 2025 - podepsane.pdf`), so the PDF has to give it. The note of the company stage (*About this result*) says when the IČO came from another page or from the file name.

| What | Printed as |
| --- | --- |
| IČO after its label | `IČO: 26161516`, `Identifikační číslo 14706725`, also in groups: `IČ 084 97 222` |
| IČO below its label, in the header of the form | `IČ`, and on the next line `25 49 70 06` or `04146905` |
| IČO with a label OCR did not read | an 8-digit number in the header, written as one number or in the groups 2-2-2-2 or 3-2-3, with a valid check digit and not a date |
| name after a label with a colon | `Firma: Draslovka Holding a.s.`, `Obchodní firma: …` |
| name below the label of the form, in its column | below `Obchodní firma nebo jiný název účetní jednotky`, `Název a sídlo účetní jednotky`, `Název účetní jednotky`, `Obchodní firma a sídlo`; a legal form on the next line is joined (`Workswell` / `s.r.o.`) |
| name at the head of the page | `Siemens, s.r.o. k 30.9.2025`, `Power Reality s.r.o.` |

- **The header** is the lines above the table, up to "Označení", "Brutto", "Korekce" or "Netto". Amounts in the table are never taken for an IČO.
- **A valid check digit** wins wherever it was found. One with a wrong check digit counts only after a label, so the company stage can ask for the right IČO.
- **A name below a label or at the head of the page** counts only with its legal form. There the other texts are addresses ("Česká republika") and dotted lines.
- **OCR words** read with a confidence below 60 are left out of a name ("Nobilis ě Tilia vpsny s.r.o" becomes "Nobilis Tilia s.r.o"). Once the IČO is known, ARES gives the registered spelling anyway.

**Measured** on the 118 stored results of the full run, without the IČO of the file name:

| | Before | After |
| --- | --- | --- |
| IČO right | 29 | 62 |
| IČO wrong | 2 | 0 |
| Name found | 6 | 64 |
| Name wrong | 0 | 0 |

Five IČOs that differ from their file names are the typos of the table below. CertiCon a.s. is printed under the name it had then; ARES has its present name, High Tech Engineering Center s.r.o.

### The rest of the PDF (CIPW-75)

Audited statements in their own layout often print no IČO on the statement pages. The annual report prints it elsewhere, on its first pages or in the notes, but next to the IČOs of the parent, the subsidiaries, the auditor and ministries. On the 30 digital annual reports whose statement pages give none, the most frequent IČO after a label was wrong in 9 of 27. So the company stage (`_ico_elsewhere` in `src/pipeline.py`):

1. collects the IČOs after their label (`IČ`, `IČO`, `Identifikační číslo`, `Company ID No.` …) with a valid check digit in the text layer of every page, the most frequent first, at most 8 (`identity.document_icos`);
2. asks ARES for each, and keeps one only when ARES gives it a company name with a legal form that is printed on the statement pages (a person or a ministry has no legal form);
3. drops a name that stands inside a longer kept one: the parent of the group ("ČEZ" in "ČEZ Distribuce");
4. takes the IČO only when one name is left. Two different names, for example the company and its auditor, give none.

An ARES that does not answer is asked once, not once per IČO. Offline, only saved answers and the snapshot can confirm. Scanned pages are not read again: their text layer is empty.

**Measured** on the 84 annual reports of the dataset, renamed so the file name gives no IČO:

| | CIPW-73 | CIPW-75 |
| --- | --- | --- |
| IČO right | 39 | 51 |
| IČO wrong | 0 | 0 |
| No IČO | 45 | 33 (15 of them scans) |

On every digital PDF of the dataset, with the IČO of the statement pages left out, the rule gives 29 right, 0 wrong and none in the rest.

### The IČO entered by hand (CIPW-76)

When neither the PDF nor the file name gives an IČO, or ARES does not know the one found, there is no industry, so no industry benchmarks. The app then asks for the IČO (`docs/app.md`); `POST /api/results/{id}/company` looks it up (`corrections.enter_ico`) and computes the result again. It is kept in `audit.ico_entries`.

## Where the data comes from

| Order | Source | When |
| --- | --- | --- |
| 1 | saved answer in `outputs/cache/ares/{ico}.json` | the company was asked before |
| 2 | ARES REST API: `ekonomicke-subjekty/{ico}` (register), `ekonomicke-subjekty-res/{ico}` (CZ-NACE and size, statistical register of ČSÚ) | `ares.enabled` and not `offline`; the answer is saved |
| 3 | `data/companies.csv`, the snapshot of every company of our dataset | no network: offline mode, ARES switched off, a closed network, ARES down or slower than `ares.timeout` |

With none of them the company stays unknown: the step's note says why, and the result is complete otherwise. Only the IČO is sent to ARES. Names of codes (CZ-NACE, legal forms, employee bands) come from `config/ares_codebooks.json`, downloaded from the same API, so they also work offline.

## Checks against the statement

| Finding | Warning |
| --- | --- |
| IČO with a wrong check digit (weights 8…2, mod 11) | `company: IČO … has a wrong check digit (misread, or a typo in the file name); enter the right IČO`. Nothing is sent to ARES |
| IČO that ARES does not know | `company: IČO … is not in ARES; enter the right IČO` |
| The statement prints another name than ARES has for the IČO | `company: the statement names '…', ARES '…' for IČO …; check the IČO` |

Names are compared without diacritics, punctuation and legal form (`a.s.`, `s.r.o.`, `spol. s r.o.` …). They differ when their rapidfuzz `token_set_ratio` is below 60. A misread IČO belongs to an unrelated company and scores far lower. OCR noise in a printed name stays above 70 ("Morxfi Štětí a.s" against "Mondi Štětí a.s.": 78). A company that changed its name since the statement is flagged as well: CertiCon a.s. against High Tech Engineering Center s.r.o.

## The name Fides shows (CIPW-56)

The app header and the PDF report show one name, `Result.display_name`. `Result.name_source` says where it comes from.

| Case | Name shown | `name_source` |
| --- | --- | --- |
| ARES names the statement's company (the names do not differ by the rule above), or nothing is printed | ARES' name: its spelling is the registered one, and a scan's OCR text may be misread | `ares` |
| ARES names another company for the IČO (a misread IČO, with the warning above) | the printed name. The PDF shows no ARES address or industry; it says that ARES names another company | `statement` |
| ARES does not know the company | the printed name | `statement` |

When the name comes from ARES and the print reads differently, the app says so under the name, e.g. "Name from ARES; the statement reads “Morxfi Štětí a.s”". Both fields are computed from the statement and `Result.company`, so results saved before have them as well.

The check digit found three typos in our dataset:

| File | IČO in the file name | Real IČO |
| --- | --- | --- |
| `25556149_2011_statement.pdf` | 25556149 | PLOMA, a.s. 25556045, corrected in `data/index.csv` |
| `27958331_*` | 27958331 | Czech Games Edition s.r.o. 27920992, which the parser reads from the statement |
| `29048579_Workswell_Financial-Report_2024.pdf` | 29048579 | Workswell s.r.o. 29048575 |

## Keeping the snapshot current

```
python scripts/ares_lookup.py               # every company in data/index.csv and data/raw/, then data/companies.csv
python scripts/ares_lookup.py 25556045      # add one company
python scripts/ares_lookup.py --refresh     # ask ARES again instead of using the saved answers
python scripts/ares_lookup.py --codebooks   # download config/ares_codebooks.json again
```

The snapshot holds all 79 companies of the dataset, every one with its CZ-NACE (`tests/test_ares.py` checks it for `data/index.csv`).

## Settings

`ares.enabled` (true), `ares.url`, `ares.timeout` (5 s), `ares.cache` (`''` = `outputs/cache/ares`); `offline: true` also stops the lookup. Tests never use the network: `tests/conftest.py` switches ARES off and gives the saved answers a temporary folder, and `tests/test_ares.py` replays a recorded answer.

## CZ-NACE versions

ARES gives the predominant activity in the CZ-NACE classification valid since 2025 (`nace`, named from the codebook with its section) and in CZ-NACE 2008 (`nace_2008`). Statistics for years before 2025, such as industry benchmarks, mostly use the 2008 codes.
