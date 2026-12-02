import { FolderOpen, Search, Upload, X } from "lucide-react";
import { useMemo, useRef, useState, type DragEvent } from "react";
import { modelName } from "../lib/evidence";
import { formatDate, formatNumber } from "../lib/format";
import { t, tn } from "../lib/i18n";
import { note } from "../lib/messages";
import { caseOf, href, verifyOf } from "../lib/route";
import type { Rating, Summary } from "../types";
import { Gauge } from "./Gauge";

/** One statement in the list: a stored result, or a sample that comes with Fides. */
export interface Entry {
  id: string;
  file: string;
  label: string;
  owner: string | null;
  created_at: string | null;
  sample: boolean;
  summary: Summary | null;
}

/** A file being read or waiting for its turn. */
export interface Job {
  file: string;
  state: "reading" | "waiting" | "failed";
  seconds: number;
  error?: string;
}

interface Props {
  entries: Entry[];
  jobs: Job[];
  canAnalyse: boolean;
  canDelete: (entry: Entry) => boolean;
  onFiles: (files: File[]) => void;
  /** Open a saved analysis (CIPW-43). */
  onOpenSaved: (file: File) => void;
  onCancel: (file: string) => void;
  onDelete: (entry: Entry) => void;
}

type Filter = "all" | "verify" | "ready" | "high";
const RATING = (r: Rating) => ({ high: t("High"), medium: t("Medium"), low: t("Low") })[r];
const RISK = (r: Rating) => ({ high: t("High risk"), medium: t("Medium risk"), low: t("Low risk") })[r];

/** 75 -> "1:15". */
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
const needs = (e: Entry) => (e.summary?.to_verify ?? 0) > 0;
const ready = (e: Entry) => !!e.summary && e.summary.to_verify === 0 && e.summary.rating !== null;

export function RatingTag({ rating }: { rating: Rating | null | undefined }) {
  return <span className={`rating-tag ${rating ?? "none"}`}>{rating ? RATING(rating) : t("No rating")}</span>;
}

