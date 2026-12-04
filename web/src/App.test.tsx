import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { setLang } from "./lib/i18n";

// The saved sample result as the API serves it (src/api.py _view): without page_words, plus id, page sizes and limits
function sampleView() {
  const raw = JSON.parse(readFileSync(resolve(__dirname, "../../data/fixtures/result_26161516_2025.json"), "utf8"));
  const pageSizes = Object.fromEntries(raw.page_words.map((pw: { page: number; width: number; height: number }) => [pw.page, [pw.width, pw.height]]));
  const stubbed = raw.stages.filter((s: { status: string }) => s.status === "stub").map((s: { stage: string }) => s.stage);
  delete raw.page_words;
  return {
    ...raw, id: "mondi-2025", sample: true, page_sizes: pageSizes, stubbed_stages: stubbed,
    limits: {
      models: { in05: { distress: 0.9, safe: 1.6, higher_is_safer: true }, altman_z_prime: { distress: 1.23, safe: 2.9, higher_is_safer: true } },
      ratios: { current_ratio: { rule: "range", limits: [1.5, 2.5, 1] }, debt_ratio: { rule: "lower", limits: [60, 80] } },
    },
  };
}

const summary = {
  company: "Mondi Štětí a.s.", ico: "26161516", industry: "Výroba papíru a lepenky", period_end: "2025-12-31", scope: "full",
  consolidation: "individual", source: "ocr", rating: "high", report_source: "rules",
  models: [
    { key: "in05", name: "IN05 (Neumaierová & Neumaier)", score: 0.5501, zone: "distress", flag: "unreliable", distress: 0.9, safe: 1.6, higher_is_safer: true },
    { key: "altman_z_prime", name: "Altman Z′ (private companies)", score: 0.6096, zone: "distress", flag: "unreliable", distress: 1.23, safe: 2.9, higher_is_safer: true },
  ],
  values: 136, to_verify: 20, verified_by_hand: 0, checks: 56, failed: 6, error: null,
};
const clean = { ...summary, company: "Iveco Czech Republic, a. s.", ico: "48171131", rating: "medium", to_verify: 0, failed: 0 };
const samples = [
  { id: "mondi-2025", label: "Mondi", file: "26161516_2025_statement.pdf", summary },
  { id: "iveco-2025", label: "Iveco", file: "48171131_2025_statement.pdf", summary: clean },
];
const dictionary = [
  { key: "total_assets", statement: "balance_sheet", side: "assets", code: "", label: "AKTIVA CELKEM", en: "Total assets" },
  { key: "current_assets", statement: "balance_sheet", side: "assets", code: "C.", label: "Oběžná aktiva", en: "Current assets" },
  { key: "cash", statement: "balance_sheet", side: "assets", code: "C.IV.", label: "Peněžní prostředky", en: "Cash" },
];
const cashCheck = {
  name: "Net = gross − adjustment (cash)", period: "current", passed: false, severity: "error", expected: 201_565_000, actual: 20_186_000,
  difference: -181_379_000, fields: ["cash"], message: "", relation: "=",
  terms: [
    { key: "cash", period: "gross", sign: 1, side: "left" },
    { key: "cash", period: "adjustment", sign: 1, side: "left" },
    { key: "cash", period: "current", sign: 1, side: "right" },
  ],
};
const cashTask = {
  id: "cash", kind: "check", check: cashCheck, values: cashCheck.terms.map((t) => ({ key: t.key, period: t.period })),
  suggestion: { key: "cash", period: "gross", value: 20_186_000, solves: 1, derived: true },
};

const ok = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
type Handler = (url: string, init?: RequestInit) => unknown;

/** The API: `over` answers first; undefined falls through to the usual answers. */
function serve(over: Handler = () => undefined) {
  const calls: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const body = typeof init?.body === "string" ? JSON.parse(init.body) : init?.body;
    calls.push({ method: init?.method ?? "GET", url, body });
    const found = over(url, init);
    if (found instanceof Response) return found;
    if (found !== undefined) return ok(found);
    if (url === "/api/samples") return ok(samples);
    if (url === "/api/dictionary") return ok(dictionary);
    if (url === "/api/results") return ok([]);
    if (url.endsWith("/review")) return ok([cashTask]);
    if (url.endsWith("/trial")) return ok([cashCheck]);
    return ok(sampleView());
  }));
  return calls;
}

beforeEach(() => {
  window.location.hash = "";
  Element.prototype.scrollIntoView = vi.fn();
  HTMLDialogElement.prototype.showModal ??= function (this: HTMLDialogElement) { this.open = true; };
  HTMLDialogElement.prototype.close ??= function (this: HTMLDialogElement) { this.open = false; };
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  serve();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear(); // the language chosen in a test
  setLang("en");
});

