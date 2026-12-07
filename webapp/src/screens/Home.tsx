import { Ring, WeekBars } from "../components/charts";
import { TaskRow } from "../components/TaskRow";
import { Empty, Icon, Section, Skeleton } from "../components/ui";
import { useApp } from "../context";
import { fmt, relDay } from "../dates";
import { useLoad } from "../useLoad";
import { ErrorCard } from "./common";

function greeting(hour: number): "greet.morning" | "greet.day" | "greet.evening" | "greet.night" {
  if (hour >= 5 && hour < 12) return "greet.morning";
  if (hour >= 12 && hour < 18) return "greet.day";
  if (hour >= 18 && hour < 23) return "greet.evening";
  return "greet.night";
}

export function Home() {
  const { api, me, t, lang, today } = useApp();
  const { data, error, reload } = useLoad(() => api.dashboard(), []);
  const hour = Number(me.now.slice(11, 13));
  const weekdays = Array.from({ length: 7 }, (_, i) => fmt(lang, `2026-12-${String(7 + i).padStart(2, "0")}`, { weekday: "narrow" }));
  const todayIdx = (new Date(`${today}T00:00:00Z`).getUTCDay() + 6) % 7;

  const total = data ? data.today.length : 0;
  const done = data ? data.today.filter((x) => x.done).length : 0;

  return (
    <div className="screen">
      <header className="hero">
        <div>
          <p className="hero-date">{fmt(lang, today, { weekday: "long", day: "numeric", month: "long" })}</p>
          <h1>{t(greeting(hour))}{me.first_name ? `, ${me.first_name}` : ""}</h1>
        </div>
      </header>

      {error && <ErrorCard text={error} onRetry={reload} />}
      {!data && !error && <Skeleton rows={4} />}

      {data && (
        <>
          <div className="card hero-card">
            <Ring value={done} total={total}>
              <strong className="num">{total ? Math.round((done / total) * 100) : 0}%</strong>
            </Ring>
            <div className="hero-card-text">
              <p className="big">{total ? t("home.progress", { done, total }) : t("home.empty_day")}</p>
              <p className="hint">{total ? "" : t("home.empty_hint")}</p>
              {data.week.streak > 0 && (
                <span className="pill pill-warm"><Icon name="flame" size={15} /> {t("home.streak", { n: data.week.streak })}</span>
              )}
            </div>
          </div>

          {data.overdue.length > 0 && (
            <Section title={t("home.overdue")} extra={<span className="badge badge-danger">{data.overdue.length}</span>}>
              <div className="card list">{data.overdue.map((x) => <TaskRow key={x.id} task={x} />)}</div>
            </Section>
          )}

          <Section title={t("home.today")}>
            {data.today.length
              ? <div className="card list">{data.today.map((x) => <TaskRow key={x.id} task={x} showDate={false} />)}</div>
              : <div className="card"><Empty emoji="🌤" title={t("home.empty_day")} hint={t("home.empty_hint")} /></div>}
          </Section>

          {data.reminders.length > 0 && (
            <Section title={t("home.reminders")}>
              <div className="card list">
                {data.reminders.map((r) => (
                  <div key={`${r.id}-${r.date}-${r.time}`} className="row">
                    <span className="row-icon"><Icon name={r.repeats ? "repeat" : "bell"} size={18} /></span>
                    <div className="row-main">
                      <div className="row-title">{r.text}</div>
                      <div className="row-meta">
                        {relDay(lang, r.date, today, { today: t("day.today"), tomorrow: t("day.tomorrow"), yesterday: t("day.yesterday") })} · {r.time}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </Section>
          )}

          <Section title={t("home.week")}>
            <div className="card">
              <div className="kpi-inline">
                <strong className="num big">{data.week.completed}</strong>
                <span className="hint">{t("home.done_week")}</span>
              </div>
              <WeekBars values={data.week.per_day} labels={weekdays} today={todayIdx} />
            </div>
          </Section>
        </>
      )}
    </div>
  );
}
