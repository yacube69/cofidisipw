import { useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { api } from "../lib/api";
import { modelName } from "../lib/evidence";
import { formatAmount, formatNumber, parseAmount, unitLabel } from "../lib/format";
import { accountingChecks, CONFIDENCE_LABEL, PERIOD_LABEL, type Confidence, type ValueRow } from "../lib/values";
import type { CheckResult, LineDef, Period, ResultView } from "../types";
import { Status } from "./ui";

interface Props {
  result: ResultView;
  rows: ValueRow[];
  dictionary: LineDef[];
  selectedId: string | null;
  onSelect: (rowId: string | null) => void;
  /** Confirm or correct a value by hand (CIPW-42): the amount in CZK. */
  onCorrect?: (row: ValueRow, czk: number) => Promise<void>;
}

type Tab = "assets" | "liabilities" | "income" | "checks";
type Zoom = 1 | 1.5 | 2;
const TABS: [Tab, string][] = [["assets", "Assets"], ["liabilities", "Equity and liabilities"], ["income", "Income statement"], ["checks", "Checks"]];
const TONE: Record<Confidence, "ok" | "warn" | "bad"> = { high: "ok", check: "warn", review: "bad", manual: "ok" };
const WORST: Confidence[] = ["review", "check", "manual", "high"];
const PERIODS: Period[] = ["gross", "adjustment", "current", "prior"];

interface Line {
  key: string;
  tab: Exclude<Tab, "checks">;
  code: string;
  czech: string;
  english: string;
  depth: number;
  cells: Partial<Record<Period, ValueRow>>;
  state: Confidence;
}

function lines(rows: ValueRow[], dictionary: LineDef[]): Line[] {
  const defs = new Map(dictionary.map((d, i) => [d.key, { ...d, order: i }]));
  const out = new Map<string, Line & { order: number }>();
  for (const r of rows) {
    const def = defs.get(r.key);
    const code = def?.code || r.code;
    let line = out.get(r.key);
    if (!line) {
      const tab = r.statement === "income_statement" ? "income" : def?.side === "liabilities" ? "liabilities" : "assets";
      line = {
        key: r.key, tab, code, czech: r.officialLabel || r.readLabel || r.name, english: r.name,
        depth: code.split(".").filter(Boolean).length, cells: {}, state: "high", order: def?.order ?? 10_000 + out.size,
      };
      out.set(r.key, line);
    }
    line.cells[r.period] = r;
  }
  for (const line of out.values()) {
    const states = Object.values(line.cells).map((c) => c!.confidence);
    line.state = WORST.find((w) => states.includes(w)) ?? "high";
  }
  return [...out.values()].sort((a, b) => a.order - b.order);
}

const mainCell = (line: Line): ValueRow | null =>
  line.cells.current ?? line.cells.prior ?? line.cells.gross ?? line.cells.adjustment ?? null;

/** The statement as a table of two years; a line shows its place on the page, its checks and what uses it (CIPW-65). */
export function Workbench({ result, rows, dictionary, selectedId, onSelect, onCorrect }: Props) {
  const all = useMemo(() => lines(rows, dictionary), [rows, dictionary]);
  const names = useMemo(() => new Map(all.map((l) => [l.key, l.english])), [all]);
  const selected = rows.find((r) => r.id === selectedId) ?? null;
  const selectedLine = selected ? all.find((l) => l.key === selected.key) ?? null : null;
  const [tab, setTab] = useState<Tab>(selectedLine?.tab ?? "assets");
  const [onlyDoubt, setOnlyDoubt] = useState(false);
  const unit = result.statements.metadata.unit_multiplier;
  const checks = accountingChecks(result.validation?.checks ?? []);
  const failed = checks.filter((c) => !c.passed && c.severity === "error").length;
  const toVerify = rows.filter((r) => r.confidence === "review").length;
  const shown = all.filter((l) => l.tab === tab && (!onlyDoubt || l.state === "review" || l.state === "check"));

  // a value picked elsewhere (case file, checks) opens its part of the statement
  useEffect(() => {
    if (selectedLine && tab !== "checks") setTab(selectedLine.tab);
  }, [selectedId]);

  const move = (e: KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const i = shown.findIndex((l) => l.key === selected?.key);
    const next = shown[e.key === "ArrowDown" ? Math.min(shown.length - 1, i + 1) : Math.max(0, i - 1)];
    const cell = next && mainCell(next);
    if (cell) onSelect(cell.id);
  };

  return (
    <div className="workbench">
      <section className="wb-main" aria-label="Statement">
        <div className="wb-bar">
          <div className="tabs" role="group" aria-label="Part of the statement">
            {TABS.map(([key, label]) => (
              <button key={key} type="button" aria-pressed={tab === key} onClick={() => setTab(key)}>
                {label}{key === "checks" && failed > 0 && <span className="count bad">{failed}</span>}
              </button>
            ))}
          </div>
          {tab !== "checks" && (
            <label className="toggle"><input type="checkbox" checked={onlyDoubt} onChange={(e) => setOnlyDoubt(e.target.checked)} />Only lines to look at</label>
          )}
        </div>
        {tab === "checks" ? (
          <Checks checks={checks} names={names} unit={unit} onShow={(id) => {
            const row = rows.find((r) => r.id === id);
            const line = row && all.find((l) => l.key === row.key);
            if (line) setTab(line.tab);
            onSelect(id);
          }} rows={rows} />
        ) : (
          <div className="wb-table" tabIndex={0} onKeyDown={move} aria-label="Lines, use arrow keys to move">
            <table className="statement">
              <thead><tr><th>Line</th><th className="r">Current</th><th className="r">Year before</th><th className="r">Change</th><th>Status</th></tr></thead>
              <tbody>
                {shown.map((l) => {
                  const cur = l.cells.current?.value.value ?? null;
                  const prior = l.cells.prior?.value.value ?? null;
                  const change = cur !== null && prior !== null && prior !== 0 ? (cur - prior) / Math.abs(prior) : null;
                  const cell = mainCell(l);
                  return (
                    <tr key={l.key} aria-selected={l.key === selected?.key} onClick={() => cell && onSelect(cell.id)}>
                      <td style={{ paddingLeft: 12 + Math.max(l.depth - 1, 0) * 16 }} className={l.depth <= 1 ? "main" : ""}>
                        <button type="button" onClick={() => cell && onSelect(cell.id)}>
                          <span className="code">{l.code}</span> {l.czech} <span className="sub-en">{l.english}</span>
                        </button>
                      </td>
                      <td className="r num">{formatAmount(cur, unit)}</td>
                      <td className="r num muted">{formatAmount(prior, unit)}</td>
                      <td className="r num">{change === null ? "–" : `${change > 0 ? "+" : ""}${formatNumber(change * 100, 1)} %`}</td>
                      <td><span className={`state ${l.state}`}>{l.state === "review" ? "Verify" : CONFIDENCE_LABEL[l.state]}</span></td>
                    </tr>
                  );
                })}
                {shown.length === 0 && <tr><td colSpan={5} className="muted">{onlyDoubt ? "No line to look at in this part." : "No line was read in this part."}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
        <footer className="wb-foot">
          <span>Amounts in {unitLabel(unit)}, net</span>
          <span>{checks.filter((c) => c.severity === "error").length - failed} of {checks.filter((c) => c.severity === "error").length} accounting checks hold</span>
          {failed > 0 && <span className="bad">{failed} {failed === 1 ? "fails" : "fail"}</span>}
          {toVerify > 0 && <span>{toVerify} values to verify</span>}
        </footer>
      </section>

      <Inspector result={result} rows={rows} line={selectedLine} row={selected} unit={unit} checks={checks} onSelect={onSelect} onCorrect={onCorrect} />
    </div>
  );
}

function statementPages(result: ResultView): number[] {
  return [...new Set(["balance_sheet", "income_statement"].flatMap((s) => result.pages[s] ?? []))];
}

function Inspector({ result, rows, line, row, unit, checks, onSelect, onCorrect }: {
  result: ResultView;
  rows: ValueRow[];
  line: Line | null;
  row: ValueRow | null;
  unit: number | null;
  checks: CheckResult[];
  onSelect: (id: string | null) => void;
  onCorrect?: (row: ValueRow, czk: number) => Promise<void>;
}) {
  const pages = useMemo(() => statementPages(result), [result]);
  const [page, setPage] = useState<number>(row?.value.page ?? pages[0] ?? 1);
  const [zoom, setZoom] = useState<Zoom>(1.5);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const boxes = useRef(new Map<string, SVGRectElement>());
  const size = result.page_sizes[String(page)];

  useEffect(() => {
    if (row?.value.page) setPage(row.value.page);
  }, [row?.id]);
  useEffect(() => {
    if (row) boxes.current.get(row.id)?.scrollIntoView({ block: "center", inline: "center", behavior: "smooth" });
  }, [row?.id, page, zoom]);

  const save = async (czk: number) => {
    if (!row || !onCorrect) return;
    setSaving(true);
    setError("");
    try {
      await onCorrect(row, czk);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <aside className="wb-side" aria-label="Page and selected line">
      <div className="wb-viewer">
        <div className="viewer-bar">
          <div className="tabs small" role="group" aria-label="Page">
            {pages.map((p) => <button key={p} type="button" aria-pressed={page === p} onClick={() => setPage(p)}>p. {p}</button>)}
          </div>
          <div className="tabs small" role="group" aria-label="Zoom">
            {([1, 1.5, 2] as Zoom[]).map((z) => <button key={z} type="button" aria-pressed={zoom === z} onClick={() => setZoom(z)}>{z === 1 ? "Fit" : `${z * 100} %`}</button>)}
          </div>
        </div>
        <div className="viewer-scroll">
          {pages.length === 0 ? <p className="muted">No statement page was found in this PDF.</p> : (
            <div className="page" style={{ width: `${zoom * 100}%`, aspectRatio: size ? `${size[0]} / ${size[1]}` : undefined }}>
              <img src={api.pageUrl(result.id, page)} alt={`Page ${page} of ${result.file}`} />
              {size && (
                <svg viewBox={`0 0 ${size[0]} ${size[1]}`} preserveAspectRatio="none" role="group" aria-label="Value boxes">
                  {rows.filter((r) => r.value.page === page && r.value.bbox).map((r) => {
                    const b = r.value.bbox!;
                    return (
                      <rect key={r.id} ref={(el) => { if (el) boxes.current.set(r.id, el); else boxes.current.delete(r.id); }}
                        className={`vbox ${r.confidence}${r.id === row?.id ? " selected" : ""}`}
                        x={b.x0 - 1.5} y={b.y0 - 1.5} width={b.x1 - b.x0 + 3} height={b.y1 - b.y0 + 3} rx={1.5} onClick={() => onSelect(r.id)}>
                        <title>{`${r.name} (${PERIOD_LABEL[r.period]}): ${r.value.raw ?? ""}`}</title>
                      </rect>
                    );
                  })}
                </svg>
              )}
            </div>
          )}
        </div>
      </div>

      {line && row ? (
        <div className="wb-detail" aria-live="polite">
          <div className="wb-title">
            <h2>{line.czech}</h2>
            <Status tone={TONE[row.confidence]}>{CONFIDENCE_LABEL[row.confidence]}</Status>
          </div>
          <p className="muted">{[line.code, line.english, row.value.page && `page ${row.value.page}`].filter(Boolean).join(", ")}</p>
          <div className="tabs small cells" role="group" aria-label="Amounts of this line">
            {PERIODS.filter((p) => line.cells[p]).map((p) => (
              <button key={p} type="button" aria-pressed={row.period === p} onClick={() => onSelect(line.cells[p]!.id)}>
                {PERIOD_LABEL[p]} <span className="num">{formatAmount(line.cells[p]!.value.value, unit)}</span>
              </button>
            ))}
          </div>
          <p className="big-number num">{formatAmount(row.value.value, unit)} <span className="faint">{unitLabel(unit)}</span></p>
          {onCorrect && <ReviewForm key={`${row.id}:${row.value.value}`} row={row} unit={unit} saving={saving} error={error} onSave={save} />}
          <TakesPart checks={checks} row={row} />
          <UsedBy result={result} row={row} />
          <details>
            <summary>How it was read</summary>
            <dl>
              <dt>Printed text</dt><dd className="mono">{row.value.raw ?? "–"}</dd>
              <dt>Label on the page</dt><dd>{row.readLabel || "–"}</dd>
              <dt>In CZK</dt><dd className="num">{row.value.value === null ? "–" : formatNumber(row.value.value)}</dd>
              <dt>Source</dt><dd>{row.value.source === "manual" ? "checked by hand in the app" : row.value.source === "ocr" ? `OCR, confidence ${row.value.ocr_conf?.toFixed(0) ?? "–"}` : "text layer"}</dd>
              <dt>Line match</dt><dd>{row.value.match_score?.toFixed(0) ?? "–"} / 100</dd>
              {row.value.confirmed_by && (row.failedChecks.length === 0 || row.value.source === "manual") && (<><dt>Confirmed by</dt><dd>{row.value.confirmed_by}</dd></>)}
              {row.value.note && (<><dt>Note</dt><dd>{row.value.note}</dd></>)}
            </dl>
          </details>
        </div>
      ) : (
        <p className="muted wb-hint">Pick a line in the table or a box on the page to see where the number came from, which checks it takes part in and what uses it.</p>
      )}
    </aside>
  );
}

function TakesPart({ checks, row }: { checks: CheckResult[]; row: ValueRow }) {
  const mine = checks.filter((c) => c.severity === "error" && (c.terms?.length
    ? c.terms.some((t) => t.key === row.key && t.period === row.period)
    : c.fields.includes(row.key) && (c.period === row.period || c.period === null)));
  if (mine.length === 0) return <p className="muted">No accounting check uses this amount.</p>;
  return (
    <section>
      <h3>Takes part in</h3>
      <ul className="plain-list">
        {mine.map((c, i) => <li key={i}><span>{c.name}</span><span className={c.passed ? "holds" : "fails"}>{c.passed ? "Holds" : "Fails"}</span></li>)}
      </ul>
    </section>
  );
}

function UsedBy({ result, row }: { result: ResultView; row: ValueRow }) {
  if (row.period !== "current" && row.period !== "prior") return null;
  const period = row.period;
  const used = [
    ...(result.ratios?.ratios ?? []).filter((r) => row.key in (r[period].inputs ?? {})).map((r) => r.name),
    ...(result.bankruptcy?.models ?? []).filter((m) => row.key in (m[period].inputs ?? {})).map((m) => modelName(m.key, m.name)),
  ];
  return (
    <section>
      <h3>Used by</h3>
      <p>{used.length ? used.join(", ") : "No ratio or model."}</p>
    </section>
  );
}

/** Confirm the value as read or type the right one (CIPW-42): checks, ratios and the assessment are computed again. */
function ReviewForm({ row, unit, saving, error, onSave }: { row: ValueRow; unit: number | null; saving: boolean; error: string; onSave: (czk: number) => void }) {
  const v = row.value;
  const initial = v.value === null ? "" : formatAmount(v.value, unit);
  const [text, setText] = useState(initial);
  const amount = parseAmount(text);
  const czk = amount === undefined ? undefined : Math.round(amount * (unit || 1));
  const same = czk === v.value;
  const toLook = row.confidence === "review" || row.confidence === "check";
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (czk !== undefined && (!same || toLook)) onSave(czk);
  };
  return (
    <form className="review-form" onSubmit={submit} aria-label={`Check ${row.name}`}>
      <label className="field">
        <span>{toLook ? "Is this the amount on the page?" : "Correct this value"} ({unitLabel(unit)})</span>
        <input value={text} onChange={(e) => setText(e.target.value)} inputMode="decimal" aria-invalid={czk === undefined} />
        {czk === undefined && <span className="error">Enter a number, e.g. 1 234 or −56</span>}
      </label>
      {v.candidates.length > 0 && (
        <div className="readings">
          Other readings:
          {v.candidates.map((c) => <button key={c} type="button" className="btn small" onClick={() => setText(formatAmount(c, unit))}>{formatAmount(c, unit)}</button>)}
        </div>
      )}
      <div className="actions">
        {same ? (
          toLook && <button type="submit" className="btn primary" disabled={saving}>Confirm value</button>
        ) : (
          <>
            <button type="submit" className="btn primary" disabled={saving || czk === undefined}>Save correction</button>
            <button type="button" className="btn ghost" onClick={() => setText(initial)} disabled={saving}>Undo</button>
          </>
        )}
      </div>
      {saving && <p className="faint small">Computing the checks and ratios again…</p>}
      {error && <p className="error" role="alert">{error}</p>}
    </form>
  );
}

const CHECK_PERIOD = { current: "Current year", prior: "Year before", gross: "Gross" } as const;

function Checks({ checks, names, unit, rows, onShow }: { checks: CheckResult[]; names: Map<string, string>; unit: number | null; rows: ValueRow[]; onShow: (id: string) => void }) {
  const failed = checks.filter((c) => !c.passed);
  const [onlyFailed, setOnlyFailed] = useState(failed.length > 0);
  const shown = onlyFailed ? failed : checks;
  if (checks.length === 0) return <div className="empty"><h2>No checks ran</h2><p>Too few lines were read to test any accounting identity.</p></div>;
  return (
    <div className="wb-checks">
      <p className="muted">
        Each check tests an identity the statement must satisfy. A failed one means that at least one of its amounts was read wrong, or that the statement itself does not add up. Sums allow ±1 {unitLabel(unit)} for rounding.
      </p>
      <div className="tabs small" role="group" aria-label="Show checks">
        <button type="button" aria-pressed={onlyFailed} onClick={() => setOnlyFailed(true)}>Failed <span className="num">{failed.length}</span></button>
        <button type="button" aria-pressed={!onlyFailed} onClick={() => setOnlyFailed(false)}>All <span className="num">{checks.length}</span></button>
      </div>
      <div className="table-scroll">
        <table className="statement checks">
          <thead><tr><th>Status</th><th>Check</th><th>Period</th><th className="r">Difference</th><th>Amounts</th></tr></thead>
          <tbody>
            {shown.map((c, i) => {
              const cells = c.terms?.length
                ? c.terms.map((t) => ({ id: `${t.key}:${t.period}`, key: t.key, period: t.period }))
                : c.fields.map((f) => ({ id: `${f}:${c.period === "prior" ? "prior" : "current"}`, key: f, period: "current" as Period }));
              const oneLine = cells.length > 1 && cells.every((x) => x.key === cells[0].key);
              return (
                <tr key={i}>
                  <td><Status tone={c.passed ? "ok" : c.severity === "error" ? "bad" : "warn"}>{c.passed ? "Holds" : c.severity === "error" ? "Fails" : "Warning"}</Status></td>
                  <td>{c.name}{c.message && <span className="sub">{c.message}</span>}</td>
                  <td>{c.period ? CHECK_PERIOD[c.period] : "–"}</td>
                  <td className="r num">{c.difference === null || c.passed ? "–" : formatAmount(c.difference, unit)}</td>
                  <td>
                    <div className="chips">
                      {cells.filter((x) => rows.some((r) => r.id === x.id)).map((x) => (
                        <button key={x.id} type="button" className="chip" onClick={() => onShow(x.id)} title="Show on the page">
                          {oneLine ? PERIOD_LABEL[x.period] : names.get(x.key) ?? x.key}
                        </button>
                      ))}
                    </div>
                  </td>
                </tr>
              );
            })}
            {shown.length === 0 && <tr><td colSpan={5}><Status tone="ok">Every check holds</Status></td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
