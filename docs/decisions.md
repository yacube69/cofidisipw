# Decisions

Log of project decisions. Newest first. Format: date, decision, reason.

## 2026-11-30 — A saved analysis holds the PDF, not page images (CIPW-43)

- **Decision:** *Save analysis* is a ZIP with `result.json` and the PDF the result was read from. Opening it stores both like an uploaded file (`STORE.save`): in the list, with its page images, its corrections and delete, after a restart too.
- **Why not page images (the first version in PR #114):** images of every page of a 391-page annual report make a ZIP larger than the upload limit, so the app could not open its own export. The images were also written into `data/fixtures/pages/` by the file name of the PDF: read-only in `docker compose`, and two companies uploaded as `statement.pdf` would have shared them.
- **Limits:** only `result.json` (64 MB) and `statement.pdf` (the upload limit) are read, whatever size the ZIP says they have, so a ZIP cannot unpack to more; the PDF must have the pages of its result. A note in the warnings says the result was opened again, so it is not taken for a new reading.
- **Built on:** the Excel export and the first ZIP of berank10 (PR #114); `openpyxl` 3.1.5 is in `requirements.txt` and `requirements.lock`.
- **Affected tasks:** CIPW-43, CIPW-18.

## 2026-11-28 — The number check writes the report once more, flags what is left and counts how often (CIPW-17)

- **Decision:** when the report has a number that is in no field of the data, it is asked for once more, in English, before the translation. The input of the second call has a `correction_request` that names the numbers and the words around them. The report with fewer flagged numbers stays (the second one when they are equal); a second call that fails keeps the first report; there is never a third call. What is left is flagged: `number_check.status` is `contains_unverified_numbers`, and `flagged` has the field, the number, its place in the text and the words around it, for the app (CIPW-18).
- **Why one retry:** a call costs money and a third one rarely helps; the analyst is better served by a report that says which numbers are not verified than by a silent second guess. The cost limit `llm.max_cost_usd` counts the retry: a second call that would take the report over it is not sent, and the first report stays, flagged.
- **One check, not two:** the retry, the places, the status, the log event and the statistics are added to `src/report/numbercheck.py`. A first version as a separate module let through six wrong sentences the existing check catches (signs were not compared; one pool of numbers for amounts, percentages and the rest). `check_numbers` still returns `numbers_found`, `unverified` and `passed`, which the app and the tests read; `check_report` adds the rest.
- **The record of the retry stays with the AI report:** `number_check` has `passed_first_try`, `retried`, `first_unverified` and `retry_kept`. A confirmed value keeps the AI report and the record (and `llm_usage` still counts both calls); a correction that replaces the report clears it. The warnings of the first report stay with the second, marked "first report:".
- **An amount in thousands passes:** "Current assets are 4 443 661" is what the statement prints for 4 443 661 000 CZK. The sign still counts.
- **With PR #113:** the loop of the check is `_scan`; the argument `wide` (the fall word before an earlier number) is passed there. The tests of both PRs run.
- **Statistics for CIPW-19:** every AI report writes a `number_check` event to the run log; `scripts/number_check_stats.py` counts them (`docs/settings.md`). The share that passes on the first try has not been measured yet: it needs the model, so a run on the ground truth companies is open.
- **Affected tasks:** CIPW-17, CIPW-18, CIPW-19.

## 2026-11-25 — Review of the lead on CIPW-46 (PR #113): four points and two advices

- **A lone "€" is not a currency (`detect_currency`):** OCR reads the "č." of "Vyhlášky č. 500/2002 Sb." as "€.", so Czech statements were flagged as EUR (2 of 4 flagged files in a full run were wrong). "€" now counts like the codes, only after "v tis.", "v mil.", "in …" or in brackets. Test: "vyhlášky €. 500/2002 Sb." has no currency.
- **Statements in another currency are never shown as crowns:** the currency found is kept (`statements.metadata.currency`). The AI report gets `amounts_in` with it and a data quality note (overall at most "limited"); the prompt (new file `assessment_v9.md`, v8 stays as it was, so the reports reviewed with v8 can be told apart) says to write that currency instead of CZK/Kč. The rule-based assessment (its data quality note too), the rating reasoning, the PDF texts and the review pack name it too (`texts.localize`), and the data quality section of the PDF says that the amounts are not converted. Not done: conversion to crowns, and the web app's own labels (the new app, CIPW-65).
- **A scan without Tesseract:** the locator skips scanned pages when Tesseract is missing and sets `report["tesseract_missing"]` (a flag in the report dict `locate_one_set` already gets, not a Python warning: warning filters are global and not thread-safe, and the app runs analyses side by side); when nothing is found and pages were skipped, the stage fails with the Tesseract message, not with "no statements" (entering page numbers cannot help then).
- **A damaged PDF on Windows:** `open_pdf` opens from the bytes (`pymupdf.open(stream=…)`), so no file stays open and the temporary folder of the upload can be deleted.
- **Two limits, kept apart:** the app passes its own `api.max_upload_mb` to `open_pdf`; `input.max_mb` is the limit of the command line only.
- **The panel that enters pages** recognises the message by its start; the start is now a constant (`NO_STATEMENTS`), and `tests/test_web_contract.py` compares it with `web/src/lib/errors.ts`. The panel is on the case file of the new app (CIPW-65, `ed076de`).
- **Found with the real model (Mistral Medium 3.5):** the number check rejected a correct "6,8 %" in "assets fell by 0,7 % and revenue by 6,8 %", because the fall word lay before the previous number; the sign words are now read over the 40 characters before a number even when they hold another number.
- **Affected tasks:** CIPW-46, CIPW-17.

## 2026-11-24 — Edge cases: files Fides has never seen

- **One door for the file (`src/inputcheck.py`):** `open_pdf` refuses a missing, empty, too large, non-PDF (by its first bytes, not its name), damaged, password-protected, page-less or too long PDF with a message that says what happened and what to do. `run_pipeline` turns it into a failed result (stage `locate` in error, the rest skipped), so the command line, the batch and the saved results behave as for any other failure; the web app answers 415 or 422 with the same text before doing any work.
- **The page limit** (`input.max_pages`, 400; the largest file of the dataset has 391) protects the page locator, which reads every page: when the person enters the statement pages, nothing is searched and the limit does not apply.
- **Foreign currency is a warning, not an error:** ratios do not depend on the currency, amounts do. The warning says that amounts shown as CZK are in EUR (or another currency) and must not be compared with Czech companies.
- **Tesseract:** a missing program or missing Czech data is named in the stage's note, with the setting to change. Other Tesseract errors are not hidden under this message.
- **Edge-case files** are in `tests/fixtures/edge_cases/` (ten files, 900 KB), made by `tests/edge_cases.py` from synthetic statements, so no company data is in the repository; a test checks that the folder and the builder agree.
- **Manual page selection in the app:** when the locator finds nothing, the error banner is followed by a panel with the two page fields and a button that analyses the same file again with them (`RetryWithPages`, on the case file since the new app).

## 2026-11-24 — The web app starts with the verdict and leads through what to verify (CIPW-65)

- **Decision:** the app follows the analyst's questions instead of the steps of the pipeline. A list of statements is the home, a case file the result, a review desk the verification, the statement as a table the detail (`docs/app.md`). It replaces the layout of 2026-10-21 (overview, extraction, validation, ratios, report as tabs).
- **Why:** the rating was a small grey label; 20 values waited for verification and nothing led through them; a failed check named keys instead of numbers; the first screen was an empty form.
- **How:** five proposals as mockups on the data of real statements (canvas "Fides UI návrhy"), built on Mobbin references (`docs/brand/inspiration.md`). Four of them are used together, with the charts of the fifth.
- **Derived amounts are questions, not readings:** the amount a failed sum asks for was listed among the readings, also in our first mockup. Against the ground truth of Mondi Štětí 2025 (six failed checks), the suggested amount is the printed one in five and wrong in one, current assets; of all 21 derived amounts offered, 4 are printed on the page. The other samples have no failed check. They are now kept apart (`Value.proposals`), drawn dashed, and have a warning.
- **A failing check is never saved by Enter:** saving needs a check that holds. Confirming amounts of a failing check as printed has its own button, because it removes their review flag.
- **The sentences of the case file come from fixed rules,** not from a model, so each one can be traced to its amounts; the input of the AI report is unchanged.
- **Affected tasks:** CIPW-65, CIPW-41, CIPW-42, CIPW-18, CIPW-48 (usability test).

## 2026-11-24 — Tesseract 5.5.4 in the image, and what the two Tesseracts showed about the parser (CIPW-64)

- **Tesseract 5.5.4, built from the source of the release** (its commit is checked), replaces Debian's 5.5.0. On the ground truth in the image 95.7 % → 96.2 % with the same parser; on 48 scans without ground truth about equal (5 434 and 5 439 values, 298 and 309 failed checks, 55 and 59 models with a score). It fixes the 14 CVEs Debian lists as open for 5.5.0. The price: we follow its releases ourselves, and a build without a cache takes a few minutes longer.
- **Why AUDIO PARTNER 2024 had no rating in the image:** Tesseract 5.5.0 read a digit of a formula as a parenthesis, "(č124+4(127 až 133))", and the parser removed only the inner formula, so the label no longer matched. Formulas are now removed from the inside out. The row is found with either Tesseract.
- **A ruling read as "|" is not a code,** and **row number and code alone no longer overrule a readable label:** together they had made AKTIVA CELKEM of one statement the intangible assets.
- **One-sided checks confirm nothing:** "trade receivables ≤ long-term receivables" passes for many numbers, but cleared the review flag as if it proved the value. This hid a misread value (a silent error).
- **The minus of a correction:** both signs of Korekce pass the net check, so a lost minus was silent. A correction that lowers its line takes the minus the others of the statement have; a statement that prints them positive, or a correction that raises its line, is left as printed.
- **An earlier note corrected:** the entry below said the Tesseract build was the likely reason but not measured. It is measured now: the version is the reason, not the build.

## 2026-11-24 — The versions in the Docker image are fixed and the accuracy is measured in it (CIPW-64)

- **Fixed versions:** the base images by digest, Tesseract and Leptonica by the version of their Debian packages, the Python packages in `requirements.lock`. Before, every build took the newest ones, so the image could change without a change of ours and read scans differently from the computers where we measured.
- **The accuracy we quote comes from the image:** CI measures the ground truth in it on every push and publishes nothing below 95 % or above 4 silent errors. Today: 95.1 % of 1 379 values, 4 silent errors (a developer's computer: 96.1 %, 3).
- **Why the image reads differently is narrowed down, not proven:** the developer's versions of OpenCV, PyMuPDF and Pillow in the image gave the same counts for every file, so these libraries are not the reason. The Tesseract build is the likely one; it was not measured on its own. The image keeps the versions it had when it was measured.
- **The cache of read pages** of the evaluation belongs to the versions that read them; before, a page read by an older Tesseract was used again and figures could mix.
- **The price:** security updates do not come by themselves; they are taken over on purpose and measured (`docs/ocr.md`, Versions). Dependabot stays off (a7daf70).
- **A Tesseract path of another computer is ignored** when there is a Tesseract on `PATH`: `docker compose` passes `.env` with a Windows `TESSERACT_CMD` to the container.

## 2026-11-24 — Re-review of the lead on CIPW-24 (PR #110): three small points

- **Sign words after the number (1):** `numbercheck` reads up to 30 characters after a number, to the end of its clause: "Revenue was 13.7 % lower", "Tržby byly o 13,7 % nižší" pass for a fall; "nižší", "menší", "úbytek", "less", "smaller" are sign words.
- **The loss window (2):** the words before a number count from the last comma, full stop, "but"/"ale" or "while"/"zatímco"; for the rule "an amount that is positive after the word loss", also from the last profit word ("a loss, this year a profit of 15.51 billion" passes). A negative figure stays lenient: a sign word in the 40 characters before it is enough.
- **A kept AI report after a confirmation (3):** the code adds one line to its `data_quality_note` (English or Czech, once) saying that values were confirmed after the report was written and that what it says about values flagged for review may be out of date.

## 2026-11-23 — Review of the lead on CIPW-24 (PR #110): nine points

- **Stale data after a correction (1):** `stage_check_numbers` sets `number_check = None` whenever it skips, and a rule-based report clears `audit.model` and `audit.prompt_version`, so the app and the PDF never say "every number traced" under the rules' text.
- **Confirming a value (2):** a confirmation changes no amount, so `correct` calls `recompute(..., keep_report=True)` and the AI report stays when `rate()` and `recommend()` give the same rating and recommendation level as the report has (the recommendation is made again, the number check runs again). Otherwise the rule-based report is shown. A changed amount always gives the rule-based report.
- **Number check (3, 5, 8):** a number is compared with the numbers of its kind, not with all of them at four scales: amounts (a scale word or currency) with the amounts in that scale, percentages with the percentages, other numbers with the other numbers. Whole numbers 0 to 60 pass only without a %, a scale word or a currency. The sign counts: a figure that is negative in the input needs a minus or a word like loss, negative, fell before it; an amount that is positive after the word loss fails. The limit: a loss word near a positive figure is judged only for amounts. The years come from `company.period_end`; the worsening limit of the settings may be repeated.
- **Warnings and a failing translation (4, 9):** the warnings of the English call are kept with the translation; when only the translation fails, the paid English report is shown with a warning.
- **Cost cap per report (6):** `check_cost_cap(..., spent)` counts what the English call cost, so the translation cannot take the report over `llm.max_cost_usd`.
- **Audit (7):** `audit.model` is the model that answered (`run.model`), and `audit.prompt_version` carries the translation prompt after a `+`.

## 2026-11-19 — The pipeline runs the real AI report and its number check; no stub is left (CIPW-24, CIPW-17)

- **`report`** asks the language model through `generate.generate_report` (English, translated into `report.language` with `translate_report`, the path whose Czech was reviewed). Tokens and cost go into `Result.llm_usage`, the model and the prompt into `audit`.
- **Fallback to the rule-based assessment** when there is no model (offline, no key), when the model failed (warning in `Result.warnings`), and in `recompute` after a correction by a person. A failing model never fails the run, and nobody pays for a new AI report for every corrected number.
- **`check_numbers`** is real: `src/report/numbercheck.py` looks every number of the report's text up in the numbers of the assessment input (tolerance by the decimals printed, scales full / thousand / million / billion, small whole numbers and the years around the period allowed). The result is `number_check` (`numbers_found`, `unverified`, `passed`) and a warning for each unverified number; it never changes the report.
- **Mock helpers removed** from `src/pipeline.py`; `data/fixtures/mock_26161516_2025.json` stays for the tests of the report format. The `stub` status stays in the model for results saved earlier.
- **Integration test** `tests/test_pipeline_report.py`: a digital and a scanned ground-truth file from the PDF to the checked AI report (fake model), the failure paths, `recompute`, `--skip-report`, and a batch with a broken file.
- **Re-review of the lead (CIPW-16, three small points):** (1) the cost cap no longer shortens the answer: a call that could cost more than `llm.max_cost_usd` (estimated input plus `MAX_TOKENS` answer, at the prices set) is refused before it is sent, so there is no cut-off answer that is paid for and dropped, and a priced input above the cap is refused even when the output price is 0; (2) `INPUT_VERSION` moved to `src/report/models.py`, so `rating.py` imports it at the top, with no import inside `rate()`; (3) when the English reasoning is the rules' text, the translation shows `rate(data, config, language).reasoning`, the wording the app and the PDF use, not the model's translation of it.

## 2026-11-15 — Review of the lead on the rating and the LLM path (CIPW-16)

- **R9 rates only what is rated.** A company without any bankruptcy score keeps "no rating" (R4) when the partial rating is off, however many red ratios it has; with the partial rating on, R7/R8 give the rating and R9 can raise it. Before, R9 also rated companies without a score, so switching the partial rating off did not switch it off. In the app (partial rating on) nothing changes.
- **The rules' reasoning:** the scores are a sentence of their own ("Scores: IN05 0.55 (distress zone), …"); R2 and R3 no longer repeat the model names in parentheses. `rate()` refuses an assessment input of another version with a clear message (it used to fail on the old shape of `bankruptcy`). A Czech AI report gets the reasoning in Czech when its rating is replaced (`generate_report` passes the language to `rate()`).
- **`fallback.rule_based_report` defaults to `report.rating` of the settings,** the configuration of the app, so every caller rates the same.
- **Cost cap before the call:** `generate.check_cost_cap` refuses the call, sending nothing, when the estimated input plus the longest answer (`MAX_TOKENS`) could cost more than `llm.max_cost_usd` (the prices of `settings.llm`; prices at 0 = not counted). The answer is not shortened to fit: a cut-off answer is paid for and then dropped. An answer that is still above the cap is kept with a warning instead of being dropped (it was paid for, and a rerun would pay again).
- **Script cache:** the key of `scripts/generate_reports.py` holds the address of `llm.url`, so the same model name on two servers is not mixed up (the Gemini flag keeps its keys).
- The reasoning of the two app samples (`data/fixtures`) is written again with the new wording.

## 2026-11-14 — One module decides the rating, R9 for the red ratios, rules over all bankruptcy models (CIPW-16)

- **Decision (after the review of PR #109):** `src/report/rating.py` is the only module that decides the risk rating. `fallback.py` (the pipeline, the app, the PDF) takes the value and the reasoning from `rate()` and keeps building its own summary, strengths, risks and red flags. The reasoning is written in Czech and English (`rate(data, config, language)`).
- **R9 (new, on by default, can be switched off in `report.rating.disabled_rules`):** the red-ratios criterion of `fallback.py` as a rule over the traffic lights of CIPW-14: 2 or more red ratios give high risk; **1 red ratio or 3 or more amber ratios give at least medium risk**. The amber criterion of `fallback.py` is **kept inside R9** (it would otherwise disappear silently: both models safe, a profit and 3 amber ratios gave medium before). R9 is checked after R1 to R8 and only makes the rating worse, so it never lowers a rating and never overrides a partial rating of high (R7). The app keeps today's signal until Cofidis names its criteria. `rules_version` is `proposal-2`.
- **Rules over `src.ratios.bankruptcy.MODELS` (finding 3):** the assessment input lists every model (`bankruptcy` is a list with `key`, `name`, `zones`, `horizon` and, per year, `score`, `probability`, `zone`, `flag`); no rule, text or table names IN05 or Altman Z′. R2: every model with a score is in distress and at least two have one. R3: a model is in distress and the period ends with a loss. R4: no model has a score. R5: every model of the list has a score and is safe (a model that cannot be computed never makes the rating better), no loss, checks passed, no doubtful score. A model added to `MODELS` (e.g. Cofidis' 12-month default model) takes part by itself.
- **Behaviour that changes in the app:** (1) Andel Czech (no income statement) gets medium (R8) instead of no rating (partial rating, decision of 12 Nov). (2) **One model in distress without a loss is now medium (R6), as in `rating.py`; the old `fallback.py` gave high for any model in distress.** No company of the 15 ground truth files or of the two app samples is in this case; if Cofidis wants it as high, it is a new rule. The before/after table of the 15 companies and the 2 samples is in PR #109: with R9 on, only Andel Czech differs from today's app.
- **LLM path (point 2 of the review):** `src/report/generate.py` asks the model through `src.llm.ask_json` (Mistral, an own server, offline mode refused, `llm.max_cost_usd` as a cap), the prompt asks for a JSON answer (`assessment_v8.md`, translation `translation_v4.md`), and `report.provider` and `report.model` are gone from the settings. Gemini stays only as the `--gemini` flag of `scripts/generate_reports.py`, to tune the prompt on the public ground truth with a free key; it is never in the settings or the pipeline, so statements cannot go to Google through the app. Real reports need a Mistral key (CIPW-61, question 3). `python-docx` stays in `requirements.txt` for now (one requirements file).
- **Affected tasks:** CIPW-16, CIPW-52, CIPW-55, CIPW-58.

## 2026-11-12 — Local accounts and storage in SQLite, the backend stays in Python (CIPW-62, CIPW-60)

- **Decision:** sign-in with local accounts (`auth.mode: local`) and one SQLite file (`outputs/fides.db`) for the results, their PDFs and corrections, the users and the sessions. One admin account is created at the first start; its password comes from `.env` or is generated into `outputs/admin-password.txt`, never from the code. Active Directory and SSO stay options for Cofidis (`docs/users.md`, CIPW-59).
- **Why:** a shared Cofidis server needs to know who analyses and corrects, and must not lose work at a restart. SQLite needs no database server and only Python's standard library; a request costs one read of its session.
- **Kotlin was considered for the backend and dropped:** the heavy work (OCR, reading the PDF) is Python and stays Python. A Kotlin API in front of it would add a JVM to the image (more memory), a call between two runtimes for every analysis, and a second language to maintain, which is heavier for the server, not lighter.
- **Affected tasks:** CIPW-59, CIPW-60, CIPW-62.

## 2026-11-12 — Partial rating on, rules table in every report, Czech review (CIPW-16)

- **Decision:** companies without a bankruptcy score (usually no income statement) get a partial rating from the balance sheet alone (R7 high risk when the current ratio is below 1, R8 medium risk, never low risk) and therefore also a recommendation. `report.rating.partial` is `true` in `config/fides.yaml`; a rating with it carries `rules_version: proposal-1+partial`. Every report ends with the table of the rules (R1 to R8) in its own language. The Czech reviewers' corrections are in `prompts/translation_v2.md` (the English report and its prompt are unchanged) and "aktuální rok" in `src/report/texts.py`.
- **Why:** Marek asked to give what can be calculated; the Czech reviewers found the wording "běžný rok", "za období končící" and "celkem aktiv" unnatural.
- **Still open:** Cofidis' criteria for the rules (see below); Marek said to keep the current reports and give instructions later, the rules are settings and can change after the merge.

## 2026-11-11 — Mistral is the language model of the AI report (CIPW-58)

- **Decision:** in production the AI report (CIPW-16) uses Mistral, through Mistral's chat completions API or a Mistral model on a server of Cofidis' own with the same interface. The default model is `mistral-medium-3.5`, the one Cofidis uses internally. The key comes from `MISTRAL_API_KEY`. This replaces Anthropic for the AI report (entry of 2026-10-07); Anthropic stays only in the vision baseline experiment (CIPW-8).
- **Why:** Cofidis wants it. A model on its own server also keeps the statements inside its network, which fits a server of its own (CIPW-61).
- **How:** `src/llm.py` (`ask_json`) on the HTTP client of the vision baseline, no SDK; settings `llm.url`, `llm.model`, `llm.timeout`, token prices (`docs/llm.md`). Without a model the rule-based assessment stays (CIPW-55).
- **Open, for Cofidis (CIPW-61):** which model, Mistral's API or its own server, who provides the key.
- **Affected tasks:** CIPW-16, CIPW-17, CIPW-58, CIPW-61.

## 2026-11-04 — Rating by rules, the LLM only explains it (CIPW-16)

- **Decision:** the overall risk rating (read as low risk / medium risk / high risk, or no rating; high risk is the worst) is calculated by fixed rules from the numbers (`src/report/rating.py`). The LLM writes the summary, strengths, risks, red flags and the reasoning; the rating in its answer is always replaced by the rules' value. A company whose bankruptcy scores cannot be computed gets no rating, with an explanation. The report is in English for now.
- **Rules** (version `proposal-1`, the first one that applies decides):

  | rule | condition | risk rating |
  | --- | --- | --- |
  | R1 | equity is negative | high risk |
  | R2 | IN05 and Altman Z′ are both in the distress zone | high risk |
  | R3 | one of the two models is in the distress zone and the period ends with a loss | high risk |
  | R4 | no bankruptcy score could be computed (usually no income statement in the filing) | no rating |
  | R5 | both models are in the safe zone, the period is not a loss, all accounting checks passed and no score is computed from values flagged for review | low risk |
  | R6 | everything else | medium risk |

- **Why:** same numbers give the same rating every time (the LLM text changes slightly from one generation to the next), every step can be explained and checked, and the rating cannot be argued away by a well-written paragraph.
- **How:** the 15 ground truth reports (prompt v3, Gemini) were checked automatically against the input data: 380 numbers, none wrong. The rules are a proposal (`rules_version: proposal-1`). Everything still waiting for an answer is a setting in `report:` of `config/fides.yaml` (language, provider and model, risk threshold, rules left out, partial rating); see `docs/assessment.md`.
- **Still open (questions to Marek and Marvin):** Cofidis' own criteria for assessing a company (the draft is too generous for DSC Art and perhaps too harsh for ZEVO, and debt is not part of the rules); a partial rating from the balance sheet for the 7 companies without an income statement (the team leaning towards yes if it is little work); the 20 % worsening threshold; the report language if other branches use the tool; LLM provider: Mistral since 11 Nov (CIPW-58); this report code still calls its own clients (Gemini free tier for the tests) and moves to `src/llm.py` when it is wired into the pipeline.
- **Affected tasks:** CIPW-16, CIPW-17, CIPW-18.

## 2026-10-21 — Web app in React + TypeScript over a Python API, no desktop installer (CIPW-41)

- **Decision:** the user interface is a web app (React + TypeScript, `web/`) served by a small FastAPI app (`src/api.py`) over the existing pipeline. Python stays for reading, OCR, parsing, checks, ratios and the report. Both run in the one Docker image on port 8000 (`docker compose up`, then the browser). There is no Streamlit app and no `.exe` installer.
- **Why:** reviewing extracted values needs boxes drawn on the PDF page that react to hover and click, which Streamlit can only approximate; a typed result contract keeps the Python and UI sides apart. A desktop installer was considered and dropped: Cofidis approved the Docker delivery, an unsigned `.exe` needs IT approval in a bank, and Cofidis can put the same container on an internal server (browser access for a whole team, their own sign-in) or build on the documented API (`/api/docs`).
- **How:** layout "overview first" with "the document next to the data" inside, chosen from three variants; `docs/app.md` describes the screens, API and samples. CI builds and tests the web app and starts it inside the image.
- **Affected tasks:** CIPW-41, CIPW-18, CIPW-42, CIPW-46, CIPW-47.

## 2026-10-19 — Page locator scope and acceptance (CIPW-6)

- **Decision:** the page locator targets Czech companies with statements from 2022 on (older years from 2016 use the same layout and work too). Banks and investment companies are out of scope for now. One extra page per statement is acceptable; a missing page is a failure. The separate IFRS statement of other comprehensive income (OCI) is not part of the income statement (it may become a separate output, pending input from Marek).
- **Why:** Cofidis lends mainly to private partners; an extra page only costs some OCR time in CIPW-7, a missing page loses data.
- **How:** `tests/test_locate.py` compares the locator with `expected_pages` in `data/index.csv` using this tolerance. Clean test on unseen filings within this scope: 26/28 exact, 27/28 with one extra page. Image-only scans run only with `LOCATOR_FULL=1` to keep CI fast.
- **Affected tasks:** CIPW-6, CIPW-7, CIPW-8.

## 2026-10-09 — Delivery as a Docker container (CIPW-47, approved by Cofidis)

- **Decision:** Fides is delivered as a Docker image with Tesseract + Czech data and the app inside, started with `docker compose up` (app on `http://localhost:8000` since 2026-10-21, `data/` and `outputs/` as volumes). The same image is used for the demo laptop, the handover and a possible production deployment at Cofidis.
- **Why:** documents stay on the user's machine or inside Cofidis infrastructure; no Tesseract/Python installation for the user; identical environment everywhere (the OCR results depend on the Tesseract version); CI already builds, tests and publishes the image.
- **How:** CI publishes `ghcr.io/yacube69/cofidisipw:main` from `main` and `:<version>` from `v*` tags; the release also ships an offline `docker save` archive. Native install scripts are only a fallback for team laptops. Streamlit Community Cloud is not used.
- **Affected tasks:** CIPW-47, CIPW-18, CIPW-49, CIPW-31, CIPW-28, CIPW-29.

## 2026-10-07 — Environment setup (CIPW-4)

- **OCR:** Tesseract 5 with Czech data (`ces`), called via `pytesseract`. A Dockerfile / dev container is the reference environment so everyone can run the same Tesseract version.
- **PDF:** PyMuPDF for rendering pages and reading the text layer, pdfplumber for table/word geometry.
- **LLM:** Anthropic API (`anthropic` SDK), model set via `LLM_MODEL` in `.env`. Used for the AI report (CIPW-16) and the vision baseline (CIPW-8). Spending limit set in the provider console. *Superseded for the AI report on 2026-11-11: Mistral (CIPW-58).*
- **Python:** 3.11+.
