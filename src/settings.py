"""All configuration in one place (CIPW-45): `config/fides.yaml`, overridden by `.env` and environment variables.

Precedence, highest first:
    1. environment variables with the FIDES_ prefix, nested with "__":  FIDES_OFFLINE=true, FIDES_OCR__DPI=400
    2. the same names in .env
    3. the familiar names, from the environment or .env: MISTRAL_API_KEY, MISTRAL_MODEL, TESSERACT_CMD, TESSDATA_PREFIX
    4. config/fides.yaml (committed, no secrets)
    5. the defaults below

Secrets (the API key) come only from the environment or .env, never from the YAML, and never appear in
`Settings.public()`, the settings hash, a `Result` or a log.

    from src.settings import get_settings
    settings = get_settings()
    settings.paths.raw, settings.ocr.config(), settings.llm_enabled
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

from src.report.rating import RatingConfig
from src.report.recommendation import RecommendationConfig

ROOT = Path(__file__).resolve().parents[1]
CONFIG_FILE = ROOT / "config" / "fides.yaml"
ENV_FILE = ROOT / ".env"


class Paths(BaseModel):
    """Folders and files. Relative paths are relative to the repository root (/workspace in the Docker image)."""

    raw: Path = Path("data/raw")
    ground_truth: Path = Path("data/ground_truth")
    fixtures: Path = Path("data/fixtures")
    outputs: Path = Path("outputs")
    logs: Path = Path("outputs/logs")
    dictionary: Path = Path("config/line_items.yaml")
    prompts: Path = Path("prompts")

    @field_validator("*", mode="after")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value if value.is_absolute() else ROOT / value


class OcrSettings(BaseModel):
    """The reading-stage OCR (CIPW-25); same fields as `src.extraction.ocr.OcrConfig`."""

    dpi: int = Field(300, ge=72, le=600)
    lang: str = "ces"
    psm: int = 6
    remove_shading: bool = True
    deskew: bool = True
    binarize: Literal["none", "otsu", "adaptive", "fixed"] = "adaptive"
    threshold: int = 150
    block: int = 31
    offset: int = 15
    median: int = 0
    grey_profile: bool = True
    remove_lines: bool = True
    tessdata: str = Field("", description="Folder with the Czech model; '' = the one installed with Tesseract.")

    def config(self):
        from src.extraction.ocr import OcrConfig  # local import: settings must not depend on OpenCV at import

        values = self.model_dump()
        if values["tessdata"] and not Path(values["tessdata"]).is_absolute():
            values["tessdata"] = str(ROOT / values["tessdata"])  # relative to the repository, like `paths`
        return OcrConfig(**values)


class RereadSettings(BaseModel):
    """Targeted re-read of the cells the accounting checks doubt (CIPW-11)."""

    enabled: bool = True
    dpi: int = Field(400, ge=150, le=600, description="Resolution of the cell crops.")


class PerformanceSettings(BaseModel):
    """How pages are read side by side (CIPW-50, src/extraction/parallel.py)."""

    ocr_workers: int = Field(0, ge=0, description="Pages OCR'd at the same time; 0 = one per CPU core, 1 = one by one.")
    tesseract_threads: int = Field(
        1,
        ge=0,
        description="Threads per Tesseract process when pages run side by side "
        "(OMP_THREAD_LIMIT); 0 = Tesseract's own default.",
    )
    light_locator: bool = Field(
        True,
        description="Scans: find the statements from the top of each page first and "
        "read whole pages only where needed; the full read is the fallback.",
    )


class TesseractSettings(BaseModel):
    cmd: str | None = Field(None, description="Full path to the tesseract binary when it is not on PATH.")
    tessdata_prefix: str | None = Field(None, description="Folder with *.traineddata (Czech without admin rights).")


MISTRAL_API = "https://api.mistral.ai/v1"


class LlmSettings(BaseModel):
    """The language model of the AI report (CIPW-16). In production Cofidis connects Mistral (CIPW-58, docs/llm.md):
    Mistral's API, or a Mistral model on a server of its own that offers the same chat completions interface."""

    provider: Literal["mistral"] = "mistral"
    url: str = Field(MISTRAL_API, description="Chat completions API: Mistral's, or the /v1 address of an own server.")
    model: str = Field("mistral-medium-3.5", description="Default: the model Cofidis uses internally.")
    timeout: float = Field(120.0, gt=0, description="Seconds to wait for one answer.")
    max_retries: int = Field(4, ge=0, description="Retries when the service is busy (HTTP 429 or 503).")
    timeout_retries: int = Field(
        1, ge=0, description="Times the same question is asked again when no answer came within the timeout."
    )
    price_in_per_mtok: float = Field(0.0, ge=0, description="USD per million input tokens; 0 = cost not counted.")
    price_out_per_mtok: float = Field(0.0, ge=0, description="USD per million output tokens.")
    max_cost_usd: float = Field(
        0.50, gt=0, description="Upper limit for one AI report, its translation included; a call over it is refused."
    )
    api_key: SecretStr | None = Field(None, description="From MISTRAL_API_KEY in the environment or .env only.")


