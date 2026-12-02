import { bridge, structure, type Part } from "../lib/evidence";
import { formatNumber, formatRatio } from "../lib/format";
import { t } from "../lib/i18n";
import { dataText, ratioName } from "../lib/messages";
import { ratioLight } from "../lib/summary";
import type { Light, Ratio, ResultView } from "../types";

/** One scale for a whole chart, by its largest amount: billions, millions or thousands of Kč. */
function scaleOf(largest: number): { unit: string; text: (czk: number) => string } {
  const abs = Math.abs(largest);
  const [unit, by, decimals] = abs >= 1e10 ? [t("bn Kč"), 1e9, 1] as const
    : abs >= 1e8 ? [t("m Kč"), 1e6, 0] as const
      : abs >= 1e6 ? [t("m Kč"), 1e6, 1] as const
        : [t("tis. Kč"), 1e3, 0] as const;
  return { unit, text: (czk) => formatNumber(czk / by, decimals) };
}

function Bar({ parts, total, unit, text }: { parts: Part[]; total: number; unit: string; text: (czk: number) => string }) {
  return (
    <div className="stack-bar" role="img" aria-label={parts.map((p) => `${p.label} ${text(p.czk)} ${unit}`).join(", ")}>
      {parts.map((p) => {
        const share = p.czk / total;
        return (
          <div key={p.key} className={`part ${p.key}`} style={{ flexGrow: p.czk }} title={`${p.label}: ${text(p.czk)} ${unit}, ${formatNumber(share * 100)} %`}>
            {share > 0.045 && <strong className="num">{text(p.czk)}</strong>}
            {share > 0.09 && <span>{p.label}</span>}
          </div>
        );
      })}
    </div>
  );
}

/** What the company owns against what pays for it: the two sides of the balance sheet on one scale. */
export function Structure({ result }: { result: ResultView }) {
  const s = structure(result);
  if (!s) return null;
  const { unit, text } = scaleOf(s.total);
  const fixed = s.assets.find((p) => p.key === "fixed")?.czk ?? 0;
  const lasting = s.financing.filter((p) => p.key === "equity" || p.key === "long").reduce((sum, p) => sum + p.czk, 0);
  return (
    <section className="panel chart" aria-labelledby="structure-title">
      <h2 id="structure-title">{fixed > lasting ? t("Fixed assets stand partly on short-term money") : t("Fixed assets are covered by long-term money")}</h2>
      <p className="muted">{t("Balance sheet, {unit}, total {total}", { unit, total: text(s.total) })}</p>
      <div className="structure">
        <span>{t("Assets")}</span>
        <Bar parts={s.assets} total={s.total} unit={unit} text={text} />
        <span>{t("Financed by")}</span>
        <Bar parts={s.financing} total={s.total} unit={unit} text={text} />
      </div>
    </section>
  );
}

/** From the operating result to the profit. Not shown when the lines do not add up. */
export function Bridge({ result }: { result: ResultView }) {
  const steps = bridge(result);
  if (!steps) return null;
  const values = steps.flatMap((s) => [s.from, s.to]);
  const top = Math.max(...values, 0);
  const bottom = Math.min(...values, 0);
  const range = top - bottom || 1;
  const { unit, text } = scaleOf(Math.min(Math.max(Math.abs(top), Math.abs(bottom)), 9e9)); // up to billions in millions
  const pos = (v: number) => ((v - bottom) / range) * 100;
  return (
    <section className="panel chart bridge-panel" aria-labelledby="bridge-title">
      <h2 id="bridge-title">{t("From operating result to profit")}</h2>
      <p className="muted">{t("{unit}, current year", { unit })}</p>
      <div className="bridge" style={{ gridTemplateColumns: `repeat(${steps.length}, minmax(0, 1fr))` }}>
        {steps.map((s) => {
          const low = Math.min(s.from, s.to);
          const high = Math.max(s.from, s.to);
          const label = `${!s.total && s.czk > 0 ? "+" : ""}${text(s.czk)}`;
          return (
            <div key={s.label} className="bridge-col">
              <div className="bridge-plot">
                <span className="bridge-zero" style={{ bottom: `${pos(0)}%` }} aria-hidden="true" />
                <span className={`bridge-bar ${s.total ? "total" : s.czk < 0 ? "down" : "up"}`} style={{ bottom: `${pos(low)}%`, height: `max(3px, ${pos(high) - pos(low)}%)` }} aria-hidden="true" />
                <span className="bridge-value num" style={{ bottom: `calc(${pos(high)}% + 4px)` }}>{label}</span>
              </div>
              <span className="bridge-label">{s.label}</span>
            </div>
          );
        })}
      </div>
    </section>
  );
}