export function Portfolio({ entries, jobs, canAnalyse, canDelete, onFiles, onOpenSaved, onCancel, onDelete }: Props) {
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const saved = useRef<HTMLInputElement>(null);

  const counts: Record<Filter, number> = {
    all: entries.length,
    verify: entries.filter(needs).length,
    ready: entries.filter(ready).length,
    high: entries.filter((e) => e.summary?.rating === "high").length,
  };
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return entries.filter((e) => {
      if (filter === "verify" && !needs(e)) return false;
      if (filter === "ready" && !ready(e)) return false;
      if (filter === "high" && e.summary?.rating !== "high") return false;
      return !q || [e.summary?.company, e.summary?.ico, e.file, e.label].some((x) => x?.toLowerCase().includes(q));
    });
  }, [entries, filter, query]);
  const selected = shown.find((e) => e.id === picked) ?? shown[0] ?? null;
  // the models named in the list: the ones any statement has, in the order of the first
  const models = entries.find((e) => e.summary?.models.length)?.summary?.models.map((m) => ({ key: m.key, name: modelName(m.key, m.name) })) ?? [];

  const drop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    if (canAnalyse) onFiles([...e.dataTransfer.files]);
  };

  return (
    <div
      className={`portfolio${drag ? " drag" : ""}`}
      onDragOver={(e) => {
        if (!canAnalyse) return;
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={(e) => e.currentTarget === e.target && setDrag(false)}
      onDrop={drop}
    >
      <section className="portfolio-list" aria-labelledby="statements-title">
        <div className="list-head">
          <h1 id="statements-title">{t("Statements")}</h1>
          <label className="search">
            <Search aria-hidden="true" />
            <span className="sr-only">{t("Search")}</span>
            <input type="search" placeholder={t("Company, IČO or file")} value={query} onChange={(e) => setQuery(e.target.value)} />
          </label>
          {canAnalyse && (
            <>
              <button type="button" className="btn" onClick={() => saved.current?.click()}><FolderOpen aria-hidden="true" />{t("Open saved analysis")}</button>
              <input ref={saved} type="file" accept=".zip,application/zip" hidden aria-label={t("Saved analysis (ZIP)")}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) onOpenSaved(file);
                  e.target.value = "";
                }} />
              <a className="btn primary" href={href({ page: "new" })}><Upload aria-hidden="true" />{t("Add statements")}</a>
            </>
          )}
        </div>
        <div className="filters" role="group" aria-label={t("Filter")}>
          {([["all", t("All")], ["verify", t("To verify")], ["ready", t("Ready")], ["high", t("High risk")]] as const).map(([key, label]) => (
            <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>
              {label} <span className="num">{counts[key]}</span>
            </button>
          ))}
        </div>

        {jobs.length > 0 && (
          <ul className="jobs" aria-label={t("Files being read")}>
            {jobs.map((j) => (
              <li key={j.file} className={j.state}>
                {j.state === "reading" && <span className="spinner small" aria-hidden="true" />}
                <span className="job-file">{j.file}</span>
                <span role="status">
                  {j.state === "reading" && t("Reading, {time}. A digital PDF takes seconds, a scan about 20 seconds per page.", { time: clock(j.seconds) })}
                  {j.state === "waiting" && t("Waiting for its turn")}
                  {j.state === "failed" && `${t("Not read:")} ${note(j.error ?? "")}`}
                </span>
                {j.state === "reading" && <span className="job-progress" role="progressbar" aria-label={t("Reading {file}", { file: j.file })} />}
                <button type="button" className="btn ghost" aria-label={j.state === "failed" ? t("Dismiss {file}", { file: j.file }) : t("Cancel {file}", { file: j.file })} onClick={() => onCancel(j.file)}>
                  <X aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}

        <div className="table-scroll">
          <table className="statements">
            <thead>
              <tr>
                <th>{t("Company")}</th>
                <th>{t("Period")}</th>
                <th>{t("Rating")}</th>
                {models.map((m) => <th key={m.key} className="r">{m.name}</th>)}
                <th>{t("Data")}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((e) => {
                const s = e.summary;
                return (
                  <tr key={e.id} aria-selected={e.id === selected?.id} onClick={() => setPicked(e.id)} onDoubleClick={() => { window.location.hash = href(caseOf(e.id)); }}>
                    <td>
                      <button type="button" className="row-open" onClick={() => setPicked(e.id)}>
                        <span className="row-name">{s?.company || e.label}</span>
                        <span className="sub">
                          {[s?.ico, s?.industry, e.sample ? t("sample") : null].filter(Boolean).join(" · ") || e.file}
                        </span>
                      </button>
                    </td>
                    <td className="nowrap">{formatDate(s?.period_end ?? null)}</td>
                    <td><RatingTag rating={s?.rating} /></td>
                    {models.map((m) => {
                      const score = s?.models.find((x) => x.key === m.key);
                      return <td key={m.key} className="r num">{score?.score == null ? "–" : formatNumber(score.score, 2)}</td>;
                    })}
                    <td className="nowrap">
                      {s?.error ? <span className="data-tag failed">{t("Not read")}</span>
                        : needs(e) ? <a className="data-tag verify" href={href(verifyOf(e.id))} onClick={(ev) => ev.stopPropagation()}>{t("{n} to verify", { n: s!.to_verify })}</a>
                          : s ? <span className="muted">{t("Verified")}</span> : "–"}
                    </td>
                  </tr>
                );
              })}
              {shown.length === 0 && (
                <tr><td colSpan={4 + models.length} className="muted">{entries.length ? t("No statement fits the filter.") : t("No statement yet.")}</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {canAnalyse && (
          <p className="drop-hint">
            <strong>{t("Drop PDFs here.")}</strong> {t("Whole annual reports are fine: Fides finds the statements in them. Several files are read one after another; a saved analysis (ZIP) opens without being read again.")}
          </p>
        )}
      </section>

      {selected && <Preview entry={selected} canVerify={canAnalyse} deletable={canDelete(selected)} onDelete={() => onDelete(selected)} />}
    </div>
  );
}

function Preview({ entry, canVerify, deletable, onDelete }: { entry: Entry; canVerify: boolean; deletable: boolean; onDelete: () => void }) {
  const s = entry.summary;
  return (
    <aside className="preview" aria-label={t("Selected statement")}>
      <div>
        <h2>{s?.company || entry.label}</h2>
        <p className="muted">
          {[s?.ico && `IČO ${s.ico}`, s?.period_end && formatDate(s.period_end), s?.consolidation === "consolidated" ? t("consolidated") : null, s && (s.source === "ocr" ? t("scan") : t("digital"))].filter(Boolean).join(" · ")}
        </p>
      </div>
      <div className="panel">
        <p className="preview-rating">{s?.rating ? RISK(s.rating) : t("No rating")}</p>
        <p className="muted">
          {!s ? t("This result has no summary.") : s.error ? note(s.error)
            : s.rating ? (s.report_source === "llm" ? t("AI report, rating by fixed rules.") : t("Assessment by fixed rules."))
              : t("The models and the ratios could not be computed from this filing.")}
        </p>
      </div>
      {s && s.models.length > 0 && (
        <div className="panel gauges">
          {s.models.map((m) => (
            <Gauge key={m.key} name={modelName(m.key, m.name)} score={m.score} distress={m.distress} safe={m.safe} higher_is_safer={m.higher_is_safer} />
          ))}
        </div>
      )}
      {s && (
        <p>
          {s.to_verify > 0
            ? `${t("{a} of {b} values to verify", { a: s.to_verify, b: s.values })}${s.failed ? `, ${tn(s.failed, "{n} accounting check fails", "{n} accounting checks fail")}` : ""}.`
            : s.values
              ? `${tn(s.values, "All {n} values read without doubt", "All {n} values read without doubt")}${s.checks ? `, ${tn(s.checks, "all {n} accounting checks hold", "all {n} accounting checks hold")}` : ""}.`
              : t("No value was read.")}
          {s.verified_by_hand > 0 && ` ${t("{n} verified by hand.", { n: s.verified_by_hand })}`}
        </p>
      )}
      <div className="actions">
        <a className="btn primary" href={href(caseOf(entry.id))}>{t("Open case file")}</a>
        {canVerify && needs(entry) && <a className="btn" href={href(verifyOf(entry.id))}>{tn(s!.to_verify, "Verify {n} value", "Verify {n} values")}</a>}
      </div>
      <p className="faint preview-file">
        {entry.file}
        {entry.created_at && `, ${new Date(entry.created_at).toLocaleDateString("cs-CZ")}`}
        {entry.owner && `, ${entry.owner}`}
      </p>
      {deletable && <button type="button" className="link danger" onClick={onDelete}>{t("Delete this statement")}</button>}
    </aside>
  );
}
