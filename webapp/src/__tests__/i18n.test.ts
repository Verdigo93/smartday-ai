import { describe, expect, it } from "vitest";
import { DICTS, makeT, pickLang } from "../i18n";

describe("i18n", () => {
  it("has the same keys in every language", () => {
    const base = Object.keys(DICTS.uk).sort();
    for (const lang of ["en", "ru"]) expect(Object.keys(DICTS[lang]).sort()).toEqual(base);
  });

  it("has no empty texts and keeps placeholders", () => {
    for (const [lang, dict] of Object.entries(DICTS)) {
      for (const [key, text] of Object.entries(dict)) {
        expect(text.trim(), `${lang}:${key}`).not.toBe("");
        const want = (DICTS.en[key as keyof typeof dict].match(/\{\w+\}/g) ?? []).sort();
        expect((text.match(/\{\w+\}/g) ?? []).sort(), `${lang}:${key}`).toEqual(want);
      }
    }
  });

  it("fills parameters and falls back to English", () => {
    expect(makeT("uk")("home.progress", { done: 2, total: 5 })).toBe("2 з 5 виконано");
    expect(makeT("de")("tab.home")).toBe("Today");
  });

  it("picks the language from Telegram's language_code", () => {
    expect(pickLang("uk")).toBe("uk");
    expect(pickLang("ru-RU")).toBe("ru");
    expect(pickLang("en-US")).toBe("en");
    expect(pickLang(undefined)).toBe("en");
  });
});
