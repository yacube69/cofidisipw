// What Python writes (warnings, errors, the names of the checks) stays English in the result, the audit and the logs;
// the app shows the frequent ones in Czech by their pattern (CIPW-70). Anything else is shown as written.
import { lang } from "./i18n";

type Names = Map<string, string>;
type Rule = [RegExp, (m: RegExpExecArray, names: Names) => string];

const PERIOD: Record<string, string> = { current: "běžné období", prior: "minulé období", gross: "brutto", adjustment: "korekce" };
const SCOPE: Record<string, string> = { individual: "individuální", consolidated: "konsolidované" };
const line = (key: string, names: Names) => names.get(key) ?? key;

// a file Fides cannot read (src/inputcheck.py, src/pipeline.py): also the answer of the API to an upload
const FILE: Rule[] = [
  [/^This is not a PDF file, it looks like (.+?)\. Fides reads PDF files of annual reports and financial statements: export or save the document as PDF and try again\.$/,
    (m) => `Toto není soubor PDF, vypadá jako ${KIND[m[1]] ?? m[1]}. Fides čte PDF výročních zpráv a účetních závěrek: uložte nebo exportujte dokument jako PDF a zkuste to znovu.`],
  [/^The file is empty \(0 bytes\)\./, () => "Soubor je prázdný (0 bajtů). Nahrání nebo stažení se zřejmě nepovedlo: získejte soubor znovu a zkuste to znovu."],
  [/^The file is (\d+) MB, above the limit of ([\d.]+) MB\./,
    (m) => `Soubor má ${m[1]} MB, víc než limit ${m[2]} MB. Pošlete jen strany s rozvahou a výkazem zisku a ztráty.`],
  [/^The PDF is damaged and cannot be opened/, () => "PDF je poškozené a nejde otevřít (stahování se možná přerušilo). Stáhněte nebo exportujte ho znovu a zkuste to znovu."],
  [/^The PDF is protected by a password\./, () => "PDF je chráněné heslem. Odstraňte heslo (otevřete ho a vytiskněte nebo uložte jako nové PDF) a zkuste to znovu."],
  [/^The PDF has no pages\./, () => "PDF nemá žádné strany. Zkontrolujte, že je to správný soubor, a zkuste to znovu."],
  [/^The PDF has (\d+) pages, above the limit of (\d+)\./,
    (m) => `PDF má ${m[1]} stran, víc než limit ${m[2]}. Zadejte čísla stran rozvahy a výkazu zisku a ztráty (pak limit neplatí), nebo pošlete jen tyto strany.`],
  [/^The file '(.+)' was not found\./, (m) => `Soubor „${m[1]}“ nebyl nalezen. Zkontrolujte název a složku a zkuste to znovu.`],
  [/^The file is larger than (\d+) MB$/, (m) => `Soubor je větší než ${m[1]} MB`],
  [/^Tesseract \(the OCR program\) was not found/,
    () => "Tesseract (program pro OCR) nebyl nalezen, takže naskenované strany nejde přečíst. Nainstalujte Tesseract s českými daty, nebo nastavte tesseract.cmd (TESSERACT_CMD); PDF s textovou vrstvou OCR nepotřebuje."],
  [/^Tesseract has no data for the language '(\w+)'/,
    (m) => `Tesseract nemá data pro jazyk „${m[1]}“, takže naskenované strany nejde přečíst. Nainstalujte česká data, nebo nastavte tesseract.tessdata_prefix (TESSDATA_PREFIX).`],
  [/^no balance sheet or income statement found/,
    () => "nenalezena rozvaha ani výkaz zisku a ztráty. PDF možná účetní závěrku neobsahuje, nebo je sken příliš špatný. Pokud víte, kde jsou, zadejte čísla stran výkazů ručně."],
  [/^no text on pages (\[.*?\])(.*)$/, (m) => `na stranách ${m[1]} není žádný text${m[2] ? " (režim čtení „text“ u skenu? použijte auto nebo ocr)" : ""}`],
  [/^pages (\[.*?\]) out of range \(the PDF has (\d+) pages\)$/, (m) => `strany ${m[1]} jsou mimo rozsah (PDF má ${m[2]} stran)`],
  [/^This is not a saved analysis of Fides \(not a ZIP file\)\.$/, () => "Toto není uložená analýza Fides (není to soubor ZIP)."],
  [/^This ZIP is not a saved analysis of Fides: it has no result\.json\.$/, () => "Tento ZIP není uložená analýza Fides: chybí v něm result.json."],
  [/^The PDF in the ZIP does not belong to its result/, () => "PDF v ZIPu nepatří k jeho výsledku: má méně stran."],
];

