import { Info, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import { formatAmount, formatNumber, unitLabel } from "../lib/format";
import { t } from "../lib/i18n";
import { note, stageName } from "../lib/messages";
import { PERIOD_LABEL } from "../lib/values";
import type { Company, ResultView } from "../types";
import { Status } from "./ui";

const STAGE_TONE = { ok: "ok", stub: "neutral", skipped: "neutral", error: "bad" } as const;
const source = (s: "ares" | "cache" | "snapshot") =>
  ({ ares: t("ARES, asked now"), cache: t("ARES, saved answer"), snapshot: t("dataset snapshot (offline)") })[s];
const status = (s: "ok" | "stub" | "skipped" | "error") => ({ ok: t("ok"), stub: t("mock data"), skipped: t("skipped"), error: t("error") })[s];

function when(iso: string | null): string {
  if (!iso) return "–";
  return new Date(iso).toLocaleString("cs-CZ", { dateStyle: "medium", timeStyle: "medium" });
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </>
  );
}

/** The company of another IČO in ARES, for a statement whose IČO was misread (CIPW-44). */
function Lookup({ result }: { result: ResultView }) {
  const printed = result.statements.metadata.ico ?? "";
  const [ico, setIco] = useState(printed);
  const [found, setFound] = useState<{ ico: string; company?: Company; error?: string } | null>(null);
  const own = result.company && result.company.ico === ico ? result.company : null;
  useEffect(() => {
    if (own || !/^\d{8}$/.test(ico)) return;
    let alive = true;
    api.company(ico)
      .then((company) => alive && setFound({ ico, company }))
      .catch((e: Error) => alive && setFound({ ico, error: e.message }));
    return () => {
      alive = false;
    };
  }, [ico, own]);
  const company = own ?? (found?.ico === ico ? found.company : undefined);
  const error = !own && found?.ico === ico ? found.error : undefined;
  const invalid = ico !== "" && !/^\d{8}$/.test(ico);
  return (
    <label className="field lookup">
      <span>{t("Look up an IČO")}</span>
      <input value={ico} inputMode="numeric" maxLength={8} placeholder="26161516" onChange={(e) => setIco(e.target.value.trim())} aria-invalid={invalid} />
      {invalid ? <span className="error">{t("IČO has 8 digits")}</span> : error ? <span className="error">{note(error)}</span> : (
        <span className="hint">
          {company ? `${company.name ?? t("Name unknown")} · ${company.nace_name ?? t("industry unknown")}${company.nace ? ` (CZ-NACE ${company.nace})` : ""}` : t("The company of this IČO in ARES")}
          {printed && ico !== printed && ` · ${t("the statement says {ico}", { ico: printed })}`}
        </span>
      )}
    </label>
  );
}

