(() => {
  // Build pipeline (scripts/build_pages.py) replaces this placeholder with
  // the production Render backend URL (e.g. https://ortak-not-defteri.onrender.com).
  const BUILD_API_BASE_URL = "https://not-defteri-zeta.vercel.app";
  const isInjected =
    BUILD_API_BASE_URL &&
    BUILD_API_BASE_URL !== "__API_BASE_URL__" &&
    /^https?:\/\//i.test(BUILD_API_BASE_URL);

  const host = window.location.hostname || "";
  const port = window.location.port || "";
  const pathname = window.location.pathname || "/";
  const isGitHubPages = host.endsWith("github.io");
  const isRenderHost = host.endsWith("onrender.com");
  const isVercelHost = host.endsWith("vercel.app");
  const isLocalBackend = (host === "127.0.0.1" || host === "localhost") && port === "8000";

  let apiBaseUrl = "";
  if (typeof window.__APP_API_URL__ === "string" && window.__APP_API_URL__.trim()) {
    apiBaseUrl = window.__APP_API_URL__.trim();
  } else if (isLocalBackend || isRenderHost || isVercelHost) {
    // Served directly by FastAPI (same-origin)
    apiBaseUrl = "";
  } else if (isInjected) {
    apiBaseUrl = BUILD_API_BASE_URL.trim();
  } else if (isGitHubPages) {
    apiBaseUrl = "https://not-defteri-zeta.vercel.app";
  } else {
    // Local static preview server or other host without explicit injection:
    // keep empty unless __APP_API_URL__ or build-time API_BASE_URL is provided.
    apiBaseUrl = "";
  }

  apiBaseUrl = apiBaseUrl.replace(/\/+$/, "");

  const basePath = isGitHubPages && pathname.startsWith("/not-defteri")
    ? "/not-defteri/"
    : "./";

  window.APP_CONFIG = Object.freeze({
    API_BASE_URL: apiBaseUrl,
    BASE_PATH: basePath,
    ENV: isGitHubPages || isRenderHost || isVercelHost ? "production" : "development",
  });
})();