const openCase = async () => {
  window.location.hash = "#/r/mondi-2025";
  render(<App />);
  return screen.findByRole("heading", { level: 1, name: "Mondi Štětí a.s." });
};

describe("List of statements", () => {
  it("lists the statements with their rating and what waits for verification, and filters them", async () => {
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Statements" })).toBeTruthy();
    const row = (await screen.findByRole("button", { name: /Mondi Štětí a\.s\./ })).closest("tr")!;
    expect(within(row).getByText("High")).toBeTruthy();
    expect(within(row).getByText("0,55")).toBeTruthy();
    expect(within(row).getByRole("link", { name: "20 to verify" }).getAttribute("href")).toBe("#/r/mondi-2025/verify"); // CIPW-66

    // the first one is previewed, with the way to the case file and to the review desk
    const preview = screen.getByRole("complementary", { name: "Selected statement" });
    expect(within(preview).getByText("High risk")).toBeTruthy();
    expect(within(preview).getByRole("img", { name: /IN05 0,55.*distress below 0,90/ })).toBeTruthy();
    expect(within(preview).getByRole("link", { name: "Open case file" }).getAttribute("href")).toBe("#/r/mondi-2025");
    expect(within(preview).getByRole("link", { name: "Verify 20 values" }).getAttribute("href")).toBe("#/r/mondi-2025/verify");

    fireEvent.click(screen.getByRole("button", { name: /Ready/ }));
    expect(screen.queryByRole("button", { name: /Mondi Štětí a\.s\./ })).toBeNull();
    expect(within(preview).getByText("Medium risk")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /^All/ }));
    fireEvent.change(screen.getByRole("searchbox"), { target: { value: "26161516" } });
    expect(screen.queryByRole("button", { name: /Iveco/ })).toBeNull();
    expect(screen.getByRole("button", { name: /Mondi Štětí a\.s\./ })).toBeTruthy();
  });

  it("reads several files one after another and opens a single one", async () => {
    const answers: ((r: Response) => void)[] = [];
    const calls = serve((url) => (url === "/api/analyse" ? new Promise((done) => answers.push(done)) : undefined) as never);
    vi.mocked(fetch).mockImplementation((async (url: string, init?: RequestInit) => {
      calls.push({ method: init?.method ?? "GET", url, body: init?.body });
      if (url === "/api/analyse") return new Promise<Response>((done) => answers.push(done));
      return ok(url === "/api/samples" ? samples : url === "/api/dictionary" ? dictionary : url === "/api/results" ? [] : sampleView());
    }) as typeof fetch);
    window.location.hash = "#/new";
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: "Add statements" });
    const pdf = (name: string) => new File(["%PDF-1.7"], name, { type: "application/pdf" });
    fireEvent.change(document.querySelector('input[type="file"]') as HTMLInputElement, { target: { files: [pdf("a.pdf"), pdf("b.pdf"), new File(["x"], "c.txt")] } });
    expect(screen.getByText("Only the PDF files were taken")).toBeTruthy();
    expect(screen.queryByPlaceholderText("auto")).toBeNull(); // pages belong to one file only
    fireEvent.click(screen.getByRole("button", { name: "Read 2 files" }));

    const jobs = await screen.findByRole("list", { name: "Files being read" });
    expect(within(jobs).getByText(/^Reading, 0:\d\d\. A digital PDF takes seconds/)).toBeTruthy();
    expect(within(jobs).getByRole("progressbar", { name: "Reading a.pdf" })).toBeTruthy(); // CIPW-66
    expect(within(jobs).getByText("Waiting for its turn")).toBeTruthy();
    await waitFor(() => expect(answers).toHaveLength(1));
    answers[0](ok({ detail: "The PDF could not be read" }, 422));
    expect(await within(jobs).findByText("Not read: The PDF could not be read")).toBeTruthy();
    await waitFor(() => expect(answers).toHaveLength(2)); // the next one goes on
    fireEvent.click(within(jobs).getByRole("button", { name: "Dismiss a.pdf" }));
    expect(within(jobs).queryByText("a.pdf")).toBeNull();
  });

  it("sends the statement pages the user entered with the PDF and opens the case file", async () => {
    const calls = serve();
    window.location.hash = "#/new";
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: "Add statements" });
    const pdf = new File(["%PDF-1.7"], "annual-report.pdf", { type: "application/pdf" });
    fireEvent.change(document.querySelector('input[type="file"]') as HTMLInputElement, { target: { files: [pdf] } });
    const [balanceSheet, incomeStatement] = screen.getAllByPlaceholderText("auto");
    fireEvent.change(balanceSheet, { target: { value: "75 a 76" } });
    expect(screen.getByText("Page numbers or ranges, e.g. 75-76")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Read the statement" }));
    expect(calls.some((c) => c.url === "/api/analyse")).toBe(false); // not sent

    fireEvent.change(balanceSheet, { target: { value: "75-76" } });
    fireEvent.change(incomeStatement, { target: { value: "77" } });
    fireEvent.click(screen.getByRole("button", { name: "Read the statement" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Mondi Štětí a.s." })).toBeTruthy();
    const form = calls.find((c) => c.url === "/api/analyse")!.body as FormData;
    expect([form.get("balance_sheet_pages"), form.get("income_statement_pages")]).toEqual(["75-76", "77"]);
  });
});

