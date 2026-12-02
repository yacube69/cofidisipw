import { formatNumber } from "../lib/format";
import { t } from "../lib/i18n";
import type { ModelLimits } from "../types";

interface Props extends ModelLimits {
  name: string;
  score: number | null;
  prior?: number | null;
  large?: boolean;
}

/** A bankruptcy score on its zones. The zones are named below the bar, so the position never depends on colour. */
export function Gauge({ name, score, prior = null, distress, safe, higher_is_safer, large = false }: Props) {
  const known = [score, prior, distress, safe].filter((x): x is number => x !== null);
  const span = Math.abs(safe - distress) || 1;
  const low = Math.min(...known, Math.min(distress, safe) - span * 0.9);
  const high = Math.max(...known, Math.max(distress, safe) + span * 0.7);
  // an axis always runs from distress on the left to safe on the right
  const at = (x: number) => ((higher_is_safer ? x - low : high - x) / (high - low)) * 100;
  const a = at(distress);
  const b = at(safe);
  const text = score === null ? t("not computed") : formatNumber(score, 2);
  return (
    <div className={`gauge${large ? " large" : ""}`}>
      <div className="gauge-head"><span>{name}</span><strong className="num">{score === null ? "–" : text}</strong></div>
      <div
        className="gauge-bar"
        role="img"
        aria-label={`${name} ${text}${prior !== null ? `, ${t("{x} the year before", { x: formatNumber(prior, 2) })}` : ""}; ${higher_is_safer ? t("distress below {d}, safe above {s}", { d: formatNumber(distress, 2), s: formatNumber(safe, 2) }) : t("distress above {d}, safe below {s}", { d: formatNumber(distress, 2), s: formatNumber(safe, 2) })}`}
      >
        <span className="z distress" style={{ width: `${a}%` }} />
        <span className="z grey" style={{ left: `${a}%`, width: `${b - a}%` }} />
        <span className="z safe" style={{ left: `${b}%`, width: `${100 - b}%` }} />
        {prior !== null && <span className="mark prior" style={{ left: `${at(prior)}%` }} />}
        {score !== null && <span className="mark" style={{ left: `${at(score)}%` }} />}
      </div>
      <div className="gauge-zones" aria-hidden="true">
        <span style={{ width: `${a}%` }}>{t("distress")}</span>
        <span style={{ width: `${b - a}%` }}>{t("grey")}</span>
        <span style={{ width: `${100 - b}%` }}>{t("safe")}</span>
      </div>
    </div>
  );
}
