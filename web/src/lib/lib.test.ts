import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import type { CheckResult, LineDef, Ratio, ResultView, Value } from "../types";
import { formatAmount, formatChange, formatDate, formatNumber, formatRatio } from "./format";
import { CS, CS_PLURAL } from "./cs";
import { NO_STATEMENTS } from "./errors";
import { bridge, claims, short, structure, verdict } from "./evidence";
import { setLang, t, tn } from "./i18n";
import { checkMessage, checkName, note, ratioName } from "./messages";
import { href, parseRoute, statementOf, verifyOf } from "./route";
import { ratioLight } from "./summary";
import { accountingChecks, checkTitle, confidence, failedFields, lineName, valueRows } from "./values";

const value = (over: Partial<Value> = {}): Value => ({
  value: 1000,
  raw: "1",
  page: 1,
  bbox: { x0: 0, y0: 0, x1: 10, y1: 5 },
  ocr_conf: null,
  match_score: 100,
  source: "text_layer",
  needs_review: false,
  candidates: [],
  note: null,
  ...over,
});

const check = (over: Partial<CheckResult>): CheckResult => ({
  name: "Balance: total assets = total liabilities and equity",
  period: "current",
  passed: false,
  severity: "error",
  expected: null,
  actual: null,
  difference: 1000,
  fields: ["total_assets", "total_liabilities_equity"],
  message: "",
  ...over,
});

describe("format", () => {
  it("writes numbers the Czech way", () => {
    expect(formatNumber(29457798)).toBe("29 457 798");
    expect(formatNumber(-17406042)).toBe("−17 406 042");
    expect(formatNumber(0.2227, 2)).toBe("0,22");
    expect(formatNumber(-0.001, 2)).toBe("0,00"); // no "minus zero"
  });
  it("shows amounts in the printed unit", () => {
    expect(formatAmount(29_457_798_000, 1000)).toBe("29 457 798");
    expect(formatAmount(null, 1000)).toBe("–");
  });
  it("formats ratios and changes by unit", () => {
    expect(formatRatio(0.2227, "x")).toBe("0,22×");
    expect(formatRatio(4.97, "%")).toBe("5,0 %");
    expect(formatRatio(46.68, "days")).toBe("47 days");
    expect(formatChange(-11.53, "%")).toBe("−11,5 pp");
    expect(formatChange(0.0063, "x")).toBe("+0,01");
  });
  it("formats dates", () => {
    expect(formatDate("2025-12-31")).toBe("31. 12. 2025");
  });
});

describe("confidence", () => {
  it("trusts the text layer and clean OCR", () => {
    expect(confidence(value())).toBe("high");
    expect(confidence(value({ ocr_conf: 93, source: "ocr" }))).toBe("high");
  });
  it("asks to check middling OCR and to review poor or flagged values", () => {
    expect(confidence(value({ ocr_conf: 80, source: "ocr" }))).toBe("check");
    expect(confidence(value({ ocr_conf: 60, source: "ocr" }))).toBe("review");
    expect(confidence(value({ needs_review: true }))).toBe("review");
    expect(confidence(value(), true)).toBe("review"); // breaks an accounting identity
  });
  it("trusts a value a passing accounting check confirms, unless another check fails", () => {
    const confirmed = value({ ocr_conf: 30, source: "ocr", needs_review: true, confirmed_by: "Assets" });
    expect(confidence(confirmed)).toBe("high");
    expect(confidence(confirmed, true)).toBe("review");
  });
});

describe("checks", () => {
  it("keeps the per-value review notes out of the accounting checks", () => {
    const checks = [check({}), check({ name: "Value needs review (cash)", severity: "warning", fields: ["cash"] })];
    expect(accountingChecks(checks).map((c) => c.name)).toEqual([checks[0].name]);
  });
  it("says what a failed check means instead of its formula", () => {
    const names = new Map([["cash", "Cash"]]);
    expect(checkTitle(check({ name: "Net = gross − adjustment (cash)" }), names)).toBe("Cash: gross and correction do not give the net amount");
    expect(checkTitle(check({ name: "Equity: A.I + … + A.V − A.VI = A" }), names)).toBe("Equity: the lines do not add up");
    expect(checkTitle(check({ name: "Operating result + financial result = profit before tax" }), names)).toContain("does not hold");
  });
  it("marks every amount of the equation, so the list, the case file and the review desk count the same", () => {
    const terms = (["gross", "adjustment", "current"] as const).map((period) => ({ key: "cash", period, sign: 1 as const, side: "left" as const }));
    const named = failedFields([check({ name: "Net = gross − adjustment (cash)", fields: ["cash"], terms })]);
    const older = failedFields([check({ name: "Net = gross − adjustment (cash)", fields: ["cash"] })]); // saved before CIPW-65
    expect([...named.keys()]).toEqual(["cash:gross", "cash:adjustment", "cash:current"]);
    expect([...older.keys()]).toEqual([...named.keys()]);
  });
  it("marks only the values of failed identities", () => {
    const fields = failedFields([
      check({}),
      check({ name: "Negative value where none is expected (cash)", severity: "warning", fields: ["cash"] }),
      check({ name: "passed", passed: true, fields: ["equity"] }),
    ]);
    expect([...fields.keys()].sort()).toEqual(["total_assets:current", "total_liabilities_equity:current"]);
  });
});

