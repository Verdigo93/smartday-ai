import { describe, expect, it, vi } from "vitest";
import { ApiError, makeClient } from "../api";

function fakeFetch(status: number, body: unknown) {
  return vi.fn(async () => new Response(status === 204 ? null : JSON.stringify(body), { status }));
}

describe("api client", () => {
  it("sends the Telegram signature and JSON body", async () => {
    const f = fakeFetch(201, { id: 1 });
    const api = makeClient(() => "user=abc&hash=xyz", f as unknown as typeof fetch);
    await api.createTask({ title: "Buy milk", category: "shopping", priority: 2, date: null, time: null, remind: false });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("./api/tasks");
    expect(init.method).toBe("POST");
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe("tma user=abc&hash=xyz");
    expect(headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(init.body as string).title).toBe("Buy milk");
  });

  it("does not send a body or content type on GET", async () => {
    const f = fakeFetch(200, []);
    await makeClient(() => "x", f as unknown as typeof fetch).tasks("today");
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("./api/tasks?filter=today");
    expect(init.body).toBeUndefined();
    expect((init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });

  it("turns error responses into ApiError with the server message", async () => {
    const api = makeClient(() => "x", fakeFetch(409, { error: "limit", message: "Too many tasks" }) as unknown as typeof fetch);
    await expect(api.dashboard()).rejects.toEqual(new ApiError(409, "Too many tasks"));
    await expect(api.dashboard()).rejects.toMatchObject({ status: 409 });
  });

  it("handles 204 No Content", async () => {
    const api = makeClient(() => "x", fakeFetch(204, null) as unknown as typeof fetch);
    await expect(api.deleteTask(5)).resolves.toBeUndefined();
  });
});
