import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { api, type Amount } from "../lib/api";
import { formatAmount, parseAmount, unitLabel } from "../lib/format";
import { caseOf, href } from "../lib/route";
import { checkTitle, PERIOD_LABEL, type ValueRow } from "../lib/values";
import type { CheckResult, LineDef, ResultView, ReviewTask } from "../types";
import { PageSource } from "./PageSource";
import { TopBar } from "./TopBar";

interface Props {
  result: ResultView;
  rows: ValueRow[];
  dictionary: LineDef[];
  canVerify: boolean;
  /** Save amounts (in CZK) as checked on the page; the new result is shown when it resolves. */
  onSave: (values: Amount[]) => Promise<void>;
}

const cellId = (c: { key: string; period: string }) => `${c.key}:${c.period}`;
const TRIAL_DELAY = 180; // ms after the last key before the checks are tried with the typed amounts
const RISK = { high: "High risk", medium: "Medium risk", low: "Low risk" } as const;

/** The doubted amounts, one failed check after another, next to the printed row (CIPW-65). */
export function ReviewDesk({ result, rows, dictionary, canVerify, onSave }: Props) {
  const [tasks, setTasks] = useState<ReviewTask[] | null>(null);
  const [total, setTotal] = useState(0);
  const [current, setCurrent] = useState<string | null>(null);
  const [cell, setCell] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [tried, setTried] = useState<CheckResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const skipped = useRef(new Set<string>());
  const unit = result.statements.metadata.unit_multiplier;
  const names = useMemo(() => new Map(dictionary.map((d) => [d.key, d.en])), [dictionary]);
  const byId = useMemo(() => new Map(rows.map((r) => [r.id, r])), [rows]);

  useEffect(() => {
    let alive = true;
    api.review(result.id)
      .then((list) => {
        if (!alive) return;
        setTasks(list);
        setTotal((t) => Math.max(t, list.length));
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [result]);

  const task = tasks?.find((t) => t.id === current) ?? tasks?.find((t) => !skipped.current.has(t.id)) ?? tasks?.[0] ?? null;
  // the amount to look at first: the suggested one, else the one OCR was least sure of
  const firstCell = task
    ? task.suggestion
      ? cellId(task.suggestion)
      : [...task.values].map(cellId).filter((id) => byId.has(id)).sort((a, b) => conf(byId.get(a)!) - conf(byId.get(b)!))[0] ?? null
    : null;
  const activeId = cell && task?.values.some((v) => cellId(v) === cell) ? cell : firstCell;
  const row = activeId ? byId.get(activeId) ?? null : null;

  // before the new task is painted: an amount typed right after it must not be cleared
  useLayoutEffect(() => {
    setCell(null);
    setDrafts({});
    setTried(null);
    setError("");
  }, [task?.id]);

  const amountOf = useCallback((id: string): number | null | undefined => {
    const read = byId.get(id)?.value.value ?? null;
    const text = drafts[id];
    if (text === undefined) return read;
    const typed = parseAmount(text);
    return typed === undefined ? undefined : Math.round(typed * (unit || 1));
  }, [byId, drafts, unit]);

  const cells = task ? task.values.map(cellId).filter((id) => byId.has(id)) : [];
  const invalid = cells.some((id) => amountOf(id) === undefined);
  const changed: Amount[] = cells
    .filter((id) => drafts[id] !== undefined && amountOf(id) !== undefined && amountOf(id) !== byId.get(id)!.value.value)
    .map((id) => ({ key: byId.get(id)!.key, period: byId.get(id)!.period, value: amountOf(id) as number }));
  const changedKey = JSON.stringify(changed);

  // what the checks would say with the typed amounts; nothing is saved
  useEffect(() => {
    const values = JSON.parse(changedKey) as Amount[];
    if (!task?.check || values.length === 0) {
      setTried(null);
      return;
    }
    let alive = true;
    const timer = window.setTimeout(() => {
      api.trial(result.id, values).then((checks) => alive && setTried(checks)).catch((e: Error) => alive && setError(e.message));
    }, TRIAL_DELAY);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [changedKey, task?.id, result.id]);

  const check = task?.check
    ? tried?.find((c) => c.name === task.check!.name && c.period === task.check!.period) ?? task.check
    : null;
  const holds = check?.passed ?? false;
  const pending = changed.length > 0 && tried === null && !!task?.check;

  const save = async (values: Amount[]) => {
    if (!task || values.length === 0) return;
    setBusy(true);
    setError("");
    try {
      setCurrent(null);
      await onSave(values);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const all = (): Amount[] => cells.map((id) => ({ key: byId.get(id)!.key, period: byId.get(id)!.period, value: amountOf(id) as number }));
  // Enter saves only what the check supports: amounts of a failing check are confirmed with their own button
  const ready = !!task && !busy && !invalid && !pending && canVerify && (task.kind === "value" || (holds && changed.length > 0));
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (ready) void save(task!.kind === "check" ? changed : all());
  };
  const skip = () => {
    if (!task || !tasks) return;
    skipped.current.add(task.id);
    const i = tasks.findIndex((t) => t.id === task.id);
    setCurrent(tasks[(i + 1) % tasks.length]?.id ?? null);
  };

  const options = row ? readings(row, unit) : [];
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
      if (typing || e.ctrlKey || e.metaKey || e.altKey || !task) return;
      if (e.key === "Enter" && !(e.target instanceof HTMLButtonElement) && !(e.target instanceof HTMLAnchorElement)) submit();
      else if (e.key.toLowerCase() === "s") skip();
      else if (/^[1-9]$/.test(e.key) && activeId && options[Number(e.key) - 1]) {
        setDrafts((d) => ({ ...d, [activeId]: options[Number(e.key) - 1].text }));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const company = result.display_name ?? result.file;
  const done = tasks ? Math.max(total - tasks.length, 0) : 0;
  const progress = tasks ? `${done} of ${total} resolved` : "Loading";

  return (
    <div className="desk">
      <TopBar crumbs={[{ label: company, to: caseOf(result.id) }, { label: "Verify" }]}>
        {total > 0 && (
          <div className="desk-progress">
            <div role="img" aria-label={progress} className="desk-steps">
              {Array.from({ length: Math.min(total, 40) }, (_, i) => <span key={i} className={i < done ? "done" : ""} />)}
            </div>
            <span>{progress}</span>
          </div>
        )}
        <a className="btn" href={href(caseOf(result.id))}>Back to case file</a>
      </TopBar>

      {error && <div className="banner error" role="alert">{error}</div>}
      {tasks && tasks.length === 0 && (
        <main className="desk-done">
          <h1>Everything is verified</h1>
          <p>
            {result.report?.rating.value ? `${RISK[result.report.rating.value]} after the verification.` : "No rating is possible from this statement."}
          </p>
          <a className="btn primary" href={href(caseOf(result.id))}>Open case file</a>
        </main>
      )}

      {task && (
        <div className="desk-body">
          <nav className="desk-queue" aria-label="To verify">
            <p>{queueNote(tasks!)}</p>
            {tasks!.map((t) => (
              <button key={t.id} type="button" aria-current={t.id === task.id ? "true" : undefined} onClick={() => setCurrent(t.id)}>
                <span className="q-name">{taskTitle(t, names)}</span>
                <span className="q-sub">{taskSub(t, byId)}</span>
                <span className="q-tag">{skipped.current.has(t.id) && t.id !== task.id ? "Skipped" : t.kind === "check" ? "Fails" : "Doubted"}</span>
              </button>
            ))}
          </nav>

          <main className="desk-main">
            {row ? (
              <>
                <div className="desk-ask">
                  <h1>{row.name}, {PERIOD_LABEL[row.period].toLowerCase()}</h1>
                  <p className="muted">{[row.officialLabel, row.value.page && `page ${row.value.page}`, row.code].filter(Boolean).join(", ")}</p>
                </div>
                {row.value.page !== null && (
                  <PageSource result={result} page={row.value.page} bbox={row.value.bbox} zoom={1.08} height={230} label={`The row on page ${row.value.page} of ${result.file}`} />
                )}
                <form className="desk-form" onSubmit={submit}>
                  <div className="desk-read">
                    <h2>What is printed?</h2>
                    <div className="desk-options" role="group" aria-label="Readings">
                      {options.map((o, i) => (
                        <button key={o.text} type="button" className={o.derived ? "derived" : ""} aria-pressed={(drafts[activeId!] ?? formatAmount(row.value.value, unit)) === o.text}
                          onClick={() => setDrafts((d) => ({ ...d, [activeId!]: o.text }))} disabled={!canVerify}>
                          <span className="num">{o.text}</span>
                          <span className="why">{i + 1}. {o.why}</span>
                        </button>
                      ))}
                    </div>
                    {options.some((o) => o.derived) && (
                      <p className="desk-warning">
                        An amount the check needs was not read. Take it only when the page prints it: if another amount of the check is misread too, it is wrong.
                      </p>
                    )}
                    <label className="field">
                      <span>Amount, {unitLabel(unit)}</span>
                      <input inputMode="decimal" value={drafts[activeId!] ?? formatAmount(row.value.value, unit)} disabled={!canVerify}
                        onChange={(e) => setDrafts((d) => ({ ...d, [activeId!]: e.target.value }))} aria-invalid={amountOf(activeId!) === undefined} />
                      {amountOf(activeId!) === undefined && <span className="error">Enter a number, e.g. 1 234 or −56</span>}
                    </label>
                  </div>

                  {task.check && check && (
                    <section className={`desk-check ${holds ? "holds" : "fails"}`} aria-label="The check">
                      <h2>{holds ? "The check holds" : "The check fails"}</h2>
                      <Equation task={task} byId={byId} amountOf={amountOf} unit={unit} active={activeId} onPick={setCell} />
                      <p aria-live="polite">
                        {pending ? "Checking…" : holds
                          ? solvedNote(task, tried)
                          : check.difference !== null ? `Off by ${formatAmount(Math.abs(check.difference), unit)} ${unitLabel(unit)}. Pick an amount above to see it on the page.` : ""}
                      </p>
                    </section>
                  )}
                  <div className="desk-actions">
                    {canVerify ? (
                      <>
                        <button type="submit" className="btn primary" disabled={!ready}>
                          {busy ? "Saving…" : task.kind === "value" && changed.length === 0 ? "Confirm and next" : "Save and next"}
                        </button>
                        {task.kind === "check" && !holds && (
                          <button type="button" className="btn" disabled={busy || invalid || pending} onClick={() => void save(all())}
                            title="The page really prints these amounts, so the statement itself does not add up">
                            Confirm all {cells.length} amounts as printed
                          </button>
                        )}
                        <button type="button" className="btn" onClick={skip} disabled={busy}>Not readable, skip</button>
                        <span className="faint small">Enter saves, 1 to 9 choose an amount, S skips</span>
                      </>
                    ) : (
                      <span className="muted">Your role can read this but not verify it.</span>
                    )}
                  </div>
                </form>
              </>
            ) : (
              <div className="empty"><h2>No amount to show</h2><p>The lines of this check were not read. Check it on the page in the statement.</p></div>
            )}
          </main>
        </div>
      )}
    </div>
  );
}

function conf(row: ValueRow): number {
  if (row.value.source === "manual") return 1000; // checked already
  return row.value.ocr_conf ?? 100;
}

function taskTitle(t: ReviewTask, names: Map<string, string>): string {
  if (t.check) {
    const net = /^Net = gross − adjustment \((.+)\)$/.exec(t.check.name);
    if (net) return names.get(net[1]) ?? net[1];
    return checkTitle(t.check, names).replace(/: the lines do not add up$| does not hold$/, "");
  }
  return names.get(t.values[0].key) ?? t.values[0].key;
}

function taskSub(t: ReviewTask, byId: Map<string, ValueRow>): string {
  const pages = new Set(t.values.map((v) => byId.get(cellId(v))?.value.page).filter(Boolean));
  const when = t.check?.period === "prior" || (t.kind === "value" && t.values[0].period === "prior") ? ", year before" : "";
  return `${t.values.length} ${t.values.length === 1 ? "amount" : "amounts"}${pages.size ? `, page ${[...pages].join(", ")}` : ""}${when}`;
}

function queueNote(tasks: ReviewTask[]): string {
  const checks = tasks.filter((t) => t.kind === "check").length;
  const single = tasks.length - checks;
  const parts = [];
  if (checks) parts.push(`${checks} failed ${checks === 1 ? "check" : "checks"}`);
  if (single) parts.push(`${single} doubted ${single === 1 ? "amount" : "amounts"}`);
  return `${parts.join(" and ")} to verify. The right amount usually clears the whole check.`;
}

/** What the amount may be: as read, other readings, and what a check needs (never a reading). */
function readings(row: ValueRow, unit: number | null): { text: string; why: string; derived: boolean }[] {
  const v = row.value;
  const out: { text: string; why: string; derived: boolean }[] = [];
  const add = (czk: number, why: string, derived: boolean) => {
    const text = formatAmount(czk, unit);
    if (!out.some((o) => o.text === text)) out.push({ text, why, derived });
  };
  if (v.value !== null) {
    add(v.value, v.source === "manual" ? "checked by hand" : v.ocr_conf === null ? "as read" : `as read, OCR ${Math.round(v.ocr_conf)} % sure`, false);
  }
  for (const c of v.candidates) add(c, "another reading", false);
  for (const p of v.proposals ?? []) add(p, "the check needs it", true);
  return out.slice(0, 9);
}

function solvedNote(task: ReviewTask, tried: CheckResult[] | null): string {
  if (!tried || !task.check) return "";
  const failing = tried.filter((c) => !c.passed).length;
  return failing === 0 ? "Every accounting check holds then." : `${failing} ${failing === 1 ? "check is" : "checks are"} left after it.`;
}

function Equation({ task, byId, amountOf, unit, active, onPick }: {
  task: ReviewTask;
  byId: Map<string, ValueRow>;
  amountOf: (id: string) => number | null | undefined;
  unit: number | null;
  active: string | null;
  onPick: (id: string) => void;
}) {
  const terms = task.check?.terms ?? [];
  const label = (id: string, key: string) => {
    const row = byId.get(id);
    const sameLine = terms.every((t) => t.key === terms[0].key);
    return sameLine && row ? PERIOD_LABEL[row.period === "current" ? "current" : row.period].replace("Current year", "Net") : row?.name ?? key;
  };
  return (
    <table className="equation">
      <tbody>
        {terms.map((t, i) => {
          const id = cellId(t);
          const amount = amountOf(id);
          const firstRight = t.side === "right" && terms[i - 1]?.side === "left";
          return (
            <tr key={id + i} className={firstRight ? "total" : ""} aria-selected={id === active}>
              <td className="op">{firstRight ? task.check?.relation ?? "=" : i === 0 ? "" : t.sign === -1 ? "−" : "+"}</td>
              <td>
                <button type="button" onClick={() => onPick(id)} aria-pressed={id === active}>{label(id, t.key)}</button>
              </td>
              <td className="r num">{amount === undefined ? "?" : formatAmount(amount, unit)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