describe("rows and summaries", () => {
  const dictionary: LineDef[] = [
    { key: "total_assets", statement: "balance_sheet", side: "assets", code: "", label: "AKTIVA CELKEM", en: "Total assets" },
  ];
  const result = {
    id: "t",
    statements: {
      metadata: { unit_multiplier: 1000 },
      balance_sheet: {
        total_assets: {
          key: "total_assets", code: "", row: "001", label: "AKTIVA CELKEM",
          gross: null, adjustment: null, current: value(), prior: value({ needs_review: true }),
        },
      },
      income_statement: {},
    },
    validation: { checks: [check({ passed: true })], tolerance: 1000 },
    ratios: null, benchmarks: null, report: null, number_check: null,
    stubbed_stages: ["report"], pages: {}, page_sizes: {},
  } as unknown as ResultView;

  it("lists every amount with its English name and confidence", () => {
    const rows = valueRows(result, dictionary);
    expect(rows.map((r) => [r.id, r.name, r.confidence])).toEqual([
      ["total_assets:current", "Total assets", "high"],
      ["total_assets:prior", "Total assets", "review"],
    ]);
  });

  it("shows benchmark lights only when they belong to the same data as the ratios", () => {
    const ratio = { key: "current_ratio" } as Ratio;
    const benchmarks = { ratios: { current_ratio: { light: "red" } } };
    const view = (stubbed_stages: string[]) => ({ ...result, benchmarks, stubbed_stages }) as unknown as ResultView;
    expect(ratioLight(view(["ratios", "benchmarks"]), ratio)).toBe("red"); // both mock
    expect(ratioLight(view([]), ratio)).toBe("red"); // both computed
    expect(ratioLight(view(["benchmarks"]), ratio)).toBeNull(); // real ratios, mock lights
  });
});

describe("routes", () => {
  it("reads and writes the address", () => {
    expect(parseRoute("")).toEqual({ page: "home" });
    expect(parseRoute("#/new")).toEqual({ page: "new" });
    expect(parseRoute("#/r/abc")).toEqual({ page: "result", id: "abc", view: "case", row: null });
    expect(parseRoute(href(verifyOf("abc")))).toEqual(verifyOf("abc"));
    expect(parseRoute(href(statementOf("abc", "cash:gross")))).toEqual(statementOf("abc", "cash:gross"));
    expect(parseRoute("#overview")).toEqual({ page: "home" }); // an address from before CIPW-65
  });
});

