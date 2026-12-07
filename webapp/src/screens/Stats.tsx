import { useState } from "react";
import { CategoryBars, Ring, WeekBars } from "../components/charts";
import { Empty, Icon, Section, Skeleton } from "../components/ui";
import { useApp } from "../context";
import { fmt } from "../dates";
import { haptic } from "../telegram";
import { useLoad } from "../useLoad";
import { ErrorCard } from "./common";

export function Stats() {
  const { api, t, lang } = useApp();
  const [offset, setOffset] = useState(0);
  const { data: w, error, reload } = useLoad(() => api.stats(offset), [offset]);
  const weekdays = Array.from({ length: 7 }, (_, i) => fmt(lang, `2026-12-${String(7 + i).padStart(2, "0")}`, { weekday: "narrow" }));
  const range = w ? `${fmt(lang, w.start, { day: "numeric", month: "short" })} – ${fmt(lang, w.end, { day: "numeric", month: "short" })}` : "";
  const diff = w ? w.completed - w.prev_completed : 0;
  const empty = w && !w.created && !w.completed && !w.planned && !w.notes;

  function go(delta: number) {
    haptic.tap();
    setOffset((x) => x + delta);
  }

  return (
    <div className="screen">
      <header className="screen-head cal-head">
        <button type="button" className="icon-btn" aria-label="previous week" disabled={!w?.can_go_back} onClick={() => go(-1)}><Icon name="left" /></button>
        <div className="center">
          <h1>{offset === 0 ? t("stats.this_week") : range}</h1>
          {offset === 0 && <p className="hint">{range}</p>}
        </div>
        <button type="button" className="icon-btn" aria-label="next week" disabled={offset >= 0} onClick={() => go(1)}><Icon name="right" /></button>
      </header>
      {error && <ErrorCard text={error} onRetry={reload} />}
      {!w && !error && <Skeleton rows={6} />}
      {w && empty && <div className="card"><Empty emoji="📊" title={t("stats.empty")} /></div>}
      {w && !empty && (
        <div className="fade-in" key={offset}>
          <div className="kpis">
            <div className="card kpi">
              <span className="hint">{t("stats.completed")}</span>
              <strong className="num big">{w.completed}</strong>
              <span className={`trend ${diff > 0 ? "up" : diff < 0 ? "down" : ""}`}>
                {diff === 0 ? t("stats.same") : t("stats.vs_prev", { sign: diff > 0 ? "↑" : "↓", n: Math.abs(diff) })}
              </span>
            </div>
            <div className="card kpi">
              <span className="hint">{t("stats.created")}</span>
              <strong className="num big">{w.created}</strong>
            </div>
            <div className="card kpi kpi-ring">
              <Ring value={w.planned_done} total={w.planned} size={64} stroke={7}>
                <strong className="num">{w.planned ? Math.round((w.planned_done / w.planned) * 100) : 0}%</strong>
              </Ring>
              <span className="hint">{t("stats.planned")} · {w.planned_done}/{w.planned}</span>
            </div>
            <div className="card kpi">
              <span className="hint">{t("stats.streak")}</span>
              <strong className="num big warm"><Icon name="flame" size={22} /> {w.streak}</strong>
            </div>
          </div>

          <Section title={t("stats.by_day")}>
            <div className="card"><WeekBars values={w.per_day} labels={weekdays} /></div>
          </Section>

          {w.top_categories.length > 0 && (
            <Section title={t("stats.categories")}>
              <div className="card"><CategoryBars items={w.top_categories} label={(c) => t(`cat.${c}`)} /></div>
            </Section>
          )}

          <p className="hint center foot-note">
            {w.overdue_now > 0 && <>{t("stats.overdue", { n: w.overdue_now })}<br /></>}
            {w.notes > 0 && t("stats.notes", { n: w.notes })}
          </p>
        </div>
      )}
    </div>
  );
}
