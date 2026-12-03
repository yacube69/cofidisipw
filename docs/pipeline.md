# Pipeline and `Result` (CIPW-40, completed in CIPW-24)

`src/pipeline.py` turns one PDF into one `Result` (`src/result.py`): everything a run produces, in one object that the app, the evaluation and the demo read. Every track plugs its module into this one code path.

## Run

```bash
python -m src.pipeline data/raw/26161516_2025_statement.pdf --out outputs/ --skip-report
python -m src.pipeline data/raw/ --out outputs/          # every PDF in a folder
```

| Option | Default | What |
| --- | --- | --- |
| `--out` | `outputs/` | folder for `{file}.result.json` |
| `--mode` | `auto` | `auto` = text layer when it is clean, OCR otherwise; `text`; `ocr` |
| `--dpi` | 300 | OCR resolution of the reading stage (the page locator uses its own quick pass) |
| `--skip-report` | off | deterministic part only: `report` and `check_numbers` are skipped, no LLM call |
| `--scope` | `individual` | group annual reports hold an individual and a consolidated set of statements: only this one is read (the other one if the PDF has only that), so their numbers are never mixed. `Result.consolidation` says which set was read; a warning lists the pages of the other set |

The CLI prints one line per file with the status of every stage, then the first error and all warnings. **Exit code 1** when a stage of any file failed (or a PDF could not be opened), 0 otherwise.

From Python:

```python
from src.pipeline import run_pipeline, write_result
from src.result import PipelineOptions

result = run_pipeline("data/raw/25080776_2025_statement.pdf", PipelineOptions(skip_report=True))
write_result(result, "outputs/")
result.statements.get("total_assets")       # 10 000 000 CZK
```

`PipelineOptions(pages={"balance_sheet": [20, 21], "income_statement": [22]})` skips the page locator (1-based pages; pages outside the PDF fail the `locate` stage).

## Stages

They run in this order. A stage is a function `stage(result, ctx) -> StageStatus` listed in `STAGES`.

