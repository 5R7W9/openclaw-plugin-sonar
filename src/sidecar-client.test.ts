import { describe, expect, it, vi } from "vitest";
import { createSidecarClient } from "./sidecar-client.js";

describe("sidecar client", () => {
  it("sends token and parses health JSON", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765",
      token: "abc",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await expect(client.health()).resolves.toEqual({ ok: true });

    expect(fetchMock).toHaveBeenCalledOnce();
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:8765/health");
    const headers = init.headers as Headers;
    expect(headers.get("accept")).toBe("application/json");
    expect(headers.get("x-openclaw-sonar-token")).toBe("abc");
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("posts JSON for listen requests", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765/",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await client.listen({ durationSeconds: 3, minConfidence: 0.4 });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Headers;
    expect(url).toBe("http://127.0.0.1:8765/listen");
    expect(init.method).toBe("POST");
    expect(headers.get("content-type")).toBe("application/json");
    expect(init.body).toBe(JSON.stringify({ durationSeconds: 3, minConfidence: 0.4 }));
  });

  it("serializes event query params, joins arrays, and skips undefined values", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true, events: [] }), { status: 200 }));
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await client.events({
      labels: ["Keyboard typing", "Mouse click"],
      minutes: 5,
      since: undefined,
      summary: false,
      limit: 10
    });

    const [url] = fetchMock.mock.calls[0] as [string, RequestInit];
    const parsedUrl = new URL(url);
    expect(parsedUrl.pathname).toBe("/events");
    expect(parsedUrl.searchParams.get("labels")).toBe("Keyboard typing,Mouse click");
    expect(parsedUrl.searchParams.get("minutes")).toBe("5");
    expect(parsedUrl.searchParams.get("summary")).toBe("false");
    expect(parsedUrl.searchParams.get("limit")).toBe("10");
    expect(parsedUrl.searchParams.has("since")).toBe(false);
  });

  it("posts JSON for diary control requests", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true }), { status: 200 }));
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await client.startDiary({ minConfidence: 0.3 });
    await client.stopDiary();

    const [startUrl, startInit] = fetchMock.mock.calls[0] as [string, RequestInit];
    const [stopUrl, stopInit] = fetchMock.mock.calls[1] as [string, RequestInit];
    expect(startUrl).toBe("http://127.0.0.1:8765/diary/start");
    expect(startInit.method).toBe("POST");
    expect(startInit.body).toBe(JSON.stringify({ minConfidence: 0.3 }));
    expect(stopUrl).toBe("http://127.0.0.1:8765/diary/stop");
    expect(stopInit.method).toBe("POST");
  });

  it("serializes day query params", async () => {
    const fetchMock = vi.fn(async () => new Response(JSON.stringify({ ok: true, events: [] }), { status: 200 }));
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await client.day({ date: "2026-06-28", summary: true, labels: ["Door", "Music"] });

    const [url] = fetchMock.mock.calls[0] as [string, RequestInit];
    const parsedUrl = new URL(url);
    expect(parsedUrl.pathname).toBe("/day");
    expect(parsedUrl.searchParams.get("date")).toBe("2026-06-28");
    expect(parsedUrl.searchParams.get("summary")).toBe("true");
    expect(parsedUrl.searchParams.get("labels")).toBe("Door,Music");
  });

  it("turns non-ok JSON responses into readable errors", async () => {
    const fetchMock = vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            ok: false,
            error: { code: "model_unavailable", message: "TensorFlow missing" }
          }),
          { status: 503 }
        )
    );
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765",
      token: "abc",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await expect(client.health()).rejects.toThrow("model_unavailable: TensorFlow missing");
  });

  it("uses an HTTP fallback when non-ok responses are not JSON", async () => {
    const fetchMock = vi.fn(async () => new Response("plain failure", { status: 500 }));
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await expect(client.health()).rejects.toThrow("http_500: plain failure");
  });

  it("reports malformed JSON from successful responses", async () => {
    const fetchMock = vi.fn(async () => new Response("{not-json", { status: 200 }));
    const client = createSidecarClient({
      gatewayUrl: "http://127.0.0.1:8765",
      timeoutMs: 1000,
      fetchImpl: fetchMock as unknown as typeof fetch
    });

    await expect(client.health()).rejects.toThrow("Invalid JSON response from Sonar sidecar");
  });
});
