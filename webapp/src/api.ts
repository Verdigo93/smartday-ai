// API client. Every request carries the Telegram signature: "Authorization: tma <initData>".
// The server takes the user id from that signature only.
import { initData } from "./telegram";

export type Task = {
  id: number;
  title: string;
  category: Category;
  priority: 1 | 2 | 3;
  done: boolean;
  date: string | null;
  time: string | null;
  overdue: boolean;
  has_reminder: boolean;
};
export type Reminder = { id: number; text: string; date: string; time: string; repeats: boolean };
export type Category = "work" | "personal" | "home" | "health" | "study" | "shopping" | "other";
export const CATEGORIES: Category[] = ["work", "personal", "home", "health", "study", "shopping", "other"];

export type Me = { id: number; first_name: string; language: string; timezone: string; now: string; demo_mode: boolean };
export type Week = {
  start: string;
  end: string;
  created: number;
  completed: number;
  planned: number;
  planned_done: number;
  per_day: number[];
  top_categories: [Category, number][];
  notes: number;
  prev_completed: number;
  overdue_now: number;
  streak: number;
  can_go_back: boolean;
};
export type Dashboard = { today: Task[]; overdue: Task[]; reminders: Reminder[]; done_today: number; week: Week };
export type DayCount = { tasks: number; done: number; reminders: number };
export type Calendar = { month: string; days: Record<string, DayCount> };
export type Day = { date: string; tasks: Task[]; reminders: Reminder[] };
export type ListSummary = { id: number; title: string; owned: boolean; items: number; checked: number };
export type Item = { id: number; text: string; checked: boolean };
export type ListDetail = { id: number; title: string; owned: boolean; items: Item[] };
export type TaskInput = {
  title: string;
  category: Category;
  priority: number;
  date: string | null;
  time: string | null;
  remind: boolean;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Fetch = typeof fetch;

export function makeClient(getInitData: () => string = initData, doFetch: Fetch = (...a) => fetch(...a)) {
  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    const res = await doFetch(`./api${path}`, {
      method,
      headers: {
        Authorization: `tma ${getInitData()}`,
        ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (res.status === 204) return undefined as T;
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(res.status, (data as { message?: string }).message ?? "");
    return data as T;
  }

  return {
    me: () => call<Me>("GET", "/me"),
    dashboard: () => call<Dashboard>("GET", "/dashboard"),
    tasks: (filter: "active" | "today" | "done") => call<Task[]>("GET", `/tasks?filter=${filter}`),
    createTask: (t: TaskInput) => call<Task>("POST", "/tasks", t),
    updateTask: (id: number, patch: Record<string, unknown>) => call<Task>("PATCH", `/tasks/${id}`, patch),
    deleteTask: (id: number) => call<void>("DELETE", `/tasks/${id}`),
    calendar: (month: string) => call<Calendar>("GET", `/calendar?month=${month}`),
    day: (date: string) => call<Day>("GET", `/day?date=${date}`),
    stats: (offset: number) => call<Week>("GET", `/stats?offset=${offset}`),
    lists: () => call<ListSummary[]>("GET", "/lists"),
    list: (id: number) => call<ListDetail>("GET", `/lists/${id}`),
    createList: (title: string) => call<ListDetail>("POST", "/lists", { title }),
    addItems: (id: number, text: string) => call<ListDetail>("POST", `/lists/${id}/items`, { text }),
    clearChecked: (id: number) => call<ListDetail>("POST", `/lists/${id}/clear`),
    toggleItem: (id: number) => call<Item>("POST", `/items/${id}/toggle`),
    deleteItem: (id: number) => call<void>("DELETE", `/items/${id}`),
  };
}

export const api = makeClient();
export type Api = ReturnType<typeof makeClient>;