/** "About this result": the audit block (CIPW-45), so anyone can see what produced the numbers. */
export function About({ result }: { result: ResultView }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const a = result.audit;
  const unit = result.statements.metadata.unit_multiplier;
  const seconds = a?.finished_at ? (Date.parse(a.finished_at) - Date.parse(a.started_at)) / 1000 : null;

  return (
    <>
      <button type="button" className="btn ghost" onClick={() => dialog.current?.showModal()}>
        <Info aria-hidden="true" size={16} />
        {t("About this result")}
      </button>
      <dialog ref={dialog} className="about" aria-labelledby="about-title" onClick={(e) => e.target === dialog.current && dialog.current?.close()}>
        <div className="card-title">
          <h2 id="about-title">{t("About this result")}</h2>
          <button type="button" className="btn ghost" aria-label={t("Close")} onClick={() => dialog.current?.close()}>
            <X aria-hidden="true" size={18} />
          </button>
        </div>
        {!a ? (
          <p className="muted">{t("This result was saved before Fides recorded an audit block, so its origin is unknown.")}</p>
        ) : (
          <>
            <p className="muted" style={{ marginTop: 0, fontSize: 13 }}>
              {t("Everything needed to reproduce and explain this result. Two results with the same settings, dictionary and code version give the same numbers.")}
            </p>
            <dl className="audit">
              <Row label={t("Run")}>{a.run_id} · {when(a.started_at)}{seconds !== null && ` · ${formatNumber(seconds, 1)} s`}</Row>
              {a.user && <Row label={t("Analysed by")}>{a.user}</Row>}
              <Row label={t("Fides version")}>
                {a.tool_version}
                {a.git_describe && <> · <span className="mono">{a.git_describe}</span></>}
                {a.git_dirty && <span className="faint"> ({t("uncommitted changes")})</span>}
              </Row>
              <Row label={t("Commit")}><span className="mono">{a.git_commit ?? t("unknown")}</span></Row>
              <Row label={t("Settings")}><span className="mono">{a.settings_hash}</span> <span className="faint">(config/fides.yaml)</span></Row>
              <Row label={t("Line dictionary")}><span className="mono">{a.dictionary_version}</span></Row>
              <Row label="OCR">{a.ocr_config ?? "–"}{a.tesseract_version && <span className="faint"> · Tesseract {a.tesseract_version}</span>}</Row>
              <Row label={t("AI model")}>
                {a.offline ? t("Offline mode: no LLM call") : a.model ? <>{a.model}{a.prompt_version && <span className="faint"> · {t("prompt")} {a.prompt_version}</span>}</> : t("No LLM call for this result")}
              </Row>
              <Row label="Python">{a.python_version}</Row>
              <Row label={t("Run log")}><span className="mono">{a.log_file ?? t("not written")}</span></Row>
              {(a.ico_entries ?? []).length > 0 && (
                <Row label={t("IČO entered by hand")}>
                  <ul className="plain">
                    {a.ico_entries!.map((e, i) => (
                      <li key={i}>
                        {e.old ? `${e.old} → ${e.new}` : e.new}{e.by && `, ${t("by {name}", { name: e.by })}`}, {when(e.at)}
                      </li>
                    ))}
                  </ul>
                </Row>
              )}
              <Row label={t("Manual corrections")}>
                {a.corrections.length === 0 ? t("None") : (
                  <ul className="plain">
                    {a.corrections.map((c, i) => (
                      <li key={i}>
                        {c.key} ({PERIOD_LABEL[c.period].toLowerCase()}):{" "}
                        {c.old === c.new
                          ? t("confirmed {x}", { x: formatAmount(c.new, unit) })
                          : `${formatAmount(c.old, unit)} → ${formatAmount(c.new, unit)}`} {unitLabel(unit)}
                        {c.by && `, ${t("by {name}", { name: c.by })}`}, {when(c.at)}
                      </li>
                    ))}
                  </ul>
                )}
              </Row>
            </dl>
          </>
        )}
        <h3 style={{ margin: "16px 0 8px", fontSize: 14 }}>{t("Company in ARES")}</h3>
        {!result.company ? (
          <p className="muted" style={{ margin: 0, fontSize: 13 }}>
            {t("Not known:")} {result.stages.find((s) => s.stage === "company")?.note ? note(result.stages.find((s) => s.stage === "company")!.note!) : t("looked up only in results made since Fides 0.3")}.
          </p>
        ) : (
          <dl className="audit">
            <Row label={t("Name")}>{result.company.name ?? "–"} <span className="faint">(IČO {result.company.ico})</span></Row>
            <Row label={t("Legal form")}>{result.company.legal_form ?? "–"}</Row>
            <Row label={t("Address")}>{result.company.address ?? "–"}</Row>
            <Row label={t("Industry")}>
              {result.company.nace ? <>{result.company.nace_name ?? "–"} <span className="faint">(CZ-NACE {result.company.nace}, {t("section")} {result.company.nace_section ?? "–"} {result.company.nace_section_name ?? ""})</span></> : "–"}
            </Row>
            <Row label={t("Employees")}>{result.company.employees ?? "–"}</Row>
            <Row label={t("Source")}>{source(result.company.source)}{result.company.retrieved && `, ${result.company.retrieved}`}</Row>
          </dl>
        )}
        <Lookup result={result} />
        <h3 style={{ margin: "16px 0 8px", fontSize: 14 }}>{t("Steps")}</h3>
        <table className="values">
          <thead><tr><th>{t("Step")}</th><th>{t("Status")}</th><th className="r">{t("Time")}</th><th>{t("Note")}</th></tr></thead>
          <tbody>
            {result.stages.map((s) => (
              <tr key={s.stage} style={{ cursor: "default" }}>
                <td>{stageName(s.stage)}</td>
                <td><Status tone={STAGE_TONE[s.status]}>{status(s.status)}</Status></td>
                <td className="r num">{formatNumber(s.seconds, 2)} s</td>
                <td className="faint">{s.note ? note(s.note) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </dialog>
    </>
  );
}