describe("A saved analysis (CIPW-43)", () => {
  it("opens a saved analysis from the list, and a dropped ZIP too, without reading it again", async () => {
    const calls = serve((url) => (url === "/api/results/import" ? { ...sampleView(), id: "opened-again", sample: false } : undefined));
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: "Statements" });
    fireEvent.click(screen.getByRole("button", { name: /Open saved analysis/ }));
    const saved = new File(["PK"], "26161516_2025_fides.zip", { type: "application/zip" });
    fireEvent.change(screen.getByLabelText("Saved analysis (ZIP)"), { target: { files: [saved] } });
    expect(await screen.findByRole("heading", { level: 1, name: "Mondi Štětí a.s." })).toBeTruthy();
    expect(window.location.hash).toBe("#/r/opened-again");
    const sent = calls.find((c) => c.url === "/api/results/import")!;
    expect(sent.method).toBe("POST");
    expect(((sent.body as FormData).get("file") as File).name).toBe("26161516_2025_fides.zip");
    expect(calls.some((c) => c.url === "/api/analyse")).toBe(false); // nothing is read again
  });

  it("says why a file is not a saved analysis", async () => {
    serve((url) => (url === "/api/results/import" ? ok({ detail: "This is not a saved analysis of Fides (not a ZIP file)." }, 422) : undefined));
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: "Statements" });
    const wrong = new File(["hello"], "notes.zip", { type: "application/zip" });
    fireEvent.change(screen.getByLabelText("Saved analysis (ZIP)"), { target: { files: [wrong] } });
    expect(await screen.findByText("notes.zip: This is not a saved analysis of Fides (not a ZIP file).")).toBeTruthy();
  });

  it("does not offer it to a viewer", async () => {
    serve((url) => (url === "/api/auth/me" ? { mode: "local", user: { name: "jnovak", role: "viewer" } } : undefined));
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: "Statements" });
    expect(screen.queryByRole("button", { name: /Open saved analysis/ })).toBeNull();
  });
});

describe("A file whose statements were not found (CIPW-46)", () => {
  const nothing = (error = "locate: no balance sheet or income statement found; pass the pages manually") => ({
    ...sampleView(), id: "nothing-found", sample: false, file: "annual-report.pdf", display_name: null, errors: [error],
  });
  const read = async (view: unknown) => {
    let sent = 0;
    const calls = serve((url) => (url === "/api/analyse" ? (sent++ === 0 ? view : sampleView()) : undefined));
    window.location.hash = "#/new";
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: "Add statements" });
    const pdf = new File(["%PDF-1.7"], "annual-report.pdf", { type: "application/pdf" });
    fireEvent.change(document.querySelector('input[type="file"]') as HTMLInputElement, { target: { files: [pdf] } });
    fireEvent.click(screen.getByRole("button", { name: "Consolidated" }));
    fireEvent.click(screen.getByRole("button", { name: "Read the statement" }));
    await screen.findByRole("alert");
    return () => calls.filter((c) => c.url === "/api/analyse").map((c) => c.body as FormData);
  };

  it("offers to enter the pages and reads the same file again with them", async () => {
    const sent = await read(nothing());
    const panel = await screen.findByRole("region", { name: "Enter the pages by hand" });
    const again = within(panel).getByRole("button", { name: "Read again with these pages" }) as HTMLButtonElement;
    expect(again.disabled).toBe(true); // nothing entered yet
    const [balanceSheet, incomeStatement] = within(panel).getAllByRole("textbox");
    fireEvent.change(balanceSheet, { target: { value: "12 a 13" } });
    expect(within(panel).getByText("Page numbers or ranges, e.g. 75-76")).toBeTruthy();
    fireEvent.submit(panel.querySelector("form")!);
    expect(sent()).toHaveLength(1); // not sent

    fireEvent.change(balanceSheet, { target: { value: "12-13" } });
    fireEvent.change(incomeStatement, { target: { value: "14" } });
    fireEvent.click(again);
    expect(await screen.findByRole("heading", { level: 1, name: "Mondi Štětí a.s." })).toBeTruthy();
    expect(sent()).toHaveLength(2);
    const form = sent()[1];
    expect([form.get("balance_sheet_pages"), form.get("income_statement_pages"), form.get("scope")]).toEqual(["12-13", "14", "consolidated"]);
    expect((form.get("file") as File).name).toBe("annual-report.pdf"); // the same file
    expect(screen.queryByRole("region", { name: "Enter the pages by hand" })).toBeNull();
  });

  it("does not offer the pages for another error", async () => {
    await read(nothing("read: no text on pages [3]"));
    expect(screen.getByText("read: no text on pages [3]")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "Enter the pages by hand" })).toBeNull();
  });

  it("sends back to the upload when the file is no longer in the browser", async () => {
    serve((url) => (url === "/api/results/nothing-found" ? nothing() : undefined));
    window.location.hash = "#/r/nothing-found";
    render(<App />);
    const panel = await screen.findByRole("region", { name: "Enter the pages by hand" });
    expect(within(panel).queryByRole("textbox")).toBeNull();
    expect(within(panel).getByRole("link", { name: "add it again" }).getAttribute("href")).toBe("#/new");
  });
});