const WORD: Record<Light, string> = { green: "Good", amber: "Watch", red: "Weak" };
const STATE_CLASS: Record<string, string> = { Good: "good", Watch: "watch", Weak: "weak", Verify: "verify" };
const stateText = (state: string) => ({ Good: t("Good"), Watch: t("Watch"), Weak: t("Weak"), Verify: t("Verify") } as Record<string, string>)[state] ?? state;
const UNLIMITED = { x: 2, "%": 25, days: 120 } as const;

/** Every ratio against its limit and against the year before, on one line. */
export function RatioBars({ result }: { result: ResultView }) {
  const ratios = result.ratios?.ratios ?? [];
  if (ratios.length === 0) return null;
  const industry = result.benchmarks?.industry_benchmarks ?? {};
  return (
    <section className="panel chart" aria-labelledby="ratios-title">
      <h2 id="ratios-title">{t("Ratios against the limits")}</h2>
      <p className="muted">{t("Line: limit of a good value. Dot: current year. Ring: year before.")}{Object.keys(industry).length > 0 && ` ${t("Triangle: industry.")}`}</p>
      <ul className="ratio-bars">
        {ratios.map((r) => <RatioLine key={r.key} result={result} ratio={r} industry={industry[r.key]?.value} />)}
      </ul>
      {result.benchmarks?.source && <p className="faint small">{t("Limits:")} {dataText(result.benchmarks.source)}.</p>}
    </section>
  );
}

function RatioLine({ result, ratio, industry }: { result: ResultView; ratio: Ratio; industry?: number }) {
  const limits = result.limits?.ratios[ratio.key];
  const good = limits ? limits.limits[0] : null;
  const value = ratio.current.value;
  const prior = ratio.prior.value;
  const light = ratioLight(result, ratio);
  const state = value === null ? "–" : ratio.current.flag === "unreliable" ? "Verify" : light ? WORD[light] : "";
  const known = [value, prior, good, industry].filter((x): x is number => x !== null && x !== undefined);
  const low = Math.min(0, ...known) * 1.1;
  const high = Math.max(good !== null ? good * 1.6 : UNLIMITED[ratio.unit], ...known.map((x) => x * 1.08));
  const at = (x: number) => ((x - low) / (high - low || 1)) * 100;
  return (
    <li>
      <span className="ratio-name" title={ratio.formula}>{ratioName(ratio.key, ratio.name)}{limits?.rule === "lower" && <span className="faint"> {t("lower is better")}</span>}</span>
      <span
        className="ratio-track"
        role="img"
        aria-label={`${ratioName(ratio.key, ratio.name)} ${formatRatio(value, ratio.unit)}, ${t("year before")} ${formatRatio(prior, ratio.unit)}${good !== null ? `, ${t("limit")} ${formatRatio(good, ratio.unit)}` : ""}${industry !== undefined ? `, ${t("industry")} ${formatRatio(industry, ratio.unit)}` : ""}`}
      >
        <span className="ratio-axis" />
        {good !== null && <span className="ratio-limit" style={{ left: `${at(good)}%` }} />}
        {industry !== undefined && <span className="ratio-industry" style={{ left: `${at(industry)}%` }} />}
        {prior !== null && <span className="ratio-ring" style={{ left: `${at(prior)}%` }} />}
        {value !== null && <span className="ratio-dot" style={{ left: `${at(value)}%` }} />}
      </span>
      <strong className="num ratio-value">{formatRatio(value, ratio.unit)}</strong>
      <span className={`ratio-state ${STATE_CLASS[state] ?? ""}`} title={ratio.current.reason ?? undefined}>{stateText(state)}</span>
    </li>
  );
}