class AresSettings(BaseModel):
    """Company data by IČO from the public register ARES (CIPW-44, src/integrations/ares.py)."""

    enabled: bool = Field(True, description="Ask ARES; off: only saved answers and the dataset snapshot.")
    url: str = "https://ares.gov.cz/ekonomicke-subjekty-v-be/rest"
    timeout: float = Field(5.0, gt=0, description="Seconds to wait for ARES before the company stays unknown.")
    cache: str = Field("", description="Folder of the saved answers; '' = paths.outputs/cache/ares.")


class ReportSettings(BaseModel):
    """The report: the AI assessment (CIPW-16) and its PDF (CIPW-43, src/report/pdf.py), in Cofidis' brand.

    The language model is `llm` (Mistral, CIPW-58); the rules and the recommendation wait for answers of Cofidis.
    """

    language: Literal["cs", "en"] = Field(
        "cs", description="Language of the report: the labels of the PDF and the language of the AI report."
    )
    worsening_pct: float = Field(
        20.0, gt=0, description="A worsening above this percentage is a risk (prompts from v4 on; v1-v3 say 20)."
    )
    rating: RatingConfig = Field(default_factory=RatingConfig)
    recommendation: RecommendationConfig = Field(
        default_factory=RecommendationConfig, description="Recommendation for each risk rating (open question)."
    )
    primary: str = Field("#D0103A", description="Cofidis red (cofidis.hu/toolkit): header band, headings.")
    accent: str = Field("#FECB00", description="Cofidis yellow (cofidis.hu/toolkit): the verdict box.")
    logo: str = Field("config/brand/cofidis-logo.png", description="Cofidis' logo (PNG or JPEG), relative to the "
                      "repository; '' = the name in the primary colour.")


class InputSettings(BaseModel):
    """What a file may be before Fides reads it (`src/inputcheck.py`)."""

    max_pages: int = Field(
        400, gt=0, description="Longest PDF the page locator searches; longer: the pages must be entered."
    )
    max_mb: int = Field(100, gt=0, description="Largest file the command line reads (the app: api.max_upload_mb).")


class ApiSettings(BaseModel):
    max_upload_mb: int = Field(60, gt=0)
    max_results: int = Field(20, gt=0, description="Results kept in memory by the API (the rest is in storage).")


class AuthSettings(BaseModel):
    """Sign-in (CIPW-62, docs/users.md). `none`: no sign-in, for one computer, development and the tests. `local`:
    users kept by Fides (scripts/users.py). `ldap`, `header` and `oidc` are the options Cofidis may choose (CIPW-59)."""

    mode: Literal["none", "local"] = "none"
    idle_minutes: int = Field(120, gt=0, description="A session ends after this long without a request.")
    max_hours: int = Field(12, gt=0, description="A session ends after this long in any case.")
    max_failures: int = Field(5, gt=0, description="Wrong passwords for one name before its sign-in is blocked.")
    block_minutes: int = Field(15, gt=0, description="How long the sign-in of that name stays blocked.")
    secure_cookie: Literal["auto", "always", "never"] = Field(
        "auto", description="Secure flag of the session cookie; auto: when the request came over HTTPS."
    )
    admin_name: str = Field("admin", description="The one admin account, created at the first start.")
    admin_password: SecretStr | None = Field(
        None, description="From FIDES_AUTH__ADMIN_PASSWORD in .env or the environment only; applied at every start."
    )


