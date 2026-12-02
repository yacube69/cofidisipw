// The language of the app (CIPW-70): Czech for the analysts of Cofidis' Czech branch, English for everyone else.
// Texts are written in English in the code; `CS` (lib/cs.ts) has their Czech form. tests check that every text of the
// code has one (lib.test.ts).
import { CS, CS_PLURAL } from "./cs";

export type Lang = "cs" | "en";
const KEY = "fides-language";
/** Fired by the switch in the top bar with the language as `detail`; the app listens to it (App.tsx). */
export const LANGUAGE_EVENT = "fides-language";

/** The language chosen in this browser, else the one of the browser (a Czech browser gets Czech). */
export function initialLang(): Lang {
  try {
    const saved = window.localStorage.getItem(KEY);
    if (saved === "cs" || saved === "en") return saved;
  } catch {
    // no storage (a private window): the browser decides
  }
  return (navigator.language || "").toLowerCase().startsWith("cs") ? "cs" : "en";
}

export function saveLang(lang: Lang): void {
  try {
    window.localStorage.setItem(KEY, lang);
  } catch {
    // not remembered; the switch still works for this visit
  }
}

// one language for the whole app: the app is drawn again when it changes (App.tsx), so plain functions can use it too
let current: Lang = "en";

export function setLang(lang: Lang): void {
  current = lang;
  if (typeof document !== "undefined") document.documentElement.lang = lang;
}

export function lang(): Lang {
  return current;
}

const fill = (template: string, vars?: Record<string, string | number>) =>
  vars ? template.replace(/\{(\w+)\}/g, (all, name: string) => (name in vars ? String(vars[name]) : all)) : template;

/** A text of the app in the current language; `{name}` takes `vars.name`. */
export function t(text: string, vars?: Record<string, string | number>): string {
  return fill(current === "cs" ? CS[text] ?? text : text, vars);
}

/** A text with a count: English one/other, Czech 1 / 2–4 / 0 and 5+ ("1 hodnota", "3 hodnoty", "20 hodnot"). */
export function tn(count: number, one: string, other: string, vars?: Record<string, string | number>): string {
  const all = { n: count, ...vars };
  if (current === "cs") {
    const forms = CS_PLURAL[`${one}|${other}`];
    if (forms) {
      const abs = Math.abs(count);
      return fill(abs === 1 ? forms[0] : abs >= 2 && abs <= 4 ? forms[1] : forms[2], all);
    }
  }
  return fill(count === 1 ? one : other, all);
}
