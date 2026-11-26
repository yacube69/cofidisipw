import { LogOut } from "lucide-react";
import type { ReactNode } from "react";
import { href, type Route } from "../lib/route";
import type { AuthUser } from "../types";

interface Props {
  /** Where the page is below the list of statements, e.g. the company and "Verify". */
  crumbs?: { label: string; to?: Route }[];
  user?: AuthUser | null;
  onSignOut?: () => void;
  children?: ReactNode;
}

export function TopBar({ crumbs = [], user = null, onSignOut, children }: Props) {
  return (
    <header className="topbar">
      <a href="#/" aria-label="Fides, all statements" className="brand">
        <img className="logo logo-light" src="/fides-logo.svg" alt="Fides" />
        <img className="logo logo-dark" src="/fides-logo-white.svg" alt="" />
      </a>
      {crumbs.length > 0 && (
        <nav className="crumbs" aria-label="Breadcrumb">
          <a href="#/">Statements</a>
          {crumbs.map((c, i) => (
            <span key={i}>
              <span aria-hidden="true" className="sep">/</span>
              {c.to ? <a href={href(c.to)}>{c.label}</a> : <span aria-current="page">{c.label}</span>}
            </span>
          ))}
        </nav>
      )}
      <div className="topbar-end">
        {children}
        {user?.name && (
          <div className="who">
            <span><strong>{user.name}</strong> <span className="faint">{user.role}</span></span>
            <button type="button" className="btn ghost" onClick={onSignOut}>
              <LogOut aria-hidden="true" />
              Sign out
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
