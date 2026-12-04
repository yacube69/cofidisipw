// The result view served by GET /api/results/{id}: src/result.py `Result` without `page_words`, plus `id`,
// `page_sizes` and `stubbed_stages` (see src/api.py). Keep in sync with src/schema.py and src/result.py.

export type Period = "gross" | "adjustment" | "current" | "prior";
export type Source = "text_layer" | "ocr" | "manual" | "ground_truth"; // manual: checked by hand (CIPW-42)
export type StageStatus = "ok" | "stub" | "skipped" | "error";

export interface BBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface Value {
  value: number | null; // CZK
  raw: string | null;
  page: number | null;
  bbox: BBox | null; // PDF points, top-left origin
  ocr_conf: number | null; // 0-100, null for a text layer
  match_score: number | null; // 0-100
  source: Source | null;
  needs_review: boolean;
  confirmed_by?: string | null; // a passing accounting check that includes this value
  candidates: number[];
  /** Amounts a failed check would need (CIPW-65): derived from the sum, nobody read them on the page. */
  proposals?: number[];
  note: string | null;
}

export interface LineItem {
  key: string;
  code: string | null;
  row: string | null;
  label: string | null;
  gross: Value | null;
  adjustment: Value | null;
  current: Value | null;
  prior: Value | null;
}

export interface Metadata {
  company_name: string | null;
  ico: string | null;
  period_end: string | null;
  prior_period_end: string | null;
  scope: "full" | "abbreviated" | null;
  accounting_standard: string;
  currency: string;
  unit_multiplier: number | null;
  source_file: string | null;
  statement_pages: Record<string, number[]>;
  extraction_source: Record<string, Source>;
}

export interface FinancialStatements {
  metadata: Metadata;
  balance_sheet: Record<string, LineItem>;
  income_statement: Record<string, LineItem>;
}

/** One amount in the equation of a check (CIPW-65). */
export interface CheckTerm {
  key: string;
  period: Period;
  sign: 1 | -1;
  side: "left" | "right";
}

export interface CheckResult {
  name: string;
  period: "current" | "prior" | "gross" | null;
  passed: boolean;
  severity: "error" | "warning";
  expected: number | null;
  actual: number | null;
  difference: number | null;
  fields: string[];
  message: string;
  terms?: CheckTerm[]; // results saved before CIPW-65 have none
  relation?: "=" | "≤";
}

export interface ValidationReport {
  checks: CheckResult[];
  tolerance: number;
}

export interface RatioValue {
  value: number | null;
  flag: Flag;
  reason: string | null;
  inputs: Record<string, number | null>;
}

export interface Ratio {
  key: string;
  name: string;
  group: "liquidity" | "profitability" | "leverage" | "activity";
  formula: string;
  unit: "x" | "%" | "days";
  current: RatioValue;
  prior: RatioValue;
}

export type Light = "green" | "amber" | "red";
export type Zone = "safe" | "grey" | "distress";
export type Rating = "low" | "medium" | "high";

export type Flag = "ok" | "unreliable" | "not_meaningful" | "missing";

// src/ratios/bankruptcy.py (CIPW-13, CIPW-52)
export interface BankruptcyScore {
  score: number | null;
  probability: number | null; // of bankruptcy within the model's horizon (logit/probit models only)
  zone: Zone | null;
  flag: Flag;
  reason: string | null;
  variables: { key: string; formula: string; weight: number; value: number | null }[];
  inputs: Record<string, number | null>;
}

export interface BankruptcyModel {
  key: string; // the model's key in MODELS (src/ratios/bankruptcy.py), e.g. "in05"
  name: string;
  source: string;
  zones: string;
  horizon: string | null; // period of the probability, e.g. "12 months" (logit/probit models)
  current: BankruptcyScore;
  prior: BankruptcyScore;
}

/** Every bankruptcy model in the order of MODELS (CIPW-52). */
export interface Bankruptcy {
  models: BankruptcyModel[];
}

// benchmarks, report and number_check are free-form dicts in Python until CIPW-14/16/17 fix them

export interface IndustryBenchmark {
  value: number;
  unit: string;
  sector: string;
  period: string;
}

export interface Benchmarks {
  mock?: boolean;
  source?: string;
  ratios: Record<string, { value: number | null; light: Light | null; prior_value?: number | null; prior_light?: Light | null }>;
  industry_benchmarks?: Record<string, IndustryBenchmark>;
}

export interface Report {
  mock?: boolean;
  /** "rules": built by fixed rules from the numbers, no AI model connected (CIPW-55); "llm": the AI report */
  source?: "rules" | "llm";
  language?: "cs" | "en";
  summary: string;
  strengths: string[];
  risks: string[];
  red_flags: string[];
  rating: { value: Rating | null; reasoning: string };
  recommendation?: { level: string; label: string; criteria: string[] } | null;
  data_quality_note?: string;
}

export interface NumberCheck {
  mock?: boolean;
  numbers_found: number;
  unverified: unknown[];
  names?: string[]; // company names with a legal form that are not the statement's (CIPW-72)
  passed: boolean;
}