describe("Case file", () => {
  it("says the risk, whether the numbers can be relied on, and why", async () => {
    await openCase();
    const verdict = screen.getByRole("region", { name: "Verdict" });
    expect(within(verdict).getByText("High risk")).toBeTruthy();
    expect(within(verdict).getByText("Provisional")).toBeTruthy();
    expect(within(verdict).getByText(/20 to verify\. 6 of 56 accounting checks fail/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Verify 20 values" })).toBeTruthy();
    // CIPW-66: next to "Can I rely on it?", where the usability test looked for it
    expect(screen.getByRole("link", { name: "Verify them now" }).getAttribute("href")).toBe("#/r/mondi-2025/verify");

    const why = screen.getByRole("region", { name: "Why" });
    expect(within(why).getByText("Both bankruptcy models are in the distress zone")).toBeTruthy();
    expect(within(why).getByText("Short-term liabilities exceed current assets 4,5 times")).toBeTruthy();
    expect(within(why).getByText("The group holds 83 % of the short-term debt")).toBeTruthy();
    expect(within(why).getByText("Profit fell by 68 %")).toBeTruthy();

    // a statement opens the place its number was read from
    fireEvent.click(within(why).getByRole("button", { name: /The group holds/ }));
    const source = screen.getByRole("complementary", { name: "Where the number comes from" });
    expect(within(source).getByText("16 547 077")).toBeTruthy();
    expect(source.querySelector("img")!.getAttribute("src")).toBe("/api/results/mondi-2025/pages/21");
    expect(source.querySelector(".source-box")).not.toBeNull();
    expect(within(source).getByRole("link", { name: "Open in the statement" }).getAttribute("href")).toBe("#/r/mondi-2025/statement/group_payables_short_term%3Acurrent");
  });

  it("draws the models, the structure, the ratios and the way to the profit, and shows the written assessment", async () => {
    await openCase();
    expect(screen.getByRole("heading", { name: "Bankruptcy models" })).toBeTruthy();
    expect(screen.getByText("IN05 (Neumaierová & Neumaier)")).toBeTruthy();
    expect(screen.getByRole("img", { name: /Altman Z′ 0,61, 0,65 the year before/ })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Fixed assets stand partly on short-term money" })).toBeTruthy();
    expect(screen.getByRole("img", { name: /short-term, owed to the group 16,5 bn Kč/ })).toBeTruthy();
    expect(screen.getByRole("img", { name: /^Current ratio 0,22×, year before 0,22×, limit 1,50×/ })).toBeTruthy();
    const bridge = screen.getByRole("region", { name: "From operating result to profit" });
    expect(within(bridge).getByText("−798")).toBeTruthy(); // interest, million Kč
    const checks = screen.getByRole("region", { name: "Accounting checks" });
    expect(within(checks).getByText("Cash: gross and correction do not give the net amount")).toBeTruthy();
    // no AI model: the rule-based assessment says so (CIPW-55), in the language of the report
    expect(screen.getByText(/Rule-based assessment: no AI model is connected/)).toBeTruthy();
    expect(document.querySelector('[lang="cs"] .assessment-summary')).not.toBeNull();
    expect(screen.getByRole("link", { name: /Export PDF/ }).getAttribute("href")).toBe("/api/results/mondi-2025/report.pdf");
    // CIPW-43: the Excel file and the saved analysis
    expect(screen.getByRole("link", { name: /Export Excel/ }).getAttribute("href")).toBe("/api/results/mondi-2025/export.xlsx");
    expect(screen.getByRole("link", { name: /Save analysis/ }).getAttribute("href")).toBe("/api/results/mondi-2025/export.zip");
  });

  it("shows the probability of a model that gives one", async () => {
    const view = sampleView();
    view.bankruptcy.models.push({
      ...view.bankruptcy.models[0], key: "probit_test", name: "12-month default model", horizon: "12 months",
      current: { ...view.bankruptcy.models[0].current, score: 0.4588, probability: 0.6768, zone: "distress" },
    });
    (view.limits.models as Record<string, unknown>).probit_test = { distress: 0, safe: -1, higher_is_safer: false };
    serve((url) => (url === "/api/results/mondi-2025" ? view : undefined));
    await openCase();
    expect(screen.getByText("Probability of bankruptcy within 12 months: 67,7 %")).toBeTruthy();
    expect(screen.getByRole("img", { name: /12-month default model 0,46.*distress above 0,00/ })).toBeTruthy();
    expect(screen.getByText("All bankruptcy models are in the distress zone")).toBeTruthy();
  });

  it("names the audit block and looks another IČO up (CIPW-44, CIPW-45)", async () => {
    const ploma = { ...sampleView().company, ico: "25556045", name: "PLOMA, a.s.", nace: "16200", nace_name: "Výroba dřevěných výrobků" };
    serve((url) => (url.startsWith("/api/company/") ? (url.endsWith("25556045") ? ploma : ok({ detail: "IČO 27920992 is not in ARES" }, 404)) : undefined));
    await openCase();
    fireEvent.click(screen.getByRole("button", { name: /About this result/ }));
    const about = document.querySelector("dialog.about") as HTMLDialogElement;
    expect(about.open).toBe(true);
    const audit = sampleView().audit;
    expect(within(about).getByText(audit.settings_hash)).toBeTruthy();
    expect(within(about).getByText("Akciová společnost")).toBeTruthy();
    const field = within(about).getByPlaceholderText("26161516");
    fireEvent.change(field, { target: { value: "25556045" } });
    expect(await within(about).findByText(/PLOMA, a\.s\. · Výroba dřevěných výrobků/)).toBeTruthy();
    fireEvent.change(field, { target: { value: "27920992" } });
    expect(await within(about).findByText("IČO 27920992 is not in ARES")).toBeTruthy();
  });

  it("shows ARES' name when OCR misread the printed one, and says what the statement reads (CIPW-56)", async () => {
    await openCase();
    const meta = document.querySelector(".case-head .meta") as HTMLElement;
    expect(within(meta).getByText("Name from ARES; the statement reads “Morxfi Štětí a.s”")).toBeTruthy();
  });

  it("says nothing under ARES' name when the print differs only in punctuation (CIPW-73)", async () => {
    const view = sampleView();
    view.statements.metadata.company_name = "Mondi Štětí, a.s";
    serve((url) => (url === "/api/results/mondi-2025" ? view : undefined));
    window.location.hash = "#/r/mondi-2025";
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Mondi Štětí a.s." })).toBeTruthy();
    expect(screen.queryByText(/the statement reads/)).toBeNull();
  });

  it("keeps the printed name when ARES names another company for the IČO", async () => {
    const view = { ...sampleView(), display_name: "PLOMA, a.s.", name_source: "statement" };
    view.statements.metadata.company_name = "PLOMA, a.s.";
    serve((url) => (url === "/api/results/mondi-2025" ? view : undefined));
    window.location.hash = "#/r/mondi-2025";
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "PLOMA, a.s." })).toBeTruthy();
    expect(screen.queryByText(/Name from ARES/)).toBeNull();
  });
});