describe("evidence", () => {
  const item = (key: string, current: number | null, prior: number | null = null) => ({
    key, code: null, row: null, label: null, gross: null, adjustment: null,
    current: current === null ? null : value({ value: current }), prior: prior === null ? null : value({ value: prior }),
  });
  const company = (over: Record<string, (number | null)[]>, income: Record<string, (number | null)[]> = {}) => ({
    id: "t", limits: undefined, stubbed_stages: [], benchmarks: null, number_check: null, pages: {}, page_sizes: {},
    statements: {
      metadata: { unit_multiplier: 1000 },
      balance_sheet: Object.fromEntries(Object.entries(over).map(([k, [c, p]]) => [k, item(k, c, p ?? null)])),
      income_statement: Object.fromEntries(Object.entries(income).map(([k, [c, p]]) => [k, item(k, c, p ?? null)])),
    },
    validation: { checks: [], tolerance: 1000 }, ratios: { ratios: [] }, bankruptcy: { models: [] },
    report: { rating: { value: "high", reasoning: "" }, summary: "", strengths: [], risks: [], red_flags: [] },
  }) as unknown as ResultView;
  const heads = (r: ResultView) => claims(r, valueRows(r, [])).map((c) => c.head);

  it("writes amounts for a sentence", () => {
    expect([short(16_547_077_000), short(396_011_000), short(12_300_000), short(-2_500)]).toEqual(["16,5 bn", "396 m", "12,3 m", "−2 500"]);
  });
  it("says what weighs on the company first", () => {
    const r = company(
      { equity: [-5e6], current_assets: [2e6], liabilities_short_term: [9e6], group_payables_short_term: [6e6] },
      { profit_for_period: [-3e6, 1e6] },
    );
    expect(heads(r)).toEqual(["Equity is negative", "Short-term liabilities exceed current assets 4,5 times", "The year ends with a loss", "The group holds 67 % of the short-term debt"]);
    expect(verdict(r, claims(r, valueRows(r, [])))).toBe("Equity is negative. Short-term liabilities exceed current assets 4,5 times.");
  });
  it("names the good side of a healthy one and marks a doubtful amount", () => {
    const r = company({ current_assets: [30e6], liabilities_short_term: [10e6] }, { profit_for_period: [5e6, 4e6] });
    r.statements.balance_sheet.current_assets.current!.needs_review = true;
    const list = claims(r, valueRows(r, []));
    expect(list.map((c) => [c.head, c.doubtful, c.tone])).toEqual([
      ["Current assets cover short-term liabilities 3,0 times", true, "good"],
      ["Profit rose by 25 %", false, "good"],
    ]);
  });
  it("has nothing to say about a statement without numbers, and no verdict without a rating", () => {
    const r = company({});
    expect(heads(r)).toEqual([]);
    r.report!.rating.value = null;
    expect(verdict(r, [])).toBe("The numbers of this statement do not allow a rating.");
  });
  it("splits the balance sheet so that both sides have the same length", () => {
    const r = company({ total_assets: [100e6], fixed_assets: [70e6], current_assets: [28e6], equity: [30e6], provisions: [2e6], liabilities_long_term: [8e6], liabilities_short_term: [60e6], group_payables_short_term: [40e6] });
    const s = structure(r)!;
    const sum = (parts: { czk: number }[]) => parts.reduce((a, p) => a + p.czk, 0);
    expect(sum(s.assets)).toBe(100e6);
    expect(sum(s.financing)).toBe(100e6);
    expect(s.financing.map((p) => p.key)).toEqual(["equity", "long", "group", "short"]);
    expect(structure(company({ total_assets: [100e6] }))).toBeNull(); // not enough lines
  });
  it("goes from the operating result to the profit, unless the lines do not add up", () => {
    const lines = { operating_result: [100e6], interest_expense: [30e6], financial_result: [-25e6], profit_before_tax: [75e6], profit_after_tax: [60e6] };
    expect(bridge(company({}, lines))!.map((s) => [s.label, s.czk])).toEqual([
      ["Operating result", 100e6], ["Interest", -30e6], ["Other financial", 5e6], ["Tax", -15e6], ["Profit", 60e6],
    ]);
    expect(bridge(company({}, { ...lines, profit_before_tax: [70e6] }))).toBeNull(); // a misread line
  });
});

