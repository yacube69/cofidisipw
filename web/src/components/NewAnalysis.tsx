import { Upload } from "lucide-react";
import { useRef, useState, type DragEvent } from "react";
import type { StatementPages } from "../types";
import { PageFields, pagesInvalid } from "./PageFields";

interface Props {
  onAnalyse: (files: File[], scope: "individual" | "consolidated", pages: StatementPages) => void;
}

export function NewAnalysis({ onAnalyse }: Props) {
  const [files, setFiles] = useState<File[]>([]);
  const [scope, setScope] = useState<"individual" | "consolidated">("individual");
  const [pages, setPages] = useState<StatementPages>({ balanceSheet: "", incomeStatement: "" });
  const [drag, setDrag] = useState(false);
  const [fileError, setFileError] = useState("");
  const input = useRef<HTMLInputElement>(null);

  const pick = (picked: File[]) => {
    if (picked.length === 0) return;
    const pdfs = picked.filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    setFileError(pdfs.length === picked.length ? "" : pdfs.length ? "Only the PDF files were taken" : "Choose a PDF file");
    setFiles(pdfs);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    pick([...e.dataTransfer.files]);
  };
  const single = files.length <= 1; // the pages of one file mean nothing for the others
  const invalid = single && pagesInvalid(pages);
  const analyse = () => {
    if (files.length === 0) {
      setFileError("Choose a PDF first");
      return;
    }
    if (invalid) return;
    onAnalyse(files, scope, single ? pages : { balanceSheet: "", incomeStatement: "" });
  };

  return (
    <main className="new-analysis" aria-labelledby="new-title">
      <div>
        <h1 id="new-title">Add statements</h1>
        <p className="muted">
          Fides finds the balance sheet and the income statement in the PDF, reads every number and checks the totals.
        </p>
      </div>
      <div className="panel">
        <div
          className={`dropzone${drag ? " drag" : ""}`}
          role="button"
          tabIndex={0}
          onClick={() => input.current?.click()}
          onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={onDrop}
        >
          <Upload aria-hidden="true" />
          {files.length === 0 ? <strong>Drop PDFs or browse</strong>
            : files.length === 1 ? <strong>{files[0].name}</strong>
              : <strong>{files.length} files: {files.slice(0, 3).map((f) => f.name).join(", ")}{files.length > 3 && "…"}</strong>}
          <span>Financial statements or annual reports, digital or scanned</span>
          <input ref={input} type="file" accept="application/pdf,.pdf" multiple hidden onChange={(e) => pick([...(e.target.files ?? [])])} />
        </div>
        {fileError && <span className="field"><span className="error" role="alert">{fileError}</span></span>}
        <div className="field">
          <span>Statements to read</span>
          <div className="tabs small" role="group" aria-label="Statements to read">
            {(["individual", "consolidated"] as const).map((s) => (
              <button key={s} type="button" aria-pressed={scope === s} onClick={() => setScope(s)}>
                {s === "individual" ? "Individual" : "Consolidated"}
              </button>
            ))}
          </div>
          <span className="hint">Individual: the company alone. Consolidated: the group with its subsidiaries. An annual report of a group often holds both; only the chosen set is read.</span>
        </div>
        {single && (
          <div className="field">
            <span>Statement pages <span className="hint">optional</span></span>
            <PageFields pages={pages} onChange={setPages} placeholders={["auto", "auto"]} />
            {invalid ? (
              <span className="error">Page numbers or ranges, e.g. 75-76</span>
            ) : (
              <span className="hint">Found automatically; enter them when an annual report gives few values</span>
            )}
          </div>
        )}
        <div className="actions">
          <button className="btn primary" type="button" onClick={analyse}>{files.length > 1 ? `Read ${files.length} files` : "Read the statement"}</button>
          <a className="btn" href="#/">Back</a>
        </div>
      </div>
    </main>
  );
}
