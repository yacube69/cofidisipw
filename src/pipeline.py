"""End-to-end pipeline: PDF → Result (CIPW-40 skeleton, completed in CIPW-24).

    locate → read → parse → company → validate → reread → ratios → bankruptcy → benchmarks → report → check_numbers

Every stage is a function `stage(result, ctx) -> StageStatus`, and every stage is the real module: no stage writes
mock data any more. `report` asks the language model (`src.llm`, through `src/report/generate.py`) and falls back to
the rule-based assessment when there is no model (offline mode, no key) or the model failed; `check_numbers` then
looks every number of the AI report up in the data the model was given.

Settings (OCR, offline mode, paths) come from src/settings.py. Every run writes a JSON-lines log to
settings.paths.logs and fills `Result.audit` with what produced the result (CIPW-45).

A stage that cannot do its job raises StageFailed (expected problem, e.g. no statement pages found) or any other
exception (bug). Both mark the stage "error", and the stages that need its output (REQUIRES) are "skipped" instead
of running on empty data. The CLI exits with 1 when a stage of any file failed.

CLI:
    python -m src.pipeline data/raw/26161516_2025_statement.pdf --out outputs/ [--skip-report] [--mode ocr]
"""

from __future__ import annotations

import argparse
import re
import sys
import time
import traceback
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path

import pymupdf
import pytesseract

from src.extraction.identity import document_icos, has_legal_form
from src.extraction.locate import locate_one_set
from src.extraction.numbers import detect_currency, detect_format, detect_unit
from src.extraction.parallel import pmap
from src.extraction.parser import parse_statements
from src.extraction.reading import read_page
from src.extraction.reread import reread
from src.inputcheck import InputRejected, open_pdf
from src.integrations.ares import Company, lookup, name_differs, plain_name
from src.line_items import load_dictionary
from src.ratios.bankruptcy import compute_bankruptcy
from src.ratios.benchmarks import SOURCE as BENCHMARK_SOURCE
from src.ratios.benchmarks import industry_benchmarks, industry_group, light
from src.ratios.engine import compute_ratios
from src.report import generate
from src.report.fallback import rule_based_report
from src.report.inputs import assessment_input_from_result
from src.report.numbercheck import check_report, run_with_retry
from src.report.rating import rate
from src.report.recommendation import recommend
from src.result import Audit, PipelineOptions, Result, StageRun, StageStatus
from src.runlog import RunLog
from src.settings import ROOT, Settings, get_settings
from src.validation.review import validate_and_review
from src.version import file_version, git_info, package_version, python_version, tesseract_version

FEW_LINES = 5  # fewer lines with a value than the smallest statement prints (a micro balance sheet has 9)
LOW_OCR_CONF = 60  # mean word confidence of the OCR pages below which a scan is hard to read
NOT_READ = {
    "ifrs": "the statements look like IFRS (výkaz o finanční pozici, úplný výsledek). Fides reads the Czech form "
    "of Vyhláška 500/2002 Sb.; IFRS lines are found only where their names match it, so values are missing",
    "bank": "these look like bank statements (Vyhláška 501/2002 Sb.), which Fides does not read; values are "
    "missing or on other lines",
}


NO_STATEMENTS = "no balance sheet or income statement found"  # the web app tells this message by its start
NO_TESSERACT = (
    "Tesseract (the OCR program) was not found, so scanned pages cannot be read. Install Tesseract with the Czech "
    "language data, or set tesseract.cmd (TESSERACT_CMD); a PDF with a text layer needs no OCR"
)
NO_CZECH = (
    "Tesseract has no data for the language '{lang}' ({lang}.traineddata), so scanned pages cannot be read. Install "
    "the Czech language data, or set tesseract.tessdata_prefix (TESSDATA_PREFIX)"
)


class StageFailed(Exception):
    """An expected failure of a stage (no pages found, no text read): reported without a traceback."""


@contextmanager
def _ocr_errors(settings: Settings):
    """A Tesseract that is missing or has no Czech data is said as it is, not as a traceback from the library."""
    try:
        yield
    except pytesseract.TesseractNotFoundError as exc:
        raise StageFailed(NO_TESSERACT) from exc
    except pytesseract.TesseractError as exc:
        text = str(exc).lower()
        if "traineddata" in text or "failed loading language" in text or "error opening data file" in text:
            raise StageFailed(NO_CZECH.format(lang=settings.ocr.lang)) from exc
        raise