export interface StageRun {
  stage: string;
  status: StageStatus;
  seconds: number;
  note: string | null;
}

export interface Correction {
  key: string;
  period: Period;
  old: number | null;
  new: number | null;
  by: string | null;
  at: string;
  reason: string | null;
}

// An IČO entered by hand (src/result.py IcoEntry, CIPW-76)
export interface IcoEntry {
  old: string | null;
  new: string;
  by: string | null;
  at: string;
}

// What produced the result (src/result.py Audit, CIPW-45)
export interface Audit {
  run_id: string;
  tool_version: string;
  git_commit: string | null;
  git_describe: string | null;
  git_dirty: boolean | null;
  settings_hash: string;
  settings: Record<string, unknown>;
  dictionary_version: string;
  prompt_version: string | null;
  model: string | null;
  offline: boolean;
  ocr_config: string | null;
  tesseract_version: string | null;
  python_version: string;
  started_at: string;
  finished_at: string | null;
  log_file: string | null;
  user?: string | null; // who analysed the file (CIPW-62)
  corrections: Correction[];
  ico_entries?: IcoEntry[]; // CIPW-76; missing in results made before
}

/** The company in the public register ARES by the IČO of the statement (CIPW-44). */
export interface Company {
  ico: string;
  name: string | null;
  legal_form: string | null;
  address: string | null;
  founded: string | null;
  nace: string | null;
  nace_name: string | null;
  nace_section: string | null;
  nace_section_name: string | null;
  nace_2008: string | null;
  employees: string | null;
  source: "ares" | "cache" | "snapshot";
  retrieved: string | null;
}

/** Sign-in (CIPW-62): the mode of the server and the signed-in user; without sign-in an anonymous admin. */
export type Role = "viewer" | "analyst" | "admin";
export interface AuthUser {
  name: string | null;
  role: Role;
}
export interface AuthState {
  mode: "none" | "local";
  user: AuthUser | null;
}

/** A result kept in the server's storage (CIPW-60), as GET /api/results lists it. */
export interface StoredResult {
  id: string;
  file: string;
  company: string | null;
  ico: string | null;
  owner: string | null;
  created_at: string;
  updated_at: string;
  summary?: Summary | null;
}

/** One result in a few numbers (src/summary.py, CIPW-65). */
export interface Summary {
  company: string | null;
  ico: string | null;
  industry: string | null;
  period_end: string | null;
  scope: "full" | "abbreviated" | null;
  consolidation: "individual" | "consolidated" | null;
  source: "ocr" | "text_layer";
  rating: Rating | null;
  report_source: "rules" | "llm" | null;
  models: ({ key: string; name: string; score: number | null; zone: Zone | null; flag: Flag } & ModelLimits)[];
  values: number;
  to_verify: number;
  verified_by_hand: number;
  checks: number;
  failed: number;
  error: string | null;
}

export interface ModelLimits {
  distress: number;
  safe: number;
  higher_is_safer: boolean;
}

export interface RatioLimits {
  rule: "range" | "higher" | "lower";
  limits: number[];
}

/** One thing to verify: a failed check with its amounts, or one doubted amount (src/review_desk.py, CIPW-65). */
export interface ReviewTask {
  id: string;
  kind: "check" | "value";
  check: CheckResult | null;
  values: { key: string; period: Period }[];
  /** The amount the check would hold with; derived: from the sum, not read on the page. */
  suggestion: { key: string; period: Period; value: number; solves: number; derived: boolean } | null;
}

export interface ResultView {
  id: string;
  owner?: string | null; // who analysed it (CIPW-62); null without sign-in
  sample?: boolean; // a sample: never stored, its corrections last until the restart
  tool_version: string;
  file: string;
  created_at: string;
  pages: Record<string, number[]>;
  consolidation: "individual" | "consolidated" | null;
  page_sizes: Record<string, [number, number]>;
  statements: FinancialStatements;
  company?: Company | null; // results saved before CIPW-44 have none
  /** The name to show (CIPW-56): ARES' when it names the statement's company, else the printed one */
  display_name?: string | null;
  name_source?: "ares" | "statement" | null;
  validation: ValidationReport | null;
  ratios: { ratios: Ratio[] } | null;
  bankruptcy: Bankruptcy | null;
  benchmarks: Benchmarks | null;
  report: Report | null;
  number_check: NumberCheck | null;
  stages: StageRun[];
  stubbed_stages: string[];
  /** The limits behind the charts (CIPW-65). */
  limits?: { ratios: Record<string, RatioLimits>; models: Record<string, ModelLimits> };
  errors: string[];
  warnings: string[];
  audit: Audit | null;
}

export interface LineDef {
  key: string;
  statement: "balance_sheet" | "income_statement";
  side: "assets" | "liabilities" | null;
  code: string;
  label: string; // official Czech label
  en: string;
}

export interface Sample {
  id: string;
  label: string;
  file?: string;
  summary?: Summary | null;
}

/** Statement pages the user entered ("75-76"); empty = found automatically. */
export interface StatementPages {
  balanceSheet: string;
  incomeStatement: string;
}