describe("IČO by hand (CIPW-76)", () => {
  // the sample as it would be without an IČO: no company from ARES, so no industry
  const noIco = () => {
    const view = { ...sampleView(), company: null, display_name: "Mondi Štětí a.s.", name_source: "statement" };
    view.statements.metadata.ico = null;
    return view;
  };
  const dialog = () => document.querySelector("dialog.ico-dialog") as HTMLDialogElement;

  it("asks for the IČO when the PDF gave none, looks the company up and shows it", async () => {
    const calls = serve((url, init) => {
      if (url === "/api/results/mondi-2025/company" && init?.method === "POST") return sampleView();
      if (url === "/api/results/mondi-2025") return noIco();
      return undefined;
    });
    window.location.hash = "#/r/mondi-2025";
    render(<App />);
    await waitFor(() => expect(dialog()?.open).toBe(true));
    const box = within(dialog());
    expect(box.getByText(/found no IČO on the statement, elsewhere in the PDF or in the file name/)).toBeTruthy();
    const input = box.getByRole("textbox", { hidden: true });
    const submit = box.getByRole("button", { name: "Look up and compute again", hidden: true }) as HTMLButtonElement;
    fireEvent.change(input, { target: { value: "26161517" } });
    expect(box.getByText("An IČO has 8 digits and a valid check digit")).toBeTruthy();
    expect(submit.disabled).toBe(true);
    fireEvent.change(input, { target: { value: "261 61 516" } });
    expect(submit.disabled).toBe(false);
    fireEvent.click(submit);
    await waitFor(() => expect(dialog()).toBeNull()); // the company is known: no dialog, no button
    expect(calls.find((c) => c.url === "/api/results/mondi-2025/company")?.body).toEqual({ ico: "26161516" });
    expect(screen.getByText("IČO 26161516")).toBeTruthy();
  });

  it("does not open again by itself after continuing without the IČO; the button next to the IČO opens it", async () => {
    serve((url) => (url === "/api/results/mondi-2025" ? noIco() : undefined));
    window.location.hash = "#/r/mondi-2025";
    const first = render(<App />);
    await waitFor(() => expect(dialog()?.open).toBe(true));
    fireEvent.click(within(dialog()).getByRole("button", { name: "Continue without the IČO", hidden: true }));
    expect(dialog().open).toBe(false);
    first.unmount();
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Enter the IČO" }));
    expect(dialog().open).toBe(true);
  });

  it("says when ARES has no company for the IČO entered", async () => {
    const unknown = { ...noIco(), stages: [{ stage: "company", status: "ok", seconds: 0, note: "IČO entered by hand; IČO 12345679 is not in ARES" }] };
    unknown.statements.metadata.ico = "12345679";
    serve((url, init) => {
      if (url.endsWith("/company") && init?.method === "POST") return unknown;
      if (url === "/api/results/mondi-2025") return noIco();
      return undefined;
    });
    window.location.hash = "#/r/mondi-2025";
    render(<App />);
    await waitFor(() => expect(dialog()?.open).toBe(true));
    fireEvent.change(within(dialog()).getByRole("textbox", { hidden: true }), { target: { value: "12345679" } });
    fireEvent.click(within(dialog()).getByRole("button", { name: "Look up and compute again", hidden: true }));
    expect(await within(dialog()).findByText("IČO 12345679 is not in ARES")).toBeTruthy();
    expect(dialog().open).toBe(true);
  });
});