@dataclass
class Context:
    pdf_path: Path
    options: PipelineOptions
    doc: pymupdf.Document
    settings: Settings = field(default_factory=get_settings)
    notes: dict[str, str] = field(default_factory=dict)  # stage -> note for a status without an exception
    extra: dict = field(default_factory=dict)
    allow_llm: bool = True  # False when numbers were changed by a person (`recompute`): no silent model call
    keep_report: bool = False  # `recompute` after a confirmation: the AI report stays when its code-made parts hold


Stage = Callable[[Result, Context], StageStatus]


# ------------------------------------------------------------------------------------------------- stages


def stage_locate(result: Result, ctx: Context) -> StageStatus:
    """CIPW-6: find the balance sheet and income statement pages (or take them from the options).

    Group annual reports hold an individual and a consolidated set of statements: only one set is read (the
    `scope` option, individual by default), so their numbers are never mixed."""
    skipped = False  # pages without a text layer that were left unread because Tesseract is missing
    if ctx.options.pages:
        n = ctx.doc.page_count
        outside = sorted({p for pages in ctx.options.pages.values() for p in pages if not 1 <= p <= n})
        if outside:
            raise StageFailed(f"pages {outside} out of range (the PDF has {n} pages)")
        result.pages = ctx.options.pages
    else:
        report: dict = {}
        with _ocr_errors(ctx.settings):
            result.pages, result.consolidation, other = locate_one_set(ctx.doc, ctx.options.scope, report)
        skipped = bool(report.get("tesseract_missing"))
        ctx.notes["locate"] = f"{report.get('locator', '')} locator"
        if result.consolidation != ctx.options.scope and result.consolidation is not None:
            result.warnings.append(
                f"locate: no {ctx.options.scope} statements found, read the {result.consolidation} ones"
            )
        elif any(other.values()):
            pages = sorted({p for ps in other.values() for p in ps})
            rest = "consolidated" if result.consolidation == "individual" else "individual"
            result.warnings.append(f"locate: the PDF also has {rest} statements (pages {pages}), not read")
    if not any(result.pages.values()):
        if skipped:  # the scans could not be read, so nothing was found: entering page numbers cannot help
            raise StageFailed(NO_TESSERACT)
        raise StageFailed(
            f"{NO_STATEMENTS}. The PDF may not hold financial statements, or it is a scan too poor to read. If you "
            "know where they are, enter the page numbers of the statements by hand"
        )
    if not ctx.options.pages and not result.pages.get("balance_sheet"):
        result.warnings.append("locate: no balance sheet found; enter its pages if the PDF has one")
    if not ctx.options.pages and not result.pages.get("income_statement"):
        result.warnings.append(
            "locate: no income statement found (small companies may publish only the balance sheet); enter its "
            "pages if the PDF has one"
        )
    return "ok"


def stage_read(result: Result, ctx: Context) -> StageStatus:
    """CIPW-7: text layer for digital pages, Tesseract OCR for scans."""
    config = ctx.settings.ocr.config()
    if ctx.options.ocr_dpi:
        config = replace(config, dpi=ctx.options.ocr_dpi)
    pages = sorted({p for pages in result.pages.values() for p in pages})
    # pages side by side (CIPW-50): OCR of a scan takes ~15 s a page
    with _ocr_errors(ctx.settings):
        result.page_words = pmap(
            lambda p: read_page(ctx.doc, p, ctx.options.read_mode, config, ctx.pdf_path.name), pages
        )
    empty = [pw.page for pw in result.page_words if not pw.words]
    if empty:
        hint = " (read mode 'text' on a scan? use --mode auto or ocr)" if ctx.options.read_mode == "text" else ""
        if len(empty) == len(result.page_words):
            raise StageFailed(f"no text on pages {empty}{hint}")
        result.warnings.append(f"read: no text on pages {empty}{hint}")
    return "ok"


