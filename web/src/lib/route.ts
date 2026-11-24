// Where the app is (CIPW-65), kept in the address: #/ the list of statements, #/new the upload, #/r/<id> the case file,
// #/r/<id>/verify the review desk, #/r/<id>/statement[/<line:period>] the statement with its page.

export type View = "case" | "verify" | "statement";
export type Route =
  | { page: "home" }
  | { page: "new" }
  | { page: "result"; id: string; view: View; row: string | null };

export function parseRoute(hash: string): Route {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  if (parts[0] === "new") return { page: "new" };
  if (parts[0] === "r" && parts[1]) {
    const view: View = parts[2] === "verify" ? "verify" : parts[2] === "statement" ? "statement" : "case";
    return { page: "result", id: parts[1], view, row: view === "statement" ? (parts[3] ?? null) : null };
  }
  return { page: "home" };
}

export function href(route: Route): string {
  if (route.page === "home") return "#/";
  if (route.page === "new") return "#/new";
  const tail = route.view === "case" ? "" : `/${route.view}${route.row ? `/${encodeURIComponent(route.row)}` : ""}`;
  return `#/r/${encodeURIComponent(route.id)}${tail}`;
}

export const caseOf = (id: string): Route => ({ page: "result", id, view: "case", row: null });
export const verifyOf = (id: string): Route => ({ page: "result", id, view: "verify", row: null });
export const statementOf = (id: string, row: string | null = null): Route => ({ page: "result", id, view: "statement", row });