const KIND: Record<string, string> = {
  "a Word, Excel or other Office file (or a ZIP archive)": "soubor Wordu, Excelu nebo jiný soubor Office (nebo archiv ZIP)",
  "an old Word or Excel file": "starší soubor Wordu nebo Excelu",
  "an image": "obrázek",
  "a Word (RTF) file": "soubor Wordu (RTF)",
  "an XML file": "soubor XML",
  "a web page": "webová stránka",
  "a text file": "textový soubor",
  "a file of another kind": "soubor jiného druhu",
};

// notes of the stages, "<stage>: <text>"
const NOTE: Rule[] = [
  [/^the PDF also has (individual|consolidated) statements \(pages (.+)\), not read$/,
    (m) => `PDF obsahuje také ${SCOPE[m[1]]} výkazy (strany ${m[2]}), ty se nečtou`],
  [/^no (individual|consolidated) statements found, read the (individual|consolidated) ones$/,
    (m) => `${SCOPE[m[1]]} výkazy nenalezeny, čtou se ${SCOPE[m[2]]}`],
  [/^no balance sheet found; enter its pages if the PDF has one$/, () => "rozvaha nenalezena; pokud ji PDF obsahuje, zadejte její strany"],
  [/^no income statement found \(small companies may publish only the balance sheet\)/,
    () => "výkaz zisku a ztráty nenalezen (malé firmy někdy zveřejní jen rozvahu); pokud ho PDF obsahuje, zadejte jeho strany"],
  [/^unit not printed on the statement pages, assumed tis\. Kč$/, () => "jednotka na stranách výkazů není uvedena, předpokládají se tis. Kč"],
  [/^balance sheet date not found, assumed (.+) from the file name$/, (m) => `rozvahový den nenalezen, z názvu souboru předpokládán ${m[1]}`],
  [/^the statements seem to be in (\w+), not Czech crowns/,
    (m) => `výkazy jsou zřejmě v ${m[1]}, ne v českých korunách: částky se zobrazují jako Kč, ale jsou v ${m[1]} (ukazatele to neovlivní); nesrovnávejte je s českými firmami v Kč`],
  [/^the statements look like IFRS/, () => "výkazy vypadají jako IFRS (výkaz o finanční pozici, úplný výsledek). Fides čte český formát podle vyhlášky 500/2002 Sb.; řádky IFRS najde jen tam, kde se názvy shodují, takže hodnoty chybí"],
  [/^these look like bank statements/, () => "vypadá to na výkazy banky (vyhláška 501/2002 Sb.), které Fides nečte; hodnoty chybí"],
  [/^(\w+) (current|prior|gross|adjustment): (.+) read again as (.+)$/,
    (m, names) => `${line(m[1], names)} (${PERIOD[m[2]]}): ${m[3]} přečteno znovu jako ${m[4]}`],
  [/^(\w+): sign restored: printed '(.+)', the accounting checks pass with (.+)$/,
    (m, names) => `${line(m[1], names)}: znaménko obnoveno: vytištěno „${m[2]}“, účetní kontroly souhlasí s ${m[3]}`],
  [/^not in the data \((.+)\); the report was written again once, the second is shown$/,
    (m) => `není v datech (${m[1]}); report byl jednou napsán znovu, zobrazuje se druhý`],
  [/^not in the data \((.+)\); the report was written again once, the first is shown, the second was no better$/,
    (m) => `není v datech (${m[1]}); report byl jednou napsán znovu, zobrazuje se první, druhý nebyl lepší`],
  [/^not in the data: (.+)$/, (m) => `není v datech: ${m[1]}`],
  [/^the AI report failed \((.+)\); rule-based assessment shown instead$/, (m) => `AI report se nepodařil (${m[1]}); zobrazuje se hodnocení podle pravidel`],
  [/^the translation into (\w+) failed \((.+)\); the English report is shown$/, (m) => `překlad do jazyka ${m[1]} se nepodařil (${m[2]}); zobrazuje se anglický report`],
  [/^opened again from the saved analysis (.+); nothing was read again$/, (m) => `znovu otevřeno z uložené analýzy ${m[1]}; nic se znovu nečetlo`],
  [/^the statement names (.+), ARES (.+) for IČO (\d+); check the IČO$/, (m) => `výkaz uvádí ${m[1]}, ARES pro IČO ${m[3]} ${m[2]}; zkontrolujte IČO`],
  [/^IČO (\d+) has a wrong check digit \(misread, or a typo in the file name\)(; enter the right IČO)?$/,
    (m) => `IČO ${m[1]} má špatnou kontrolní číslici (chybně přečteno, nebo překlep v názvu souboru)${m[2] ? "; zadejte správné IČO" : ""}`],
  [/^IČO (\d+) is not in ARES(; enter the right IČO)?$/, (m) => `IČO ${m[1]} v ARES není${m[2] ? "; zadejte správné IČO" : ""}`],
  // the notes of the steps (About this result)
  [/^ARES, saved answer of (.+)$/, (m) => `ARES, uložená odpověď z ${m[1]}`],
  [/^no IČO on the statement or in the file name$/, () => "IČO není ve výkazu ani v názvu souboru"],
  [/^no IČO on the statement, elsewhere in the PDF or in the file name$/, () => "IČO není ve výkazu, jinde v PDF ani v názvu souboru"],
  [/^IČO from page (\d+) of the PDF \(ARES' name for it is on the statement pages\); (.+)$/s,
    (m, names) => `IČO ze strany ${m[1]} PDF (název, který k němu uvádí ARES, je na stranách výkazu); ${note(m[2], names)}`],
  [/^IČO from the file name; (.+)$/s, (m, names) => `IČO z názvu souboru; ${note(m[1], names)}`],
  [/^IČO entered by hand; (.+)$/s, (m, names) => `IČO zadané ručně; ${note(m[1], names)}`],
  [/^An IČO has 8 digits$/, () => "IČO má 8 číslic"],
  [/^IČO (\d+) has a wrong check digit$/, (m) => `IČO ${m[1]} má špatnou kontrolní číslici`],
  [/^offline mode: company not known$/, () => "režim offline: firma není známa"],
  [/^ARES not reachable \((\w+)\): company not known$/, (m) => `ARES není dostupný (${m[1]}): firma není známa`],
  [/^(full|text layer) locator$/, (m) => (m[1] === "full" ? "hledání ve všech stranách" : "hledání v textové vrstvě")],
  [/^nothing to re-read$/, () => "není co číst znovu"],
  [/^disabled in the settings$/, () => "vypnuto v nastavení"],
  [/^(\d+) cells, (\d+) corrected, failing (\d+)→(\d+)$/, (m) => `${m[1]} buněk, ${m[2]} opraveno, nesouhlasících kontrol ${m[3]}→${m[4]}`],
  [/^offline mode: no LLM call, rule-based assessment$/, () => "režim offline: bez volání LLM, hodnocení podle pravidel"],
  [/^rule-based report: its numbers are the data's own$/, () => "report podle pravidel: jeho čísla jsou přímo z dat"],
  [/^(\d+) numbers, (\d+) not in the data$/, (m) => `${m[1]} čísel, ${m[2]} není v datech`],
];

const STAGE: Record<string, string> = {
  locate: "hledání stran", read: "čtení", parse: "rozpoznání řádků", company: "firma", validate: "účetní kontroly",
  reread: "opakované čtení", ratios: "ukazatele", bankruptcy: "modely bankrotu", benchmarks: "srovnání s oborem",
  report: "hodnocení", check_numbers: "kontrola čísel v textu",
  import: "import",
};

/** The name of a step of the pipeline (result.stages) in the language of the app. */
export function stageName(stage: string): string {
  return lang() === "cs" ? STAGE[stage] ?? stage : stage;
}

// the ratios of src/ratios/engine.py by their keys
const RATIO: Record<string, string> = {
  current_ratio: "Běžná likvidita", quick_ratio: "Pohotová likvidita", cash_ratio: "Okamžitá likvidita",
  roa: "Rentabilita aktiv", roe: "Rentabilita vlastního kapitálu", ros: "Rentabilita tržeb", ebitda_margin: "EBITDA marže",
  debt_ratio: "Celková zadluženost", debt_to_equity: "Míra zadluženosti", interest_coverage: "Úrokové krytí",
  receivables_days: "Doba obratu pohledávek", payables_days: "Doba obratu závazků",
};

/** The name of a ratio in the language of the app. */
export function ratioName(key: string, name: string): string {
  return lang() === "cs" ? RATIO[key] ?? name : name;
}

// the zones of the bankruptcy models (src/ratios/bankruptcy.py)
const ZONES: Record<string, string> = {
  "above 1.6 the firm creates value (safe), 0.9–1.6 grey zone, below 0.9 it destroys value (distress)":
    "nad 1,6 firma tvoří hodnotu (bezpečná zóna), 0,9–1,6 šedá zóna, pod 0,9 hodnotu ničí (zóna ohrožení)",
  "above 2.9 safe, 1.23–2.9 grey zone, below 1.23 distress": "nad 2,9 bezpečná zóna, 1,23–2,9 šedá zóna, pod 1,23 zóna ohrožení",
};

// names and sources the result gives in English (src/ratios/bankruptcy.py, src/ratios/benchmarks.py)
const DATA: Record<string, string> = {
  "Altman Z′ (private companies)": "Altman Z′ (soukromé firmy)",
  "Temporary project limits, not confirmed by Cofidis": "Dočasné hranice projektu, Cofidis je zatím nepotvrdil",
};

/** A name or a source of the result in the language of the app. */
export function dataText(text: string): string {
  return lang() === "cs" ? DATA[text] ?? text : text;
}

/** The zones of a bankruptcy model in words, in the language of the app. */
export function zonesText(zones: string): string {
  return lang() === "cs" ? ZONES[zones] ?? zones : zones;
}

/** A warning or error of a result ("parse: …") or a message of the API, in the language of the app. */
export function note(text: string, names: Names = new Map()): string {
  if (lang() !== "cs") return text;
  const stage = /^([a-z_]+): (.*)$/s.exec(text);
  const body = stage ? stage[2] : text;
  for (const [pattern, czech] of [...FILE, ...NOTE]) {
    const m = pattern.exec(body);
    if (m) return stage ? `${STAGE[stage[1]] ?? stage[1]}: ${czech(m, names)}` : czech(m, names);
  }
  return text;
}

// the accounting checks of src/validation/checks.py by their names
const CHECK: Record<string, string> = {
  "Liabilities and equity: A + (B + C) + D = total": "Pasiva: A + (B + C) + D = pasiva celkem",
  "Balance: total assets = total liabilities and equity": "Bilanční rovnost: aktiva celkem = pasiva celkem",
  "Assets: A + B + C + D = total assets": "Aktiva: A + B + C + D = aktiva celkem",
  "External sources: B + C = B + C total": "Cizí zdroje: B + C = B + C celkem",
  "Equity: A.I + … + A.V − A.VI = A": "Vlastní kapitál: A.I + … + A.V − A.VI = A",
  "Fixed assets: B.I + B.II + B.III = B": "Stálá aktiva: B.I + B.II + B.III = B",
  "Financial result: IV − G + V − H + VI − I − J + VII − K": "Finanční výsledek: IV − G + V − H + VI − I − J + VII − K",
  "Liabilities: C.I + C.II + C.III = C": "Závazky: C.I + C.II + C.III = C",
  "Short-term liabilities: C.II.1 + … + C.II.8 = C.II": "Krátkodobé závazky: C.II.1 + … + C.II.8 = C.II",
  "Trade receivables C.II.2.1 ≤ short-term receivables C.II.2": "Pohledávky z obchodních vztahů C.II.2.1 ≤ krátkodobé pohledávky C.II.2",
  "Current assets: C.I + C.II + C.III + C.IV = C": "Oběžná aktiva: C.I + C.II + C.III + C.IV = C",
  "Profit after tax = profit for the period (no transfer to partners, line M.)": "Výsledek po zdanění = výsledek za účetní období (bez převodu společníkům, řádek M.)",
  "Operating result: I + II − A − B − C − D − E + III − F": "Provozní výsledek: I + II − A − B − C − D − E + III − F",
  "Operating result + financial result = profit before tax": "Provozní výsledek + finanční výsledek = výsledek před zdaněním",
  "Receivables: C.II.1 + C.II.2 + C.II.3 = C.II": "Pohledávky: C.II.1 + C.II.2 + C.II.3 = C.II",
  "Cost of sales: A.1 + A.2 + A.3 = A": "Výkonová spotřeba: A.1 + A.2 + A.3 = A",
  "Value adjustments: E.1 + E.2 + E.3 = E": "Úpravy hodnot: E.1 + E.2 + E.3 = E",
  "Interest income: VI.1 + VI.2 = VI": "Výnosové úroky: VI.1 + VI.2 = VI",
  "Profit for the period (P&L) = A.V. in the balance sheet": "Výsledek za účetní období (výkaz zisku a ztráty) = A.V. v rozvaze",
  "Profit before tax − income tax = profit after tax": "Výsledek před zdaněním − daň z příjmů = výsledek po zdanění",
  "Interest expense: J.1 + J.2 = J": "Nákladové úroky: J.1 + J.2 = J",
  "Long-term liabilities: C.I.1 + … + C.I.9 = C.I": "Dlouhodobé závazky: C.I.1 + … + C.I.9 = C.I",
  "Income from shares: IV.1 + IV.2 = IV": "Výnosy z podílů: IV.1 + IV.2 = IV",
  "Trade receivables C.II.1.1 ≤ long-term receivables C.II.1": "Pohledávky z obchodních vztahů C.II.1.1 ≤ dlouhodobé pohledávky C.II.1",
  "Income from other financial assets: V.1 + V.2 = V": "Výnosy z ostatního dlouhodobého finančního majetku: V.1 + V.2 = V",
};

/** The name of an accounting check in the language of the app. */
export function checkName(name: string, names: Names = new Map()): string {
  if (lang() !== "cs") return name;
  if (CHECK[name]) return CHECK[name];
  const key = /^(Net = gross − adjustment|Value needs review|Year-over-year change above 500%|Negative value where none is expected) \((\w+)\)$/.exec(name);
  if (key) {
    const what = { "Net = gross − adjustment": "Netto = brutto − korekce", "Value needs review": "Hodnota k ověření",
      "Year-over-year change above 500%": "Meziroční změna nad 500 %", "Negative value where none is expected": "Neočekávaná záporná hodnota" }[key[1]];
    return `${what} (${line(key[2], names)})`;
  }
  return name;
}

// Python writes "-1,234": the Czech way is "−1 234"
const czk = (n: string) => n.replace(/,/g, " ").replace(/^-/, "−");

/** The note of a check ("sum of parts differs by …") in the language of the app. */
export function checkMessage(message: string): string {
  if (lang() !== "cs" || !message) return message;
  return message
    .replace(/unclear digits/g, "nejasné číslice")
    .replace(/OCR confidence/g, "jistota OCR")
    .replace(/line match/g, "shoda řádku")
    .replace(/unusual change, check the digits/g, "neobvyklá změna, zkontrolujte číslice")
    .replace(/sum of parts differs by (-?[\d,.]+) CZK/g, (_, n: string) => `součet částí se liší o ${czk(n)} Kč`)
    .replace(/sides differ by (-?[\d,.]+) CZK/g, (_, n: string) => `strany se liší o ${czk(n)} Kč`)
    .replace(/netto does not equal brutto plus korekce/g, "netto se nerovná brutto plus korekce");
}
