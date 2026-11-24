import { useState } from "react";
import type { StatementPages } from "../types";

const PAGES = /^[\d\s,;\-–]*$/; // "75-76", "77, 79"

interface Props {
  disabled: boolean;
  onRetry: (pages: StatementPages) => void;
}

// Shown under the error "no balance sheet or income statement found": the person knows where the statements are
export function RetryWithPages({ disabled, onRetry }: Props) {
  const [pages, setPages] = useState<StatementPages>({ balanceSheet: "", incomeStatement: "" });
  const invalid = !PAGES.test(pages.balanceSheet) || !PAGES.test(pages.incomeStatement);
  const empty = !pages.balanceSheet.trim() && !pages.incomeStatement.trim();
  return (
    <div className="card" role="group" aria-label="Enter the statement pages" style={{ marginBottom: 16, display: "grid", gap: 10 }}>
      <strong>Enter the pages by hand</strong>
      <span className="hint">
        Fides did not find the statements. If the PDF has them, look up their page numbers and try again; the same file is used.
      </span>
      <div className="field-pair">
        <label>
          <span className="hint">Balance sheet</span>
          <input
            value={pages.balanceSheet}
            placeholder="e.g. 75-76"
            inputMode="numeric"
            onChange={(e) => setPages({ ...pages, balanceSheet: e.target.value })}
            aria-invalid={!PAGES.test(pages.balanceSheet)}
          />
        </label>
        <label>
          <span className="hint">Income statement</span>
          <input
            value={pages.incomeStatement}
            placeholder="e.g. 77"
            inputMode="numeric"
            onChange={(e) => setPages({ ...pages, incomeStatement: e.target.value })}
            aria-invalid={!PAGES.test(pages.incomeStatement)}
          />
        </label>
      </div>
      {invalid && <span className="error">Page numbers or ranges, e.g. 75-76</span>}
      <button
        type="button"
        className="btn primary"
        style={{ justifySelf: "start" }}
        aria-disabled={disabled || invalid || empty}
        onClick={() => !(disabled || invalid || empty) && onRetry(pages)}
      >
        Try again with these pages
      </button>
    </div>
  );
}
