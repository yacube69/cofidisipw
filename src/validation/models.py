"""Result types of the accounting checks (CIPW-10)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["error", "warning"]


class CheckTerm(BaseModel):
    """One amount in the equation of a check, for the app to show it (CIPW-65)."""

    key: str
    period: Literal["gross", "adjustment", "current", "prior"]
    sign: Literal[1, -1] = 1
    side: Literal["left", "right"] = "left"


class CheckResult(BaseModel):
    name: str
    period: Literal["current", "prior", "gross"] | None = None
    passed: bool
    severity: Severity = "error"
    expected: float | None = None
    actual: float | None = None
    difference: float | None = None
    fields: list[str] = Field(default_factory=list)
    terms: list[CheckTerm] = Field(default_factory=list, description="left side = right side (or ≤, see relation).")
    relation: Literal["=", "≤"] = "="
    message: str = ""


class ValidationReport(BaseModel):
    checks: list[CheckResult] = Field(default_factory=list)
    tolerance: float = 0.0

    @property
    def errors(self) -> list[CheckResult]:
        return [c for c in self.checks if not c.passed and c.severity == "error"]

    @property
    def warnings(self) -> list[CheckResult]:
        return [c for c in self.checks if not c.passed and c.severity == "warning"]

    @property
    def passed(self) -> bool:
        return not self.errors