describe("Czech (CIPW-70)", () => {
  afterEach(() => setLang("en"));

  // the texts of the code: t("…") and tn(count, "…", "…") as written, in every file but the tests and the dictionary
  const sources = () => {
    const files: string[] = [];
    const walk = (dir: string) => {
      for (const e of readdirSync(dir, { withFileTypes: true })) {
        const path = join(dir, e.name);
        if (e.isDirectory()) walk(path);
        else if (/\.tsx?$/.test(e.name) && !e.name.includes(".test.") && e.name !== "cs.ts") files.push(path);
      }
    };
    walk(resolve(__dirname, ".."));
    return files.map((f) => readFileSync(f, "utf8"));
  };
  const BACKSLASH = String.fromCharCode(92);
  const STR = `"((?:[^"${BACKSLASH}${BACKSLASH}]|${BACKSLASH}${BACKSLASH}.)*)"`; // a string literal, escapes included
  const text = (literal: string) => JSON.parse(`"${literal}"`) as string;
  const holes = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort().join(",");

  it("has every text of the app in Czech, with the same placeholders, and nothing the app no longer says", () => {
    const texts = new Set<string>();
    const plurals = new Set<string>();
    for (const source of sources()) {
      for (const m of source.matchAll(new RegExp(String.raw`\b(?:t|tr)\(\s*${STR}`, "g"))) texts.add(text(m[1]));
      for (const m of source.matchAll(new RegExp(String.raw`\btn\(\s*[^,]+?,\s*${STR}\s*,\s*${STR}`, "g"))) {
        plurals.add(`${text(m[1])}|${text(m[2])}`);
      }
    }
    expect(texts.size).toBeGreaterThan(300);
    expect([...texts].filter((x) => !(x in CS))).toEqual([]);
    expect([...plurals].filter((x) => !(x in CS_PLURAL))).toEqual([]);
    expect(Object.keys(CS).filter((x) => !texts.has(x))).toEqual([]);
    expect(Object.keys(CS_PLURAL).filter((x) => !plurals.has(x))).toEqual([]);
    expect(Object.entries(CS).filter(([en, cs]) => holes(en) !== holes(cs)).map(([en]) => en)).toEqual([]);
    for (const [key, [one, few, many]] of Object.entries(CS_PLURAL)) {
      const other = holes(key.split("|")[1]);
      expect([holes(few), holes(many)], key).toEqual([other, other]);
      // the form for 1 may leave the count out ("Účetní kontrola souhlasí."), nothing else
      expect(holes(one.replace("{n}", "")), key).toBe(holes(key.split("|")[1].replace("{n}", "")));
    }
  });

  it("counts the Czech way: 1, 2 to 4, and 0 or 5 and more", () => {
    setLang("cs");
    expect([1, 3, 5, 0].map((n) => tn(n, "{n} file", "{n} files"))).toEqual(["1 soubor", "3 soubory", "5 souborů", "0 souborů"]);
    expect(t("Statements")).toBe("Výkazy");
    expect(t("Balance sheet, {unit}, total {total}", { unit: "mil. Kč", total: "12,5" })).toBe("Rozvaha, mil. Kč, celkem 12,5");
    expect(t("A text nobody translated")).toBe("A text nobody translated");
    expect(formatRatio(12, "days")).toBe("12 dní");
    setLang("en");
    expect(tn(1, "{n} file", "{n} files")).toBe("1 file");
    expect(t("Statements")).toBe("Statements");
  });

  it("names the lines by the decree and says the frequent messages of Python in Czech, the rest as written", () => {
    const names = new Map([["cash", "Peněžní prostředky"]]);
    setLang("cs");
    expect(lineName({ label: "AKTIVA CELKEM", en: "Total assets" }, "total_assets")).toBe("Aktiva celkem");
    expect(lineName({ label: "Peněžní prostředky", en: "Cash" }, "cash")).toBe("Peněžní prostředky");
    expect(note("reread: cash current: '20 156' read again as '20186'", names))
      .toBe("opakované čtení: Peněžní prostředky (běžné období): '20 156' přečteno znovu jako '20186'");
    expect(note(`${NO_STATEMENTS}. The PDF may not hold the statements.`)).toMatch(/^hledání stran: nenalezena rozvaha ani výkaz zisku a ztráty\./);
    expect(note("locate: the PDF also has consolidated statements (pages [12, 13]), not read"))
      .toBe("hledání stran: PDF obsahuje také konsolidované výkazy (strany [12, 13]), ty se nečtou");
    expect(note("This is not a PDF file, it looks like an image. Fides reads PDF files of annual reports and financial statements: export or save the document as PDF and try again."))
      .toMatch(/^Toto není soubor PDF, vypadá jako obrázek\./);
    expect(note("parse: something new")).toBe("parse: something new");
    expect(note("IČO from page 3 of the PDF (ARES' name for it is on the statement pages); ARES, saved answer of 2026-12-04"))
      .toBe("IČO ze strany 3 PDF (název, který k němu uvádí ARES, je na stranách výkazu); ARES, uložená odpověď z 2026-12-04");
    expect(note("IČO from the file name; ARES, saved answer of 2026-12-04")).toBe("IČO z názvu souboru; ARES, uložená odpověď z 2026-12-04");
    expect(note("no IČO on the statement, elsewhere in the PDF or in the file name")).toBe("IČO není ve výkazu, jinde v PDF ani v názvu souboru");
    expect(checkName("Net = gross − adjustment (cash)", names)).toBe("Netto = brutto − korekce (Peněžní prostředky)");
    expect(checkTitle(check({}), names)).toBe("Bilanční rovnost: součet řádků nesouhlasí");
    expect(checkMessage("sum of parts differs by -1,000 CZK")).toBe("součet částí se liší o −1 000 Kč");
    expect(ratioName("current_ratio", "Current ratio")).toBe("Běžná likvidita");
    setLang("en");
    expect(lineName({ label: "AKTIVA CELKEM", en: "Total assets" }, "total_assets")).toBe("Total assets");
    expect(note("reread: cash current: '20 156' read again as '20186'", names)).toBe("reread: cash current: '20 156' read again as '20186'");
    expect(checkName("Net = gross − adjustment (cash)", names)).toBe("Net = gross − adjustment (cash)");
  });
});
