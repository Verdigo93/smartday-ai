// Date helpers working on local "YYYY-MM-DD" strings (the server already converts to the user's zone).

export const pad = (n: number) => String(n).padStart(2, "0");
export const iso = (y: number, m: number, d: number) => `${y}-${pad(m)}-${pad(d)}`;

export function parseIso(s: string): { y: number; m: number; d: number } {
  const [y, m, d] = s.split("-").map(Number);
  return { y, m, d };
}

/** Day of week, Monday = 0. */
export function weekday(y: number, m: number, d: number): number {
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
}

export function daysInMonth(y: number, m: number): number {
  return new Date(Date.UTC(y, m, 0)).getUTCDate();
}

/** Weeks (Monday first) of a month; days outside the month are null. */
export function monthGrid(y: number, m: number): (string | null)[][] {
  const cells: (string | null)[] = Array(weekday(y, m, 1)).fill(null);
  for (let d = 1; d <= daysInMonth(y, m); d++) cells.push(iso(y, m, d));
  while (cells.length % 7) cells.push(null);
  const weeks: (string | null)[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

export function addMonths(month: string, delta: number): string {
  const [y, m] = month.split("-").map(Number);
  const total = y * 12 + (m - 1) + delta;
  return `${Math.floor(total / 12)}-${pad((total % 12) + 1)}`;
}

export function addDays(date: string, delta: number): string {
  const { y, m, d } = parseIso(date);
  const t = new Date(Date.UTC(y, m - 1, d + delta));
  return iso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
}

const LOCALES: Record<string, string> = { uk: "uk-UA", en: "en-GB", ru: "ru-RU" };

export function fmt(lang: string, date: string, opts: Intl.DateTimeFormatOptions): string {
  const { y, m, d } = parseIso(date);
  return new Intl.DateTimeFormat(LOCALES[lang] ?? "en-GB", { ...opts, timeZone: "UTC" }).format(
    new Date(Date.UTC(y, m - 1, d)),
  );
}

export function monthTitle(lang: string, month: string): string {
  const s = fmt(lang, `${month}-01`, { month: "long", year: "numeric" });
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** "Today", "Tomorrow", "Yesterday" or a short date. */
export function relDay(lang: string, date: string, today: string, words: { today: string; tomorrow: string; yesterday: string }): string {
  if (date === today) return words.today;
  if (date === addDays(today, 1)) return words.tomorrow;
  if (date === addDays(today, -1)) return words.yesterday;
  return fmt(lang, date, { day: "numeric", month: "short" });
}