class StorageSettings(BaseModel):
    """Results, their PDFs and corrections, users and sessions in one SQLite file (CIPW-60)."""

    path: Path = Field(Path("outputs/fides.db"), description="Relative to the repository root (/workspace in Docker).")
    keep_days: int | None = Field(None, gt=0, description="Results older than this are deleted; None: kept.")
    visibility: Literal["team", "own"] = Field(
        "team", description="team: every signed-in user sees every stored result; own: only their own (admins all)."
    )

    @field_validator("path", mode="after")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value if value.is_absolute() else ROOT / value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FIDES_",
        env_nested_delimiter="__",
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        yaml_file=CONFIG_FILE,
        yaml_file_encoding="utf-8",
    )

    offline: bool = Field(False, description="No call to the internet: no LLM (the assessment is the rule-based one) "
                          "and no ARES lookup (company data from saved answers and the dataset snapshot only).")
    log_runs: bool = Field(True, description="Write a JSON-lines log of every pipeline run to paths.logs.")
    paths: Paths = Field(default_factory=Paths)
    ocr: OcrSettings = Field(default_factory=OcrSettings)
    reread: RereadSettings = Field(default_factory=RereadSettings)
    performance: PerformanceSettings = Field(default_factory=PerformanceSettings)
    tesseract: TesseractSettings = Field(default_factory=TesseractSettings)
    llm: LlmSettings = Field(default_factory=LlmSettings)
    report: ReportSettings = Field(default_factory=ReportSettings)
    input: InputSettings = Field(default_factory=InputSettings)
    api: ApiSettings = Field(default_factory=ApiSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    storage: StorageSettings = Field(default_factory=StorageSettings)
    ares: AresSettings = Field(default_factory=AresSettings)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            _FamiliarNames(settings_cls),
            _YamlWithoutSecrets(settings_cls),
        )

    @property
    def llm_enabled(self) -> bool:
        """An LLM may be called: not offline, and an API key is set or the model runs on an own server (`llm.url`
        other than Mistral's API), which may need no key."""
        has_key = self.llm.api_key is not None and bool(self.llm.api_key.get_secret_value())
        return not self.offline and (has_key or self.llm.url.rstrip("/") != MISTRAL_API)

    def public(self) -> dict[str, Any]:
        """Every setting except secrets, with paths relative to the repository root where possible."""
        data = self.model_dump(mode="json", exclude={"llm": {"api_key"}, "auth": {"admin_password"}})
        for key, value in data["paths"].items():
            path = Path(value)
            data["paths"][key] = path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.as_posix()
        return data

    def result_settings(self) -> dict[str, Any]:
        """The settings that change a result (OCR, LLM, offline). Paths, the Tesseract location and API limits
        differ per computer without changing a single number, so they stay out of the hash."""
        public = self.public()
        return {"offline": public["offline"], "ocr": public["ocr"], "llm": public["llm"]}

    def hash(self) -> str:
        """Short fingerprint of `result_settings()`: two results with the same hash used the same configuration."""
        return hashlib.sha256(json.dumps(self.result_settings(), sort_keys=True).encode()).hexdigest()[:12]

    def apply_tesseract(self) -> None:
        """Point pytesseract (and Tesseract's data lookup) at the configured binary and language data."""
        import pytesseract

        # a path of another computer (a Windows path in the .env that docker compose passes to the container) is
        # ignored when this one has its own Tesseract on PATH
        cmd = self.tesseract.cmd
        if cmd and (shutil.which(cmd) or not shutil.which("tesseract")):
            pytesseract.pytesseract.tesseract_cmd = cmd
        if self.tesseract.tessdata_prefix:
            os.environ["TESSDATA_PREFIX"] = self.tesseract.tessdata_prefix
        if self.ocr.tessdata:
            # the models shipped with Fides (models/tessdata: ces for the pages, eng for the digits of the re-read)
            # are used on every machine; an environment variable takes a path with spaces, --tessdata-dir does not
            folder = Path(self.ocr.tessdata)
            os.environ["TESSDATA_PREFIX"] = str(folder if folder.is_absolute() else ROOT / folder)


class _FamiliarNames(PydanticBaseSettingsSource):
    """MISTRAL_API_KEY, MISTRAL_MODEL, the token prices, TESSERACT_CMD and TESSDATA_PREFIX: the names in .env.example,
    the README and every tool's documentation. The environment wins over .env."""

    NAMES = {
        "MISTRAL_API_KEY": ("llm", "api_key"),
        "MISTRAL_MODEL": ("llm", "model"),
        "LLM_PRICE_IN_PER_MTOK": ("llm", "price_in_per_mtok"),
        "LLM_PRICE_OUT_PER_MTOK": ("llm", "price_out_per_mtok"),
        "TESSERACT_CMD": ("tesseract", "cmd"),
        "TESSDATA_PREFIX": ("tesseract", "tessdata_prefix"),
    }

    def get_field_value(self, field, field_name):  # required by the base class, unused
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        env_file = self.settings_cls.model_config.get("env_file")
        file_values = dotenv_values(env_file) if env_file and Path(env_file).exists() else {}
        out: dict[str, dict[str, str]] = {}
        for name, (section, key) in self.NAMES.items():
            value = os.environ.get(name) or file_values.get(name)
            if value:
                out.setdefault(section, {})[key] = value
        return out


class _YamlWithoutSecrets(YamlConfigSettingsSource):
    """config/fides.yaml is committed: an API key there is refused instead of silently used."""

    def __call__(self) -> dict[str, Any]:
        data = super().__call__()
        if (data.get("llm") or {}).get("api_key"):
            raise ValueError(f"{CONFIG_FILE.name} must not contain llm.api_key; set MISTRAL_API_KEY in .env instead")
        if (data.get("auth") or {}).get("admin_password"):
            raise ValueError(
                f"{CONFIG_FILE.name} must not contain auth.admin_password; set FIDES_AUTH__ADMIN_PASSWORD in .env"
            )
        return data


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reload_settings() -> Settings:
    """Read the configuration again (tests, or after editing config/fides.yaml in a running process)."""
    get_settings.cache_clear()
    return get_settings()
