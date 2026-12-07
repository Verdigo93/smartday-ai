import { useEffect, useState } from "react";
import type { ListDetail } from "../api";
import { Check, Empty, Icon, Skeleton } from "../components/ui";
import { useApp } from "../context";
import { haptic, showNativeBack } from "../telegram";
import { useLoad } from "../useLoad";
import { ErrorCard } from "./common";

export function Lists() {
  const { api, t, toast, changed } = useApp();
  const [openId, setOpenId] = useState<number | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const { data, error, reload } = useLoad(() => api.lists(), []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!newTitle.trim()) return;
    try {
      const lst = await api.createList(newTitle.trim());
      setNewTitle("");
      haptic.success();
      changed();
      setOpenId(lst.id);
    } catch (err) {
      haptic.error();
      toast((err as Error).message || t("err.network"), "error");
    }
  }

  if (openId !== null) return <ListView id={openId} onBack={() => setOpenId(null)} />;

  return (
    <div className="screen">
      <header className="screen-head"><h1>{t("lists.title")}</h1></header>
      {error && <ErrorCard text={error} onRetry={reload} />}
      {!data && !error && <Skeleton rows={3} />}
      {data && (data.length ? (
        <div className="list-grid fade-in">
          {data.map((l) => (
            <button key={l.id} type="button" className="card list-card" onClick={() => { haptic.tap(); setOpenId(l.id); }}>
              <div className="list-card-top">
                <span className="list-card-title">{l.title}</span>
                {!l.owned && <span className="chip">{t("lists.shared")}</span>}
              </div>
              <div className="progress"><div style={{ width: `${l.items ? (l.checked / l.items) * 100 : 0}%` }} /></div>
              <span className="hint">{t("lists.progress", { checked: l.checked, items: l.items })}</span>
            </button>
          ))}
        </div>
      ) : <div className="card"><Empty emoji="🛒" title={t("lists.empty")} /></div>)}
      <form className="card inline-form" onSubmit={create}>
        <input className="input" maxLength={100} placeholder={t("lists.new_ph")} value={newTitle}
          onChange={(e) => setNewTitle(e.target.value)} aria-label={t("lists.new")} />
        <button type="submit" className="btn btn-primary btn-icon" aria-label={t("lists.new")} disabled={!newTitle.trim()}>
          <Icon name="plus" />
        </button>
      </form>
    </div>
  );
}

function ListView({ id, onBack }: { id: number; onBack: () => void }) {
  const { api, t, toast } = useApp();
  const [list, setList] = useState<ListDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [text, setText] = useState("");

  useEffect(() => showNativeBack(onBack), [onBack]);
  useEffect(() => {
    api.list(id).then(setList).catch((e: Error) => setError(e.message || t("err.network")));
  }, [api, id, t]);

  async function act(fn: () => Promise<ListDetail | void>) {
    try {
      const res = await fn();
      if (res) setList(res);
    } catch (e) {
      haptic.error();
      toast((e as Error).message || t("err.network"), "error");
    }
  }

  async function toggle(itemId: number) {
    if (!list) return;
    // optimistic: flip immediately, the server confirms
    setList({ ...list, items: list.items.map((i) => (i.id === itemId ? { ...i, checked: !i.checked } : i)) });
    await act(async () => { await api.toggleItem(itemId); });
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    await act(() => api.addItems(id, text));
    setText("");
    haptic.success();
  }

  const checked = list?.items.filter((i) => i.checked).length ?? 0;

  return (
    <div className="screen slide-in">
      <header className="screen-head cal-head">
        <button type="button" className="icon-btn" aria-label="back" onClick={onBack}><Icon name="left" /></button>
        <h1 className="ellipsis">{list?.title ?? ""}</h1>
        <span className="icon-btn" />
      </header>
      {error && <ErrorCard text={error} onRetry={onBack} />}
      <form className="card inline-form" onSubmit={add}>
        <input className="input" maxLength={2000} placeholder={t("lists.add_ph")} value={text}
          onChange={(e) => setText(e.target.value)} aria-label={t("lists.add_ph")} />
        <button type="submit" className="btn btn-primary btn-icon" aria-label="add" disabled={!text.trim()}><Icon name="plus" /></button>
      </form>
      {!list && !error && <Skeleton rows={4} />}
      {list && (list.items.length ? (
        <div className="card list">
          {list.items.map((i) => (
            <div key={i.id} className={`row item-row${i.checked ? " is-done" : ""}`} onClick={() => toggle(i.id)}>
              <Check checked={i.checked} onChange={() => toggle(i.id)} label={i.text} />
              <div className="row-main"><div className="row-title">{i.text}</div></div>
              <button type="button" className="icon-btn subtle" aria-label="delete"
                onClick={(e) => { e.stopPropagation(); act(async () => { await api.deleteItem(i.id); setList((l) => l && { ...l, items: l.items.filter((x) => x.id !== i.id) }); }); }}>
                <Icon name="trash" size={18} />
              </button>
            </div>
          ))}
        </div>
      ) : <div className="card"><Empty emoji="📝" title={t("lists.no_items")} /></div>)}
      {checked > 0 && (
        <button type="button" className="btn btn-ghost full" onClick={() => act(() => api.clearChecked(id))}>
          {t("lists.clear")} ({checked})
        </button>
      )}
    </div>
  );
}
