// Thin wrapper over window.Telegram.WebApp (https://core.telegram.org/bots/webapps).
// Outside Telegram (plain browser) every call is a safe no-op.

type Haptic = {
  impactOccurred(style: "light" | "medium" | "heavy" | "rigid" | "soft"): void;
  notificationOccurred(type: "error" | "success" | "warning"): void;
  selectionChanged(): void;
};

type BackButton = { show(): void; hide(): void; onClick(cb: () => void): void; offClick(cb: () => void): void };

export type WebApp = {
  initData: string;
  initDataUnsafe: { user?: { id: number; first_name?: string; language_code?: string } };
  colorScheme: "light" | "dark";
  themeParams: Record<string, string>;
  version: string;
  platform: string;
  isVersionAtLeast(v: string): boolean;
  ready(): void;
  expand(): void;
  setHeaderColor?(color: string): void;
  setBackgroundColor?(color: string): void;
  setBottomBarColor?(color: string): void;
  enableClosingConfirmation?(): void;
  disableVerticalSwipes?(): void;
  onEvent(event: string, cb: () => void): void;
  offEvent(event: string, cb: () => void): void;
  showConfirm?(message: string, cb: (ok: boolean) => void): void;
  HapticFeedback?: Haptic;
  BackButton?: BackButton;
};

declare global {
  interface Window {
    Telegram?: { WebApp?: WebApp };
  }
}

export const tg: WebApp | undefined = typeof window === "undefined" ? undefined : window.Telegram?.WebApp;

/** The signed initData string; empty when opened outside Telegram. */
export function initData(): string {
  return tg?.initData ?? "";
}

function applyScheme(): void {
  const dark = tg?.initData
    ? tg.colorScheme === "dark"
    : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  document.documentElement.dataset.inTelegram = tg?.initData ? "1" : "0";
}

export function setupTelegram(): void {
  applyScheme();
  if (!tg) return;
  tg.ready();
  tg.expand();
  if (tg.isVersionAtLeast("7.7")) tg.disableVerticalSwipes?.();
  if (tg.isVersionAtLeast("6.1")) {
    tg.setHeaderColor?.("secondary_bg_color");
    tg.setBackgroundColor?.("secondary_bg_color");
  }
  tg.onEvent("themeChanged", applyScheme);
}

export const haptic = {
  tap: () => tg?.HapticFeedback?.selectionChanged(),
  impact: () => tg?.HapticFeedback?.impactOccurred("light"),
  success: () => tg?.HapticFeedback?.notificationOccurred("success"),
  error: () => tg?.HapticFeedback?.notificationOccurred("error"),
};

/** Show Telegram's native back button while `onBack` is set. Returns a cleanup function. */
export function showNativeBack(onBack: () => void): () => void {
  const btn = tg?.isVersionAtLeast("6.1") ? tg.BackButton : undefined;
  if (!btn) return () => undefined;
  btn.onClick(onBack);
  btn.show();
  return () => {
    btn.offClick(onBack);
    btn.hide();
  };
}

/** Native confirm dialog in Telegram, window.confirm elsewhere. */
export function confirmAction(message: string): Promise<boolean> {
  return new Promise((resolve) => {
    if (tg?.initData && tg.isVersionAtLeast("6.2") && tg.showConfirm) tg.showConfirm(message, resolve);
    else resolve(window.confirm(message));
  });
}
