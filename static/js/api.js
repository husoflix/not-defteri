window.API = (() => {
  let eventSource = null;
  let reconnectTimer = null;
  let onUnauthorized = null;
  let onEventCallback = null;
  let onSyncStateChange = null;

  function setUnauthorizedHandler(fn) {
    onUnauthorized = fn;
  }

  function setSyncHandlers(eventFn, stateFn) {
    onEventCallback = eventFn;
    onSyncStateChange = stateFn;
  }

  async function request(path, options = {}) {
    const opts = {
      credentials: "same-origin",
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {}),
      },
      ...options,
    };
    if (opts.body && typeof opts.body !== "string") {
      opts.body = JSON.stringify(opts.body);
    }

    const res = await fetch(path, opts);
    let data = null;
    const text = await res.text();
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = { detail: text };
      }
    }

    if (res.status === 401 && !path.startsWith("/api/auth/login") && !path.startsWith("/api/auth/profiles")) {
      if (onUnauthorized) onUnauthorized();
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

  function connectEvents() {
    disconnectEvents();
    if (!window.EventSource) return;

    eventSource = new EventSource("/api/events");
    eventSource.addEventListener("connected", () => {
      if (onSyncStateChange) onSyncStateChange(true);
    });
    eventSource.onopen = () => {
      if (onSyncStateChange) onSyncStateChange(true);
    };

    const eventTypes = [
      "shopping_updated",
      "purchases_updated",
      "balances_updated",
      "notes_updated",
      "members_updated",
    ];
    for (const type of eventTypes) {
      eventSource.addEventListener(type, (ev) => {
        let payload = {};
        try { payload = JSON.parse(ev.data || "{}"); } catch {}
        if (onEventCallback) onEventCallback(type, payload);
      });
    }

    eventSource.onerror = () => {
      if (onSyncStateChange) onSyncStateChange(false);
      disconnectEvents();
      reconnectTimer = setTimeout(() => {
        connectEvents();
      }, 4000);
    };
  }

  function disconnectEvents() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
  }

  return {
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