def stage_parse(result: Result, ctx: Context) -> StageStatus:
    """CIPW-32: rule-based parser, words with positions -> FinancialStatements."""
    result.statements = parse_statements(result.page_words, result.pages)
    meta = result.statements.metadata
    meta.source_file = ctx.pdf_path.name
    parts = ctx.pdf_path.stem.split("_")  # ICO_year_type.pdf; the IČO of the name is the company stage's last resort
    currency = detect_currency("\n".join(pw.text for pw in result.page_words))
    if currency:
        meta.currency = currency  # the report names it instead of "Kč" (inputs, fallback, PDF)
        result.warnings.append(
            f"parse: the statements seem to be in {currency}, not Czech crowns: the amounts are shown as CZK but are "
            f"in {currency} (ratios are not affected); do not compare them with Czech companies in CZK"
        )
    if detect_unit("\n".join(pw.text for pw in result.page_words)) is None:
        result.warnings.append("parse: unit not printed on the statement pages, assumed tis. Kč")
    if meta.period_end is None and len(parts) > 1 and re.fullmatch(r"(19|20)\d{2}", parts[1]):
        year = int(parts[1])
        meta.period_end, meta.prior_period_end = date(year, 12, 31), date(year - 1, 12, 31)
        result.warnings.append(f"parse: balance sheet date not found, assumed 31.12.{year} from the file name")
    result.warnings.extend(f"parse: {note}" for note in _few_values(result))
    return "ok"


def _few_values(result: Result) -> list[str]:
    """Why a statement gave few or no values: a format Fides does not read, a scan too poor to read, or pages
    that are not the statements. Said once, so the user does not take an empty result for a clean one."""
    form = detect_format("\n".join(pw.text for pw in result.page_words))
    if form:
        return [NOT_READ[form]]
    confs = [w.conf for pw in result.page_words if pw.source == "ocr" for w in pw.words
             if w.conf is not None and w.conf >= 0]  # fmt: skip
    if confs and sum(confs) / len(confs) < LOW_OCR_CONF:
        return [f"the scan is hard to read (mean OCR confidence {sum(confs) / len(confs):.0f} %): values may be "
                "missing or misread"]  # fmt: skip
    st = result.statements
    lines = sum(any(v.value is not None for v in item.values()) for s in (st.balance_sheet, st.income_statement)
                for item in s.values())  # fmt: skip
    if lines < FEW_LINES:
        pages = sorted({p for ps in result.pages.values() for p in ps})
        return [f"only {lines} lines found on pages {pages}; if these are not the statements, enter the pages"]
    return []


def stage_company(result: Result, ctx: Context) -> StageStatus:
    """CIPW-44: name, legal form, address, industry (CZ-NACE) and size of the company from ARES by its IČO, and a
    warning when ARES does not know the IČO or names another company than the statement (a misread IČO).

    The IČO is the one the statement pages print (CIPW-73); else one printed elsewhere in the PDF that ARES confirms
    (`_ico_elsewhere`, CIPW-75); else, last, the 8 digits the file name starts with (`26161516_2025_statement.pdf`,
    the files of our dataset). The note says where it came from when not from the statement."""
    meta = result.statements.metadata
    source, found = "", None
    if not meta.ico and ctx.doc is not None:
        try:
            found = _ico_elsewhere(result, ctx)
        except Exception as exc:  # the search is a help: a failure leaves the file name
            result.warnings.append(f"company: the rest of the PDF could not be searched for the IČO ({exc})")
        if found:
            meta.ico = found.ico
            source = f"IČO from page {found.page} of the PDF (ARES' name for it is on the statement pages); "
    named = _file_name_ico(ctx.pdf_path)
    if not meta.ico and named:
        meta.ico, source = named, "IČO from the file name; "
    if not meta.ico:
        ctx.notes["company"] = "no IČO on the statement, elsewhere in the PDF or in the file name"
        return "skipped"
    result.company, note = (found.company, found.note) if found else lookup(meta.ico, ctx.settings)
    ctx.notes["company"] = source + note
    result.warnings.extend(company_warnings(result, note))
    return "ok"


def company_warnings(result: Result, note: str) -> list[str]:
    """What the user must know about the company of the result: ARES does not know its IČO, or names another
    company than the statement (a misread IČO). The IČO entered by hand gets the same (`corrections.enter_ico`)."""
    meta = result.statements.metadata
    if result.company is None and ("check digit" in note or "not in ARES" in note):
        return [f"company: {note}; enter the right IČO"]
    if result.company is not None and name_differs(meta.company_name, result.company.name):
        return [
            f"company: the statement names {meta.company_name!r}, ARES {result.company.name!r} for IČO {meta.ico}; "
            "check the IČO"
        ]
    return []


def _file_name_ico(path: Path) -> str | None:
    first = path.stem.split("_")[0]
    return first if first.isdigit() and len(first) == 8 else None


@dataclass
class _Found:
    ico: str
    page: int
    company: Company
    note: str
    name: str  # without legal form and punctuation (`plain_name`)


