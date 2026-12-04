import { X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";
import { t } from "../lib/i18n";
import { note } from "../lib/messages";
import type { ResultView } from "../types";

/** The check digit of an IČO: weights 8…2 on the first seven digits, (11 − sum mod 11) mod 10 is the eighth
 * (src/integrations/ares.py `valid_ico`). */
export function validIco(ico: string): boolean {
  if (!/^\d{8}$/.test(ico)) return false;
  const sum = [8, 7, 6, 5, 4, 3, 2].reduce((s, w, i) => s + w * Number(ico[i]), 0);
  return (11 - (sum % 11)) % 10 === Number(ico[7]);
}

const UNKNOWN_ICO = /^company: .*; enter the right IČO$/;

/** No company from ARES because the PDF gave no IČO, or one ARES does not know (CIPW-76): no industry, so no
 * industry benchmarks in the assessment. An ARES that did not answer is not this: another IČO would not help. */
export function needsIco(result: ResultView): boolean {
  if (result.company || !result.ratios) return false;
  return !result.statements.metadata.ico || result.warnings.some((w) => UNKNOWN_ICO.test(w));
}

// "Continue without the IČO" is remembered per result, in this browser only: the dialog does not open by itself again
const LATER = "fides-ico-later:";
const later = (id: string) => {
  try {
    return localStorage.getItem(LATER + id) === "1";
  } catch {
    return false;
  }
};
const remember = (id: string) => {
  try {
    localStorage.setItem(LATER + id, "1");
  } catch {
    // private window or blocked storage: the dialog opens again next time
  }
};

interface Props {
  result: ResultView;
  /** Store the IČO (POST /api/results/{id}/company); the result comes back computed again. */
  onSave: (ico: string) => Promise<ResultView>;
}

/** The IČO entered by hand (CIPW-76). Opens by itself on a result that needs one, until the person says to
 * continue without it; the button next to the IČO opens it again. The dialog is rendered into the body, not into the
 * line of facts under the name, where a form may not stand. */
export function IcoDialog({ result, onSave }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ico = text.replace(/\s/g, "");
  const ready = validIco(ico) && !busy;
  const printed = result.statements.metadata.ico;

  useEffect(() => {
    if (needsIco(result) && !later(result.id) && !dialog.current?.open) dialog.current?.showModal();
  }, [result.id]); // once per result, not after every change of it

  const close = () => {
    remember(result.id);
    dialog.current?.close();
  };
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    try {
      const fresh = await onSave(ico);
      if (fresh.company) {
        dialog.current?.close();
        setText("");
      } else {
        // ARES does not know it, or did not answer: the note of the company stage says which
        const why = fresh.stages.find((s) => s.stage === "company")?.note?.replace(/^IČO entered by hand; /, "");
        setError(why ?? t("ARES has no company for this IČO"));
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button type="button" className="link" onClick={() => dialog.current?.showModal()}>
        {printed ? t("Enter another IČO") : t("Enter the IČO")}
      </button>
      {createPortal(<dialog ref={dialog} className="about ico-dialog" aria-labelledby="ico-title" onCancel={() => remember(result.id)}>
        <div className="card-title">
          <h2 id="ico-title">{printed ? t("ARES does not know this IČO") : t("IČO not found")}</h2>
          <button type="button" className="btn ghost" aria-label={t("Close")} onClick={close}>
            <X aria-hidden="true" size={18} />
          </button>
        </div>
        <p>
          {printed
            ? t("ARES has no company for IČO {ico}, so Fides does not know the company's industry (CZ-NACE).", { ico: printed })
            : t("Fides found no IČO on the statement, elsewhere in the PDF or in the file name, so it does not know the company's industry (CZ-NACE).")}
        </p>
        <p className="muted">
          {t("Without the industry there is no comparison with the industry, and the assessment does not take it into account. Enter the IČO: Fides looks the company up in ARES and computes the comparison and the assessment again.")}
        </p>
        <form className="field" onSubmit={submit}>
          <label className="field">
            <span>IČO</span>
            <input value={text} onChange={(e) => setText(e.target.value)} inputMode="numeric" autoComplete="off" maxLength={12}
              placeholder={t("8 digits, e.g. 26161516")} aria-invalid={ico.length >= 8 && !validIco(ico)} />
          </label>
          {ico.length >= 8 && !validIco(ico) && <span className="error">{t("An IČO has 8 digits and a valid check digit")}</span>}
          {error && <span className="error" role="alert">{note(error)}</span>}
          <div className="actions">
            <button type="submit" className="btn primary" disabled={!ready}>{busy ? t("Looking it up in ARES…") : t("Look up and compute again")}</button>
            <button type="button" className="btn ghost" onClick={close}>{t("Continue without the IČO")}</button>
          </div>
        </form>
      </dialog>, document.body)}
    </>
  );
}
