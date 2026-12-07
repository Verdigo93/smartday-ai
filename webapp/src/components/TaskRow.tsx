import type { Task } from "../api";
import { useApp } from "../context";
import { relDay } from "../dates";
import { haptic } from "../telegram";
import { CAT_EMOJI, Check, Icon } from "./ui";

export function TaskRow({ task, showDate = true, onToggled }: { task: Task; showDate?: boolean; onToggled?: (t: Task) => void }) {
  const { api, t, lang, today, openTask, changed, toast } = useApp();

  async function toggle() {
    try {
      const updated = await api.updateTask(task.id, { done: !task.done });
      if (updated.done) haptic.success();
      onToggled?.(updated);
      changed();
    } catch (e) {
      haptic.error();
      toast((e as Error).message || t("err.network"), "error");
    }
  }

  const when: string[] = [];
  if (task.date && showDate) when.push(relDay(lang, task.date, today, { today: t("day.today"), tomorrow: t("day.tomorrow"), yesterday: t("day.yesterday") }));
  if (task.time) when.push(task.time);

  return (
    <div className={`row task-row${task.done ? " is-done" : ""}`} role="button" tabIndex={0}
      onClick={() => openTask(task)} onKeyDown={(e) => e.key === "Enter" && openTask(task)}>
      <Check checked={task.done} onChange={toggle} label={task.title} />
      <div className="row-main">
        <div className="row-title">{task.title}</div>
        <div className="row-meta">
          <span className={`chip cat-${task.category}`}>{CAT_EMOJI[task.category]} {t(`cat.${task.category}`)}</span>
          {when.length > 0 && <span className={task.overdue ? "meta-overdue" : ""}>{when.join(" · ")}</span>}
          {task.has_reminder && <span className="meta-icon" aria-label="reminder"><Icon name="bell" size={14} /></span>}
        </div>
      </div>
      {task.priority === 3 && !task.done && <span className="prio-dot" aria-label={t("prio.3")} />}
    </div>
  );
}