def _ico_elsewhere(result: Result, ctx: Context) -> _Found | None:
    """CIPW-75: the IČO of an annual report whose statement pages do not print it (audited statements in their own
    layout), from the rest of the PDF. Such a report prints many IČOs: of the parent, the subsidiaries, the auditor,
    ministries. One counts only when ARES gives it a company name (with its legal form) that the statement pages
    print, and only when one such name is left: a name inside a longer one is the parent of the group ("ČEZ" in
    "ČEZ Distribuce"). Searched in the text layer only; the pages of a scan are not read again."""
    texts = [page.get_text() for page in ctx.doc]
    statement = [pw.text for pw in result.page_words] + [result.statements.metadata.company_name or ""]
    printed = f" {plain_name(' '.join(statement))} "
    confirmed: list[_Found] = []
    for ico, page in document_icos(texts):
        company, note = lookup(ico, ctx.settings)
        if note.startswith(("ARES not reachable", "ARES answered HTTP")):
            break  # no more waiting for an ARES that does not answer
        name = plain_name(company.name) if company and has_legal_form(company.name) else ""
        if len(name) >= 3 and f" {name} " in printed:
            confirmed.append(_Found(ico, page, company, note, name))  # type: ignore[arg-type]
    own = [c for c in confirmed if not any(c.name != o.name and f" {c.name} " in f" {o.name} " for o in confirmed)]
    return own[0] if len(own) == 1 else None


def stage_validate(result: Result, ctx: Context) -> StageStatus:
    """CIPW-10: accounting identity checks, plausibility and OCR-quality warnings; the checks restore lost minus
    signs and decide which values need review (src/validation/review.py)."""
    result.validation, notes = validate_and_review(result.statements)
    result.warnings.extend(f"validate: {note}" for note in notes)
    return "ok"


def stage_reread(result: Result, ctx: Context) -> StageStatus:
    """CIPW-11: read the cells the checks doubt again at higher resolution; take readings the checks support."""
    if not ctx.settings.reread.enabled:
        ctx.notes["reread"] = "disabled in the settings"
        return "skipped"
    result.reread = reread(ctx.doc, result.statements, result.validation, ctx.settings.reread.dpi)
    if not result.reread.cells:
        ctx.notes["reread"] = "nothing to re-read"
        return "skipped"
    result.validation, notes = validate_and_review(result.statements)
    result.warnings.extend(f"reread: {c.key} {c.period}: {c.old_text!r} read again as {c.new_text!r}"
                           for c in result.reread.changes)  # fmt: skip
    result.warnings.extend(f"validate: {note}" for note in notes)
    r = result.reread
    ctx.notes["reread"] = f"{r.cells} cells, {len(r.changes)} corrected, failing {r.failed_before}→{r.failed_after}"
    return "ok"


def stage_ratios(result: Result, ctx: Context) -> StageStatus:
    """CIPW-12: ratios for both years; values in failed checks or to review are flagged unreliable."""
    result.ratios = compute_ratios(result.statements, result.validation)
    return "ok"


def stage_bankruptcy(result: Result, ctx: Context) -> StageStatus:
    """CIPW-13: IN05 and Altman Z' for both years, on the ratio engine's definitions."""
    result.bankruptcy = compute_bankruptcy(result.statements, result.validation)
    return "ok"


def stage_benchmarks(result: Result, ctx: Context) -> StageStatus:
    """CIPW-14: a traffic light for every ratio (temporary project limits) and the MPO values of the company's
    industry for reference (src/ratios/benchmarks.py)."""
    result.benchmarks = {
        "mock": False,
        "industry_group": industry_group(result.company),
        "industry_benchmarks": industry_benchmarks(result.company),
        "nace": result.company.nace if result.company else None,
        "nace_2008": result.company.nace_2008 if result.company else None,
        "source": BENCHMARK_SOURCE,
        "ratios": {
            r.key: {
                "value": r.current.value,
                "light": light(r.key, r.current.value, r.current.flag),
                "prior_value": r.prior.value,
                "prior_light": light(r.key, r.prior.value, r.prior.flag),
            }
            for r in result.ratios.ratios
        },
    }
    return "ok"


def _rules_report(result: Result, ctx: Context, note: str) -> StageStatus:
    result.report = rule_based_report(result, ctx.settings.report.language, ctx.settings.report.rating)
    if result.audit is not None:  # no model wrote this report: the audit must not name one
        result.audit.model, result.audit.prompt_version = None, None
    ctx.notes["report"] = note
    return "ok"


