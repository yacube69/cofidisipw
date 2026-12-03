# Settings, run log and audit trail (CIPW-45)

Every result can be reproduced and explained: it records which code, settings, line dictionary, OCR, prompt and model produced it.

## Settings: one place

`src/settings.py` loads one `Settings` object. Use it instead of reading files or environment variables yourself:

```python
from src.settings import get_settings

settings = get_settings()
settings.paths.raw              # data/raw as an absolute path
settings.ocr.config()           # OcrConfig of the reading stage
settings.offline, settings.llm_enabled
```

Where a value comes from, highest first:

| Source | Example | For |
| --- | --- | --- |
| environment variable, `FIDES_` prefix, `__` for nesting | `FIDES_OFFLINE=true`, `FIDES_OCR__DPI=400` | a single run, Docker, CI |
| the same names in `.env` | `FIDES_LLM__MAX_COST_USD=0.2` | your computer |
| the familiar names, environment or `.env` | `MISTRAL_API_KEY`, `MISTRAL_MODEL`, `LLM_PRICE_IN_PER_MTOK`, `LLM_PRICE_OUT_PER_MTOK`, `TESSERACT_CMD`, `TESSDATA_PREFIX` | secrets and per-computer paths |
| `config/fides.yaml` (committed) | `ocr.dpi: 300` | the team's shared configuration |
| defaults in `src/settings.py` | | |

| Setting | Default | |
| --- | --- | --- |
| `offline` | false | no call to the internet: no LLM (the assessment is the rule-based one) and no ARES lookup; everything else runs; needs no API key |
| `log_runs` | true | JSON-lines log of every run in `paths.logs` |
| `paths.*` | `data/raw`, `data/ground_truth`, `data/fixtures`, `outputs`, `outputs/logs`, `config/line_items.yaml`, `prompts` | relative to the repository root (`/workspace` in the image) |
| `ocr.*` | dpi 300, psm 6, adaptive 31/15, shading removal, deskew, line removal, grey second pass, `tessdata: models/tessdata` | compared in CIPW-25, see `docs/ocr.md`; the model folder is set through `TESSDATA_PREFIX` |
| `reread.enabled`, `reread.dpi` | true, 400 | re-read of the cells the checks doubt (CIPW-11, `docs/validation.md`); needs the `eng` Tesseract data |
| `performance.ocr_workers`, `performance.tesseract_threads`, `performance.light_locator` | 0 (one per core), 1, true | pages read side by side and the light page locator (CIPW-50, `docs/ocr.md`) |
| `tesseract.cmd`, `tesseract.tessdata_prefix` | – | set `TESSERACT_CMD`, `TESSDATA_PREFIX` in `.env` |
| `llm.provider`, `llm.model` | mistral, mistral-medium-3.5 | the language model of the AI report (`docs/llm.md`) |
| `llm.url` | `https://api.mistral.ai/v1` | Mistral's API, or the `/v1` address of a Mistral model on an own server (which may need no key) |
| `llm.timeout`, `llm.max_retries`, `llm.timeout_retries` | 120 s, 4, 1 | per answer; retries when the service is busy (429, 503); the same question once more when no answer came in time (CIPW-72) |
| `llm.price_in_per_mtok`, `llm.price_out_per_mtok` | 0, 0 | USD per million tokens for `Result.llm_usage.cost_usd`; 0 = not counted |
| `llm.max_cost_usd` | 0.50 | upper limit for one AI report, its retry (CIPW-17) and translation included (CIPW-16) |
| `llm.api_key` | – | `MISTRAL_API_KEY` only; a key in `config/fides.yaml` is refused |
| `report.*` | `cs`, 20 %, partial rating on | language (`cs`, `en`) of the PDF labels and the AI report, risk threshold, rating rules and the recommendation per rating of the AI report (CIPW-16, `docs/assessment.md`); `primary`, `accent`, `logo`: Cofidis' colours and logo of the PDF (CIPW-43, `docs/report.md`) |
| `input.max_pages`, `input.max_mb` | 400, 100 | the longest PDF the page locator searches (longer: enter the pages) and the largest file the command line reads; the app uses `api.max_upload_mb` instead |
| `api.max_upload_mb`, `api.max_results` | 60, 20 | web app API; `max_results` results are also kept in memory, the rest is read from storage |
| `auth.mode` | none | sign-in: `none` (one computer) or `local` (accounts kept by Fides), `docs/users.md` |
| `auth.idle_minutes`, `auth.max_hours` | 120, 12 | a session ends after this long without a request, and after this long in any case |
| `auth.max_failures`, `auth.block_minutes` | 5, 15 | wrong passwords for one name before its sign-in is blocked, and for how long |
| `auth.secure_cookie` | auto | `Secure` flag of the session cookie: auto (when the request came over HTTPS), always, never |
| `auth.admin_name` | admin | the one admin account, created at the first start |
| `auth.admin_password` | – | `FIDES_AUTH__ADMIN_PASSWORD` only, applied at every start; without it a generated password is written to `admin-password.txt` next to the database |
| `storage.path` | `outputs/fides.db` | results, PDFs, corrections, users and sessions (SQLite) |
| `storage.keep_days` | null | results older than this are deleted at start and after each analysis; null keeps them |
| `storage.visibility` | team | `team`: every signed-in user sees every stored result; `own`: only their own (admins see all) |
| `ares.enabled`, `ares.url`, `ares.timeout`, `ares.cache` | true, the public ARES REST API, 5 s, `outputs/cache/ares` | company data by IČO (CIPW-44, `docs/ares.md`); off: saved answers and the dataset snapshot only |

