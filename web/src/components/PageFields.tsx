import { t } from "../lib/i18n";
import type { StatementPages } from "../types";

const PAGES = /^[\d\s,;\-–]*$/; // "75-76", "77, 79"
export const pagesInvalid = (p: StatementPages) => !PAGES.test(p.balanceSheet) || !PAGES.test(p.incomeStatement);
export const pagesEmpty = (p: StatementPages) => !p.balanceSheet.trim() && !p.incomeStatement.trim();

interface Props {
  pages: StatementPages;
  onChange: (pages: StatementPages) => void;
  /** What the empty fields show, the balance sheet first. */
  placeholders: [string, string];
}

/** The pages of the two statements, entered by hand. */
export function PageFields({ pages, onChange, placeholders }: Props) {
  return (
    <div className="field-pair">
      <label>
        <span className="hint">{t("Balance sheet")}</span>
        <input value={pages.balanceSheet} placeholder={placeholders[0]} inputMode="numeric"
          onChange={(e) => onChange({ ...pages, balanceSheet: e.target.value })} aria-invalid={!PAGES.test(pages.balanceSheet)} />
      </label>
      <label>
        <span className="hint">{t("Income statement")}</span>
        <input value={pages.incomeStatement} placeholder={placeholders[1]} inputMode="numeric"
          onChange={(e) => onChange({ ...pages, incomeStatement: e.target.value })} aria-invalid={!PAGES.test(pages.incomeStatement)} />
      </label>
    </div>
  );
}
