import { createContext, useContext } from "react";
import type { Api, Me, Task } from "./api";
import type { T } from "./i18n";

export type AppState = {
  api: Api;
  me: Me;
  t: T;
  lang: string;
  today: string; // local YYYY-MM-DD from the server
  version: number; // bumps after every change, screens reload on it
  changed: () => void;
  openTask: (task: Task | null, presetDate?: string) => void;
  toast: (text: string, kind?: "ok" | "error") => void;
};

export const AppContext = createContext<AppState | null>(null);

export function useApp(): AppState {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("AppContext missing");
  return ctx;
}
