import { useCallback, useEffect, useState } from "react";

export type Route =
  | { name: "overview" }
  | { name: "generate" }
  | { name: "queue"; jobId: string }
  | { name: "library"; itemId: string }
  /** Assets page; `key === "downloads"` opens with the download centre focused. */
  | { name: "assets"; key: string }
  /** Saved specs (presets): built-in examples plus user presets. */
  | { name: "presets" }
  | { name: "settings"; tab: string }
  | { name: "soon"; key: string }
  | { name: "notfound"; hash: string };

export function parseHash(hash: string): Route {
  const clean = hash.replace(/^#/, "") || "/";
  const parts = clean.split("/").filter(Boolean);
  if (parts.length === 0) return { name: "overview" };
  if (parts[0] === "generate") return { name: "generate" };
  if (parts[0] === "queue") return { name: "queue", jobId: parts[1] || "" };
  if (parts[0] === "library") return { name: "library", itemId: parts[1] || "" };
  if (parts[0] === "assets") return { name: "assets", key: parts[1] || "" };
  if (parts[0] === "presets") return { name: "presets" };
  if (parts[0] === "settings") return { name: "settings", tab: parts[1] || "general" };
  if (parts[0] === "soon") return { name: "soon", key: parts[1] || "generate" };
  return { name: "notfound", hash: clean };
}

export function queueHash(jobId = ""): string {
  return jobId ? `#/queue/${jobId}` : "#/queue";
}

export function useRoute(): { route: Route; navigate: (hash: string) => void } {
  const [route, setRoute] = useState<Route>(() => parseHash(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const navigate = useCallback((hash: string) => {
    if (window.location.hash === hash) {
      setRoute(parseHash(hash));
      return;
    }
    window.location.hash = hash;
  }, []);

  return { route, navigate };
}

export function settingsHash(tab: string): string {
  return tab === "general" ? "#/settings" : `#/settings/${tab}`;
}

/** Assets page with the download centre focused (`#/assets/downloads`). */
export const ASSETS_DOWNLOADS_HASH = "#/assets/downloads";

/**
 * Ctrl+1 … Ctrl+8 page order. Keep this next to the route parser: the numbers
 * are a UI affordance for the same destinations, not a second routing table.
 */
export const NUMBERED_PAGES: { key: string; label: string; hash: string }[] = [
  { key: "overview", label: "总览", hash: "#/" },
  { key: "generate", label: "生成", hash: "#/generate" },
  { key: "queue", label: "队列", hash: "#/queue" },
  { key: "library", label: "作品库", hash: "#/library" },
  { key: "assets", label: "资产", hash: "#/assets" },
  { key: "presets", label: "配方", hash: "#/presets" },
  { key: "tools", label: "工具", hash: "#/soon/tools" },
  { key: "settings", label: "设置", hash: settingsHash("general") },
];

/** Highest Ctrl+N index in `NUMBERED_PAGES` (the number shown in the UI hint). */
export const NUMBERED_PAGE_MAX = NUMBERED_PAGES.length;

/* ------------------------------------------------------------------ */
/* last visited page (ui.startPage === "last")                        */
/* ------------------------------------------------------------------ */
const LAST_PAGE_KEY = "tela.lastPage";

/**
 * Page-level hash to remember. Detail ids are deliberately dropped: a job or
 * library item can be deleted between launches, while the page itself still
 * makes sense. Transient pages (soon / notfound) are never remembered.
 */
export function rememberableHash(route: Route): string | null {
  switch (route.name) {
    case "generate":
      return "#/generate";
    case "queue":
      return "#/queue";
    case "library":
      return "#/library";
    case "assets":
      return "#/assets";
    case "presets":
      return "#/presets";
    case "settings":
      return settingsHash(route.tab || "general");
    default:
      return null;
  }
}

export function rememberLastPage(hash: string): void {
  const stable = rememberableHash(parseHash(hash));
  if (!stable) return;
  try {
    window.localStorage.setItem(LAST_PAGE_KEY, stable);
  } catch {
    // Private mode / disabled storage: remembering is best effort.
  }
}

export function lastPageHash(): string | null {
  let stored: string | null = null;
  try {
    stored = window.localStorage.getItem(LAST_PAGE_KEY);
  } catch {
    return null;
  }
  if (!stored) return null;
  return rememberableHash(parseHash(stored));
}
