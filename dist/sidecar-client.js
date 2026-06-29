export function createSidecarClient(options) {
    const fetchImpl = options.fetchImpl ?? fetch;
    const baseUrl = options.gatewayUrl;
    async function request(path, init = {}) {
        const url = new URL(path, baseUrl);
        const headers = new Headers(init.headers);
        headers.set("accept", "application/json");
        if (options.token) {
            headers.set("x-openclaw-sonar-token", options.token);
        }
        const response = await fetchImpl(url.toString(), {
            ...init,
            headers,
            signal: AbortSignal.timeout(options.timeoutMs)
        });
        const text = await response.text();
        const payload = parsePayload(text, response.ok);
        if (!response.ok) {
            throw new Error(formatHttpError(response.status, payload, text));
        }
        return payload;
    }
    function post(path, body) {
        return request(path, {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify(body)
        });
    }
    function get(path, params) {
        const url = new URL(path, baseUrl);
        for (const [key, value] of Object.entries(params)) {
            if (value !== undefined) {
                url.searchParams.set(key, Array.isArray(value) ? value.join(",") : String(value));
            }
        }
        return request(`${url.pathname}${url.search}`);
    }
    return {
        health: () => request("/health"),
        listen: (params) => post("/listen", params),
        startDiary: (params) => post("/diary/start", params),
        stopDiary: () => post("/diary/stop", {}),
        events: (params) => get("/events", params),
        day: (params) => get("/day", params)
    };
}
function parsePayload(text, responseOk) {
    if (text.length === 0) {
        return {};
    }
    try {
        return JSON.parse(text);
    }
    catch (error) {
        if (!responseOk) {
            return undefined;
        }
        throw new Error("Invalid JSON response from Sonar sidecar", { cause: error });
    }
}
function formatHttpError(status, payload, text) {
    const error = isRecord(payload) && isRecord(payload.error) ? payload.error : undefined;
    const code = typeof error?.code === "string" ? error.code : `http_${status}`;
    const fallbackMessage = text.trim().length > 0 ? text.trim().slice(0, 300) : "request failed";
    const message = typeof error?.message === "string" ? error.message : fallbackMessage;
    return `${code}: ${message}`;
}
function isRecord(value) {
    return typeof value === "object" && value !== null;
}
