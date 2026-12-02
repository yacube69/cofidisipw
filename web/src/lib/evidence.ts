// What the case file says about a company (CIPW-65): short statements made by fixed rules from the numbers, each with
// its figure and the amounts it stands on. Nothing here is written by a model.

import type { Period, ResultView, Zone } from "../types";
import { formatAmount, formatNumber } from "./format";
import { t } from "./i18n";
import type { ValueRow } from "./values";

export interface Claim {
  id: string;
  head: string;
  text: string;
  figure: string;
  /** The amounts the statement stands on, as row ids ("equity:current"); the first one opens by default. */
  sources: string[];
  /** Some of its amounts wait for verification. */
  doubtful: boolean;
  tone: "weak" | "good" | "neutral";
}

const SHORT: Record<string, string> = { in05: "IN05", altman_z_prime: "Altman Z′" };
export const modelName = (key: string, name: string) => SHORT[key] ?? name.split(" (")[0];
const zoneText = (zone: Zone) => ({ distress: t("the distress zone"), grey: t("the grey zone"), safe: t("the safe zone") })[zone];
const percent = (x: number, decimals = 0) => `${formatNumber(x * 100, decimals)} %`;

/** Amounts in billions or millions for a sentence: 16 547 077 000 -> "16,5 bn". */
export function short(czk: number): string {
  const abs = Math.abs(czk);
  if (abs >= 1e9) return `${formatNumber(czk / 1e9, 1)} ${t("bn")}`;
  if (abs >= 1e6) return `${formatNumber(czk / 1e6, abs >= 1e8 ? 0 : 1)} ${t("m")}`;
  return formatNumber(czk);
}

export function amountOf(result: ResultView, key: string, period: Period = "current"): number | null {
  const item = result.statements.balance_sheet[key] ?? result.statements.income_statement[key];
  return item?.[period]?.value ?? null;
}

