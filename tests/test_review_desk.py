"""CIPW-65: the summary of a result, the tasks of the review desk and the trial of typed amounts."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.result import Result
from src.review_desk import tasks, trial
from src.schema import Value
from src.storage import Store
from src.summary import confidence, summarise, values

ROOT = Path(__file__).resolve().parents[1]
MONDI = ROOT / "data/fixtures/result_26161516_2025.json"


@pytest.fixture
def mondi() -> Result:
    return Result.model_validate_json(MONDI.read_text(encoding="utf-8"))


def _value(**over) -> Value:
    return Value(**{"value": 1.0, "source": "ocr", "ocr_conf": 95, **over})


def test_confidence_is_the_rule_of_the_app():
    """The same cases as `confidence` in web/src/lib/lib.test.ts."""
    assert confidence(_value(source="text_layer", ocr_conf=None), False) == "high"
    assert confidence(_value(ocr_conf=93), False) == "high"
    assert confidence(_value(ocr_conf=80), False) == "check"
    assert confidence(_value(ocr_conf=60), False) == "review"
    assert confidence(_value(needs_review=True), False) == "review"
    assert confidence(_value(), True) == "review"  # breaks an accounting identity
    assert confidence(_value(ocr_conf=30, needs_review=True, confirmed_by="Assets"), False) == "high"
    assert confidence(_value(ocr_conf=30, confirmed_by="Assets"), True) == "review"
    assert confidence(_value(source="manual", ocr_conf=10, needs_review=True), True) == "manual"


def test_the_summary_has_what_the_list_shows(mondi):
    s = summarise(mondi)
    assert (s["company"], s["ico"]) == ("Mondi Štětí a.s.", "26161516")
    assert (s["period_end"], s["source"]) == ("2025-12-31", "ocr")
    assert s["rating"] == "high" and [m["key"] for m in s["models"]] == ["in05", "altman_z_prime"]
    assert s["to_verify"] > 0 and s["failed"] > 0 and s["values"] > 100
    assert s["to_verify"] == sum(level == "review" for *_, level in values(mondi))
    empty = summarise(Result(file="empty.pdf", errors=["locate: no statement\nTraceback"]))
    assert empty["rating"] is None and empty["values"] == 0 and empty["error"] == "locate: no statement"


def test_every_failed_check_is_a_task_with_its_equation(mondi):
    todo = tasks(mondi)
    checks = [t for t in todo if t["kind"] == "check"]
    assert len(checks) == len(mondi.validation.errors)
    cash = next(t for t in checks if t["check"]["fields"] == ["cash"])
    assert [c["period"] for c in cash["values"]] == ["gross", "adjustment", "current"]
    assert [t["side"] for t in cash["check"]["terms"]] == ["left", "left", "right"]
    # the gross amount is read as 201 565, the page prints 20 186: the sum names it, so it is only a question
    assert cash["suggestion"] == {"key": "cash", "period": "gross", "value": 20_186_000.0, "solves": 1, "derived": True}
    # together the tasks cover every value the list counts
    covered = {(c["key"], c["period"]) for t in todo for c in t["values"]}
    assert {(k, p) for k, p, _, level in values(mondi) if level == "review"} <= covered


def test_one_amount_can_solve_two_checks(mondi):
    result = next(t for t in tasks(mondi) if t["check"] and t["check"]["fields"][0] == "financial_result")
    assert result["suggestion"]["key"] == "financial_result" and result["suggestion"]["solves"] == 2
    assert result["suggestion"]["value"] == -132_321_000  # read as 321: the digits it looks like


def test_a_derived_amount_says_so_and_a_real_reading_goes_first(mondi):
    """Current assets: the sum needs other amounts than the page prints (5 454 486 and -1 010 825), because two of
    the three are misread. What the sum needs is marked as derived; a reading that fits wins over it."""
    todo = next(t for t in tasks(mondi) if t["check"] and t["check"]["fields"] == ["current_assets"])
    assert todo["suggestion"]["derived"] and abs(todo["suggestion"]["value"]) not in (5_454_486_000, 1_010_825_000)
    mondi.statements.value("cash", "adjustment").candidates = [-181_379_000.0]
    cash = next(t for t in tasks(mondi) if t["check"] and t["check"]["fields"] == ["cash"])
    assert cash["suggestion"] == {
        "key": "cash", "period": "adjustment", "value": -181_379_000.0, "solves": 1, "derived": False,
    }  # fmt: skip


def test_a_check_whose_amounts_a_person_confirmed_is_no_task(mondi):
    for period in ("gross", "adjustment", "current"):
        mondi.statements.value("cash", period).source = "manual"
    assert not [t for t in tasks(mondi) if t["check"] and t["check"]["fields"] == ["cash"]]


def test_a_doubted_reading_no_check_covers_is_a_task_of_its_own(mondi):
    value = mondi.statements.value("net_turnover", "prior")
    value.needs_review, value.confirmed_by = True, None
    todo = next(t for t in tasks(mondi) if t["id"] == "net_turnover:prior")
    assert todo["kind"] == "value" and todo["values"] == [{"key": "net_turnover", "period": "prior"}]


def test_a_trial_changes_nothing(mondi):
    before = mondi.model_dump_json()
    with_it = trial(mondi, [("cash", "gross", 20_186_000.0), ("no_such_line", "current", 1.0)])
    cash = next(c for c in with_it if c["fields"] == ["cash"])
    assert cash["passed"] and cash["relation"] == "="
    assert sum(not c["passed"] for c in with_it) == len(mondi.validation.errors) - 1
    assert mondi.model_dump_json() == before


def test_the_api_serves_the_list_the_tasks_and_the_trial(monkeypatch):
    import src.api as api

    monkeypatch.setattr(api, "_cache", type(api._cache)())
    client = TestClient(api.app)
    sample = next(s for s in client.get("/api/samples").json() if s["id"] == "mondi-2025")
    assert sample["file"] == "26161516_2025_statement.pdf" and sample["summary"]["rating"] == "high"
    view = client.get("/api/results/mondi-2025").json()
    assert view["limits"]["models"]["in05"] == {"distress": 0.9, "safe": 1.6, "higher_is_safer": True}
    assert view["limits"]["ratios"]["current_ratio"] == {"rule": "range", "limits": [1.5, 2.5, 1.0]}
    todo = client.get("/api/results/mondi-2025/review").json()
    assert len(todo) == sum(t["kind"] == "check" for t in todo) + sum(t["kind"] == "value" for t in todo) > 0
    body = {"values": [{"key": "cash", "period": "gross", "value": 20_186_000}]}
    tried = client.post("/api/results/mondi-2025/trial", json=body).json()
    assert next(c for c in tried if c["fields"] == ["cash"])["passed"]

    # two values of one check saved together: the check is gone from the tasks, both are in the audit
    body["values"].append({"key": "cash", "period": "adjustment", "value": 0})
    fixed = client.post("/api/results/mondi-2025/corrections/batch", json=body).json()
    assert [c["period"] for c in fixed["audit"]["corrections"]] == ["gross", "adjustment"]
    after = client.get("/api/results/mondi-2025/review").json()
    assert len(after) == len(todo) - 1
    wrong = {"values": [{"key": key, "period": "gross", "value": 1} for key in ("cash", "no_such_line")]}
    assert client.post("/api/results/mondi-2025/corrections/batch", json=wrong).status_code == 404
    assert len(client.get("/api/results/mondi-2025").json()["audit"]["corrections"]) == 2  # all or none


def test_the_list_of_an_older_database_gets_its_summaries(tmp_path, mondi):
    path = tmp_path / "fides.db"
    Store(path).save("abc", mondi, b"%PDF", owner="jnovak")
    with sqlite3.connect(path) as db:  # as before CIPW-65: no summary column
        db.execute("ALTER TABLE results DROP COLUMN summary")
    store = Store(path)
    assert store.list()[0]["summary"] == summarise(mondi)
    with store.connect() as db:
        assert db.execute("SELECT summary FROM results").fetchone()[0]  # kept for the next time
