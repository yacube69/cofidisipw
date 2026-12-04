# Changelog

What changed for the people who use Fides, one section per version. The version is set in `pyproject.toml` (the web app's `web/package.json` must match, `tests/test_api.py` checks it). A tag `vX.Y.Z` publishes a GitHub release with the section of that version and the Docker image `ghcr.io/yacube69/cofidisipw:X.Y.Z` (`docs/run.md`).

## 1.1.0 — 2026-12-04

### The app

- **Czech** (CIPW-70): *CZ / EN* in the top bar and on the sign-in switch the whole app, for the analysts of Cofidis' Czech branch. The choice is remembered; a Czech browser starts in Czech. The lines have the names of the decree, and the frequent warnings, errors and check names of the pipeline are shown in Czech; results, exports and logs stay as they were.
- **Clearer Czech** (CIPW-77): the Czech texts of the app, the PDF report and the rule-based assessment use one term for each thing: "modely bankrotu", "bezpečná zóna / šedá zóna / zóna ohrožení" (no more "tíseň" or "pásmo tísně"), and an accounting check that "souhlasí / nesouhlasí" (not the colloquial "sedí"). Literal translations that misled are reworded. For example, "Skupině patří 83 % krátkodobých závazků" is now "83 % krátkodobých závazků je vůči skupině", and the *Rating* column of the list is now *Riziko*.
- **The IČO when the PDF has none** (CIPW-76): when Fides finds no IČO, or ARES does not know it, the case file says so in a dialog and asks for it. Without the IČO there is no industry, so no comparison with the industry, and the assessment would not take it into account. Fides looks the IČO up in ARES and computes the comparison, the rating and the assessment again; *About this result* shows who entered it and when.
- **Findings of the usability test** (CIPW-66):
  - A file being read has a moving bar and its time.
  - *To verify* in the list and *Verify them now* next to *Can I rely on it?* open the review desk.
  - *Add statements* says in one sentence what individual and consolidated statements are.
  - `docs/run.md` starts with a quick start of three steps.
- **A healthy sample for the demo:** Farmet a.s. 2023, a digital statement with low risk, both bankruptcy models in the safe zone, every accounting check holding and nothing to verify. Next to Mondi Štětí 2025 (high risk), the demo shows both ends (CIPW-49).

### Analysis

- **A translated report always has the numbers of the English one** (CIPW-67). A translation that changes a number is refused, and the English report is shown with the reason. The examples of the translation prompt (v5) no longer have figures a model could copy. This fixes the known issue of 1.0.0.
- **The company is read from the statement itself** (CIPW-73). Until now the IČO came from the file name, as in the files of our dataset. A real annual report, named anything, opened as "Company name not given", with no ARES data and no industry benchmarks.
  - The IČO is now also found below its label in the header of the form, in groups (`25 49 70 06`), or with no label at all, with a valid check digit.
  - The name is found below "Obchodní firma nebo jiný název účetní jednotky" and similar labels, or at the head of the page. OCR noise is left out.
  - On the 118 statements of the full run, without the file name: the IČO is found in 62 (before: 29, and 2 were wrong), the name in 64 (before: 6). None of them is wrong.
- **The IČO of an annual report is also found on its other pages** (CIPW-75). Audited statements in their own layout often print no IČO; the annual report prints it on its first pages or in the notes, next to the IČOs of the parent, the subsidiaries and the auditor. One is taken only when ARES gives it the name printed on the statement pages. On the 84 annual reports of the dataset without the file name: 51 IČOs right (before 39), none wrong. The IČO of the file name now comes last, and *About this result* says when it was used.
- **Prepayments of D. are no longer taken for those inside receivables** (CIPW-73). Both lines are named "Časové rozlišení aktiv". On a scan where OCR read the code "D." as "D.I.", the receivables took the line. Two checks then failed and asked the user to correct the right current assets.
- **Findings of the test on Mistral** (CIPW-72, test of CIPW-69):
  - **The company name is checked.** A report once wrote "Morxfi Štětí a.s." for "Mondi Štětí a.s.". A company name with a legal form must now be the one of the statement. Otherwise the report is written once more, like one with a number that is not in the data. A translation that changes the name is refused. A name that stays wrong is named in the case file, in the PDF report and in the warnings.
  - **Percentages with one decimal.** The model now reads the ratios, scores and benchmarks rounded the way the report writes them, so it no longer writes "4,97 %" where "5 %" is meant. The rules and the number check keep the exact values.
  - **Czech grammar:** translation prompt v6 asks for the case after a preposition ("při výsledku hospodaření a vlastním kapitálu") and for the company name letter for letter.
  - **Changes computed by the code, not by the model** (CIPW-74, assessment prompt v10). The model now gets the change of every ratio in percent, and the amounts already rounded the way the report writes them. On Mistral it once wrote "fell by 20.4 %" for a fall of 19.8 % and "1.99 million" for 1 998 000; the report was then written again. The text of the prompt is that of v9, which wrote all 15 test reports with every number verified on the first try.
  - **No answer in time:** when Mistral does not answer within `llm.timeout`, the question is asked once more (`llm.timeout_retries`), before the rule-based text stands in.

### Delivery

- **Licenses** (CIPW-71): `docs/licenses.md` lists every Python package of the image, the web packages of the app, the system components, the models, fonts and logos, each with its license, and says what needs attention (PyMuPDF under the AGPL-3.0 or a commercial license). A test keeps it equal to the lock files. The image now carries the license of Tesseract.

### Known issues

- **Some annual reports still give no IČO.** Without the file name, 33 of the 84 annual reports of the dataset have none: 15 are scans, and the others print none that ARES confirms for the company of the statement. The case file asks for it (CIPW-76).
- **A first word written with digits can be lost from the name read on the statement.** The text layer of O2 Czech Republic a.s. prints "02", and the name is read as "Czech Republic a.s". With the IČO, the name from ARES is shown.

### Upgrading from 1.0.0

- **Nothing to change:** the database and `.env` are taken over. `docker-compose.yml` runs `1.1.0`, and the offline image is `fides-1.1.0.tar.gz`.
- **One new setting,** `llm.timeout_retries` (default 1): a `config/fides.yaml` copied from 1.0.0 without it gets the default.
- **Stored results open as before.** When one has no IČO, or one ARES does not know, the case file asks for the IČO once. Its written assessment keeps the words it was made with until it is computed again (after a correction or an IČO entered).
- **AI reports are written with assessment prompt v10 and translation prompt v6.** *About this result* names the prompt of each result, so reports made with v9 can be told apart.

## 1.0.0 — 2026-11-30

### The app

- **Export to Excel** (CIPW-43): *Export Excel* on the case file gives `ICO_year_fides.xlsx` with three sheets.
  - *Data*: every value with its page, code, OCR confidence, review flag and correction.
  - *Ratios*: formula, flags, traffic lights and the change.
  - *Checks*: the accounting checks.
  - Also on the command line: `python scripts/export_excel.py <result.json>`.
- **Saved analyses** (CIPW-43): *Save analysis* downloads a ZIP with the result, its corrections and its PDF. *Open saved analysis* on the list opens it again, on any computer with Fides, without reading it again.
- **Files Fides cannot read get a clear message before any work** (CIPW-46), saying what happened and what to do.
  - The cases: not a PDF (also a Word file or an image renamed to `.pdf`), empty, damaged, protected by a password, or longer than 400 pages without the statement pages entered.
  - A scan on a computer without Tesseract or its Czech data is named as such, instead of "no statements found".
- **When no statements are found,** their pages can be entered right on the case file, and the same file is read again (CIPW-46).

### Analysis

- **Wrong numbers in the AI report are caught and asked for once more** (CIPW-17).
  - When a number of the English report is in no field of the data, the model writes the report once more, with those numbers named.
  - What is still wrong is marked, with its place in the text. The cost limit `llm.max_cost_usd` counts the second call.
  - Every report records whether it passed on the first try; `python scripts/number_check_stats.py` counts it.
  - On the 15 ground truth companies with Mistral Medium 3.5, every English report passed on the first try (CIPW-19).
- **Statements in another currency** (EUR, USD, …) are named in a warning, in the input of the AI report, in the assessment and in the PDF. Their amounts are never shown as crowns and are not converted (CIPW-46).
- **The prompt of the AI report is v9:** it names the currency of the amounts. v8 is kept, so the reports reviewed with it can be told apart.

### Delivery

- **The evaluation of CIPW-19 runs in the image:** `docker compose run --rm fides python scripts/measure_cipw19.py`. It measures the values found, the checks before and after the re-read, the OCR confidence and the times, split by scan and digital and by full and abbreviated (`docs/ocr.md`).
- **The accuracy in the image is unchanged:** 96.2 % of the ground truth values, 1 wrong value not flagged.

### Known issues

- **A Czech translation can carry the number of an example.** The translation prompt shows the format with "176.52 million CZK". In 1 of 15 reports the translation wrote 176,52 instead of the right 137,56. The number check marks it in the report. New prompt versions without an example number follow.

### Upgrading from 0.9.0

- **Nothing to change:** the database and `.env` are taken over. `docker-compose.yml` runs `1.0.0`, and the offline image is `fides-1.0.0.tar.gz`.
- Every stored result, also one of 0.9.0, can be saved as a ZIP and exported to Excel.

## 0.9.0 — 2026-11-24

### The app

- **A new app around the analyst's questions** (CIPW-65, `docs/app.md`).
  - **Statements** is the home: all companies with their rating, the bankruptcy models and what waits for verification, with search, filters and a preview. Several PDFs can be dropped at once.
  - **The case file** starts with the verdict and whether the numbers can be relied on. Every reason shows the place on the page it comes from. New charts: the models on their zones, the structure of the balance sheet, the ratios against the limits and the year before, the way from operating result to profit.
  - **Verify** leads through the failed checks one by one, next to the printed row, and computes the check while you type.
  - **Statement** is the statement as a table of two years, with the place on the page, the checks and what uses a number.
  - Every screen has its own address, and the app works on a phone.
- **An amount computed from a sum is no longer offered as a reading.** Nobody read it on the page, and it is wrong when another amount of the sum is misread too. It is marked *the check needs it*, with a warning.
- **Amounts of a failing check are confirmed on purpose,** with their own button; Enter saves only amounts with which the check holds.
- **Three more samples:** Česká pošta 2024, Albatros Media 2024 and Iveco Czech Republic 2025.

### Analysis

- **One set of rating rules** (R1 to R9, `src/report/rating.py`, CIPW-16) decides the overall risk of the app, the PDF and the AI report. The rules work over every bankruptcy model, the reasoning is in Czech or English, and 1 red or 3 amber ratios give at least medium risk (R9). A company without an income statement gets a partial rating from the balance sheet (R7, R8).
- **Scans are read better in the image:** 96.2 % of the ground truth values are right (95.1 % before), 1 wrong value is not flagged (4 before). Tesseract 5.5.4 replaces 5.5.0; the parser copes with formulas inside formulas, rulings read as codes and pieces of words before a label (CIPW-64).
- **A value is confirmed only by a check that determines it.** "A part is at most the whole" no longer clears the review flag, so a few more values are to be reviewed.

### Delivery

- **The versions in the image are fixed** (base images, Tesseract, every Python package in `requirements.lock`), so a build reads the same as the one before. They change only on purpose (`docs/ocr.md`, Versions).
- **The accuracy is measured in the image** on every push; below 96 % or above 1 silent error nothing is published. `docker compose run --rm fides python scripts/evaluate_extraction.py` measures it on your computer.
- **A Windows path in `TESSERACT_CMD`** in `.env` no longer breaks OCR in the container.
- **The app in Docker runs without root rights,** as the user `fides` (uid 10001), who may write only `outputs/`. On Linux a mounted `./outputs` must belong to that user, or set `FIDES_UID` / `FIDES_GID` in `.env` (`docs/run.md`). A folder Fides cannot write gives a clear message at start.
- **`docker-compose.yml` runs a release** (`0.9.0` then), not the latest build; `docker compose up --build` builds the code you have.
- **Offline image:** every GitHub release has the image as a file (`fides-<version>.tar.gz`, `docker load -i …`) and its `docker-compose.yml`, so Fides runs on a computer without internet.
- **The command line in the container:** `docker compose run --rm fides python -m src.pipeline data/raw/<file>.pdf --out outputs/` (`docs/run.md`).

### Upgrading from 0.3.1

- **The database is taken over as it is.** Results of 0.3.1 appear in the list with their summary. In them, an amount computed from a sum is still listed as another reading; analyse the file again to have it marked.
- **On Linux,** a mounted `./outputs` must belong to the user of the container (see *Delivery*).

## 0.3.1 — 2026-11-12

### The app

- **Sign-in with local accounts.** With `auth.mode: local` everyone signs in with a name and password.
  - The roles: *viewer* reads, *analyst* also uploads and corrects values, *admin* also deletes results.
  - Every analysis and every correction names its user.
  - One admin account is created at the first start. Its password comes from `.env`, or is generated into `outputs/admin-password.txt`.
  - More users are added with `python scripts/users.py`.
  - After 5 wrong passwords the name is blocked for 15 minutes.
  - Without sign-in (the default) nothing changes (`docs/users.md`).
- **Results are kept.** Analysed files, their PDFs and corrections are stored in `outputs/fides.db` and survive a restart.
  - The sidebar lists them with company, date and owner.
  - Their owner or an admin can delete them.
  - `storage.keep_days` deletes old ones (`docs/app.md`).

### Report

- **Mistral is the language model of the AI report**, as Cofidis wants: its API with `MISTRAL_API_KEY`, or a Mistral model on a server of Cofidis' own (`llm.url`). The default model is `mistral-medium-3.5`. `python scripts/hello_llm.py` checks the connection (`docs/llm.md`). Without a model the assessment stays rule-based.

### Documentation

- **Sign-in options for a Cofidis server:** local accounts, Active Directory (LDAP or Windows sign-on) and SSO, with what each needs and costs (`docs/users.md`).
- **On a Cofidis server:** what a shared server needs (`docs/run.md`, section D).

### Upgrading from 0.3.0

- **The key of the AI report** is `MISTRAL_API_KEY` in `.env` now; `ANTHROPIC_API_KEY` is used only by the vision baseline experiment.
- **`docker run` keeps the results** only with a volume: `docker run --rm -p 8000:8000 -v fides-data:/workspace/outputs ghcr.io/yacube69/cofidisipw:0.3.1`. `docker compose` keeps them in `outputs/` already.

## 0.3.0 — 2026-11-11

### The app

- **Check values by hand.** In the Extraction step, a value to review is confirmed with one click, or the right amount is typed in or picked from the other readings.
  - The checks, ratios, bankruptcy models, traffic lights and the assessment are computed again at once.
  - A verified value is no longer flagged, and OCR never overwrites it.
  - Every change is kept with the result: in *About this result*, the JSON export and the PDF report.
- **The company from ARES.** Fides looks the IČO up in the public register ARES: name, legal form, address, industry (CZ-NACE) and size. The industry sits in the header, everything else in *About this result*.
- **One company name in the app and the PDF.** When ARES names the same company as the statement, its name is shown, so a name misread by OCR on a scan is not. When ARES names another company (a misread IČO), the printed name stays and the PDF shows none of the other company's data (`docs/ares.md`).
- **Wrong IČO warnings.** A warning appears when the IČO has a wrong check digit, is not in ARES, or belongs to a company of another name.
- **Works offline.** Without network the companies of our dataset come from a saved snapshot (`docs/ares.md`).

### Analysis

- **Traffic lights for the ratios (CIPW-14).** Every ratio is rated green, amber or red against temporary project limits, and the company's industry is compared with MPO sector values.
  - Liquidity above the usual range is amber, never red: it is no risk for a lender.
  - The industry follows CZ-NACE 2008, as the MPO statistics do.
- **Bankruptcy models are a list.** A model is defined in one place (`MODELS` in `src/ratios/bankruptcy.py`) and the app shows a card for each. Models that give the probability of bankruptcy within a period, such as a 12-month default model, are supported, and so are models where a higher score means more risk. Results saved before still open (`docs/ratios.md`).

### Report

- **PDF report in Cofidis' layout.**
  - Contents: company, the overall risk with the bankruptcy scores, the AI's summary, strengths, risks and red flags, key figures, the ratios with their traffic lights and the industry values, the bankruptcy models, and data quality.
  - The numbers come straight from the statements, never from the AI.
  - The Fides logo and the line "Vytvořeno v programu Fides, který vznikl ve spolupráci s ČVUT v rámci projektu IPW" sit in the footer of every page.
  - Cofidis' own logo and colours from its brand toolkit, set in `config/fides.yaml` (`docs/report.md`).
- **Export PDF** in the header of a result downloads the report (`fides_IČO_year.pdf`).
- **An assessment without an AI model.** Offline, without an API key and until the AI report is built, fixed rules build the summary, strengths, risks, red flags and the overall risk from the numbers.
  - The app and the PDF say that the text comes from rules.
  - Values to review are marked "ověřit".
  - Without bankruptcy scores the overall risk is not rated.
- **The samples are up to date:** company from ARES, real traffic lights and the rule-based assessment.

### Not yet in this version

- **The AI report (CIPW-16)** and its number check (CIPW-17): until they are built, the assessment is the rule-based one.
- **Excel export and reopening a saved analysis (CIPW-43).** *Export JSON* keeps a result with its corrections.
- **IFRS and bank statements** are not read; a note above the result says so.
- **Results and corrections live in memory** until the app restarts.

## 0.2.0 — 2026-11-01

### The app

- **Calmer, corporate look.**
  - Red marks only what failed and needs a person: a failed check, a value to review, an error. Everything you can click is navy, and passed checks and confident values are neutral.
  - A weak ratio, a distress zone or a high risk rating is a finding about the company, so it is marked with an icon, not red.
  - One typeface, IBM Plex Sans, with tabular figures for numbers.
- **Clearer navigation.**
  - The sidebar only navigates: *New analysis*, the files analysed in this session, and the samples.
  - Uploading a PDF has its own screen.
  - *Export JSON* and *About this result* are in the result header, and the IČO for benchmarks is in the Ratios step.
- **Statement pages can be entered** when the page locator picks the wrong pages of a long annual report (e.g. `75-76` and `77`); the API takes them too.
- **A near-empty result says why.** IFRS statements and bank statements are not read yet (`docs/decisions.md`). A note also says when a scan is too poor to read, when only a few lines were found, or when no balance sheet or income statement was found.

### Extraction

- A number kept as one word of the text layer, with thin spaces between the thousands groups, is now read. Albatros Media 2024 gives 151 values instead of 3, and all 57 checks pass.
- The balance sheet is found even when it has no title and sits right before the income statement (Metrostav 2024).
- Every value carries its line match score and OCR confidence, including dashes and cells filled by the re-read.
- Vision LLM baseline for comparison (CIPW-8): `scripts/run_vision_baseline.py`, measured with the same evaluation as the parser (`docs/vision_baseline.md`).

### Measured

- Ground truth: 15 files, all verified by a second person; 96.1 % of 1 379 values correct, 3 wrong and not flagged.
- All 117 collected PDFs run through the whole pipeline without an error.

### Documentation

- `docs/run.md`: how to run Fides (Docker image, from the repository, on a network) and what to do when something goes wrong.

## 0.1.0

The first prototype, never tagged:
- page locator, text layer and Tesseract OCR, rule-based parser;
- accounting checks with a targeted re-read of doubted cells;
- 12 ratios, IN05 and Altman Z′;
- the web app and the Docker image.
