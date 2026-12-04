import { Archive, Bot, Download, FileSpreadsheet, FileText, Info, Table2, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "../lib/api";
import { amountOf, claims, modelName, verdict, type Claim } from "../lib/evidence";
import { noStatements } from "../lib/errors";
import { formatAmount, formatDate, formatNumber, unitLabel } from "../lib/format";
import { lang, t, tn } from "../lib/i18n";
import { checkName, dataText, note, zonesText } from "../lib/messages";
import { href, statementOf, verifyOf } from "../lib/route";
import { checkTitle, CONFIDENCE_LABEL, accountingChecks, lineNames, PERIOD_LABEL, type ValueRow } from "../lib/values";
import type { LineDef, Rating, ResultView, StatementPages } from "../types";
import { About } from "./About";
import { Bridge, RatioBars, Structure } from "./Charts";
import { Gauge } from "./Gauge";
import { IcoDialog } from "./IcoDialog";
import { PageSource } from "./PageSource";
import { RetryWithPages } from "./RetryWithPages";
import { MockBanner, Status } from "./ui";

interface Props {
  result: ResultView;
  rows: ValueRow[];
  dictionary: LineDef[];
  canVerify: boolean;
  onDelete?: () => void;
  /** Read the file again with the pages of the statements entered by hand (CIPW-46). */
  onRetry?: (pages: StatementPages) => void;
  /** Enter the IČO by hand when ARES gave no company (CIPW-76); the result comes back computed again. */
  onIco?: (ico: string) => Promise<ResultView>;
}

const risk = (r: Rating) => ({ high: t("High risk"), medium: t("Medium risk"), low: t("Low risk") })[r];
// notes on what was read (pages, a format Fides does not read, unit, date) stay in view; the rest can be folded
const READ_NOTE = /^(locate|read|parse):/;
// the printed name reads like ARES' one but for case, spaces and punctuation ("Nobilis Tilia, s.r.o" and
// "Nobilis Tilia s.r.o."): no note under the name, which is for a name OCR misread ("Morxfi Štětí a.s", CIPW-73)
const plainName = (s: string) => s.toLocaleLowerCase("cs").replace(/[^\p{L}\p{N}]+/gu, "");
const sameName = (a: string, b: string | null) => b !== null && plainName(a) === plainName(b);
const OPEN_NOTES = 2;

export function CaseFile({ result, rows, dictionary, canVerify, onDelete, onRetry, onIco }: Props) {
  const list = useMemo(() => claims(result, rows), [result, rows]);
  const [picked, setPicked] = useState<{ claim: string; source: number }>({ claim: "", source: 0 });
  const claim = list.find((c) => c.id === picked.claim) ?? list.find((c) => c.doubtful) ?? list[0] ?? null;
  useEffect(() => setPicked({ claim: "", source: 0 }), [result.id]);

  const meta = result.statements.metadata;
  const company = result.company ?? null;
  const printed = meta.company_name;
  const name = result.display_name ?? (printed || company?.name || null);
  const nameFromAres = result.name_source ? result.name_source === "ares" : !printed && !!company?.name;
  const toVerify = rows.filter((r) => r.confidence === "review").length;
  const byHand = rows.filter((r) => r.confidence === "manual").length;
  const checks = accountingChecks(result.validation?.checks ?? []).filter((c) => c.severity === "error");
  const failed = checks.filter((c) => !c.passed);
  const warnings = accountingChecks(result.validation?.checks ?? []).filter((c) => c.severity === "warning" && !c.passed);
  const rating = result.report?.rating.value ?? null;
  const models = (result.bankruptcy?.models ?? []).filter((m) => result.limits?.models[m.key]);
  const readNotes = result.warnings.filter((w) => READ_NOTE.test(w));
  const otherNotes = result.warnings.filter((w) => !READ_NOTE.test(w));
  const names = lineNames(dictionary);

  return (
    <main className="case">
      <div className="case-head">
        <div>
          <h1>{name || (meta.ico ? t("Company IČO {ico}", { ico: meta.ico }) : t("Company name not printed"))}</h1>
          <p className="meta">
            {nameFromAres && !printed && <span>{t("Name from ARES")}</span>}
            {nameFromAres && printed && !sameName(printed, name) && <span>{t("Name from ARES; the statement reads “{name}”", { name: printed })}</span>}
            {!nameFromAres && !printed && <span>{t("Name not printed on the statement")}</span>}
            <span>IČO {meta.ico || "–"}{onIco && !company && result.ratios && <> <IcoDialog key={result.id} result={result} onSave={onIco} /></>}</span>
            {company?.nace && <span title={`CZ-NACE ${company.nace}, ${t("section")} ${company.nace_section ?? "–"}`}>{company.nace_name ?? `CZ-NACE ${company.nace}`}</span>}
            {company?.employees && <span>{company.employees}</span>}
            <span>{t("Balance sheet date")} {formatDate(meta.period_end)}</span>
            <span>{meta.scope === "abbreviated" ? t("Abbreviated statement") : meta.scope === "full" ? t("Full statement") : t("Unknown statement")}</span>
            {result.consolidation && <span>{result.consolidation === "individual" ? t("Individual") : t("Consolidated")}</span>}
            <span>{Object.values(meta.extraction_source).includes("ocr") ? t("Scan, read with OCR") : t("Digital, text layer")}</span>
          </p>
        </div>
        <div className="actions">
          {toVerify > 0 && canVerify && <a className="btn primary" href={href(verifyOf(result.id))}>{tn(toVerify, "Verify {n} value", "Verify {n} values")}</a>}
          <a className="btn" href={href(statementOf(result.id))}><Table2 aria-hidden="true" />{t("Statement")}</a>
          <a className="btn" href={api.reportUrl(result.id)} download><FileText aria-hidden="true" />{t("Export PDF")}</a>
          <a className="btn" href={api.excelUrl(result.id)} download><FileSpreadsheet aria-hidden="true" />{t("Export Excel")}</a>
          <a className="btn" href={api.exportUrl(result.id)} download><Download aria-hidden="true" />{t("Export JSON")}</a>
          <a className="btn" href={api.archiveUrl(result.id)} download title={t("The result with its PDF, to open again in Fides without reading it again")}>
            <Archive aria-hidden="true" />{t("Save analysis")}
          </a>
          <About result={result} />
          {onDelete && <button type="button" className="btn ghost" onClick={onDelete}><Trash2 aria-hidden="true" />{t("Delete")}</button>}
        </div>
      </div>

      {result.stubbed_stages.length > 0 && <MockBanner what={t("Some of these results")} />}
      {result.errors.length > 0 && <div className="banner error" role="alert">{note(result.errors[0].split("\n")[0], names)}</div>}
      {canVerify && noStatements(result) && <RetryWithPages key={result.id} onRetry={onRetry} />}
      {readNotes.length > 0 && (
        <div className="notes" role="note"><ul className="read">{readNotes.map((w) => <li key={w}><Info aria-hidden="true" />{note(w, names)}</li>)}</ul></div>
      )}

      <section className="verdict-card" aria-label={t("Verdict")}>
        <div className="verdict-main">
          <span className="muted">{result.report?.source === "llm" ? t("AI report, rating by fixed rules") : t("Assessment by fixed rules")}</span>
          <p className="verdict-rating">{rating ? risk(rating) : t("No rating")}</p>
          <p className="verdict-text">{verdict(result, list)}</p>
          {result.report?.recommendation && <p className="muted" lang={result.report.language}>{result.report.recommendation.label}</p>}
        </div>
        <Trust total={rows.length} toVerify={toVerify} byHand={byHand} failed={failed.length} checks={checks.length}
          verify={toVerify > 0 && canVerify ? href(verifyOf(result.id)) : undefined} />
      </section>

      <div className="case-body">
        <div className="case-main">
          {list.length > 0 && (
            <section aria-labelledby="why-title">
              <h2 id="why-title" className="section-title">{t("Why")}</h2>
              <ol className="claims">
                {list.map((c) => (
                  <li key={c.id}>
                    <ClaimButton claim={c} rows={rows} active={c.id === claim?.id} onPick={() => setPicked({ claim: c.id, source: 0 })} />
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
        {claim && <SourcePanel result={result} claim={claim} rows={rows} index={picked.claim === claim.id ? picked.source : 0} onIndex={(source) => setPicked({ claim: claim.id, source })} />}
      </div>

      {models.length > 0 && (
        <section className="panel chart models" aria-labelledby="models-title">
          <h2 id="models-title">{t("Bankruptcy models")}</h2>
          <p className="muted">{t("Bar: current year. Ring: year before.")}</p>
          <div className="gauges">
            {models.map((m) => (
              <div key={m.key}>
                <Gauge {...result.limits!.models[m.key]} name={modelName(m.key, m.name)} score={m.current.score} prior={m.prior.score} large />
                {m.current.probability !== null && (
                  <p>{m.horizon ? t("Probability of bankruptcy within {h}", { h: m.horizon }) : t("Probability of bankruptcy")}: {formatNumber(m.current.probability * 100, 1)} %</p>
                )}
                <details>
                  <summary>{dataText(m.name)}</summary>
                  <p className="faint small">{zonesText(m.zones)}.</p>
                  <p className="faint small num">{m.current.variables.map((v) => `${v.key} ${v.value === null ? "–" : formatNumber(v.value, 2)}`).join(" · ")}</p>
                  {m.current.reason && <p className="faint small">{m.current.reason}</p>}
                </details>
              </div>
            ))}
          </div>
        </section>
      )}

      <Structure result={result} />

      <div className="case-charts">
        <RatioBars result={result} />
        <Bridge result={result} />
      </div>

      <div className="case-charts">
        <TwoYears result={result} names={names} />
        <section className="panel" aria-labelledby="checks-title">
          <h2 id="checks-title">{t("Accounting checks")}</h2>
          <p className="muted">{checks.length === 0 ? t("Too few lines were read to test any identity.") : t("{a} of {b} hold.", { a: checks.length - failed.length, b: checks.length })}</p>
          {failed.length > 0 && (
            <ul className="plain-list">
              {failed.slice(0, 6).map((c, i) => (
                <li key={i}>
                  <Status tone="bad">{checkTitle(c, names)}</Status>
                  <span className="muted">
                    {c.period === "prior" ? `${t("year before")}, ` : ""}{t("off by")} {c.difference === null ? "–" : formatAmount(Math.abs(c.difference), meta.unit_multiplier)}
                  </span>
                </li>
              ))}
              {failed.length > 6 && <li className="muted">{t("and {n} more", { n: failed.length - 6 })}</li>}
            </ul>
          )}
          {warnings.length > 0 && (
            <ul className="plain-list">{warnings.slice(0, 4).map((c, i) => <li key={i}><Status tone="warn">{checkName(c.name, names)}</Status></li>)}</ul>
          )}
          <p><a href={href(statementOf(result.id))}>{t("Every check in the statement")}</a></p>
        </section>
      </div>

      <Assessment result={result} />

      {otherNotes.length > 0 && (
        <details className="notes" open={otherNotes.length <= OPEN_NOTES}>
          <summary><Info aria-hidden="true" />{tn(otherNotes.length, "{n} note from the checks and the re-read", "{n} notes from the checks and the re-read")}</summary>
          <ul>{otherNotes.map((w) => <li key={w}>{note(w, names)}</li>)}</ul>
        </details>
      )}
      <p className="faint small">{result.file}</p>
    </main>
  );
}

/** Can the numbers be relied on? Next to the verdict, because the verdict is only as good as they are. */
function Trust({ total, toVerify, byHand, failed, checks, verify }: { total: number; toVerify: number; byHand: number; failed: number; checks: number; verify?: string }) {
  const clean = total - toVerify - byHand;
  const word = total === 0 ? t("Nothing was read") : toVerify > 0 ? t("Provisional") : byHand > 0 ? t("Verified by hand") : t("Verified by the checks");
  return (
    <div className={`trust${toVerify > 0 ? " provisional" : ""}`}>
      <span>{t("Can I rely on it?")}</span>
      <p className="trust-word">{word}</p>
      {total > 0 && (
        <div className="trust-bar" role="img" aria-label={t("{a} of {b} values read without doubt, {c} verified by hand, {d} to verify", { a: clean, b: total, c: byHand, d: toVerify })}>
          {clean > 0 && <span className="clean" style={{ flexGrow: clean }} />}
          {byHand > 0 && <span className="hand" style={{ flexGrow: byHand }} />}
          {toVerify > 0 && <span className="open" style={{ flexGrow: toVerify }} />}
        </div>
      )}
      <p>
        {total > 0 && `${t("{a} of {b} values read without doubt", { a: clean, b: total })}${byHand ? `, ${t("{n} verified by hand", { n: byHand })}` : ""}. `}
        {toVerify > 0 && `${t("{n} to verify.", { n: toVerify })} `}
        {checks > 0 && (failed
          ? failed === 1 ? t("{a} of {b} accounting checks fails.", { a: failed, b: checks }) : t("{a} of {b} accounting checks fail.", { a: failed, b: checks })
          : tn(checks, "The {n} accounting check holds.", "All {n} accounting checks hold."))}
      </p>
      {verify && <a className="btn primary" href={verify}>{t("Verify them now")}</a>}
    </div>
  );
}

function ClaimButton({ claim, rows, active, onPick }: { claim: Claim; rows: ValueRow[]; active: boolean; onPick: () => void }) {
  const first = rows.find((r) => r.id === claim.sources[0]);
  return (
    <button type="button" className={`claim ${claim.tone}`} aria-pressed={active} onClick={onPick}>
      <span className="claim-text">
        <span className="claim-head">{claim.head}</span>
        <span className="muted">{claim.text}</span>
      </span>
      <span className="claim-figure">
        <span className="num">{claim.figure}</span>
        {first?.value.page && (
          <span className={`source-chip${claim.doubtful ? " doubtful" : ""}`}>{t("p. {page}", { page: first.value.page })}{claim.doubtful && `, ${t("verify")}`}</span>
        )}
      </span>
    </button>
  );
}

function SourcePanel({ result, claim, rows, index, onIndex }: { result: ResultView; claim: Claim; rows: ValueRow[]; index: number; onIndex: (i: number) => void }) {
  const sources = claim.sources.map((id) => rows.find((r) => r.id === id)).filter((r): r is ValueRow => !!r && r.value.page !== null);
  const row = sources[Math.min(index, sources.length - 1)];
  const unit = result.statements.metadata.unit_multiplier;
  if (!row) return null;
  return (
    <aside className="source-panel" aria-label={t("Where the number comes from")}>
      <div className="source-head">
        <span className="source-mark" aria-hidden="true" />
        <strong>{row.officialLabel || row.name}</strong>
        <span className="muted">{t("page {page}", { page: row.value.page! })}</span>
      </div>
      <PageSource result={result} page={row.value.page!} bbox={row.value.bbox} zoom={1.45} height={320} label={t("Page {page} of {file}", { page: row.value.page!, file: result.file })} />
      <dl>
        <dt>{t("Line")}</dt><dd>{[row.code, row.name].filter(Boolean).join(" ")}, {PERIOD_LABEL[row.period].toLowerCase()}</dd>
        <dt>{t("Read as")}</dt><dd><strong className="num">{formatAmount(row.value.value, unit)}</strong> {unitLabel(unit)}</dd>
        <dt>{t("Status")}</dt>
        <dd>{row.confidence === "review" && row.failedChecks.length ? t("To verify: a check it takes part in fails") : row.value.confirmed_by && row.confidence !== "manual" ? t("Verified by a check that adds up") : CONFIDENCE_LABEL[row.confidence]}</dd>
      </dl>
      {sources.length > 1 && (
        <div className="source-list" role="group" aria-label={t("Amounts behind this statement")}>
          {sources.map((s, i) => (
            <button key={s.id} type="button" aria-pressed={s.id === row.id} onClick={() => onIndex(i)}>
              {s.name}{s.period === "prior" ? `, ${t("year before")}` : ""}
            </button>
          ))}
        </div>
      )}
      <p><a href={href(statementOf(result.id, row.id))}>{t("Open in the statement")}</a></p>
    </aside>
  );
}

const YEARS = [
  ["revenue_products_services", "revenue_goods"],
  ["operating_result"],
  ["interest_expense"],
  ["profit_for_period"],
  ["total_assets"],
  ["equity"],
  ["external_sources"],
  ["cash"],
];
const label = (key: string) => (key === "revenue_products_services" ? t("Revenue") : undefined);

function TwoYears({ result, names }: { result: ResultView; names: Map<string, string> }) {
  const unit = result.statements.metadata.unit_multiplier;
  const rows = YEARS.map((keys) => {
    const sum = (period: "current" | "prior") => {
      const found = keys.map((k) => amountOf(result, k, period)).filter((v): v is number => v !== null);
      return found.length ? found.reduce((a, b) => a + b, 0) : null;
    };
    const current = sum("current");
    const prior = sum("prior");
    return { key: keys[0], current, prior, change: current !== null && prior !== null && prior > 0 ? current / prior - 1 : null };
  }).filter((r) => r.current !== null);
  if (rows.length === 0) return null;
  return (
    <section className="panel" aria-labelledby="years-title">
      <h2 id="years-title">{t("Two years side by side")}</h2>
      <div className="table-scroll">
        <table className="years">
          <thead><tr><th>{unitLabel(unit)}</th><th className="r">{t("Current")}</th><th className="r">{t("Year before")}</th><th className="r">{t("Change")}</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <td>{label(r.key) ?? names.get(r.key) ?? r.key}</td>
                <td className="r num"><strong>{formatAmount(r.current, unit)}</strong></td>
                <td className="r num muted">{formatAmount(r.prior, unit)}</td>
                <td className="r num">{r.change === null ? "–" : `${r.change > 0 ? "+" : ""}${formatNumber(r.change * 100, 1)} %`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** The written assessment: the AI report, or the rules' text when no model is connected. */
function Assessment({ result }: { result: ResultView }) {
  const report = result.report;
  if (!report) {
    return (
      <section className="panel"><h2>{t("Written assessment")}</h2><p className="muted">{t("Not written for this file; the PDF report gets the rule-based one.")}</p></section>
    );
  }
  const check = result.number_check;
  return (
    <section className="panel assessment" aria-labelledby="assessment-title">
      <h2 id="assessment-title">{t("Written assessment")}</h2>
      {report.source === "rules" && (
        <p className="rules-note"><Bot aria-hidden="true" />{t("Rule-based assessment: no AI model is connected, so fixed rules built this text from the numbers. The PDF report says so too.")}</p>
      )}
      <div lang={report.language}>
        <p className="assessment-summary">{report.summary}</p>
        <p className="muted">{report.rating.reasoning}</p>
        <div className="assessment-lists">
          {([["strengths", t("Strengths"), report.strengths, "ok"], ["risks", t("Risks"), report.risks, "warn"], ["red", t("Red flags"), report.red_flags, "bad"]] as const).map(([key, title, items, tone]) => (
            <div key={key}>
              <h3 lang={lang()}>{title}</h3>
              {items.length ? <ul className="plain-list">{items.map((item, i) => <li key={i}><Status tone={tone}>{item}</Status></li>)}</ul> : <p className="faint" lang={lang()}>{t("None")}</p>}
            </div>
          ))}
        </div>
        {report.data_quality_note && <p className="faint">{report.data_quality_note}</p>}
      </div>
      {check && (
        <p>
          <Status tone={check.unverified.length ? "bad" : "ok"}>{check.unverified.length ? t("Numbers in the text to verify") : t("Every number in the text was traced")}</Status>{" "}
          <span className="muted">
            {t("{n} numbers compared with the values and ratios", { n: check.numbers_found })}
            {check.unverified.length ? t(", {n} could not be traced.", { n: check.unverified.length }) : t(", all of them match.")}
          </span>
        </p>
      )}
      {check?.names?.length ? (
        <p>
          <Status tone="bad">{t("Company name to check")}</Status>{" "}
          <span className="muted">{t("The text names {names}, which is not the company of the statement.", { names: check.names.join(", ") })}</span>
        </p>
      ) : null}
    </section>
  );
}