The API key never appears in `Settings.public()`, the settings hash, a result or a log.

**Offline mode:** `FIDES_OFFLINE=true` (or `offline: true` in the YAML). No LLM is called: the assessment is built by fixed rules (`src/report/fallback.py`, `docs/report.md`), with the note "offline mode: no LLM call, rule-based assessment". The number check is skipped, as the rule-based text has only the data's own numbers. `Result.audit.offline` is true and the result is complete. Without an API key the same happens, with the note "no AI model connected (no API key)". ARES is not asked either: the company comes from a saved answer or the dataset snapshot (`docs/ares.md`). `python scripts/hello_llm.py` reports offline mode instead of failing.

## Run log

Every pipeline run writes `outputs/logs/<time>_<file>_<run id>.jsonl` (switch off with `log_runs: false`). One JSON object per line:

```json
{"ts": "2026-10-21T20:57:44.786+02:00", "run_id": "6e0904db82e9", "event": "run_start", "file": "…", "options": {…}, "audit": {…}}
{"ts": "…", "run_id": "6e0904db82e9", "event": "stage", "stage": "read", "status": "ok", "seconds": 0.013, "note": null}
{"ts": "…", "run_id": "6e0904db82e9", "event": "number_check", "file": "…", "numbers_found": 31, "flagged_count": 0, "passed_first_try": true, "retried": false, "final_status": "ok"}
{"ts": "…", "run_id": "6e0904db82e9", "event": "run_end", "seconds": 0.37, "failed": false, "pages": {…}, "values": 47, "checks_failed": 0, "errors": [], "warnings": [], "model": null}
```

The `number_check` event (CIPW-17) is written for every AI report, not for a rule-based one. `python scripts/number_check_stats.py [log folder]` counts them: how many reports passed the number check on the first try, how many were written again, how many still have numbers that are not in the data (CIPW-19).

Read it with `src.runlog.read_log(path)` or `pandas.read_json(path, lines=True)`. In Docker, `docker compose` mounts `outputs/`, so the logs stay on the host. Tests write their logs to the temp folder.

## Audit block

`Result.audit` (`src/result.py`), filled by every run:

| Field | |
| --- | --- |
| `run_id` | the same id as in the run log |
| `tool_version`, `git_commit`, `git_describe`, `git_dirty` | the code: version from `pyproject.toml`, commit from git (in the image from the build argument `GIT_COMMIT`, set by CI) |
| `settings_hash`, `settings` | fingerprint and values of the settings that change a result: OCR, LLM, offline. Paths and the Tesseract location are left out, so the same configuration gives the same hash on every computer |
| `dictionary_version` | `v<version> <content hash>` of `config/line_items.yaml` |
| `prompt_version`, `model` | content hash of `prompts/assessment_v10.md` and the model, only when an LLM wrote the report; `null` for mock data, rule-based and skipped reports, and offline mode |
| `offline`, `ocr_config`, `tesseract_version`, `python_version` | |
| `started_at`, `finished_at` | |
| `log_file` | the run log, relative to the repository root |
| `corrections` | values confirmed or corrected by hand in the app (key, period, old, new, by, at, reason: `confirmed` or `corrected`), CIPW-42 (`docs/app.md`) |

The web app shows it under **About this result** in the header, together with the status and time of every step.
