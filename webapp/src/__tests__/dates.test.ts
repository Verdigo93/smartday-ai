import { describe, expect, it } from "vitest";
import { addDays, addMonths, daysInMonth, monthGrid, relDay, weekday } from "../dates";

describe("dates", () => {
  it("counts weekdays from Monday", () => {
    expect(weekday(2026, 12, 7)).toBe(0); // Monday
    expect(weekday(2026, 12, 13)).toBe(6); // Sunday
  });

  it("knows month lengths, including leap years", () => {
    expect(daysInMonth(2028, 2)).toBe(29);
    expect(daysInMonth(2026, 2)).toBe(28);
    expect(daysInMonth(2026, 12)).toBe(31);
  });

  it("builds a Monday-first month grid", () => {
    const grid = monthGrid(2026, 12); // 1 Dec 2026 is a Tuesday
    expect(grid[0]).toEqual([null, "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]);
    expect(grid.every((w) => w.length === 7)).toBe(true);
    expect(grid.flat().filter(Boolean)).toHaveLength(31);
    expect(grid.at(-1)?.at(-1)).toBeNull();
  });

  it("moves across month and year borders", () => {
    expect(addMonths("2026-12", 1)).toBe("2027-01");
    expect(addMonths("2026-01", -1)).toBe("2025-12");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
    expect(addDays("2028-03-01", -1)).toBe("2028-02-29");
  });

  it("names nearby days", () => {
    const words = { today: "T", tomorrow: "Tm", yesterday: "Y" };
    expect(relDay("en", "2026-12-07", "2026-12-07", words)).toBe("T");
    expect(relDay("en", "2026-12-08", "2026-12-07", words)).toBe("Tm");
    expect(relDay("en", "2026-12-06", "2026-12-07", words)).toBe("Y");
    expect(relDay("en", "2026-12-25", "2026-12-07", words)).toBe("25 Dec");
  });
});
