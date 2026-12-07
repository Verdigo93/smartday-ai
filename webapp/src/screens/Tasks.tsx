import { useState } from "react";
import { TaskRow } from "../components/TaskRow";
import { Empty, Segmented, Skeleton } from "../components/ui";
import { useApp } from "../context";
import { useLoad } from "../useLoad";
import { ErrorCard } from "./common";

type Filter = "active" | "today" | "done";

export function Tasks() {
  const { api, t } = useApp();
  const [filter, setFilter] = useState<Filter>("active");
  const { data, error, reload } = useLoad(() => api.tasks(filter), [filter]);
  const empty = { active: ["🎉", t("tasks.empty_active")], today: ["☕", t("tasks.empty_today")], done: ["📭", t("tasks.empty_done")] }[filter];

  return (
    <div className="screen">
      <header className="screen-head"><h1>{t("tab.tasks")}</h1></header>
      <Segmented value={filter} onChange={setFilter} options={[
        { value: "active", label: t("tasks.active") },
        { value: "today", label: t("tasks.today") },
        { value: "done", label: t("tasks.done") },
      ]} />
      <div className="gap" />
      {error && <ErrorCard text={error} onRetry={reload} />}
      {!data && !error && <Skeleton rows={5} />}
      {data && (data.length
        ? <div className="card list fade-in" key={filter}>{data.map((x) => <TaskRow key={x.id} task={x} />)}</div>
        : <div className="card"><Empty emoji={empty[0]} title={empty[1]} /></div>)}
    </div>
  );
}