_CONFIRMED_NOTE = {
    False: "Values were confirmed by a person after this report was written; what it says about values flagged for "
    "review may be out of date.",
    True: "Po sepsání této zprávy osoba potvrdila hodnoty; co zpráva uvádí o hodnotách označených ke kontrole, "
    "již nemusí platit.",
}


def _kept_report(result: Result, ctx: Context) -> StageStatus | None:
    """A value was confirmed, not changed: the AI report is still true. It stays when the parts the code makes from
    the numbers (the rating, the level of the recommendation) are what they were; the recommendation is made again.
    None when it cannot stay: the report is rule-based already, or confirming changed a flag and with it the rating."""
    report = result.report
    if report is None or report.get("source") == "rules":
        return None
    settings = ctx.settings
    data = assessment_input_from_result(result)
    decision = rate(data, settings.report.rating, "en")
    recommendation = recommend(data, decision, settings.report.recommendation, report.get("language") or "en")
    if (report.get("rating") or {}).get("value") != decision.value:
        return None
    if ((report.get("recommendation") or {}).get("level")) != recommendation.level:
        return None
    report["recommendation"] = recommendation.model_dump(mode="json")
    # the flags of the values may have changed since the model wrote its note and its sentences about them
    note, line = report.get("data_quality_note") or "", _CONFIRMED_NOTE[report.get("language") == "cs"]
    if line not in note:
        report["data_quality_note"] = f"{note} {line}".strip()
    ctx.notes["report"] = "value confirmed, numbers unchanged: the AI report stays"
    return "ok"


def _use(result: Result, run: generate.ReportRun) -> None:
    usage = result.llm_usage
    usage.input_tokens += run.input_tokens
    usage.output_tokens += run.output_tokens
    usage.cost_usd = round(usage.cost_usd + run.cost_usd, 6)


def stage_report(result: Result, ctx: Context) -> StageStatus:
    """CIPW-16, CIPW-24: the assessment. The language model writes it from the numbers (English, translated into the
    language of the settings, as the reviewed reports are); the rating and the recommendation are the code's.
    Without a model (offline mode, no key), after a change of numbers by a person, or when the model failed, the
    rule-based assessment (src/report/fallback.py, `source: "rules"`) stands in, and the result says why."""
    if ctx.options.skip_report:
        return "skipped"
    settings = ctx.settings
    if settings.offline:
        return _rules_report(result, ctx, "offline mode: no LLM call, rule-based assessment")
    if not settings.llm_enabled:
        return _rules_report(result, ctx, "no AI model connected (no API key): rule-based assessment")
    if not ctx.allow_llm:
        if ctx.keep_report and (kept := _kept_report(result, ctx)):
            return kept
        return _rules_report(result, ctx, "numbers changed by a person: rule-based assessment, not a new model call")

    language, report_settings = settings.report.language, settings.report
    data = assessment_input_from_result(result)
    common = {"settings": settings, "recommendation_config": report_settings.recommendation}
    spent = 0.0  # what the report has cost so far: the cost cap is the one of the whole report, retry included

    def write(note: str | None) -> generate.ReportRun:
        nonlocal spent
        ask = generate.default_ask(settings, spent=spent) if spent else generate.default_ask(settings)
        made = generate.generate_report(
            data,
            file=result.file,
            language="en",
            worsening_pct=report_settings.worsening_pct,
            rating_config=report_settings.rating,
            ask=ask,
            **({"feedback": note} if note else {}),
            **common,
        )
        _use(result, made)
        spent += made.cost_usd
        return made

    # CIPW-17: numbers that are not in the data: the report is written once more, with a note naming them
    attempts = run_with_retry(write, lambda made: check_report(made.report, data, [report_settings.worsening_pct]))
    run = attempts.run
    kept_first = run is attempts.first_run
    ctx.extra["number_attempts"] = {  # `stage_check_numbers` records it in `number_check` and warns
        "first_try_ok": attempts.first_try_ok,
        "retried": attempts.retried,
        "first_unverified": attempts.first_unverified,
        "kept": "first" if kept_first else "second",
    }
    if attempts.retried and not kept_first:  # what the first call said about itself is not lost with its report
        run.warnings[:0] = [f"first report: {w}" for w in attempts.first_run.warnings]
    models = [run.model]
    if run.ok and language != "en":
        english = run
        translated = generate.translate_report(
            english, data, language=language, ask=generate.default_ask(settings, spent=spent), **common
        )
        _use(result, translated)
        models.append(translated.model)
        if translated.ok:
            translated.warnings[:0] = english.warnings  # the warnings of the English call are not lost
            run = translated
        else:  # the paid English report is shown, with the reason why it is not in the language of the settings
            english.warnings.append(
                f"the translation into {language} failed ({translated.error}); the English report is shown"
            )
            english.warnings.extend(translated.warnings)
    if not run.ok or run.report is None:
        result.warnings.append(f"report: the AI report failed ({run.error}); rule-based assessment shown instead")
        return _rules_report(result, ctx, f"the AI report failed: {run.error}")
    result.report = {"mock": False, **run.report.model_dump(mode="json")}
    result.warnings.extend(f"report: {w}" for w in run.warnings)
    if result.audit is not None:  # the model that answered and the prompts that were used, not the setting
        result.audit.model = " + ".join(dict.fromkeys(m for m in models if m))
        result.audit.prompt_version = run.prompt_version  # "<report prompt>+<translation prompt>" with a translation
    usage = result.llm_usage
    answered = result.audit.model if result.audit else settings.llm.model
    ctx.notes["report"] = f"{answered}, {usage.input_tokens}/{usage.output_tokens} tokens"
    return "ok"


