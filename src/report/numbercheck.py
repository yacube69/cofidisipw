"""Number check of an AI report (CIPW-17): every number the model wrote must be in the data it was given.

The model reads the assessment input (`src/report/inputs.py`) and writes sentences with numbers in them. A number
that is in no field of the input is a number the model made up or miscalculated, and an analyst must not trust it.
This check runs after the report, with no model: it reads the numbers of the report's text (not of the rating
criteria, which the code writes) and looks each one up among the numbers of the input.

What a number is compared with depends on how the report prints it (a number is never compared with every number
of the input at every scale, which let invented figures through):

* an amount (a scale word or a currency after it: "58.2 million", "29,46 mld. Kč", "524 000 Kč"): the amounts of
  the key figures, in the scale the word says (full, thousand, million, billion);
* a percentage ("7.2 %"): the percentages of the input (ratios in %, changes in %, benchmarks in percent, the
  probabilities of the models) and nothing else;
* any other number: the other numbers of the input as printed (ratios, scores, thresholds and the digits of its
  texts), with the decimals the report prints (`0.55` matches 0.5468).

Whole numbers from 0 to 60 without a % sign, a scale word or a currency (counts, days, "3 of 4 checks") and the
years around the period are always allowed. The sign counts: a loss is not a profit (see `_sign_ok` for what is
checked and what is not). The check says what it found; it never changes the report.

`check_numbers` returns `numbers_found`, `unverified` (the numbers as printed, each once) and `passed`: the app and the
tests read these. `check_report` returns the same and adds `flagged` (every place of a number that is not in the data:
the field of the report, the number as printed, its position in the text of the field and the words around it, for
the highlighting in the app, CIPW-18) and `status` ("ok" or "contains_unverified_numbers").

`run_with_retry` is the second half of CIPW-17: when numbers are flagged, the report is written once more, with a note
(`retry_note`) naming them; the better of the two reports stays. The pipeline (`stage_report`) calls it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from src.report.generate import _NUMBER

# CZK amounts: in full, in thousands, in millions, in billions (`tables.amount`; Czech `tis.`, `mil.`, `mld.`)
_SCALE_WORDS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"\s*(?:billions?|miliard\w*|mld\b\.?)", re.I), 1e9),
    (re.compile(r"\s*(?:millions?|milion\w*|mln\b\.?|mil\b\.?)", re.I), 1e6),
    (re.compile(r"\s*(?:thousands?|tis[ií]c\w*|tis\b\.?)", re.I), 1e3),
]
_CURRENCY = re.compile(r"\s*(?:CZK|Kč|Kc|korun\w*)", re.I)
_PERCENT = re.compile(r"\s*(?:%|per ?cent|procent\w*)", re.I)
STATUS_OK = "ok"
STATUS_UNVERIFIED = "contains_unverified_numbers"
SMALL_WHOLE = range(0, 61)  # counts of ratios, days of a date, "3 of 4 checks": not data of the input

# words around a number that say it is negative (or a fall); a negative figure printed without a minus needs one
_NEGATIVE = re.compile(
    r"loss|deficit|negative|fell|fall|declin|decreas|drop|down|lower|reduc|shr[ua]nk|worse|"
    r"ztrát|záporn|pokles|propad|sníž|klesl|zhorš|nižš|menš|úbyt|\bless\b|smaller",
    re.I,
)
_LOSS = re.compile(r"\b(?:loss(?:es)?|deficit|ztrát\w*)\b", re.I)  # a loss in front of an amount that is a profit
_CONTEXT = 40  # characters before a number that are read for the sign words
_AFTER = 30  # characters after it: "13.7 % lower", "o 13,7 % nižší"
# where the words that belong to a number stop: a clause or a sentence ends; for a loss also at a profit word
_CLAUSE_END = re.compile(r"[,;]|[.!?](?:\s|$)|\b(?:but|ale|while|zatímco)\b", re.I)
_PROFIT = re.compile(r"\b(?:profit|zisk\w*)\b", re.I)

Known = dict[float, set[int]]  # value -> the signs it has in the input (0: unknown, the digits of a text)


def _add(bucket: Known, value: float, sign: int | None = None) -> None:
    bucket.setdefault(abs(value), set()).add(sign if sign is not None else (value > 0) - (value < 0))
    if value == 0:
        bucket[0.0].add(0)


def _numeric(obj: Any, bucket: Known) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        _add(bucket, float(obj))
    elif isinstance(obj, dict):
        for value in obj.values():
            _numeric(value, bucket)
    elif isinstance(obj, list):
        for value in obj:
            _numeric(value, bucket)


def _digits(obj: Any, bucket: Known) -> None:
    """The digits inside the texts of the input (names, dates, periods, the thresholds in the zones' text)."""
    if isinstance(obj, str):
        for m in re.findall(r"\d+(?:\.\d+)?", obj):
            _add(bucket, float(m), 0)
    elif isinstance(obj, dict):
        for value in obj.values():
            _digits(value, bucket)
    elif isinstance(obj, list):
        for value in obj:
            _digits(value, bucket)


def _buckets(data: dict[str, Any], allowed: Iterable[float]) -> tuple[Known, Known, Known]:
    """(amounts in CZK, percentages, other numbers) of the input."""
    amounts: Known = {}
    for figure in (data.get("key_figures") or {}).values():
        for period in ("current", "prior"):
            _numeric(figure.get(period), amounts)

    percents: Known = {}
    plain: Known = {}
    for figure in (data.get("key_figures") or {}).values():
        _numeric(figure.get("change_pct"), percents)
    for ratio in data.get("ratios") or []:
        if ratio.get("unit") == "%":
            for period in ("current", "prior"):
                _numeric((ratio.get(period) or {}).get("value"), percents)
            _numeric(ratio.get("change"), percents)  # percentage points
    for model in data.get("bankruptcy") or []:
        for period in ("current", "prior"):
            probability = (model.get(period) or {}).get("probability")
            if probability is not None:
                _numeric(probability, percents)
                _numeric(probability * 100, percents)  # kept as a fraction or as a percentage
    for item in ((data.get("benchmarks") or {}).get("industry_benchmarks") or {}).values():
        if isinstance(item, dict) and str(item.get("unit")).startswith("percent"):
            _numeric(item.get("value"), percents)
    for value in allowed:  # the project's own thresholds (settings), e.g. the worsening limit of the prompt
        _numeric(float(value), percents)
        _numeric(float(value), plain)

    for key, part in data.items():
        if key != "key_figures":
            _numeric(part, plain)
    for figure in (data.get("key_figures") or {}).values():
        _numeric(figure.get("change_pct"), plain)
    _digits(data, plain)
    for source in (percents, amounts):  # a percentage or an amount written without its sign or word
        for value, signs in source.items():
            plain.setdefault(value, set()).update(signs)
    return amounts, percents, plain


def _fields(report: dict[str, Any]) -> list[tuple[str, str]]:
    """What the model writes, as (field, text): the summary, the lists, the data quality note. Not the
    recommendation (code). The field is the place the app can highlight: `summary`, `risks[1]`, ..."""
    rating = report.get("rating") or {}
    fields = [("summary", report.get("summary") or "")]
    for name in ("strengths", "risks", "red_flags"):
        fields += [(f"{name}[{i}]", text) for i, text in enumerate(report.get(name) or [])]
    fields.append(("rating.reasoning", rating.get("reasoning") or ""))
    fields.append(("data_quality_note", report.get("data_quality_note") or ""))
    return fields


def _texts(report: dict[str, Any]) -> list[str]:
    return [text for _, text in _fields(report)]


def _parse(token: str) -> tuple[float, int, bool] | None:
    """(value, printed decimals, printed with a minus) of a number as the report prints it; None if not a number."""
    clean = token.replace(" ", "").replace(" ", "").replace(" ", "").replace("−", "-").replace(",", ".")
    try:
        value = float(clean)
    except ValueError:
        return None
    return abs(value), len(clean.split(".")[1]) if "." in clean else 0, clean.startswith("-")


def _matches(known: Known, value: float, decimals: int, scale: float = 1.0) -> set[int] | None:
    """The signs of the numbers of `known` that equal `value` (printed in `scale`) to its printed decimals."""
    half = 0.5 * 10 ** (-decimals) * scale
    signs: set[int] = set()
    for number, number_signs in known.items():
        if abs(value * scale - number) <= half * 1.001 + 1e-9:
            signs |= number_signs
    return signs or None


def _own_words(before: str, after: str) -> tuple[str, str]:
    """The words that belong to the number: after the last clause end before it, up to the first clause end after
    it. "Last year a loss, this year a profit of 15.51 billion": the loss is not the profit's."""
    ends = list(_CLAUSE_END.finditer(before))
    after_end = _CLAUSE_END.search(after[:_AFTER])
    return before[ends[-1].end() :] if ends else before, after[: after_end.start()] if after_end else after[:_AFTER]


def _since_profit(words: str) -> str:
    """"A loss of 5 million turned into a profit of 15": what comes after the last profit word is the profit's."""
    ends = list(_PROFIT.finditer(words))
    return words[ends[-1].end() :] if ends else words


def _sign_ok(signs: set[int], printed_negative: bool, before: str, after: str, amount: bool, wide: str = "") -> bool:
    """The sign of a number that was found. What is checked, and what is not:

    * printed with a minus: the input must have a negative number there;
    * a figure that is only negative in the input (a loss, negative equity, a fall): the words around it (the 40
      characters before it, even when they hold another number: "assets fell by 0.7 % and revenue by 6.8 %"; and
      a few after it in its clause: "13.7 % lower", "o 13,7 % nižší") must say so (loss, negative, fell, ...) or
      it must be printed with a minus: "a profit of 396.01 million" for a loss of 396 011 000 is wrong;
    * an amount that is only positive in the input, after the word loss in its own clause (a comma, a full stop or
      a profit word ends it: "a loss, this year a profit of 15 billion"): wrong. Other uses of the sign words with a
      positive figure ("a decline in revenue to 5 million") are not judged: the limit of a check by words.
    """
    if 0 in signs:
        return True
    if printed_negative:
        return -1 in signs
    own_before, own_after = _own_words(before, after)
    if signs == {-1}:  # lenient: a word of the 40 characters before is enough, a false warning wastes time
        return bool(_NEGATIVE.search(wide or before) or _NEGATIVE.search(own_after))
    return not (amount and signs == {1} and _LOSS.search(_since_profit(own_before)))


def _scan(report: dict[str, Any], data: dict[str, Any], allowed: Iterable[float]) -> tuple[int, list[dict[str, Any]]]:
    """(numbers found, the places of the numbers that are in no field of the data)."""
    amounts, percents, plain = _buckets(data, allowed)
    period = str((data.get("company") or {}).get("period_end") or "")
    year = int(period[:4]) if period[:4].isdigit() else None
    years = {str(y) for y in range(year - 3, year + 2)} if year else set()

    found, flagged = 0, []
    for name, text in _fields(report):
        end = 0
        for match in _NUMBER.finditer(text):
            raw = match.group(0)
            token = raw.strip()
            before, after = text[max(end, match.start() - _CONTEXT) : match.start()], text[match.end() :]
            wide = text[max(0, match.start() - _CONTEXT) : match.start()]  # also what lies before the last number
            end = match.end()
            parsed = _parse(token)
            if parsed is None:
                continue
            found += 1
            value, decimals, negative = parsed
            if token in years:
                continue
            if value == int(value) and decimals == 0 and int(value) in SMALL_WHOLE and not _has_unit(after):
                continue
            if not _verified(value, decimals, negative, before, after, amounts, percents, plain, wide):
                start = match.start() + len(raw) - len(raw.lstrip())
                stop = start + len(token)
                context = text[max(0, start - _CONTEXT) : stop + _CONTEXT]  # the words around it, for the note
                flagged.append({"field": name, "text": token, "start": start, "end": stop, "context": context})
    return found, flagged


def check_report(report: Any, data: dict[str, Any], allowed: Iterable[float] = ()) -> dict[str, Any]:
    """`check_numbers` plus `flagged` (field, number as printed, start and end in the text of the field of every
    number that is not in the data) and `status`. `report` is a dict or an `AssessmentReport`."""
    if hasattr(report, "model_dump"):
        report = report.model_dump(mode="json")
    found, flagged = _scan(report, data, allowed)
    unverified = list(dict.fromkeys(item["text"] for item in flagged))
    return {
        "numbers_found": found,
        "unverified": unverified,
        "passed": not unverified,
        "flagged": flagged,
        "status": STATUS_UNVERIFIED if flagged else STATUS_OK,
    }


def check_numbers(report: Any, data: dict[str, Any], allowed: Iterable[float] = ()) -> dict[str, Any]:
    """`{"numbers_found": n, "unverified": [numbers as printed], "passed": bool}` for a report and its input.
    `allowed`: numbers of the settings the text may repeat (the worsening limit of the prompt, in %)."""
    result = check_report(report, data, allowed)
    return {key: result[key] for key in ("numbers_found", "unverified", "passed")}


def _has_unit(after: str) -> bool:
    """A percent sign, a scale word or a currency follows: the number is an amount or a percentage, not a count."""
    return bool(_PERCENT.match(after) or _CURRENCY.match(after) or any(p.match(after) for p, _ in _SCALE_WORDS))


def _verified(
    value: float,
    decimals: int,
    negative: bool,
    before: str,
    after: str,
    amounts: Known,
    percents: Known,
    plain: Known,
    wide: str = "",
) -> bool:
    scale = next((s for pattern, s in _SCALE_WORDS if pattern.match(after)), None)
    if scale is not None:  # an amount in the scale the word says
        signs = _matches(amounts, value, decimals, scale)
        return signs is not None and _sign_ok(signs, negative, before, after, amount=True, wide=wide)
    if _CURRENCY.match(after):  # an amount in full
        signs = _matches(amounts, value, decimals)
        return signs is not None and _sign_ok(signs, negative, before, after, amount=True, wide=wide)
    if _PERCENT.match(after):  # a percentage: only the percentages of the input
        signs = _matches(percents, value, decimals)
        return signs is not None and _sign_ok(signs, negative, before, after, amount=False, wide=wide)
    signs = _matches(plain, value, decimals)
    if signs is None and decimals == 0 and value >= 1000:  # an amount in full without its currency
        signs = _matches(amounts, value, decimals)
        if signs is None:  # or in thousands of CZK, as the statements print it: 4 443 661 for 4 443 661 000 CZK
            signs = _matches(amounts, value, decimals, 1e3)
    return signs is not None and _sign_ok(signs, negative, before, after, amount=False, wide=wide)


# ------------------------------------------------------------------------------------------------ the retry

MAX_NAMED = 10  # numbers named one by one in the note of the second request


def retry_note(check: dict[str, Any]) -> str:
    """The note that goes to the model with the second request: which numbers are not in the data."""
    named = "; ".join(
        f"{item['text']!r} (in {item['field']}: \"...{item['context']}...\")" for item in check["flagged"][:MAX_NAMED]
    )
    more = len(check["flagged"]) - MAX_NAMED
    if more > 0:
        named += f"; and {more} more"
    return (
        "Your previous answer contained numbers that are not in the input data: "
        f"{named}. Write the report again. Use only numbers that appear in the input, as they are or rounded; "
        "do not calculate new ones. Where the input has no figure, say it in words instead of giving a number."
    )


@dataclass
class Attempts:
    """What `run_with_retry` did: the report that stays, its check, and what happened on the way."""

    run: Any  # the report that stays (a `ReportRun`)
    check: dict[str, Any] | None  # its check (`check_report`); None when there was no report to check
    first_try_ok: bool | None  # no number flagged in the first report; None when the first call failed
    retried: bool
    first_run: Any  # the first report, also when the second one stays
    first_unverified: list[str] = field(default_factory=list)  # what the first report had wrong


def run_with_retry(generate: Callable[[str | None], Any], check: Callable[[Any], dict[str, Any]]) -> Attempts:
    """Write the report, check its numbers and, when some are flagged, write it once more with a note about them.

    `generate(note)` returns a run with `.ok` and `.report` (`note` is None the first time); `check(run)` returns
    the dict of `check_report`. The second report stays when it has no more flagged numbers than the first; a
    second call that fails leaves the first report, flagged. There is never a third call."""
    first = generate(None)
    if not getattr(first, "ok", False) or first.report is None:
        return Attempts(first, None, None, False, first)
    first_check = check(first)
    if not first_check["flagged"]:
        return Attempts(first, first_check, True, False, first)
    second = generate(retry_note(first_check))
    if getattr(second, "ok", False) and second.report is not None:
        second_check = check(second)
        if len(second_check["flagged"]) <= len(first_check["flagged"]):
            return Attempts(second, second_check, False, True, first, first_check["unverified"])
    return Attempts(first, first_check, False, True, first, first_check["unverified"])
