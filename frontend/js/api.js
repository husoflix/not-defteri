window.API = (() => {
  const TOKEN_KEY = "ond_session_token";
  const POLL_INTERVAL_MS = 12000;
  let memoryToken = "";
  let sseController = null;
  let reconnectTimer = null;
  let pollTimer = null;
  let visibilityHandler = null;
  let sseActive = false;
  let pollMode = false;
  let onUnauthorized = null;
  let onEventCallback = null;
  let onSyncStateChange = null;

  function getBaseUrl() {
    return (window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) || "";
  }

  function apiUrl(path) {
    const base = getBaseUrl();
    if (!path.startsWith("/")) return base ? `${base}/${path}` : path;
    return base ? `${base}${path}` : path;
  }

  function getSessionToken() {
    try {
      const stored = localStorage.getItem(TOKEN_KEY);
      if (stored) {
        memoryToken = stored;
        return stored;
      }
    } catch {}
    return memoryToken || "";
  }

  function setSessionToken(token) {
    const cleaned = token ? String(token).trim() : "";
    memoryToken = cleaned;
    try {
      if (cleaned) localStorage.setItem(TOKEN_KEY, cleaned);
      else localStorage.removeItem(TOKEN_KEY);
    } catch {}
  }

  function clearSessionToken() {
    setSessionToken("");
  }

  function handleUnauthorized(failedToken) {
    const currentToken = getSessionToken();
    // Ignore stale 401 responses belonging to a previously replaced session token
    if (failedToken && currentToken && failedToken !== currentToken) {
      return;
    }
    clearSessionToken();
    if (onUnauthorized) onUnauthorized();
  }

  function setUnauthorizedHandler(fn) {
    onUnauthorized = fn;
  }

  function setSyncHandlers(eventFn, stateFn) {
    onEventCallback = eventFn;
    onSyncStateChange = stateFn;
  }

  async function request(path, options = {}) {
    const token = getSessionToken();
    const headers = {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { "X-Session-Token": token } : {}),
      ...(options.headers || {}),
    };

    const opts = {
      credentials: "include",
      ...options,
      headers,
    };
    if (opts.body && typeof opts.body !== "string") {
      opts.body = JSON.stringify(opts.body);
    }

    let res;
    try {
      res = await fetch(apiUrl(path), opts);
    } catch {
      const err = new Error("Sunucuya bağlanılamadı. Bağlantını kontrol edip tekrar dene.");
      err.status = 0;
      throw err;
    }

    let data = null;
    const text = await res.text();
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { detail: text };
      }
    }

    if (
      res.status === 401 &&
      !path.startsWith("/api/auth/login") &&
      !path.startsWith("/api/auth/profiles")
    ) {
      handleUnauthorized(token);
      const err = new Error((data && data.detail) || "Oturum süresi doldu.");
      err.status = 401;
      throw err;
    }

    if (!res.ok) {
      const err = new Error((data && data.detail) || `İşlem başarısız (${res.status})`);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function startPollMode() {
    if (pollMode) return;
    pollMode = true;
    sseActive = false;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (sseController) {
      sseController.abort();
      sseController = null;
    }
    if (onSyncStateChange) onSyncStateChange(true);

    const tick = () => {
      if (!pollMode) return;
      if (document.visibilityState === "hidden") return;
      if (onEventCallback) onEventCallback("poll_refresh", {});
    };

    pollTimer = setInterval(tick, POLL_INTERVAL_MS);
    visibilityHandler = () => {
      if (document.visibilityState === "visible") {
        tick();
      }
    };
    document.addEventListener("visibilitychange", visibilityHandler);
  }

  function stopPollMode() {
    pollMode = false;
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    if (visibilityHandler) {
      document.removeEventListener("visibilitychange", visibilityHandler);
      visibilityHandler = null;
    }
  }

  function dispatchSseFrame(rawFrame) {
    const lines = rawFrame.split(/\r?\n/);
    let eventType = "message";
    const dataLines = [];
    for (const line of lines) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    let payload = {};
    if (dataLines.length > 0) {
      try {
        payload = JSON.parse(dataLines.join("\n"));
      } catch {}
    }
    if (eventType === "connected") {
      if (payload && payload.mode === "poll") {
        startPollMode();
      } else if (onSyncStateChange) {
        onSyncStateChange(true);
      }
      return;
    }
    if (dataLines.length === 0) return;
    if (onEventCallback) onEventCallback(eventType, payload);
  }

  async function startSseLoop() {
    if (!sseActive || pollMode) return;
    sseController = new AbortController();
    const token = getSessionToken();

    try {
      const res = await fetch(apiUrl("/api/events"), {
        method: "GET",
        credentials: "include",
        headers: {
          Accept: "text/event-stream",
          ...(token ? { "X-Session-Token": token } : {}),
        },
        signal: sseController.signal,
      });

      if (res.status === 401) {
        sseActive = false;
        if (onSyncStateChange) onSyncStateChange(false);
        handleUnauthorized(token);
        return;
      }

      if (!res.ok || !res.body) {
        throw new Error(`SSE HTTP ${res.status}`);
      }

      if (onSyncStateChange) onSyncStateChange(true);

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (sseActive && !pollMode) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let sepIdx;
        while ((sepIdx = buffer.indexOf("\n\n")) !== -1) {
          const frame = buffer.slice(0, sepIdx);
          buffer = buffer.slice(sepIdx + 2);
          dispatchSseFrame(frame);
        }
      }
      if (buffer.trim()) {
        dispatchSseFrame(buffer);
      }
    } catch (err) {
      if (!sseActive || pollMode || (err && err.name === "AbortError")) return;
      if (onSyncStateChange) onSyncStateChange(false);
    }

    if (sseActive && !pollMode) {
      if (onSyncStateChange) onSyncStateChange(false);
      reconnectTimer = setTimeout(() => {
        if (sseActive && !pollMode) startSseLoop();
      }, 4000);
    }
  }

  function connectEvents() {
    disconnectEvents();
    sseActive = true;
    startSseLoop();
  }

  function disconnectEvents() {
    sseActive = false;
    stopPollMode();
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (sseController) {
      sseController.abort();
      sseController = null;
    }
  }

  return {
    apiUrl,
    getSessionToken,
    setSessionToken,
    clearSessionToken,
    request,
    get: (p) => request(p, { method: "GET" }),
    post: (p, body) => request(p, { method: "POST", body }),
    patch: (p, body) => request(p, { method: "PATCH", body }),
    del: (p) => request(p, { method: "DELETE" }),
    setUnauthorizedHandler,
    setSyncHandlers,
    connectEvents,
    disconnectEvents,
  };
})();
