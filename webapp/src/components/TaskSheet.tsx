import { useEffect, useState } from "react";
import { CATEGORIES, type Category, type Task } from "../api";
import { useApp } from "../context";
import { addDays } from "../dates";
import { confirmAction, haptic } from "../telegram";
import { CAT_EMOJI, Icon, Segmented, Sheet } from "./ui";

type Draft = { title: string; category: Category; priority: number; date: string; time: string; remind: boolean };

function draftOf(task: Task | null, presetDate?: string): Draft {
  return {
    title: task?.title ?? "",
    category: task?.category ?? "other",
    priority: task?.priority ?? 2,
    date: task?.date ?? presetDate ?? "",
    time: task?.time ?? "",
    remind: task?.has_reminder ?? false,
  };
}

export function TaskSheet({ open, task, presetDate, onClose }: {
  open: boolean; task: Task | null; presetDate?: string; onClose: () => void;
}) {
  const { api, t, today, changed, toast } = useApp();
  const [d, setD] = useState<Draft>(() => draftOf(task, presetDate));
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (open) setD(draftOf(task, presetDate)); }, [open, task, presetDate]);

  const set = <K extends keyof Draft>(k: K, v: Draft[K]) => setD((x) => ({ ...x, [k]: v }));
  const valid = d.title.trim().length > 0 && d.title.length <= 500;

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
      haptic.success();
      changed();
      onClose();
    } catch (e) {
      haptic.error();
      toast((e as Error).message || t("err.network"), "error");
    } finally {
      setBusy(false);
    }
  }

  function save() {
    if (!valid || busy) return;
    const date = d.date || null;
    const time = date && d.time ? d.time : null;
    const remind = Boolean(time && d.remind);
    if (!task) {
      return run(() => api.createTask({ title: d.title.trim(), category: d.category, priority: d.priority, date, time, remind }));
    }
    const dueChanged = date !== task.date || time !== task.time || remind !== task.has_reminder;
    return run(() => api.updateTask(task.id, {
      title: d.title.trim(), category: d.category, priority: d.priority,
      ...(dueChanged ? { set_due: true, date, time, remind } : {}),
    }));
  }

  async function remove() {
    if (task && (await confirmAction(t("task.delete_confirm")))) await run(() => api.deleteTask(task.id));
  }

  const quick = [
    { label: t("day.today"), value: today },
    { label: t("day.tomorrow"), value: addDays(today, 1) },
    { label: t("task.no_date"), value: "" },
  ];

  return (
    <Sheet open={open} title={task ? t("task.edit") : t("task.new")} onClose={onClose}>
      <form className="form" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <textarea className="input title-input" rows={2} maxLength={500} placeholder={t("task.title_ph")}
          value={d.title} onChange={(e) => set("title", e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); save(); } }} />

        <label className="field-label">{t("task.category")}</label>
        <div className="chips-scroll">
          {CATEGORIES.map((c) => (
            <button key={c} type="button" className={`chip chip-btn cat-${c}${d.category === c ? " is-on" : ""}`}
              onClick={() => { haptic.tap(); set("category", c); }}>
              {CAT_EMOJI[c]} {t(`cat.${c}`)}
            </button>
          ))}
        </div>

        <label className="field-label">{t("task.priority")}</label>
        <Segmented value={d.priority} onChange={(v) => set("priority", v)}
          options={[1, 2, 3].map((p) => ({ value: p, label: t(`prio.${p as 1 | 2 | 3}`) }))} />

        <label className="field-label">{t("task.when")}</label>
        <div className="chips-scroll">
          {quick.map((q) => (
            <button key={q.label} type="button" className={`chip chip-btn${d.date === q.value ? " is-on" : ""}`}
              onClick={() => { haptic.tap(); set("date", q.value); }}>{q.label}</button>
          ))}
        </div>
        <div className="row-2">
          <input className="input" type="date" aria-label={t("task.date")} value={d.date}
            onChange={(e) => set("date", e.target.value)} />
          <input className="input" type="time" aria-label={t("task.time")} value={d.time} disabled={!d.date}
            onChange={(e) => set("time", e.target.value)} />
        </div>
        {d.date && d.time && (
          <label className="toggle">
            <input type="checkbox" checked={d.remind} onChange={(e) => set("remind", e.target.checked)} />
            <span className="toggle-ui" aria-hidden="true" />
            <Icon name="bell" size={18} /> {t("task.remind")}
          </label>
        )}

        <div className="form-actions">
          {task && (
            <button type="button" className="btn btn-danger" onClick={remove} disabled={busy}>
              <Icon name="trash" size={18} /> {t("task.delete")}
            </button>
          )}
          <button type="submit" className="btn btn-primary" disabled={!valid || busy}>
            {task ? t("task.save") : t("task.create")}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
