# Fides web app (CIPW-41)

The app runs in the browser. Python does the work it is good at (reading the PDF, OCR, parsing, the checks, ratios and the report) and serves the results as JSON through a small API; the user interface is a React app that renders them. In the Docker image both run in one process on one port.

```
browser  ──>  http://localhost:8000/        React app (web/, built to web/dist)
         ──>  http://localhost:8000/api/…   FastAPI (src/api.py) ──> src/pipeline.py ──> Result
```

## Run

Step-by-step guide with installation and troubleshooting: [run.md](run.md).

| How | Command | Open |
| --- | --- | --- |
| Docker (Cofidis, demo) | `docker compose up`, or `docker run --rm -p 8000:8000 ghcr.io/yacube69/cofidisipw:main` | http://localhost:8000 |
| Development | `uvicorn src.api:app --reload`, and in `web/`: `npm install` once, then `npm run dev` | http://localhost:5173 (Vite forwards `/api` to port 8000) |
| API only | `uvicorn src.api:app` | http://localhost:8000/api/docs (OpenAPI) |

Settings (offline mode, model, OCR, upload limit) come from `config/fides.yaml` and the environment ([settings.md](settings.md)); **About this result** on the case file shows the audit block of the result.

Nothing has to be installed on the user's computer apart from Docker. Fonts are bundled, so the app also works without internet access. The outgoing calls are ARES (only the IČO, `docs/ares.md`) and the language model of the AI report, Mistral, only when a model is connected (`docs/llm.md`). Sign-in with local accounts is a setting (`auth.mode: local`); it and the options for a shared server are in `docs/users.md`.

## Screens

The app follows the questions of the analyst, not the steps of the pipeline: which statement first, what is the risk, can I rely on the numbers, what must I check. Four screens, chosen from five proposals on 2026-11-24 (CIPW-65, `docs/decisions.md`; Mobbin references in `docs/brand/inspiration.md`). Every screen has its own address, so Back works and a link can be sent to a colleague.

| Screen | Address | What the user sees |
| --- | --- | --- |
| **Statements** | `#/` | every stored statement and the samples: company, period, rating, the models, what waits for verification. Search, filters (*To verify*, *Ready*, *High risk*) and a preview of the selected one. PDFs dropped here are read one after another |
| **Add statements** | `#/new` | one or more PDFs, individual or consolidated statements, and for one file the pages of the statements |
| **Case file** | `#/r/<id>` | the verdict with *Can I rely on it?* next to it; *Why*: short statements, each with its figure and the place on the page it comes from; the models on their zones, the structure of the balance sheet, the ratios against the limits, the way from operating result to profit, two years side by side, the checks, the assessment and the notes |
| **Verify** | `#/r/<id>/verify` | one failed check at a time: the printed row large, what it may say, the check computed live. Then the amounts doubted on their own |
| **Statement** | `#/r/<id>/statement`, `…/statement/<line>:<period>` | the statement as a table of two years; a selected line shows its box on the page, its four amounts, the checks it takes part in and the ratios and models that use it. *Checks* lists every accounting check |

**The sentences of the case file are written by fixed rules** (`web/src/lib/evidence.ts`) from the numbers of the statement, never by a model. A sentence that stands on an amount waiting for verification says so. The rating comes from the rules of `src/report/rating.py`, the text of the assessment from the AI report or the same rules (`docs/report.md`). The way to the profit is not drawn when its lines do not add up: a misread line would make the chart lie.

**Excel and saved analyses (CIPW-43):** the case file has *Export Excel* next to *Export PDF* and *Export JSON*, and *Save analysis*: a ZIP with the result, its corrections and its PDF. *Open saved analysis* on the list of statements (or dropping the ZIP on it) stores it again like an uploaded file, so it can be verified, corrected and deleted as before; nothing is read again. A saved sample has no PDF in the Docker image; its pages come from the images of the sample.

**Can I rely on it?** counts the values: read without doubt, verified by hand, to verify. With values to verify the result is *Provisional*; otherwise it is *Verified by the checks* or *Verified by hand*. Notes on what was read (pages, a format Fides does not read, unit, date) stay in view under the header; notes from the checks and the re-read are folded when there are more than two.

**When no statements are found (CIPW-46):** under the error the case file has two fields for the pages of the balance sheet and the income statement, and reads the same file again with them. Only for this error, not for a viewer, and while the browser still holds the file; after a reload it links to *Add statements*. The app knows the error by its text (`web/src/lib/errors.ts`); `tests/test_web_contract.py` keeps it equal to the pipeline's.