def stage_check_numbers(result: Result, ctx: Context) -> StageStatus:
    """CIPW-17: every number of the AI report must be in the data the model was given, and a company name with a
    legal form must be the statement's (CIPW-72; src/report/numbercheck.py).
    A rule-based report takes its numbers from the data itself. The report was written again once when the first
    one had numbers that are not in the data (`stage_report`); what is still wrong is flagged here, with the place
    of every number in its text for the app (CIPW-18), and `status` says "contains_unverified_numbers"."""
    before = result.number_check  # the check of the report shown so far: None in a first run, set after a recompute
    result.number_check = None  # never the check of another report: after a correction the report may be a new one
    if ctx.options.skip_report or result.report is None:
        return "skipped"
    if result.report.get("source") == "rules":
        ctx.notes["check_numbers"] = "rule-based report: its numbers are the data's own"
        return "skipped"
    check = check_report(result.report, assessment_input_from_result(result), [ctx.settings.report.worsening_pct])
    attempts = ctx.extra.get("number_attempts")
    if attempts is None and before:  # a recompute makes no model call: an AI report that stays keeps its retry record
        attempts = {
            "first_try_ok": before.get("passed_first_try"),
            "retried": before.get("retried"),
            "first_unverified": before.get("first_unverified"),
            "kept": before.get("retry_kept"),
        }
    attempts = attempts or {}
    check["passed_first_try"] = attempts.get("first_try_ok")
    check["retried"] = bool(attempts.get("retried"))
    check["first_unverified"] = attempts.get("first_unverified") or []
    check["retry_kept"] = attempts.get("kept") if check["retried"] else None  # "first" or "second"
    result.number_check = check
    if check["retried"]:  # a "check_numbers: " warning: `recompute` removes it and this stage writes it again
        first_kept = check["retry_kept"] == "first"
        shown = "the first is shown, the second was no better" if first_kept else "the second is shown"
        result.warnings.append(
            f"check_numbers: not in the data ({', '.join(check['first_unverified'])}); "
            f"the report was written again once, {shown}"
        )
    unverified = check["unverified"]
    if unverified:
        result.warnings.append(f"check_numbers: not in the data: {', '.join(unverified)}")
    if check.get("names"):  # CIPW-72
        result.warnings.append(f"check_numbers: not the company of the statement: {', '.join(check['names'])}")
    ctx.notes["check_numbers"] = f"{check['numbers_found']} numbers, {len(unverified)} not in the data" + (
        f", {len(check['names'])} wrong company name" if check.get("names") else ""
    )
    return "ok"


STAGES: list[tuple[str, Stage]] = [
    ("locate", stage_locate),
    ("read", stage_read),
    ("parse", stage_parse),
    ("company", stage_company),
    ("validate", stage_validate),
    ("reread", stage_reread),
    ("ratios", stage_ratios),
    ("bankruptcy", stage_bankruptcy),
    ("benchmarks", stage_benchmarks),
    ("report", stage_report),
    ("check_numbers", stage_check_numbers),
]