describe("Review desk", () => {
  it("leads through a failed check, tries the amount and saves it", async () => {
    const solved = { ...cashCheck, passed: true, difference: 0 };
    const fixed = sampleView();
    Object.assign(fixed.statements.balance_sheet.cash.gross, { value: 20_186_000, source: "manual", needs_review: false });
    let saved = false;
    const calls = serve((url, init) => {
      if (url.endsWith("/trial")) return [solved];
      if (url.endsWith("/corrections")) {
        saved = init?.method === "POST";
        return fixed;
      }
      if (url.endsWith("/review")) return saved ? [] : [cashTask];
      return undefined;
    });
    window.location.hash = "#/r/mondi-2025/verify";
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Cash, gross" })).toBeTruthy();
    const check = screen.getByRole("region", { name: "The check" });
    expect(within(check).getByText("The check fails")).toBeTruthy();
    expect(within(check).getByText(/Off by 181.379 tis\. Kč/)).toBeTruthy();
    // amounts of a failing check are never saved by Enter or the main button, only by their own one
    expect((screen.getByRole("button", { name: "Save and next" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.submit(document.querySelector(".desk-form")!);
    expect(saved).toBe(false);
    expect(screen.getByRole("button", { name: "Confirm all 3 amounts as printed" })).toBeTruthy();

    // the amount the check needs was not read: it says so, and nothing is saved until it is confirmed
    const readings = screen.getByRole("group", { name: "Readings" });
    const needed = within(readings).getByRole("button", { name: /20.186.*the check needs it/ });
    expect(needed.className).toBe("derived");
    expect(screen.getByText(/An amount the check needs was not read/)).toBeTruthy();
    fireEvent.click(needed);
    expect(await within(check).findByText("The check holds")).toBeTruthy();
    expect(calls.find((c) => c.url.endsWith("/trial"))!.body).toEqual({ values: [{ key: "cash", period: "gross", value: 20_186_000 }] });
    expect(saved).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Save and next" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Everything is verified" })).toBeTruthy();
    expect(calls.find((c) => c.url.endsWith("/corrections"))!.body).toEqual({ key: "cash", period: "gross", value: 20_186_000 });
  });

  it("confirms every amount of a check the statement itself does not satisfy", async () => {
    const calls = serve((url) => (url.endsWith("/corrections/batch") ? sampleView() : undefined));
    window.location.hash = "#/r/mondi-2025/verify";
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm all 3 amounts as printed" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/corrections/batch"))).toBe(true));
    expect(calls.find((c) => c.url.endsWith("/corrections/batch"))!.body).toEqual({
      values: [
        { key: "cash", period: "gross", value: 201_565_000 },
        { key: "cash", period: "adjustment", value: 0 },
        { key: "cash", period: "current", value: 20_186_000 },
      ],
    });
  });

  it("shows another amount of the check and refuses what is not a number", async () => {
    window.location.hash = "#/r/mondi-2025/verify";
    render(<App />);
    const check = await screen.findByRole("region", { name: "The check" });
    fireEvent.click(within(check).getByRole("button", { name: "Net" }));
    expect(screen.getByRole("heading", { level: 1, name: "Cash, current year" })).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "20 1x6" } });
    expect(screen.getByText("Enter a number, e.g. 1 234 or −56")).toBeTruthy();
    expect((screen.getByRole("button", { name: /Confirm all/ }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Statement", () => {
  it("shows a line with its place on the page, its checks and what uses it, and corrects it (CIPW-42)", async () => {
    const posted: { key: string; period: "current"; value: number }[] = [];
    serve((url, init) => {
      if (!url.endsWith("/corrections")) return undefined;
      const c = JSON.parse(init!.body as string);
      posted.push(c);
      const fixed = sampleView();
      Object.assign(fixed.statements.balance_sheet[c.key][c.period], { value: c.value, source: "manual", needs_review: false, confirmed_by: "a person in the app" });
      return fixed;
    });
    window.location.hash = "#/r/mondi-2025/statement";
    render(<App />);
    const table = await screen.findByRole("table");
    const line = within(table).getByRole("button", { name: /Oběžná aktiva/ }).closest("tr")!;
    expect(within(line).getByText("4 443 661")).toBeTruthy();
    expect(within(line).getByText("Verify")).toBeTruthy();
    fireEvent.click(within(line).getByRole("button"));
    await waitFor(() => expect(document.querySelector(".vbox.selected")).not.toBeNull());
    const side = screen.getByRole("complementary", { name: "Page and selected line" });
    expect(within(side).getByText("Net = gross − adjustment (current_assets)")).toBeTruthy();
    expect(within(side).getByText("Current ratio, Quick ratio, IN05, Altman Z′")).toBeTruthy();
    expect(within(side).getByRole("button", { name: /Adjustment 10.525/ })).toBeTruthy();
    fireEvent.click(within(side).getByRole("button", { name: "Confirm value" }));
    await waitFor(() => expect(within(side).getAllByText("Verified").length).toBeGreaterThan(0));
    expect(posted[0]).toEqual({ key: "current_assets", period: "current", value: 4_443_661_000 });

    // a confident value can be corrected too: the amount typed in tis. Kč is sent in CZK
    fireEvent.click(within(table).getByRole("button", { name: /AKTIVA CELKEM/ }));
    const input = within(side).getByRole("textbox");
    fireEvent.change(input, { target: { value: "29 457 7x9" } });
    expect(within(side).getByText("Enter a number, e.g. 1 234 or −56")).toBeTruthy();
    fireEvent.change(input, { target: { value: "29 457 799" } });
    fireEvent.click(within(side).getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(posted).toHaveLength(2));
    expect(posted[1]).toEqual({ key: "total_assets", period: "current", value: 29_457_799_000 });
  });

  it("lists the checks and opens an amount of a failed one", async () => {
    window.location.hash = "#/r/mondi-2025/statement";
    render(<App />);
    fireEvent.click(within(await screen.findByRole("group", { name: "Part of the statement" })).getByRole("button", { name: /Checks/ }));
    const row = screen.getByText("Net = gross − adjustment (cash)").closest("tr")!;
    expect(within(row).getByText("Fails")).toBeTruthy();
    fireEvent.click(within(row).getByRole("button", { name: "Gross" }));
    expect(await screen.findByRole("heading", { name: "Peněžní prostředky" })).toBeTruthy();
    expect(window.location.hash).toBe("#/r/mondi-2025/statement/cash%3Agross");
  });
});

describe("Sign-in and errors", () => {
  it("signs in with a local account; a viewer can only read (CIPW-62)", async () => {
    let user: { name: string; role: string } | null = null;
    const calls = serve((url, init) => {
      if (url === "/api/auth/me") return { mode: "local", user };
      if (url === "/api/auth/login") {
        const { name, password } = JSON.parse(init!.body as string);
        if (password !== "correct horse battery") return ok({ detail: "Wrong name or password" }, 401);
        user = { name, role: "viewer" };
        return { mode: "local", user };
      }
      if (url === "/api/auth/logout") {
        user = null;
        return { mode: "local", user };
      }
      if (!user) return ok({ detail: "Sign in first" }, 401);
      if (url === "/api/results") {
        return [{ id: "abc123", file: "26161516_2025_statement.pdf", company: "Mondi Štětí a.s.", ico: "26161516", owner: "pdvorak", created_at: "2026-11-12T09:30:00+01:00", updated_at: "2026-11-12T09:30:00+01:00", summary }];
      }
      if (url === "/api/results/abc123") return { ...sampleView(), id: "abc123", sample: false, owner: "pdvorak" };
      return undefined;
    });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    expect(calls.some((c) => c.url === "/api/samples")).toBe(false); // nothing loads before sign-in

    fireEvent.change(screen.getByLabelText("User name"), { target: { value: "jnovak" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong one" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Wrong name or password")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "correct horse battery" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    // signed in as a viewer: the stored result and its owner; no upload, no verification, no delete, no correction
    const preview = await screen.findByRole("complementary", { name: "Selected statement" });
    expect(within(preview).getByText(/pdvorak/)).toBeTruthy();
    expect(screen.getByText("jnovak")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Add statements" })).toBeNull();
    expect(within(preview).queryByRole("link", { name: /Verify/ })).toBeNull();
    expect(within(preview).queryByRole("button", { name: /Delete/ })).toBeNull();
    window.location.hash = "#/r/abc123/statement/cash:current";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    const side = await screen.findByRole("complementary", { name: "Page and selected line" });
    expect(within(side).queryByRole("button", { name: /Confirm value|Save correction/ })).toBeNull();
    window.location.hash = "#/r/abc123/verify";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    expect(await screen.findByText("Your role can read this but not verify it.")).toBeTruthy();

    window.location.hash = "#/";
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeTruthy();
    expect(calls.some((c) => c.method === "POST" && c.url === "/api/auth/logout")).toBe(true);
  });

  it("says so when the service is not reachable", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("down", { status: 502, statusText: "Bad Gateway" })));
    render(<App />);
    expect(await screen.findByRole("alert")).toHaveProperty("textContent", expect.stringContaining("not reachable"));
  });
});

describe("Czech (CIPW-70)", () => {
  it("switches the whole app to Czech and back, and remembers the choice", async () => {
    await openCase();
    fireEvent.click(screen.getByRole("button", { name: "CZ" }));

    const verdict = await screen.findByRole("region", { name: "Závěr" });
    expect(within(verdict).getByText("Vysoké riziko")).toBeTruthy();
    expect(within(verdict).getByText("Předběžné")).toBeTruthy();
    expect(within(verdict).getByText(/20 k ověření\. 6 z 56 účetních kontrol nesouhlasí/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Ověřit 20 hodnot" })).toBeTruthy();
    const why = screen.getByRole("region", { name: "Proč" });
    expect(within(why).getByText("Oba modely bankrotu jsou v zóně ohrožení")).toBeTruthy();
    expect(within(why).getByText("Zisk klesl o 68 %")).toBeTruthy();
    // what Python wrote, in Czech by its pattern; the lines by the decree
    expect(screen.getByText(/^opakované čtení: Peněžní prostředky \(běžné období\): '20 156' přečteno znovu jako '20186'$/)).toBeTruthy();
    expect(document.documentElement.lang).toBe("cs");
    expect(window.localStorage.getItem("fides-language")).toBe("cs");

    fireEvent.click(screen.getByRole("button", { name: "EN" }));
    expect(await screen.findByRole("region", { name: "Verdict" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Verify 20 values" })).toBeTruthy();
    expect(window.localStorage.getItem("fides-language")).toBe("en");
  });

  it("opens in the language chosen before, the sign-in included", async () => {
    window.localStorage.setItem("fides-language", "cs");
    serve((url) => (url === "/api/auth/me" ? { mode: "local", user: null } : undefined));
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Přihlásit se" })).toBeTruthy();
    expect(screen.getByLabelText("Uživatelské jméno")).toBeTruthy();
    expect(screen.getByRole("button", { name: "CZ" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("shows the statement and the review desk in Czech", async () => {
    window.localStorage.setItem("fides-language", "cs");
    window.location.hash = "#/r/mondi-2025/statement/cash:current";
    render(<App />);
    const side = await screen.findByRole("complementary", { name: "Strana a vybraný řádek" });
    expect(within(side).getByRole("heading", { name: "Peněžní prostředky" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Aktiva" }).getAttribute("aria-pressed")).toBe("true");
    cleanup();

    window.location.hash = "#/r/mondi-2025/verify";
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Kontrola nesouhlasí" })).toBeTruthy();
    expect(screen.getByText(/^K ověření: 1 nesouhlasící kontrola\./)).toBeTruthy();
  });
});