| Stage | Task | Today | Writes | Needs |
| --- | --- | --- | --- | --- |
| `locate` | CIPW-6 | real | `pages` | – |
| `read` | CIPW-7 | real | `page_words` | `locate` |
| `parse` | CIPW-32 | real | `statements` (amounts already normalized to CZK, see below) | `read` |
| `company` | CIPW-44 | real | `company` (ARES by IČO, `docs/ares.md`) | `parse` |
| `validate` | CIPW-10 | real | `validation` | `parse` |
| `reread` | CIPW-11 | real | corrected cells of `statements` (a targeted re-read of cells that failed a check) | `validate` |
| `ratios` | CIPW-12 | real | `ratios` | `validate` |
| `bankruptcy` | CIPW-13 | real | `bankruptcy` | `ratios` |
| `benchmarks` | CIPW-14 | real | `benchmarks` (traffic lights, MPO industry values) | `ratios` |
| `report` | CIPW-16, CIPW-24 | real | `report` and `llm_usage`: the AI report (`src/report/generate.py`: English, translated into `report.language`; the rating and the recommendation are the code's). The rule-based assessment (`src/report/fallback.py`, `source: "rules"`) stands in when there is no model (offline mode, no key), after a correction by a person (`recompute`) or when the model failed (a warning says why) | `ratios`, `bankruptcy`, `benchmarks` |
| `check_numbers` | CIPW-17 | real | `number_check`: every number of the AI report looked up in the data the model was given, and every company name with a legal form compared with the statement's (CIPW-72, `src/report/numbercheck.py`); the report was already written once more by `report` when the first one had numbers that are not in the data. Skipped for a rule-based report, whose numbers are the data's own | `report` |

There is no separate `normalize` stage: the parser multiplies every amount by `Metadata.unit_multiplier` (tis. Kč → Kč), see `docs/schema.md`.

**Status of a stage** (`StageRun.status`):

| Status | Meaning |
| --- | --- |
| `ok` | real module, finished |
| `stub` | not implemented yet; the stage wrote mock data. No stage returns it any more (CIPW-24); the status stays for results saved earlier |
| `skipped` | `--skip-report`, or a stage it needs failed (`note`: `needs locate`) |
| `error` | the stage could not do its job; message in `note` and in `Result.errors` |

A stage that fails does not stop the run: stages that do not depend on it still run, the ones that need its output (`REQUIRES` in `src/pipeline.py`) are `skipped` instead of working on empty data. Expected failures raise `StageFailed` (no statement pages found, all pages without text, page override out of range) and are reported as one line; any other exception is a bug and is reported with a short traceback.

## `Result` fields

| Field | Type | Filled by |
| --- | --- | --- |
| `tool_version` | str | version of the tool (`pyproject.toml`, e.g. `0.2.0`) |
| `file` | str | PDF file name |
| `created_at` | datetime | start of the run (local time) |
| `options` | `PipelineOptions` | options of the run |
| `pages` | `{"balance_sheet": [..], "income_statement": [..]}` | `locate`, 1-based |
| `page_words` | list of `PageWords` | `read`: words with boxes per page, see `docs/ocr.md` |
| `statements` | `FinancialStatements` | `parse`: metadata + every line item with value, source page, box, confidence, `needs_review`; see `docs/schema.md` |
| `company` | `Company` \| None | `company`: name, legal form, address, CZ-NACE and size from ARES, with its source (ARES, a saved answer, the dataset snapshot); None when unknown, the step's note says why |
| `validation` | `ValidationReport` | `validate`: one `CheckResult` per accounting check (`passed`, `severity`, expected / actual) |
| `ratios` | `RatioReport` | `ratios`: per ratio formula, inputs, value and flag for both periods |
| `bankruptcy` | `BankruptcyReport` | `bankruptcy`: `models`, one entry per model of `MODELS` with score, zone, flag, variables and inputs for both years, and the probability for logit/probit models (`docs/ratios.md`, CIPW-13, CIPW-52) |
| `benchmarks` | dict | `benchmarks`: traffic light per ratio (format set by CIPW-14) |
| `report` | dict | `report`: summary, strengths, risks, red flags, rating, data quality note (format set by CIPW-16) |
| `number_check` | dict | `check_numbers`: `numbers_found`, `unverified` (numbers of the text that are in no field of the data, as printed, each once) and `passed`; `flagged` (every such place: `field` of the report, `text`, `start` and `end` in the text of the field, `context`: the words around it, for the highlighting in the app); `status` (`ok` or `contains_unverified_numbers`); and what the retry did: `passed_first_try` (None when the first call failed), `retried`, `first_unverified` (what the first report had wrong) and `retry_kept` (`first` or `second`: which report is shown). A confirmed value keeps the AI report and with it this record; a correction that replaces the report clears it |
| `stages` | list of `StageRun` | every stage: `stage`, `status`, `seconds`, `note` |
| `llm_usage` | `LLMUsage` | `report`: input / output tokens and cost in USD of the AI report, translation included (0 for a rule-based report) |
| `errors` | list of str | `"<stage>: <message>"` per failed stage; an unexpected exception adds its traceback as the next entry |
| `warnings` | list of str | problems that did not stop a stage, e.g. `read: no text on pages [3]` |

Properties (not in the JSON): `stubbed_stages` lists the stages that returned mock data, `failed` is true when a stage has status `error`.

`write_result()` saves the model as JSON; `Result.model_validate_json()` reads it back.

## The AI report in the run, and what happens when the model fails

- **One model call per report** (a second one when the first report has numbers that are not in the data, see below; one more for a translation): `report.language` is `cs` by default, so the pipeline asks for the English report and translates it, the way the reviewed reports were made. Tokens and cost of all calls add up in `llm_usage`; `audit.model` is the model that answered (not the setting) and `audit.prompt_version` is the report prompt, with the translation prompt after a `+`; both are empty for a rule-based report. The cost cap `llm.max_cost_usd` limits the whole report: a call that could take the report over it, the retry and the translation included, is refused before it is sent (`docs/llm.md`).
- **A failing model does not fail the run.** A network error, a quota or an answer that is not a valid report: the rule-based assessment is shown, `source` is `"rules"`, and `warnings` says `report: the AI report failed (...)`. When only the translation fails, or changes a number of the English text (CIPW-67), the English report that was paid for is shown, with the warning `report: the translation into cs failed (...); the English report is shown`. The warnings of the English call are kept with a translation.
- **A correction by a person** (`recompute`, `src/corrections.py`) never calls the model. A changed amount makes the report the rule-based one, with the note `numbers changed by a person`, so nobody pays for a new AI report for every number they fix; `number_check`, `audit.model` and `audit.prompt_version` are cleared with it, so nothing describes an AI report that is no longer shown. A value that is only confirmed (no amount changes) keeps the AI report when the rating and the level of the recommendation the code makes from the numbers are the same; the recommendation is made again, the number check runs again (the record of the retry and its warning stay: `llm_usage` still counts both calls) and one line is added to the data quality note (the values were confirmed after the report was written). If confirming changed a flag and with it the rating, the rule-based report is shown.
- **The number check** (`src/report/numbercheck.py`) looks every number of the English report up in the data the model was given (an amount is compared with the amounts, in the scale its word says, or in thousands as the statements print them; a percentage with the percentages; the sign counts, a loss is not a profit). A company name with a legal form ("a.s.", "s.r.o.", ...) must be the statement's `company.name` (CIPW-72): "Mondi a.s." or "Morxfi Štětí a.s." for "Mondi Štětí a.s." is flagged with `kind: "name"`, a name without a legal form is not checked.
  - **One retry.** When a number is in no field of the data, `report` asks the model once more, with the numbers named in a `correction_request` of the input. The report with fewer flagged numbers stays (the second one when they are equal); a retry that fails keeps the first report. There is never a third call. The warnings of the first report stay with the second, marked `first report:`, and the warning `check_numbers: not in the data (...)` names what was wrong.
  - **What is left is flagged.** `check_numbers` checks the report that is shown (the translation too, without a second retry): `number_check.status` is `contains_unverified_numbers` (`contains_unverified_names` when only a name is wrong), `flagged` has the place of every number and name for the app (CIPW-18), `names` lists the wrong names, the warning says `check_numbers: not in the data: ...` or `check_numbers: not the company of the statement: ...`, and the PDF says so in its data quality section. The check never changes the report.
  - **Statistics (CIPW-19).** Every checked AI report adds a `number_check` event to the run log (`numbers_found`, `flagged_count`, `passed_first_try`, `retried`, `final_status`). `python scripts/number_check_stats.py [log folder]` prints how many reports passed on the first try, how many were written again and how many still have numbers that are not in the data.
- **`--skip-report`** runs the deterministic part with no model call at all.

## Files that cannot be read (edge cases)

A standalone tool is given files nobody has seen. Each case below ends in a message that says what happened and what to do, never in a traceback and never in a wrong result shown as a right one. Files to try: `python -m tests.edge_cases <folder>` (`tests/fixtures/edge_cases/README.md`).

| Case | What Fides does |
|---|---|
| Not a PDF (text, Word, Excel, image), empty, damaged or cut off, password-protected, no pages | `src/inputcheck.py` refuses the file before any work. The result is failed: stage `locate` is `error` with the message, the other stages are `skipped`. The web app answers 415 (not a PDF) or 422 with the same message; the command line prints it and goes on with the next file |
| Very long PDF (`input.max_pages`, 400) or large file (`input.max_mb`, 100) | Refused with the advice to enter the statement pages (then the page limit does not apply) or to send only those pages. The app's own size limit is `api.max_upload_mb`; `input.max_mb` is the command line's |
| No statements found | `locate` is `error`: "no balance sheet or income statement found ... enter the page numbers of the statements by hand" (the web app has fields for the pages) |
| IFRS, bank statements, consolidated statements | Read as far as possible, with the warning `parse: the statements look like IFRS ...` or `bank`; consolidated and individual sets are never mixed (`scope`) |
| Statements in a foreign currency ("v tis. EUR", "(USD)", "€") | Warning `parse: the statements seem to be in EUR, not Czech crowns`; the currency is kept in `statements.metadata.currency`, so the AI report (`amounts_in`, a data quality note), the rule-based assessment and the PDF (with a line in its data quality section) name it instead of "Kč"; ratios are not affected, amounts are not converted. A "€" alone does not count (OCR reads "č." as "€.") |
| Only one statement (a balance sheet without income statement) | The run goes on with a warning; every ratio that needs the missing statement has `flag: missing` and the reason ("revenue not found") |
| Tesseract missing, or without the Czech data | Stage `read` (or `locate`, when the locator found nothing because it could not read scanned pages) is `error` with `Tesseract (the OCR program) was not found ...` or `Tesseract has no data for the language 'ces' ...`; digital PDFs need no OCR and are not affected |
| LLM unavailable, offline, no key, over budget | The rule-based report is shown (`source: "rules"`) with the warning `report: ...`; see the section on the AI report above |

## Batch mode and errors

`python -m src.pipeline folder/ --out outputs/` runs every PDF of the folder, one after the other. A file that cannot be opened is printed as `FAILED <file>: ...` and the batch goes on; a file with a failed stage is written with its errors; the exit code is 1 when any file failed. A run log (JSON lines) is written per run (`docs/settings.md`).

## Adding a stage

1. Write the function in the module of the task (e.g. `src/ratios/engine.py`) and call it from a stage in `src/pipeline.py`; return `"ok"`.
2. Raise `StageFailed("...")` for an expected failure the user can act on; let real bugs raise.
3. If the stage needs another stage's output, add it to `REQUIRES`.
4. Put problems that do not stop the stage into `result.warnings`.
5. Add the stage to `tests/test_pipeline.py` (`test_every_stage_runs_and_is_recorded`) and, when it changes the result, to the integration test (`tests/test_pipeline_report.py`).