# stages whose output a stage needs: if one of them failed (or was skipped for that reason), the stage is skipped
REQUIRES: dict[str, list[str]] = {
    "read": ["locate"],
    "parse": ["read"],
    "company": ["parse"],
    "validate": ["parse"],
    "reread": ["validate"],
    "ratios": ["validate"],
    "bankruptcy": ["ratios"],
    "benchmarks": ["ratios"],
    "report": ["ratios", "bankruptcy", "benchmarks"],
    "check_numbers": ["report"],
}


def _audit(run_id: str, settings: Settings, started: datetime, log: RunLog) -> Audit:
    dictionary = load_dictionary()
    git = git_info()
    return Audit(
        run_id=run_id,
        tool_version=package_version(),
        git_commit=git["commit"],  # type: ignore[arg-type]
        git_describe=git["describe"],  # type: ignore[arg-type]
        git_dirty=git["dirty"],  # type: ignore[arg-type]
        settings_hash=settings.hash(),
        settings=settings.result_settings(),
        dictionary_version=f"v{dictionary.version} {file_version(settings.paths.dictionary)}",
        offline=settings.offline,
        ocr_config=settings.ocr.config().describe(),
        tesseract_version=tesseract_version(),
        python_version=python_version(),
        started_at=started,
        log_file=_relative(log.path),
    )


def _relative(path: Path | None) -> str | None:
    if path is None:
        return None
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()


def _run_stage(name: str, stage: Stage, result: Result, ctx: Context, unavailable: set[str]) -> StageRun:
    """Run one stage, or skip it when a stage it needs is unavailable; an exception becomes an `error` status."""
    start = time.perf_counter()
    missing = [dep for dep in REQUIRES.get(name, []) if dep in unavailable]
    if missing:
        status, note = "skipped", f"needs {', '.join(missing)}"
    else:
        try:
            status, note = stage(result, ctx), ctx.notes.get(name)
        except StageFailed as exc:
            status, note = "error", str(exc)
            result.errors.append(f"{name}: {note}")
        except Exception as exc:  # one failing stage must not hide what the others produced
            status, note = "error", f"{type(exc).__name__}: {exc}"
            result.errors.append(f"{name}: {note}")
            result.errors.append(traceback.format_exc(limit=3))
    if status == "error" or missing:
        unavailable.add(name)
    return StageRun(stage=name, status=status, seconds=round(time.perf_counter() - start, 3), note=note)


# the stages that work on the numbers only: run again after a value is confirmed or corrected by hand (CIPW-42)
RECOMPUTED = ["validate", "ratios", "bankruptcy", "benchmarks", "report", "check_numbers"]


def recompute(result: Result, settings: Settings | None = None, keep_report: bool = False) -> Result:
    """Run the stages after the reading again on the result's numbers, in place: checks, ratios, bankruptcy models,
    traffic lights and the assessment. Reading, OCR and the re-read are not run, so they never overwrite a value a
    person set; the PDF is not needed. The notes of the checks are replaced by the new ones. The model is never
    called: the report is the rule-based one, unless `keep_report` (a value was confirmed, no amount changed) and
    the AI report still holds (`_kept_report`). The number check and the audit always describe the report shown."""
    settings = settings or get_settings()
    ctx = Context(
        pdf_path=Path(result.file),
        options=result.options,
        doc=None,  # type: ignore[arg-type]
        settings=settings,
        allow_llm=False,
        keep_report=keep_report,
    )
    before = {s.stage: s for s in result.stages}
    unavailable = {s.stage for s in result.stages if s.stage not in RECOMPUTED and s.status in ("error", "skipped")}
    unavailable -= {"company", "reread"}  # optional: the numbers do not need them
    result.warnings = [w for w in result.warnings if not w.startswith(("validate: ", "check_numbers: "))]
    result.errors = [e for e in result.errors if not any(e.startswith(f"{name}: ") for name in RECOMPUTED)]
    runs = {name: _run_stage(name, stage, result, ctx, unavailable) for name, stage in STAGES if name in RECOMPUTED}
    result.stages = [runs.get(s.stage, s) for s in result.stages] + [r for n, r in runs.items() if n not in before]
    return result


def _rejected(result: Result, message: str, log: RunLog) -> Result:
    """The result of a file that could not be opened: the first stage says why, the others are skipped."""
    result.errors.append(f"locate: {message}")
    result.stages = [StageRun(stage="locate", status="error", seconds=0.0, note=message)] + [
        StageRun(stage=name, status="skipped", seconds=0.0, note="needs locate") for name, _ in STAGES[1:]
    ]
    result.audit.finished_at = datetime.now().astimezone()
    log.event("run_end", seconds=0.0, failed=True, pages={}, values=0, checks_failed=0, errors=[message],
              warnings=[], model=None)  # fmt: skip
    return result


