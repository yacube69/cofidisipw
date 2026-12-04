import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CaseFile } from "./components/CaseFile";
import { NewAnalysis } from "./components/NewAnalysis";
import { Portfolio, type Entry, type Job } from "./components/Portfolio";
import { ReviewDesk } from "./components/ReviewDesk";
import { SignIn } from "./components/SignIn";
import { TopBar } from "./components/TopBar";
import { Workbench } from "./components/Workbench";
import { api, SIGNED_OUT, type Amount } from "./lib/api";
import { noStatements } from "./lib/errors";
import { initialLang, LANGUAGE_EVENT, saveLang, setLang, t, tn, type Lang } from "./lib/i18n";
import { note } from "./lib/messages";
import { caseOf, href, parseRoute, statementOf, verifyOf, type Route } from "./lib/route";
import { valueRows, type ValueRow } from "./lib/values";
import type { AuthState, LineDef, ResultView, Sample, StatementPages, StoredResult } from "./types";

type Scope = "individual" | "consolidated";

interface Upload {
  file: File;
  scope: Scope;
  pages: StatementPages;
  state: "waiting" | "reading" | "failed";
  started: number;
  error?: string;
}

const NO_PAGES: StatementPages = { balanceSheet: "", incomeStatement: "" };
const isPdf = (f: File) => f.name.toLowerCase().endsWith(".pdf");
const isZip = (f: File) => f.name.toLowerCase().endsWith(".zip"); // a saved analysis (CIPW-43)

