import { afterEach, expect, test, vi } from "vitest";
import { api, ApiError } from "./api";

function serve(status: number, body: unknown) {
  const fetch = vi.fn(async (_url: string, _init?: RequestInit) =>
    new Response(status === 204 ? null : JSON.stringify(body), { status }),
  );
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("document", { cookie: "other=1; csrf=abc%3D123" });
  return fetch;
}

const headers = (fetch: ReturnType<typeof serve>) => new Headers(fetch.mock.calls[0][1]?.headers);

afterEach(() => vi.unstubAllGlobals());

test("unsafe methods carry the CSRF cookie", async () => {
  const fetch = serve(200, {});
  await api("/requests", { method: "POST", body: JSON.stringify({}) });
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/requests");
  expect(headers(fetch).get("x-csrf-token")).toBe("abc=123");
  expect(headers(fetch).get("content-type")).toBe("application/json");
});

test("reads do not", async () => {
  const fetch = serve(200, { ok: true });
  expect(await api("/requests")).toEqual({ ok: true });
  expect(headers(fetch).has("x-csrf-token")).toBe(false);
});

test("file uploads keep their own content type", async () => {
  const fetch = serve(201, {});
  await api("/x", { method: "POST", body: new FormData() });
  expect(headers(fetch).has("content-type")).toBe(false);
});

test("empty replies are allowed", async () => {
  serve(204, null);
  expect(await api("/auth/logout", { method: "POST" })).toBeUndefined();
});

test.each([
  [409, { detail: { code: "duplicate", message: "Already attached" } }, "duplicate", "Already attached"],
  [403, { detail: "Your role cannot do this" }, "error", "Your role cannot do this"],
  [422, { detail: [{ loc: ["body", "quantity"], msg: "Input should be greater than 0" }] },
    "invalid", "quantity: Input should be greater than 0"],
])("errors become ApiError (%i)", async (status, body, code, message) => {
  serve(status, body);
  const error = await api("/x").catch((e) => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status, code, message });
});