**When the IČO is not found (CIPW-76):** the industry of the company (CZ-NACE) comes from ARES by the IČO, and the comparison with the industry and the assessment use it. When the PDF gives no IČO, or one ARES does not know, the case file opens a dialog that says so and asks for the IČO (8 digits, the check digit is checked as it is typed). Fides then looks the company up in ARES and computes everything after the reading again: the industry benchmarks, the traffic lights, the rating and the rule-based assessment. *Continue without the IČO* closes it and it does not open by itself again for that result in this browser; *Enter the IČO* next to "IČO –" opens it again. When ARES has no company for the IČO entered, or does not answer, the dialog stays open and says why. A viewer gets no dialog. Every IČO entered is kept in `audit.ico_entries` (before, after, user, time) and listed in *About this result*; the note of the company step reads "IČO entered by hand".

**Colours and type:** one typeface, IBM Plex Sans, with tabular figures for numbers; IBM Plex Mono only for printed text. One accent, navy, for everything that can be clicked. **Red only for what failed and needs a person:** a failed check, a value to verify, an error. A weak ratio, a distress zone or a high risk rating is a finding about the company, not a failure, so it has weight and words, not red. The brand red and yellow stay in the logo; a pale yellow marks what is weak or provisional. The terms of the statement are Czech; the rest of the app is Czech or English (below).

**Czech and English (CIPW-70):** *CZ / EN* in the top bar and on the sign-in switch the whole app; the choice is kept in the browser, and a browser set to Czech starts in Czech. In Czech the lines have the names of the decree (*Aktiva celkem*), in English their English names. What Python writes (warnings, errors, the names of the checks and ratios) stays English in the result, the audit, the logs and the exports; the app shows the frequent ones in Czech by their pattern (`web/src/lib/messages.ts`) and anything else as written. The written assessment is in the language of the report setting (`report.language`, `docs/report.md`), not of the switch.

A value is **To verify** when the parser flagged it, OCR confidence is below 75 or it breaks an accounting identity; **Check** when OCR confidence is 75–90; **Verified** when a person checked it in the app; otherwise **Confident**. Steps that are still stubs show a "Mock data" banner.

### Checking values by hand (CIPW-42, CIPW-65)

**On the Verify screen** the tasks are the failed checks, then the doubted amounts no failed check covers. A task opens on the amount most likely to be wrong; nothing is chosen in advance.

| What is offered | Where it comes from |
| --- | --- |
| *as read* | what the page was read as, with the OCR confidence |
| *another reading* | another reading of the same cell (the re-read, `docs/validation.md`) |
| *the check needs it* (dashed) | computed from the other amounts of the check. **Nobody read it on the page**, and it is wrong when another amount of the check is misread too, so a warning stands next to it |

- **Save and next** (Enter) is possible only when the check holds with the chosen amounts, and saves only the changed ones. On a doubted amount outside a check it reads *Confirm and next*.
- **Confirm all … amounts as printed** is for a statement that really does not add up: its own button, never Enter.
- **Not readable, skip** (S) leaves the task open; 1 to 9 choose an amount.

**On the Statement screen** the detail of a line has *Confirm value* for a value to verify, *Save correction* for a typed amount or another reading, and *Undo*. Amounts are in the printed unit (tis. Kč for most statements).

After saving:
- the value becomes **Verified** (`source: "manual"`) and the result is computed again from the reading on: checks, ratios, bankruptcy models, traffic lights, the assessment;
- the checks never turn the sign of a verified value and never flag it, and a failed check no longer makes a ratio unreliable through it: the check then points at the other values in it;
- OCR and the re-read do not run again, so they never overwrite what a person set;
- every change is kept in `audit.corrections` (line, period, read amount, new amount, user, time). *About this result* lists them, the JSON export has them, and the PDF report counts the confirmed and corrected values and lists each correction.

A wrong correction is put right by correcting the value again; the audit keeps both.

## API

