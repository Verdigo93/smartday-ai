import { useCallback, useEffect, useMemo, useState } from "react";
import { ApiError, api, type Me, type Task } from "./api";
import { TaskSheet } from "./components/TaskSheet";
import { Icon } from "./components/ui";
import { AppContext, type AppState } from "./context";
import { makeT, pickLang } from "./i18n";
import { CalendarScreen } from "./screens/Calendar";
import { Home } from "./screens/Home";
import { Lists } from "./screens/Lists";
import { Stats } from "./screens/Stats";
import { Tasks } from "./screens/Tasks";
import { haptic, tg } from "./telegram";

const TABS = [
  { id: "home", icon: "home", label: "tab.home" },
  { id: "tasks", icon: "tasks", label: "tab.tasks" },
  { id: "calendar", icon: "calendar", label: "tab.calendar" },
  { id: "stats", icon: "stats", label: "tab.stats" },
  { id: "lists", icon: "lists", label: "tab.lists" },
] as const;
type Tab = (typeof TABS)[number]["id"];

export function App() {
  const [me, setMe] = useState<Me | null>(null);
  const [fatal, setFatal] = useState<"auth" | "network" | null>(null);
  const [tab, setTab] = useState<Tab>("home");
  const [version, setVersion] = useState(0);
  const [sheet, setSheet] = useState<{ open: boolean; task: Task | null; date?: string }>({ open: false, task: null });
  const [toastMsg, setToastMsg] = useState<{ text: string; kind: "ok" | "error"; id: number } | null>(null);

  const t = useMemo(() => makeT(me?.language ?? pickLang(tg?.initDataUnsafe.user?.language_code ?? navigator.language)), [me]);

  const loadMe = useCallback(() => {
    setFatal(null);
    api.me().then(setMe).catch((e) => setFatal(e instanceof ApiError && e.status === 401 ? "auth" : "network"));
  }, []);
  useEffect(loadMe, [loadMe]);

  const toast = useCallback((text: string, kind: "ok" | "error" = "ok") => {
    const id = Date.now();
    setToastMsg({ text, kind, id });
    setTimeout(() => setToastMsg((x) => (x?.id === id ? null : x)), 3200);
  }, []);
  const closeSheet = useCallback(() => setSheet((s) => ({ ...s, open: false })), []);

  const state: AppState | null = useMemo(() => me && {
    api, me, t, lang: me.language, today: me.now.slice(0, 10), version,
    changed: () => setVersion((v) => v + 1),
    openTask: (task, date) => { haptic.impact(); setSheet({ open: true, task, date }); },
    toast,
  }, [me, t, version, toast]);

  if (fatal) {
    return (
      <div className="fatal">
        <div className="fatal-emoji" aria-hidden="true">{fatal === "auth" ? "🔐" : "📡"}</div>
        <h1>{fatal === "auth" ? t("err.auth_title") : t("err.network")}</h1>
        {fatal === "auth" ? <p className="hint">{t("err.auth_text")}</p>
          : <button type="button" className="btn btn-primary" onClick={loadMe}>{t("common.retry")}</button>}
      </div>
    );
  }
  if (!state) return <div className="boot" aria-busy="true"><div className="spinner" /></div>;

  return (
    <AppContext.Provider value={state}>
      {state.me.demo_mode && <div className="demo-banner">🧪 {t("demo.banner")}</div>}
      <main className="content" key={tab}>
        {tab === "home" && <Home />}
        {tab === "tasks" && <Tasks />}
        {tab === "calendar" && <CalendarScreen />}
        {tab === "stats" && <Stats />}
        {tab === "lists" && <Lists />}
      </main>

      {tab !== "lists" && tab !== "stats" && (
        <button type="button" className="fab" aria-label={t("task.new")} onClick={() => state.openTask(null)}>
          <Icon name="plus" size={26} />
        </button>
      )}

      <nav className="tabbar" aria-label="sections">
        {TABS.map((x) => (
          <button key={x.id} type="button" className={tab === x.id ? "is-on" : ""} aria-current={tab === x.id ? "page" : undefined}
            onClick={() => { if (x.id !== tab) { haptic.tap(); setTab(x.id); window.scrollTo({ top: 0 }); } }}>
            <Icon name={x.icon} />
            <span>{t(x.label)}</span>
          </button>
        ))}
      </nav>

      <TaskSheet open={sheet.open} task={sheet.task} presetDate={sheet.date} onClose={closeSheet} />
      {toastMsg && <div className={`toast toast-${toastMsg.kind}`} role="status" key={toastMsg.id}>{toastMsg.text}</div>}
    </AppContext.Provider>
  );
}
