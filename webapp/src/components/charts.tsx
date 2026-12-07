// Small hand-made SVG charts: no chart library, so the app stays light on mobile.
import { useEffect, useState } from "react";
import type { Category } from "../api";
import { CAT_EMOJI } from "./ui";

/** Animate from 0 after the first paint, so bars and rings "grow" in. */
function useMounted(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const id = requestAnimationFrame(() => setOn(true));
    return () => cancelAnimationFrame(id);
  }, []);
  return on;
}

export function Ring({ value, total, size = 96, stroke = 10, children }: {
  value: number; total: number; size?: number; stroke?: number; children?: React.ReactNode;
}) {
  const on = useMounted();
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const share = total > 0 ? Math.min(1, value / total) : 0;
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img"
        aria-label={`${value} / ${total}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--track)" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--accent)" strokeWidth={stroke}
          strokeLinecap="round" strokeDasharray={c} strokeDashoffset={on ? c * (1 - share) : c}
          transform={`rotate(-90 ${size / 2} ${size / 2})`} className="ring-value" />
      </svg>
      <div className="ring-label">{children}</div>
    </div>
  );
}

export function WeekBars({ values, labels, today }: { values: number[]; labels: string[]; today?: number }) {
  const on = useMounted();
  const max = Math.max(1, ...values);
  return (
    <div className="bars" role="img" aria-label={values.join(", ")}>
      {values.map((v, i) => (
        <div key={i} className={`bar-col${i === today ? " is-today" : ""}`}>
          <span className="bar-num">{v || ""}</span>
          <div className="bar-track">
            <div className="bar" style={{ transform: `scaleY(${on ? Math.max(v / max, v ? 0.06 : 0) : 0})`, transitionDelay: `${i * 40}ms` }} />
          </div>
          <span className="bar-label">{labels[i]}</span>
        </div>
      ))}
    </div>
  );
}

export function CategoryBars({ items, label }: { items: [Category, number][]; label: (c: Category) => string }) {
  const on = useMounted();
  const max = Math.max(1, ...items.map(([, n]) => n));
  return (
    <div className="hbars">
      {items.map(([cat, n], i) => (
        <div key={cat} className="hbar-row">
          <span className="hbar-name">{CAT_EMOJI[cat]} {label(cat)}</span>
          <div className="hbar-track">
            <div className={`hbar cat-${cat}`} style={{ transform: `scaleX(${on ? n / max : 0})`, transitionDelay: `${i * 60}ms` }} />
          </div>
          <span className="hbar-num">{n}</span>
        </div>
      ))}
    </div>
  );
}