def run_pipeline(pdf_path: str | Path, options: PipelineOptions | None = None, user: str | None = None) -> Result:
    pdf_path = Path(pdf_path)
    options = options or PipelineOptions()
    settings = get_settings()
    run_id = uuid.uuid4().hex[:12]
    log = RunLog(run_id, pdf_path.name, settings.paths.logs if settings.log_runs else None)
    result = Result(file=pdf_path.name, options=options)
    result.audit = _audit(run_id, settings, datetime.now().astimezone(), log)
    result.audit.user = user  # who analysed the file (CIPW-62); None without sign-in
    log.event("run_start", file=pdf_path.name, options=options.model_dump(mode="json"),
              audit=result.audit.model_dump(mode="json", exclude={"corrections"}))  # fmt: skip
    unavailable: set[str] = set()  # stages that failed or were skipped because an input was missing
    try:
        doc = open_pdf(pdf_path, settings, pages_given=bool(options.pages))
    except InputRejected as exc:  # not a PDF, damaged, password, too long: a failed result with the reason
        return _rejected(result, str(exc), log)
    with doc:
        ctx = Context(pdf_path=pdf_path, options=options, doc=doc, settings=settings)
        for name, stage in STAGES:
            run = _run_stage(name, stage, result, ctx, unavailable)
            result.stages.append(run)
            log.event("stage", **run.model_dump())

    result.audit.finished_at = datetime.now().astimezone()
    if (check := result.number_check) is not None:  # the statistics of CIPW-19: scripts/number_check_stats.py
        log.event(
            "number_check",
            file=pdf_path.name,
            numbers_found=check["numbers_found"],
            flagged_count=len(check["flagged"]),
            passed_first_try=check.get("passed_first_try"),
            retried=check.get("retried"),
            final_status=check["status"],
        )
    checks = result.validation.checks if result.validation else []
    log.event(
        "run_end",
        seconds=round((result.audit.finished_at - result.audit.started_at).total_seconds(), 3),
        failed=result.failed,
        pages=result.pages,
        values=sum(
            len(i.values())
            for st in (result.statements.balance_sheet, result.statements.income_statement)
            for i in st.values()
        ),
        checks_failed=sum(not c.passed and c.severity == "error" for c in checks),
        errors=[e.splitlines()[0] for e in result.errors],
        warnings=result.warnings,
        model=result.audit.model,
    )
    return result


def write_result(result: Result, out_dir: str | Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{Path(result.file).stem}.result.json"
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.pipeline", description="Fides: PDF statement → result.json")
    parser.add_argument("pdf", nargs="+", type=Path, help="PDF file(s) or folder(s)")
    parser.add_argument("--out", type=Path, default=None, help="Output folder (default: settings.paths.outputs)")
    parser.add_argument("--mode", choices=["auto", "text", "ocr"], default="auto", help="Reading mode")
    parser.add_argument("--dpi", type=int, default=None, help="OCR resolution (default: settings.ocr.dpi)")
    parser.add_argument("--skip-report", action="store_true", help="No LLM call (deterministic part only)")
    parser.add_argument(
        "--scope", choices=["individual", "consolidated"], default="individual", help="Statements to read"
    )
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1250; never crash on output
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    files: list[Path] = []
    for p in args.pdf:
        files.extend(sorted(p.glob("*.pdf")) if p.is_dir() else [p])
    if not files:
        print("No PDF files found.", file=sys.stderr)
        return 2

    options = PipelineOptions(read_mode=args.mode, ocr_dpi=args.dpi, skip_report=args.skip_report, scope=args.scope)
    failed = 0
    for pdf in files:
        try:
            result = run_pipeline(pdf, options)
        except Exception as exc:  # batch mode: log and continue
            failed += 1
            print(f"FAILED {pdf.name}: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        path = write_result(result, args.out or get_settings().paths.outputs)
        stages = " ".join(f"{s.stage}:{s.status}" for s in result.stages)
        if result.failed:
            failed += 1
        flag = "FAILED" if result.failed else "with warnings" if result.warnings else "ok"
        print(f"{pdf.name} -> {path} ({flag}) [{stages}]", flush=True)
        for msg in result.errors[:1] + result.warnings:
            print(f"  {msg.splitlines()[0]}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
