import { useState, type FormEvent } from "react";
import { t } from "../lib/i18n";
import type { StatementPages } from "../types";
import { PageFields, pagesEmpty, pagesInvalid } from "./PageFields";

interface Props {
  /** Read the same file again with these pages; missing when the file is no longer in this browser (after a reload). */
  onRetry?: (pages: StatementPages) => void;
}

/** Under the error that no statements were found: the person may know where they are (CIPW-46). */
export function RetryWithPages({ onRetry }: Props) {
  const [pages, setPages] = useState<StatementPages>({ balanceSheet: "", incomeStatement: "" });
  const invalid = pagesInvalid(pages);
  const ready = !!onRetry && !invalid && !pagesEmpty(pages);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready) onRetry(pages);
  };
  return (
    <section className="panel retry" aria-labelledby="retry-title">
      <h2 id="retry-title">{t("Enter the pages by hand")}</h2>
      {onRetry ? (
        <form className="field" onSubmit={submit}>
          <p className="muted">{t("If the PDF has the statements, look up their page numbers in it and read it again. The same file is used.")}</p>
          <PageFields pages={pages} onChange={setPages} placeholders={[t("e.g. 75-76"), t("e.g. 77")]} />
          {invalid && <span className="error">{t("Page numbers or ranges, e.g. 75-76")}</span>}
          <div className="actions">
            <button type="submit" className="btn primary" disabled={!ready}>{t("Read again with these pages")}</button>
          </div>
        </form>
      ) : (
        <p className="muted">
          {t("If the PDF has the statements,")} <a href="#/new">{t("add it again")}</a> {t("and enter their page numbers there. The file is kept for a second reading only until the app is reloaded.")}
        </p>
      )}
    </section>
  );
}