export default function App() {
  const [auth, setAuth] = useState<AuthState | null>(null);
  const [samples, setSamples] = useState<Sample[]>([]);
  const [stored, setStored] = useState<StoredResult[]>([]);
  const [dictionary, setDictionary] = useState<LineDef[]>([]);
  const [result, setResult] = useState<ResultView | null>(null);
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.hash));
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [now, setNow] = useState(() => Date.now());
  const [error, setError] = useState("");
  // CIPW-70: the language of the app; the switch draws everything again in the other one
  const [language, setLanguage] = useState<Lang>(() => {
    const first = initialLang();
    setLang(first);
    return first;
  });
  const abort = useRef<AbortController | null>(null);
  const reading = useRef<string | null>(null);
  // files of this session whose statements were not found, by result: they can be read again with the pages (CIPW-46)
  const notFound = useRef(new Map<string, { file: File; scope: Scope }>());

  // CIPW-62: who is signed in; with local accounts nothing loads before sign-in
  const signedIn = auth !== null && (auth.mode === "none" || auth.user !== null);
  const role = auth?.user?.role ?? "admin";
  const canAnalyse = role !== "viewer";
  const unreachable = (e: Error) => setError(t("The Fides service is not reachable ({e}). Is the container running?", { e: e.message }));

  const go = useCallback((to: Route) => {
    window.location.hash = href(to);
    setRoute(to);
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const onLanguage = (e: Event) => {
      const next = (e as CustomEvent<Lang>).detail;
      if (next !== "cs" && next !== "en") return;
      setLang(next);
      saveLang(next);
      setLanguage(next);
    };
    window.addEventListener(LANGUAGE_EVENT, onLanguage);
    return () => window.removeEventListener(LANGUAGE_EVENT, onLanguage);
  }, []);

  useEffect(() => {
    const onHash = () => {
      const next = parseRoute(window.location.hash);
      setRoute((before) => {
        if (href(before) === href(next)) return before;
        setError(""); // an error belongs to the page it happened on
        return next;
      });
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    api.me().then(setAuth).catch(unreachable);
    const signedOut = () => {
      setAuth((a) => (a && a.mode !== "none" ? { ...a, user: null } : a));
      setResult(null);
    };
    window.addEventListener(SIGNED_OUT, signedOut);
    return () => window.removeEventListener(SIGNED_OUT, signedOut);
  }, []);

  const loadList = useCallback(() => {
    // the stored results (CIPW-60); an older server without them lists nothing
    api.results().then(setStored).catch(() => setStored([]));
    api.samples().then(setSamples).catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!signedIn) return;
    Promise.all([api.samples(), api.dictionary()])
      .then(([s, d]) => {
        setSamples(s);
        setDictionary(d);
      })
      .catch(unreachable);
    api.results().then(setStored).catch(() => setStored([]));
  }, [signedIn, auth?.user?.name]);

  // the list shows what was verified meanwhile
  useEffect(() => {
    if (signedIn && route.page === "home" && result) loadList();
  }, [route.page]);

  const wanted = route.page === "result" ? route.id : null;
  useEffect(() => {
    if (!signedIn || !wanted || result?.id === wanted) return;
    let alive = true;
    api.result(wanted)
      .then((r) => {
        if (!alive) return;
        setResult(r);
        setError("");
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [signedIn, wanted, result?.id]);

  // files are read one after another; the queue is this browser's
  useEffect(() => {
    if (reading.current || !signedIn) return;
    const next = uploads.find((u) => u.state === "waiting");
    if (!next) return;
    const name = next.file.name;
    const alone = uploads.length === 1;
    reading.current = name;
    abort.current = new AbortController();
    const mark = (change: Partial<Upload>) => setUploads((list) => list.map((u) => (u.file === next.file ? { ...u, ...change } : u)));
    mark({ state: "reading", started: Date.now() });
    api
      .analyse(next.file, next.scope, next.pages, abort.current.signal)
      .then((r) => {
        setUploads((list) => list.filter((u) => u.file !== next.file));
        if (noStatements(r)) notFound.current.set(r.id, { file: next.file, scope: next.scope });
        loadList();
        if (alone) {
          setResult(r);
          go(caseOf(r.id));
        }
      })
      .catch((e: Error) => {
        if (e.name === "AbortError") setUploads((list) => list.filter((u) => u.file !== next.file));
        else mark({ state: "failed", error: e.message });
      })
      .finally(() => {
        reading.current = null;
        setUploads((list) => [...list]); // the next one
      });
  }, [uploads, signedIn]);

  const anyReading = uploads.some((u) => u.state === "reading");
  useEffect(() => {
    if (!anyReading) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [anyReading]);

  // CIPW-43: a saved analysis is stored again as it was; nothing is read
  const openSaved = (file: File) => {
    setError("");
    api.importArchive(file)
      .then((r) => {
        loadList();
        setResult(r);
        go(caseOf(r.id));
      })
      .catch((e: Error) => setError(`${file.name}: ${note(e.message)}`));
  };

  const add = (files: File[], scope: Scope = "individual", pages: StatementPages = NO_PAGES) => {
    const pdfs = files.filter(isPdf);
    const zips = files.filter(isZip);
    if (pdfs.length + zips.length < files.length) setError(files.length === 1 ? t("Choose a PDF file") : t("Only PDF files were added"));
    zips.forEach(openSaved);
    setUploads((list) => [
      ...list.filter((u) => u.state !== "failed"),
      ...pdfs.map((file) => ({ file, scope, pages, state: "waiting" as const, started: 0 })),
    ]);
    if (pdfs.length) go({ page: "home" });
  };
  const cancel = (name: string) => {
    if (reading.current === name) abort.current?.abort();
    else setUploads((list) => list.filter((u) => u.file.name !== name));
  };

  const signOut = () => {
    api.logout().then(setAuth).catch(() => setAuth((a) => (a ? { ...a, user: null } : a)));
    setResult(null);
    setStored([]);
    notFound.current.clear();
    go({ page: "home" });
  };

  const remove = (id: string, file: string) => {
    if (!window.confirm(t("Delete {file} with its corrections? This cannot be undone.", { file }))) return;
    api.remove(id)
      .then(() => {
        setStored((list) => list.filter((r) => r.id !== id));
        if (result?.id === id) setResult(null);
        go({ page: "home" });
      })
      .catch((e: Error) => setError(e.message));
  };

  // CIPW-42, CIPW-65: values confirmed or corrected by hand; the API computes everything after the reading again
  const save = useCallback(async (values: Amount[]) => {
    if (!result) return;
    setResult(values.length === 1 ? await api.correct(result.id, values[0]) : await api.correctAll(result.id, values));
  }, [result]);
  const correct = useCallback((row: ValueRow, czk: number) => save([{ key: row.key, period: row.period, value: czk }]), [save]);
  // CIPW-76: the IČO entered by hand; the API looks the company up in ARES and computes everything again
  const enterIco = useCallback(async (ico: string) => {
    if (!result) throw new Error("no result");
    const fresh = await api.setIco(result.id, ico);
    setResult(fresh);
    return fresh;
  }, [result]);

  // the names of the lines are those of the language shown
  const rows = useMemo(() => (result ? valueRows(result, dictionary) : []), [result, dictionary, language]);
  const entries: Entry[] = useMemo(() => [
    ...stored.map((r) => ({
      id: r.id, file: r.file, label: r.company || r.file, owner: r.owner, created_at: r.created_at, sample: false, summary: r.summary ?? null,
    })),
    ...samples.map((s) => ({ id: s.id, file: s.file ?? s.label, label: s.label, owner: null, created_at: null, sample: true, summary: s.summary ?? null })),
  ], [stored, samples]);
  const jobs: Job[] = uploads.map((u) => ({
    file: u.file.name, state: u.state, error: u.error, seconds: u.started ? Math.max(0, Math.round((now - u.started) / 1000)) : 0,
  }));
  const deletable = (owner: string | null | undefined) => role === "admin" || (!!owner && owner === auth?.user?.name);

  if (auth === null) {
    return error ? <main className="signin"><div className="banner error" role="alert">{note(error)}</div></main> : null;
  }
  if (!signedIn) return <SignIn onSignedIn={setAuth} />;

  const user = auth.mode === "local" ? auth.user : null;
  const shown = route.page === "result" && result?.id === route.id ? result : null;
  const company = shown?.display_name ?? shown?.statements.metadata.company_name ?? shown?.file ?? "";
  const again = shown ? notFound.current.get(shown.id) : undefined;
  const banner = error ? <div className="banner error" role="alert">{note(error)}</div> : null;

  if (shown && route.page === "result" && route.view === "verify") {
    return (
      <Fragment key={language}>
        {banner}
        <ReviewDesk key={shown.id} result={shown} rows={rows} dictionary={dictionary} canVerify={canAnalyse} onSave={save} />
      </Fragment>
    );
  }

  const crumbs = route.page === "new" ? [{ label: t("Add statements") }]
    : shown && route.page === "result"
      ? route.view === "statement" ? [{ label: company, to: caseOf(shown.id) }, { label: t("Statement") }] : [{ label: company }]
      : [];
  return (
    <div className="app" key={language}>
      <TopBar crumbs={crumbs} user={user} onSignOut={signOut}>
        {shown && route.page === "result" && route.view === "statement" && canAnalyse && rows.some((r) => r.confidence === "review") && (
          <a className="btn" href={href(verifyOf(shown.id))}>{tn(rows.filter((r) => r.confidence === "review").length, "Verify {n} value", "Verify {n} values")}</a>
        )}
      </TopBar>
      {banner}
      {route.page === "home" && (
        <Portfolio
          entries={entries}
          jobs={jobs}
          canAnalyse={canAnalyse}
          canDelete={(e) => !e.sample && deletable(e.owner)}
          onFiles={(files) => add(files)}
          onOpenSaved={openSaved}
          onCancel={cancel}
          onDelete={(e) => remove(e.id, e.file)}
        />
      )}
      {route.page === "new" && (canAnalyse ? <NewAnalysis onAnalyse={add} /> : (
        <div className="empty"><h2>{t("Your role can only read")}</h2><p>{t("As a viewer you can open the statements and download them.")}</p></div>
      ))}
      {route.page === "result" && !shown && !error && <div className="empty" role="status"><div className="spinner" aria-hidden="true" /><p>{t("Opening the statement")}</p></div>}
      {shown && route.page === "result" && route.view === "case" && (
        <CaseFile
          result={shown}
          rows={rows}
          dictionary={dictionary}
          canVerify={canAnalyse}
          onDelete={shown.sample === false && deletable(shown.owner) ? () => remove(shown.id, shown.file) : undefined}
          onRetry={again ? (pages) => add([again.file], again.scope, pages) : undefined}
          onIco={canAnalyse ? enterIco : undefined}
        />
      )}
      {shown && route.page === "result" && route.view === "statement" && (
        <Workbench
          key={shown.id}
          result={shown}
          rows={rows}
          dictionary={dictionary}
          selectedId={route.row}
          onSelect={(row) => {
            const to = statementOf(shown.id, row);
            window.history.replaceState(null, "", href(to)); // a pick is not a step back
            setRoute(to);
          }}
          onCorrect={canAnalyse ? correct : undefined}
        />
      )}
      <footer className="app-foot">
        <span>{t("Every number, traced to its page.")}</span>
        <span>{t("Fides {v}, Cofidis IPW 2026 prototype", { v: __FIDES_VERSION__ })}</span>
      </footer>
    </div>
  );
}
