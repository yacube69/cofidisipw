"""CIPW-45: one settings object, run log and audit block."""

import json
from pathlib import Path

import pytest

from src.pipeline import run_pipeline
from src.result import PipelineOptions
from src.runlog import read_log
from src.settings import CONFIG_FILE, ROOT, Settings, reload_settings
from tests.synthetic import make_digital_pdf

# names that would leak a key or a machine's paths into results and logs
FAMILIAR = ["MISTRAL_API_KEY", "MISTRAL_MODEL", "LLM_PRICE_IN_PER_MTOK", "LLM_PRICE_OUT_PER_MTOK", "TESSERACT_CMD",
            "TESSDATA_PREFIX"]  # fmt: skip


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    """Settings from config/fides.yaml only: no .env, no FIDES_ or familiar variables of this computer."""
    for name in [*FAMILIAR, *(k for k in __import__("os").environ if k.startswith("FIDES_"))]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", tmp_path / "missing.env")
    monkeypatch.setenv("FIDES_PATHS__LOGS", str(tmp_path / "logs"))
    monkeypatch.setenv("FIDES_ARES__ENABLED", "false")  # no network in tests (CIPW-44)
    monkeypatch.setenv("FIDES_ARES__CACHE", str(tmp_path / "ares"))
    yield monkeypatch
    monkeypatch.undo()  # restore the environment and config before reading the settings again
    reload_settings()


def test_defaults_come_from_the_yaml(clean_env):
    s = reload_settings()
    assert CONFIG_FILE.exists()
    assert s.ocr.dpi == 300 and s.ocr.binarize == "adaptive" and s.llm.provider == "mistral"
    assert s.paths.raw == ROOT / "data" / "raw" and s.paths.dictionary.exists()
    assert not s.offline and not s.llm_enabled  # no key


def test_environment_overrides_the_yaml(clean_env):
    clean_env.setenv("FIDES_OCR__DPI", "400")
    clean_env.setenv("FIDES_OFFLINE", "true")
    clean_env.setenv("MISTRAL_MODEL", "mistral-large-latest")
    s = reload_settings()
    assert s.ocr.dpi == 400 and s.ocr.config().dpi == 400
    assert s.offline and s.llm.model == "mistral-large-latest"


def test_the_api_key_never_leaves_the_settings(clean_env):
    clean_env.setenv("MISTRAL_API_KEY", "mistral-secret")
    s = reload_settings()
    assert s.llm_enabled and s.llm.api_key.get_secret_value() == "mistral-secret"
    assert "mistral-secret" not in json.dumps(s.public()) and "api_key" not in json.dumps(s.result_settings())
    assert "mistral-secret" not in repr(s)


def test_offline_disables_the_llm_even_with_a_key(clean_env):
    clean_env.setenv("MISTRAL_API_KEY", "mistral-secret")
    clean_env.setenv("FIDES_OFFLINE", "1")
    assert not reload_settings().llm_enabled


def test_hash_follows_result_settings_not_machine_paths(clean_env):
    base = reload_settings().hash()
    clean_env.setenv("TESSERACT_CMD", r"C:\Other\tesseract.exe")
    clean_env.setenv("FIDES_PATHS__OUTPUTS", "/elsewhere")
    assert reload_settings().hash() == base
    clean_env.setenv("FIDES_OCR__PSM", "4")
    assert reload_settings().hash() != base


def test_a_tesseract_path_of_another_computer_is_ignored(clean_env):
    """docker compose passes .env to the container, also a Windows path in TESSERACT_CMD (CIPW-64)."""
    import pytesseract

    clean_env.setattr(pytesseract.pytesseract, "tesseract_cmd", "tesseract")
    clean_env.setenv("TESSERACT_CMD", r"C:\Other\tesseract.exe")
    settings = reload_settings()
    clean_env.setattr("shutil.which", lambda cmd: "/usr/bin/tesseract" if cmd == "tesseract" else None)
    settings.apply_tesseract()
    assert pytesseract.pytesseract.tesseract_cmd == "tesseract"  # the one of this computer

    clean_env.setattr("shutil.which", lambda cmd: None)  # none at all: the error names the path in .env
    settings.apply_tesseract()
    assert pytesseract.pytesseract.tesseract_cmd == r"C:\Other\tesseract.exe"


def test_a_key_in_the_committed_yaml_is_refused(clean_env, tmp_path):
    bad = tmp_path / "fides.yaml"
    bad.write_text("llm:\n  api_key: sk-ant-oops\n", encoding="utf-8")
    clean_env.setitem(Settings.model_config, "yaml_file", bad)
    with pytest.raises(ValueError, match="must not contain llm.api_key"):
        Settings()
    bad.write_text("auth:\n  admin_password: oops-in-git\n", encoding="utf-8")  # CIPW-62: the admin password too
    with pytest.raises(ValueError, match="must not contain auth.admin_password"):
        Settings()


def test_the_admin_password_never_leaves_the_settings(clean_env):
    clean_env.setenv("FIDES_AUTH__ADMIN_PASSWORD", "a long admin password")
    s = reload_settings()
    assert s.auth.admin_password.get_secret_value() == "a long admin password"
    assert "a long admin password" not in json.dumps(s.public()) and "admin_password" not in s.public()["auth"]


def test_every_result_has_the_audit_block_and_a_run_log(clean_env, tmp_path):
    reload_settings()
    result = run_pipeline(make_digital_pdf(tmp_path / "12345679_2025_statement.pdf"), PipelineOptions(skip_report=True))
    audit = result.audit
    assert audit is not None and len(audit.run_id) == 12
    assert audit.tool_version and audit.settings_hash and audit.dictionary_version.startswith("v1 ")
    assert audit.settings["ocr"]["dpi"] == 300 and audit.ocr_config.startswith("dpi=300")
    assert audit.finished_at >= audit.started_at and audit.model is None and audit.corrections == []
    # the JSON-lines log: one start, one line per stage, one end
    log = read_log(Path(audit.log_file) if Path(audit.log_file).is_absolute() else ROOT / audit.log_file)
    assert [e["event"] for e in log] == ["run_start"] + ["stage"] * len(result.stages) + ["run_end"]
    assert {e["run_id"] for e in log} == {audit.run_id}
    assert log[0]["audit"]["settings_hash"] == audit.settings_hash
    assert log[-1]["failed"] is False and log[-1]["values"] > 0 and "checks_failed" in log[-1]


def test_offline_mode_runs_without_an_api_key(clean_env, tmp_path):
    clean_env.setenv("FIDES_OFFLINE", "true")
    reload_settings()
    result = run_pipeline(make_digital_pdf(tmp_path / "12345679_2025_statement.pdf"))
    status = {s.stage: (s.status, s.note) for s in result.stages}
    assert status["report"] == ("ok", "offline mode: no LLM call, rule-based assessment")
    assert status["check_numbers"][0] == "skipped"
    assert result.report["source"] == "rules" and result.audit.offline and result.audit.model is None
    assert not result.failed
    assert result.statements.get("total_assets") == 1_000_000_000  # everything else still runs


def test_logging_can_be_switched_off(clean_env, tmp_path):
    clean_env.setenv("FIDES_LOG_RUNS", "false")
    reload_settings()
    result = run_pipeline(make_digital_pdf(tmp_path / "a.pdf"), PipelineOptions(skip_report=True))
    assert result.audit.log_file is None and not (tmp_path / "logs").exists()
