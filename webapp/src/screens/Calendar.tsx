import { useState } from "react";
import { TaskRow } from "../components/TaskRow";
import { Empty, Icon, Section } from "../components/ui";
import { useApp } from "../context";
import { addMonths, fmt, monthGrid, monthTitle } from "../dates";
import { haptic } from "../telegram";
import { useLoad } from "../useLoad";
import { ErrorCard } from "./common";

export function CalendarScreen() {
  const { api, t, lang, today, openTask } = useApp();
  const [month, setMonth] = useState(today.slice(0, 7));
  const [selected, setSelected] = useState(today);
  const cal = useLoad(() => api.calendar(month), [month]);
  const day = useLoad(() => api.day(selected), [selected]);
  const [y, m] = month.split("-").map(Number);
  const weekdays = Array.from({ length: 7 }, (_, i) => fmt(lang, `2026-12-${String(7 + i).padStart(2, "0")}`, { weekday: "short" }));

  function go(delta: number) {
    haptic.tap();
    setMonth((x) => addMonths(x, delta));
  }

  return (
    <div className="screen">
      <header className="screen-head cal-head">
        <button type="button" className="icon-btn" aria-label="previous month" onClick={() => go(-1)}><Icon name="left" /></button>
        <h1>{monthTitle(lang, month)}</h1>
        <button type="button" className="icon-btn" aria-label="next month" onClick={() => go(1)}><Icon name="right" /></button>
      </header>
      {cal.error && <ErrorCard text={cal.error} onRetry={cal.reload} />}
      <div className="card calendar" key={month}>
        <div className="cal-row cal-weekdays">{weekdays.map((w) => <span key={w}>{w}</span>)}</div>
        {monthGrid(y, m).map((week, i) => (
          <div className="cal-row" key={i}>
            {week.map((date, j) => {
              if (!date) return <span key={j} className="cal-cell is-empty" />;
              const info = cal.data?.days[date];
              const open = info ? info.tasks - info.done : 0;
              const cls = ["cal-cell", date === today && "is-today", date === selected && "is-selected", date < today && "is-past"].filter(Boolean).join(" ");
              return (
                <button key={date} type="button" className={cls} aria-pressed={date === selected}
                  onClick={() => { haptic.tap(); setSelected(date); }}>
                  <span className="cal-num">{Number(date.slice(8))}</span>
                  <span className="cal-dots" aria-hidden="true">
                    {open > 0 && <i className="dot dot-task" />}
                    {info && info.done > 0 && <i className="dot dot-done" />}
                    {info && info.reminders > 0 && <i className="dot dot-rem" />}
                  </span>
                </button>
              );
            })}
          </div>
        ))}
      </div>

      <Section title={fmt(lang, selected, { weekday: "long", day: "numeric", month: "long" })}
        extra={<button type="button" className="link-btn" onClick={() => openTask(null, selected)}><Icon name="plus" size={18} /> {t("cal.add")}</button>}>
        {day.error && <ErrorCard text={day.error} onRetry={day.reload} />}
        {day.data && day.data.date === selected && (
          day.data.tasks.length || day.data.reminders.length ? (
            <div className="card list fade-in" key={selected}>
              {day.data.tasks.map((x) => <TaskRow key={x.id} task={x} showDate={false} />)}
              {day.data.reminders.map((r) => (
                <div key={`${r.id}-${r.time}`} className="row">
                  <span className="row-icon rem"><Icon name={r.repeats ? "repeat" : "bell"} size={18} /></span>
                  <div className="row-main">
                    <div className="row-title">{r.text}</div>
                    <div className="row-meta">{t("cal.reminder")} · {r.time}</div>
                  </div>
                </div>
              ))}
            </div>
          ) : <div className="card"><Empty emoji="🗓" title={t("cal.nothing")} /></div>
        )}
      </Section>
    </div>
  );
}
