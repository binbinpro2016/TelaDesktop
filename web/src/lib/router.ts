import { useCallback, useEffect, useState } from "react";

export type Route =
  | { name: "overview" }
  | { name: "generate" }
  | { name: "queue"; jobId: string }
  | { name: "library"; itemId: string }
  | { name: "assets" }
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
  if (parts[0] === "assets") return { name: "assets" };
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