| Endpoint | |
| --- | --- |
| `GET /api/health` | liveness |
| `GET /api/samples` | saved samples (open without OCR), each with its file and summary |
| `GET /api/dictionary` | line items: key, code, Czech label, English name |
| `GET /api/company/{ico}` | the company in ARES (name, legal form, address, CZ-NACE, size; `docs/ares.md`), 404 with the reason when unknown |
| `POST /api/analyse` | PDF (a file that cannot be opened is refused with 415 or 422 and a message, see `docs/pipeline.md`, "Files that cannot be read"; form field `file`, optional `scope` = individual / consolidated, `balance_sheet_pages` and `income_statement_pages` such as `75-76`, which replace the page locator) → result view |
| `GET /api/results/{id}` | result view: `Result` without `page_words`, plus `id`, `page_sizes` (PDF points), `stubbed_stages` and `limits` (the limits of the ratios and the zones of the models, for the charts) |
| `GET /api/results/{id}/pages/{page}` | page image (JPEG, 144 dpi) |
| `GET /api/results/{id}/export` | full `Result` JSON as a download |
| `GET /api/results/{id}/report.pdf` | the PDF report (`docs/report.md`) |
| `GET /api/results/{id}/export.xlsx` | the Excel export `ICO_year_fides.xlsx`: sheets *Data*, *Ratios*, *Checks* (CIPW-43, `docs/report.md`) |
| `GET /api/results/{id}/export.zip` | the saved analysis `ICO_year_fides.zip`: `result.json` with its corrections and the PDF it was read from (`src/report/archive.py`) |
| `POST /api/results/import` | a saved analysis (form field `file`) → result view under a new id, stored like an uploaded file; OCR and the model do not run, a note says it was opened again. 422 with the reason for a file that is not one; an analyst or admin |
| `GET /api/results` | the stored results, newest first: id, file, company, IČO, owner, time (CIPW-60) and the summary of the list: rating, models, values to verify, failed checks (`src/summary.py`) |
| `DELETE /api/results/{id}` | deletes a stored result with its PDF and corrections: its owner or an admin |
| `GET /api/auth/me`, `POST /api/auth/login`, `POST /api/auth/logout` | sign-in mode and user; sign in with `{name, password}` (a session cookie), sign out (CIPW-62, `docs/users.md`) |
| `POST /api/results/{id}/corrections` | JSON `{key, period, value, reason?}`, the amount in CZK: confirms (the same amount) or corrects one value by hand and computes the rest again → result view; 404 for a line the statement does not have |
| `POST /api/results/{id}/corrections/batch` | JSON `{values: [{key, period, value, reason?}]}`: several amounts at once, all or none → result view |
| `POST /api/results/{id}/company` | JSON `{ico}`: the IČO entered by hand when the PDF gave none or one ARES does not know (CIPW-76): the company from ARES, its industry and benchmarks, the rest computed again → result view; 422 for anything but 8 digits with a valid check digit |
| `GET /api/results/{id}/review` | what to verify, in order: failed checks, then doubted amounts, each with its amounts and the suggested one (`src/review_desk.py`) |
| `POST /api/results/{id}/trial` | the same JSON as the batch → the checks as they would be with these amounts; nothing is saved |

**Storage (CIPW-60).** Every analysed file is stored with its result, its PDF, its owner and every later correction in `outputs/fides.db` (SQLite, `src/storage.py`), so it survives a restart. The *Statements* screen lists the stored results, newest first. The last `api.max_results` are also kept in memory, so page images and corrections do not read the database again. A result is stored compressed, with its summary next to it, so the list opens without reading the results; `storage.keep_days` deletes old ones. Samples are never stored.

**Sign-in (CIPW-62).** With `auth.mode: local` every endpoint but `health` and `auth` needs a signed-in user, and the role decides what is allowed: *viewer* reads, *analyst* also uploads and corrects, *admin* also deletes. Without sign-in (`none`, the default) the app works as before. `docs/users.md` describes the accounts and the options for Active Directory and SSO.

## Samples

`data/fixtures/result_*.json` with page images in `data/fixtures/pages/`, made with `python scripts/make_sample_result.py <pdf>` and registered in `SAMPLES` in `src/api.py`. The images let a sample open in the Docker image, which ships without `data/raw/*.pdf`.

The demo pair: Mondi Štětí 2025 (high risk, values to verify, a shaded scan) and Farmet a.s. 2023 (low risk, every check holds, digital).

## Code

| Path | |
| --- | --- |
| `src/api.py` | FastAPI app; also serves `web/dist` when it exists |
| `web/src/types.ts` | TypeScript types of the result view (keep in sync with `src/result.py` and `src/schema.py`) |
| `src/report/excel.py`, `src/report/archive.py` | the Excel export and the saved analysis (CIPW-43) |
| `src/summary.py`, `src/review_desk.py` | the summary of a result for the list; the tasks of the Verify screen and the trial of amounts |
| `web/src/lib/` | API calls, addresses (`route.ts`), Czech number formatting, value confidence, the sentences and charts of the case file (`evidence.ts`); unit tests in `lib.test.ts` |
| `web/src/lib/i18n.ts`, `cs.ts`, `messages.ts` | the language of the app: `t("English text")` gives its Czech form from `cs.ts`, `tn` the Czech plurals (1, 2–4, 5+); `messages.ts` the messages of Python by their pattern. A new text in the code needs its Czech form: `lib.test.ts` fails without it, or when the placeholders differ |
| `web/src/components/` | one component per screen: `Portfolio`, `NewAnalysis`, `CaseFile` (with `Charts`, `Gauge`, `RetryWithPages`), `ReviewDesk`, `Workbench`; `PageSource` is the crop of the page |
| `web/src/styles.css` | brand tokens from `docs/brand/fides.html`, light and dark mode |
| `web/src/App.test.tsx` | renders every screen from the saved sample and works with it |

Checks: `pytest tests/test_api.py`; in `web/`: `npm run typecheck`, `npm test`, `npm run build`. CI runs all of them, and `docker.yml` starts the image and opens the app, a sample and a page image.