export function claims(result: ResultView, rows: ValueRow[]): Claim[] {
  const unit = result.statements.metadata.unit_multiplier;
  const get = (key: string, period: Period = "current") => amountOf(result, key, period);
  const byId = new Map(rows.map((r) => [r.id, r]));
  const show = (czk: number | null) => formatAmount(czk, unit);
  const ratio = (key: string) => result.ratios?.ratios.find((r) => r.key === key);
  const out: Claim[] = [];
  const add = (claim: Omit<Claim, "doubtful" | "sources"> & { sources: string[] }) => {
    const sources = claim.sources.filter((id) => byId.has(id));
    out.push({ ...claim, sources, doubtful: sources.some((id) => byId.get(id)!.confidence === "review") });
  };

  // the bankruptcy models
  const scored = (result.bankruptcy?.models ?? []).filter((m) => m.current.score !== null && m.current.zone !== null);
  if (scored.length) {
    const zones = new Set(scored.map((m) => m.current.zone!));
    const names = scored.map((m) => modelName(m.key, m.name));
    const same = zones.size === 1;
    const zone = scored[0].current.zone!;
    const before = scored.every((m) => m.prior.zone === m.current.zone);
    add({
      id: "models",
      head: same
        ? scored.length === 2 ? t("Both bankruptcy models are in {zone}", { zone: zoneText(zone) })
          : scored.length === 1 ? t("{name} is in {zone}", { name: names[0], zone: zoneText(zone) })
            : t("All bankruptcy models are in {zone}", { zone: zoneText(zone) })
        : scored.map((m, i) => t("{name} is in {zone}", { name: names[i], zone: zoneText(m.current.zone!) })).join(", "),
      text: before ? t("The same zones as in the year before.") : t("The zones differ from the year before."),
      figure: scored.map((m) => formatNumber(m.current.score!, 2)).join(" · "),
      sources: ["equity:current", "external_sources:current", "total_assets:current", "current_assets:current", "liabilities_short_term:current", "profit_before_tax:current"],
      tone: zones.has("distress") ? "weak" : zones.size === 1 && zone === "safe" ? "good" : "neutral",
    });
  }

  const equity = get("equity");
  if (equity !== null && equity < 0) {
    add({ id: "equity", head: t("Equity is negative"), text: t("The liabilities are larger than the assets."), figure: `${short(equity)} Kč`, sources: ["equity:current"], tone: "weak" });
  }

  // liquidity
  const current = get("current_assets");
  const due = get("liabilities_short_term");
  if (current !== null && due !== null && due > 0) {
    const cover = current / due;
    add({
      id: "liquidity",
      head: cover < 1
        ? t("Short-term liabilities exceed current assets {x} times", { x: formatNumber(1 / Math.max(cover, 0.01), 1) })
        : t("Current assets cover short-term liabilities {x} times", { x: formatNumber(cover, 1) }),
      text: t("{a} of current assets against {b} due within a year.", { a: show(current), b: show(due) }),
      figure: `${formatNumber(cover, 2)}×`,
      sources: ["current_assets:current", "liabilities_short_term:current"],
      tone: cover < 1 ? "weak" : cover >= 1.5 ? "good" : "neutral",
    });
  }

  // who holds the short-term debt
  const group = get("group_payables_short_term");
  if (group !== null && due !== null && due > 0 && group / due >= 0.25) {
    add({
      id: "group",
      head: t("The group holds {p} of the short-term debt", { p: percent(group / due) }),
      text: t("{a} of {b} is owed to the controlling or a controlled entity.", { a: show(group), b: show(due) }),
      figure: `${short(group)} Kč`,
      sources: ["group_payables_short_term:current", "liabilities_short_term:current"],
      tone: "neutral",
    });
  }

  // interest
  const operating = get("operating_result");
  const interest = get("interest_expense");
  const coverage = ratio("interest_coverage")?.current.value ?? null;
  if (interest !== null && interest > 0 && coverage !== null) {
    const share = operating !== null && operating > 0 ? interest / operating : null;
    add({
      id: "interest",
      head: coverage < 1
        ? t("The result before interest does not pay the interest")
        : share !== null && share >= 0.5
          ? t("Interest takes {p} of the operating result", { p: percent(share) })
          : t("The result pays the interest {x} times", { x: formatNumber(coverage, 1) }),
      text: share !== null
        ? t("{a} of interest, operating result {b}.", { a: show(interest), b: show(operating) })
        : t("{a} of interest.", { a: show(interest) }),
      figure: `${formatNumber(coverage, 2)}×`,
      sources: ["interest_expense:current", "operating_result:current", "profit_before_tax:current"],
      tone: coverage < 1.5 ? "weak" : coverage >= 3 ? "good" : "neutral",
    });
  }

  // profit against the year before
  const profit = get("profit_for_period") ?? get("profit_current_period");
  const before = get("profit_for_period", "prior") ?? get("profit_current_period", "prior");
  const profitKey = get("profit_for_period") !== null ? "profit_for_period" : "profit_current_period";
  if (profit !== null) {
    const change = before !== null && before > 0 ? profit / before - 1 : null;
    add({
      id: "profit",
      head: profit < 0
        ? before !== null && before < 0 ? t("A loss in both years") : t("The year ends with a loss")
        : change === null
          ? before !== null && before < 0 ? t("A profit after a loss the year before") : t("The year ends with a profit")
          : change <= -0.25 ? t("Profit fell by {p}", { p: percent(-change) })
            : change >= 0.25 ? t("Profit rose by {p}", { p: percent(change) }) : t("Profit is close to the year before"),
      text: before === null
        ? t("{a} for the year.", { a: show(profit) })
        : t("{a} after {b} the year before.", { a: show(profit), b: show(before) }),
      figure: `${short(profit)} Kč`,
      sources: [`${profitKey}:current`, `${profitKey}:prior`],
      tone: profit < 0 || (change !== null && change <= -0.5) ? "weak" : change !== null && change >= 0 ? "good" : "neutral",
    });
  }

  // debt
  const debt = ratio("debt_ratio")?.current.value ?? null;
  if (debt !== null) {
    add({
      id: "debt",
      head: t("{p} % of the assets are financed by debt", { p: formatNumber(debt, 0) }),
      text: t("External sources {a}, equity {b}.", { a: show(get("external_sources")), b: show(equity) }),
      figure: `${formatNumber(debt, 1)} %`,
      sources: ["external_sources:current", "equity:current", "total_assets:current"],
      tone: debt > 80 ? "weak" : debt <= 60 ? "good" : "neutral",
    });
  }

  // margin
  const ebitda = ratio("ebitda_margin")?.current.value ?? null;
  if (ebitda !== null) {
    const revenue = (get("revenue_products_services") ?? 0) + (get("revenue_goods") ?? 0);
    add({
      id: "margin",
      head: t("EBITDA margin {p} %", { p: formatNumber(ebitda, 1) }),
      text: t("Operating result and depreciation against revenue of {a}.", { a: show(revenue) }),
      figure: `${formatNumber(ebitda, 1)} %`,
      sources: ["operating_result:current", "revenue_products_services:current", "revenue_goods:current", "depreciation:current"],
      tone: ebitda < 0 ? "weak" : ebitda >= 10 ? "good" : "neutral",
    });
  }
  const order = { weak: 0, neutral: 1, good: 2 } as const;
  return out.map((c, i) => ({ c, i })).sort((a, b) => order[a.c.tone] - order[b.c.tone] || a.i - b.i).map(({ c }) => c);
}

