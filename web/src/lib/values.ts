import type { CheckResult, LineDef, Period, ResultView, Value } from "../types";
import { lang, t } from "./i18n";
import { checkName } from "./messages";

export type Confidence = "high" | "check" | "review" | "manual";

// Same thresholds as the parser's review flag: below 75 the OCR reading is poor, 90+ is clean
export const HIGH_CONF = 90;
export const LOW_CONF = 75;

// getters: the words are those of the language the app shows now (CIPW-70)
export const CONFIDENCE_LABEL: Record<Confidence, string> = {
  get high() { return t("Confident"); },
  get check() { return t("Check"); },
  get review() { return t("Review"); },
  get manual() { return t("Verified"); },
};
export const PERIOD_LABEL: Record<Period, string> = {
  get gross() { return t("Gross"); },
  get adjustment() { return t("Adjustment"); },
  get current() { return t("Current year"); },
  get prior() { return t("Prior year"); },
};

/** "AKTIVA CELKEM" -> "Aktiva celkem": a label of the decree as a name in a sentence or a list. */
export function sentenceCase(label: string): string {
  if (!label || /\p{Ll}/u.test(label)) return label;
  const lower = label.toLocaleLowerCase("cs");
  return lower.charAt(0).toLocaleUpperCase("cs") + lower.slice(1);
}

/** The name of a line in the language of the app: in Czech the label of the decree, in English its English name. */
export function lineName(def: Pick<LineDef, "en" | "label"> | undefined, key: string): string {
  if (!def) return key;
  return lang() === "cs" ? sentenceCase(def.label) || def.en || key : def.en || key;
}

/** key -> the name of the line in the language of the app. */
export function lineNames(dictionary: LineDef[]): Map<string, string> {
  return new Map(dictionary.map((d) => [d.key, lineName(d, d.key)]));
}

/** Confident: text layer or clean OCR. Review: flagged by the parser or poor OCR. Check: everything between.
 * Verified: a person confirmed or corrected it in the app (CIPW-42), whatever the checks say. */
export function confidence(value: Value, inFailedCheck = false): Confidence {
  if (value.source === "manual") return "manual";
  if (inFailedCheck) return "review";
  // a sum that adds up confirms its numbers, however unsure OCR was of the digits
  if (value.confirmed_by) return "high";
  if (value.needs_review || (value.ocr_conf !== null && value.ocr_conf < LOW_CONF)) return "review";
  if (value.ocr_conf === null || value.ocr_conf >= HIGH_CONF) return "high";
  return "check";
}

/** "Value needs review (key)" warnings repeat the parser's review flag, which the extraction view already shows. */
export function isReviewNote(check: CheckResult): boolean {
  return check.name.startsWith("Value needs review");
}

/** The accounting checks: identities (errors) and plausibility warnings, without the per-value review notes. */
export function accountingChecks(checks: CheckResult[]): CheckResult[] {
  return checks.filter((c) => !isReviewNote(c));
}

/** What a failed check means, in words: the line it is about instead of its formula (CIPW-65). */
export function checkTitle(check: CheckResult, names: Map<string, string>): string {
  const net = /^Net = gross − adjustment \((.+)\)$/.exec(check.name);
  if (net) return t("{line}: gross and correction do not give the net amount", { line: names.get(net[1]) ?? net[1] });
  const local = checkName(check.name, names);
  const colon = local.indexOf(": ");
  if (colon > 0) return t("{name}: the lines do not add up", { name: local.slice(0, colon) });
  return t("{name} does not hold", { name: local });
}

export interface ValueRow {
  id: string; // key:period, unique within a result
  key: string;
  name: string; // the name in the language of the app (CIPW-70): Czech label or English name
  officialLabel: string; // Czech label from the decree
  readLabel: string; // label as read from the page
  code: string;
  statement: "balance_sheet" | "income_statement";
  period: Period;
  value: Value;
  confidence: Confidence;
  failedChecks: string[];
}

const PERIODS: Period[] = ["gross", "adjustment", "current", "prior"];

/** Fields (key, period) in failed accounting identities: a value that breaks an identity must be looked at. */
export function failedFields(checks: CheckResult[]): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const check of checks) {
    if (check.passed || check.severity !== "error") continue;
    // the amounts of the equation; results saved before CIPW-65 name only the lines
    const period = check.period === "gross" || check.period === null ? "current" : check.period;
    const net = check.name.startsWith("Net = gross");
    const ids = check.terms?.length
      ? check.terms.map((t) => `${t.key}:${t.period}`)
      : check.fields.flatMap((f) => (net ? ["gross", "adjustment", "current"] : [period]).map((p) => `${f}:${p}`));
    for (const id of ids) out.set(id, [...(out.get(id) ?? []), check.name]);
  }
  return out;
}

export function valueRows(result: ResultView, dictionary: LineDef[]): ValueRow[] {
  const defs = new Map(dictionary.map((d) => [d.key, d]));
  const failed = failedFields(result.validation?.checks ?? []);
  const rows: ValueRow[] = [];
  for (const statement of ["balance_sheet", "income_statement"] as const) {
    for (const [key, item] of Object.entries(result.statements[statement])) {
      for (const period of PERIODS) {
        const value = item[period];
        if (!value) continue;
        const id = `${key}:${period}`;
        const checks = failed.get(id) ?? [];
        rows.push({
          id,
          key,
          name: lineName(defs.get(key), key),
          officialLabel: defs.get(key)?.label ?? "",
          readLabel: item.label ?? "",
          code: item.code ?? "",
          statement,
          period,
          value,
          confidence: confidence(value, checks.length > 0),
          failedChecks: checks,
        });
      }
    }
  }
  return rows;
}