/** One sentence for the verdict, from the first statements: the rating is the rules', the words are these. */
export function verdict(result: ResultView, list: Claim[]): string {
  const rating = result.report?.rating.value;
  if (!rating) return t("The numbers of this statement do not allow a rating.");
  const weak = list.filter((c) => c.tone === "weak");
  const pick = (weak.length ? weak : list).slice(0, 2).map((c) => c.head);
  return pick.length ? `${pick.join(". ")}.` : "";
}

export interface Part {
  key: string;
  label: string;
  czk: number;
}

/** The two sides of the balance sheet for the structure chart; null when the main lines are missing. */
export function structure(result: ResultView): { assets: Part[]; financing: Part[]; total: number } | null {
  const get = (key: string) => amountOf(result, key) ?? 0;
  const total = amountOf(result, "total_assets");
  const fixed = amountOf(result, "fixed_assets");
  const current = amountOf(result, "current_assets");
  const equity = amountOf(result, "equity");
  const due = amountOf(result, "liabilities_short_term");
  if (total === null || total <= 0 || fixed === null || current === null || equity === null || due === null) return null;
  const group = Math.min(Math.max(get("group_payables_short_term"), 0), due);
  const long = get("provisions") + get("liabilities_long_term");
  const other = total - equity - long - due;
  const positive = (parts: Part[]) => parts.filter((p) => p.czk > total * 0.002);
  return {
    total,
    assets: positive([
      { key: "fixed", label: t("fixed assets"), czk: fixed },
      { key: "current", label: t("current assets"), czk: current },
      { key: "rest", label: t("other"), czk: total - fixed - current },
    ]),
    financing: positive([
      { key: "equity", label: t("equity"), czk: equity },
      { key: "long", label: t("long-term and provisions"), czk: long },
      { key: "group", label: t("short-term, owed to the group"), czk: group },
      { key: "short", label: group ? t("other short-term") : t("short-term"), czk: due - group },
      { key: "rest", label: t("other"), czk: other },
    ]),
  };
}

export interface Step {
  label: string;
  czk: number;
  from: number;
  to: number;
  total: boolean;
}

/** From the operating result to the profit; null when a line is missing or the lines do not add up. */
export function bridge(result: ResultView): Step[] | null {
  const operating = amountOf(result, "operating_result");
  const financial = amountOf(result, "financial_result");
  const beforeTax = amountOf(result, "profit_before_tax");
  const profit = amountOf(result, "profit_after_tax") ?? amountOf(result, "profit_for_period");
  const interest = amountOf(result, "interest_expense");
  if (operating === null || beforeTax === null || profit === null) return null;
  const fin = financial ?? beforeTax - operating;
  const tax = profit - beforeTax;
  const parts: [string, number][] = interest !== null && interest > 0
    ? [[t("Interest"), -interest], [t("Other financial"), fin + interest], [t("Tax"), tax]]
    : [[t("Financial"), fin], [t("Tax"), tax]];
  const tolerance = 2 * (result.statements.metadata.unit_multiplier ?? 1);
  if (Math.abs(operating + fin - beforeTax) > tolerance) return null; // a misread line: the chart would lie
  const steps: Step[] = [{ label: t("Operating result"), czk: operating, from: 0, to: operating, total: true }];
  let at = operating;
  for (const [label, czk] of parts) {
    steps.push({ label, czk, from: at, to: at + czk, total: false });
    at += czk;
  }
  steps.push({ label: t("Profit"), czk: profit, from: 0, to: profit, total: true });
  return steps;
}
