(() => {
  const { esc, initials, avatarHtml, renderIcons, showToast } = window.Utils;

  const VIEW_TITLES = {
    home: "Ana Sayfa",
    shopping: "Alınacaklar",
    purchased: "Alınmışlar",
    debts: "Ödenecekler",
    history: "Harcama Geçmişi",
    members: "Kişiler",
    settings: "Ayarlar",
    notes: "Ortak Notlar",
    profile: "Profilim",
  };

  const state = {
    user: null,
    group: null,
    members: [],
    currentView: "home",
    shoppingTab: "active",
    shopping: { active: [], checked: [], archived: [] },
    purchasedFilter: { year: new Date().getFullYear(), month: new Date().getMonth() + 1 },
    historyFilter: { year: "", month: "", member_id: "", q: "" },
    viewingProfileId: null,
    authInviteCode: null,
  };

  const authScreen = document.getElementById("auth-screen");
  const appShell = document.getElementById("app-shell");
  const viewContainer = document.getElementById("view-container");
  const drawer = document.getElementById("nav-drawer");
  const drawerBackdrop = document.getElementById("drawer-backdrop");
  const checkedBar = document.getElementById("checked-action-bar");

  function openDrawer() {
    drawer.classList.add("open");
    drawerBackdrop.classList.add("open");
  }

  function closeDrawer() {
    drawer.classList.remove("open");
    drawerBackdrop.classList.remove("open");
  }

  function setShoppingBadge(count) {
    const num = Number(count || 0);
    ["nav-badge-shopping", "bottom-badge-shopping"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      if (num > 0) {
        el.textContent = num > 99 ? "99+" : String(num);
        el.classList.remove("hidden");
      } else {
        el.classList.add("hidden");
      }
    });
  }

  function updateCheckedBar(checkedItems) {
    if (state.currentView === "shopping" && checkedItems && checkedItems.length > 0) {
      document.getElementById("checked-action-text").textContent = `${checkedItems.length} ürün seçildi`;
      checkedBar.classList.remove("hidden");
    } else {
      checkedBar.classList.add("hidden");
    }
  }

  function updateHeaderAndSidebar() {
    if (!state.user || !state.group) return;
    document.getElementById("header-username").textContent = state.user.name;
    const hAv = document.getElementById("header-avatar");
    hAv.textContent = initials(state.user.name);
    hAv.style.background = state.user.avatar_color || "#48A6B8";
    document.getElementById("sidebar-group-name").textContent = state.group.name;
  }

  async function ensureMembers() {
    const data = await window.API.get("/api/members");
    state.members = data.members;
    state.group = data.group;
    updateHeaderAndSidebar();
  }

  async function syncCurrentUser() {
    const me = await window.API.get("/api/auth/me");
    state.user = me.user;
    state.group = me.group;
    updateHeaderAndSidebar();
  }

  function updateActiveNav(viewName) {
    document.querySelectorAll(".nav-item, .bottom-nav-item").forEach((el) => {
      el.classList.toggle("active", el.dataset.view === viewName);
    });
    const title = viewName === "profile" && state.viewingProfileId && state.viewingProfileId !== state.user.id
      ? "Profil Özeti"
      : (VIEW_TITLES[viewName] || "Ana Sayfa");
    document.getElementById("page-title").textContent = title;
  }

  async function openCompleteCheckedModal() {
    await ensureMembers();
    const checkedItems = state.shopping.checked || [];
    window.Modals.purchaseForm({
      checkedItems,
      members: state.members,
      currentUserId: state.user.id,
      onSaved: async () => {
        await refresh();
      },
    });
  }

  const ctx = {
    state,
    navigate,
    refresh,
    ensureMembers,
    syncCurrentUser,
    setShoppingBadge,
    updateCheckedBar,
    openCompleteCheckedModal,
    logoutToPicker,
  };

  async function refresh({ silent = false } = {}) {
    if (!state.user) return;
    const fn = window.Views[state.currentView] || window.Views.home;
    if (!silent) {
      viewContainer.innerHTML = window.Views.renderLoading();
    }
    try {
      await fn(viewContainer, ctx);
    } catch (err) {
      if (err.status === 401) return;
      if (!silent) {
        viewContainer.innerHTML = `
          <div class="empty-state">
            <div class="empty-icon"><i data-lucide="alert-circle"></i></div>
            <h3 class="empty-title">Veriler yüklenemedi</h3>
            <p class="empty-desc">${esc(err.message || "Bağlantıyı kontrol edip tekrar dene.")}</p>
            <button type="button" class="btn btn-primary btn-sm" id="retry-view-btn">Tekrar Dene</button>
          </div>
        `;
        renderIcons();
        const r = document.getElementById("retry-view-btn");
        if (r) r.onclick = () => refresh();
      }
    }
  }

  async function navigate(viewName) {
    if (!VIEW_TITLES[viewName]) viewName = "home";
    if (viewName !== "profile") state.viewingProfileId = null;
    state.currentView = viewName;
    closeDrawer();
    updateActiveNav(viewName);
    checkedBar.classList.add("hidden");
    window.scrollTo({ top: 0, behavior: "instant" });
    await refresh();
  }

  function showAppShell() {
    authScreen.classList.add("hidden");
    appShell.classList.remove("hidden");
    updateHeaderAndSidebar();
    window.API.connectEvents();
    navigate(state.currentView || "home");
  }

  function showAuthScreen(inviteCode = null) {
    state.authInviteCode = inviteCode;
    window.API.disconnectEvents();
    appShell.classList.add("hidden");
    checkedBar.classList.add("hidden");
    authScreen.classList.remove("hidden");
    loadAuthProfiles(inviteCode);
  }

  async function logoutToPicker() {
    try {
      await window.API.post("/api/auth/logout");
    } catch {}
    window.API.clearSessionToken();
    state.user = null;
    state.currentView = "home";
    state.viewingProfileId = null;
    showAuthScreen(null);
  }

  async function loadAuthProfiles(inviteCode = null) {
    const listEl = document.getElementById("auth-profiles-list");
    const groupBadge = document.getElementById("auth-group-badge");
    const groupNameEl = document.getElementById("auth-group-name");
    const backBtn = document.getElementById("btn-back-default-group");
    const secPanel = document.getElementById("auth-secondary-panel");
    secPanel.classList.add("hidden");

    listEl.innerHTML = `<div class="loading-block"><div class="spinner"></div><span>Profiller yükleniyor...</span><span class="muted" style="font-size:12px;">İlk bağlantıda sunucunun uyanması birkaç saniye sürebilir.</span></div>`;
    try {
      const qs = inviteCode ? `?invite_code=${encodeURIComponent(inviteCode)}` : "";
      const data = await window.API.get(`/api/auth/profiles${qs}`);
      groupNameEl.textContent = data.group.name;
      groupBadge.classList.remove("hidden");
      backBtn.classList.toggle("hidden", !inviteCode);

      if (!data.profiles.length) {
        listEl.innerHTML = `<div class="muted" style="text-align:center;">Bu grupta aktif profil bulunamadı.</div>`;
        return;
      }

      listEl.innerHTML = data.profiles.map((p) => `
        <button type="button" class="profile-card" style="border-left-color:${esc(p.avatar_color)};" data-login-user="${esc(p.id)}" data-group-id="${esc(data.group.id)}" data-has-pin="${p.has_pin ? "1" : "0"}" data-user-name="${esc(p.name)}">
          <div class="profile-card-left">
            ${avatarHtml(p.name, p.avatar_color, "md")}
            <div class="profile-card-meta">
              <div class="profile-card-name">
                <span class="truncate">${esc(p.name)}</span>
                ${p.has_pin ? `<i data-lucide="lock"></i>` : ""}
              </div>
              <div class="profile-card-role">${p.role === "admin" ? "Grup yöneticisi" : "Grup üyesi"}</div>
            </div>
          </div>
          <span class="profile-login-btn">
            <span>Giriş Yap</span>
            <i data-lucide="chevron-right"></i>
          </span>
        </button>
      `).join("");
      renderIcons();

      listEl.querySelectorAll("[data-login-user]").forEach((card) => {
        card.addEventListener("click", async () => {
          const userId = card.dataset.loginUser;
          const groupId = card.dataset.groupId;
          const hasPin = card.dataset.hasPin === "1";
          const userName = card.dataset.userName;

          const doLogin = async (pin = null) => {
            const res = await window.API.post("/api/auth/login", {
              user_id: userId,
              group_id: groupId,
              pin,
            });
            if (res.token) window.API.setSessionToken(res.token);
            state.user = res.user;
            state.group = res.group;
            state.currentView = "home";
            showToast(`Hoş geldin, ${res.user.name}!`, "success");
            showAppShell();
          };

          if (hasPin) {
            window.Modals.promptPin({ profileName: userName, onSubmit: (pin) => doLogin(pin) });
          } else {
            try {
              await doLogin(null);
            } catch (err) {
              if (err.message === "PIN_REQUIRED") {
                window.Modals.promptPin({ profileName: userName, onSubmit: (pin) => doLogin(pin) });
              } else {
                showToast(err.message, "error");
              }
            }
          }
        });
      });
    } catch (err) {
      listEl.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon"><i data-lucide="alert-circle"></i></div>
          <h3 class="empty-title">Bağlantı Hatası</h3>
          <p class="empty-desc">${esc(err.message || "Profiller yüklenemedi.")}</p>
          <button type="button" class="btn btn-primary btn-sm" id="auth-retry-btn">Tekrar Dene</button>
        </div>
      `;
      renderIcons();
      document.getElementById("auth-retry-btn").onclick = () => loadAuthProfiles(inviteCode);
    }
  }

  function showJoinPanel() {
    const secPanel = document.getElementById("auth-secondary-panel");
    secPanel.classList.remove("hidden");
    secPanel.innerHTML = `
      <form id="join-group-form" class="form-stack">
        <div class="form-group">
          <label class="form-label" for="jg-code">Davet Kodu</label>
          <input id="jg-code" class="input" type="text" placeholder="Örn: ORTAK-345" required />
        </div>
        <div class="form-group">
          <label class="form-label" for="jg-name">Adın</label>
          <input id="jg-name" class="input" type="text" placeholder="Örn: Deniz" required />
        </div>
        <div style="display:flex; gap:8px;">
          <button type="submit" class="btn btn-primary btn-block">Gruba Katıl</button>
          <button type="button" class="btn btn-secondary" id="jg-load-profiles">Profilleri Göster</button>
        </div>
      </form>
    `;
    document.getElementById("jg-load-profiles").onclick = () => {
      const code = document.getElementById("jg-code").value.trim();
      if (code) loadAuthProfiles(code);
    };
    document.getElementById("join-group-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const res = await window.API.post("/api/auth/join", {
          invite_code: document.getElementById("jg-code").value.trim(),
          name: document.getElementById("jg-name").value.trim(),
        });
        if (res.token) window.API.setSessionToken(res.token);
        state.user = res.user;
        state.group = res.group;
        showToast(`${res.group.name} grubuna katıldın!`, "success");
        showAppShell();
      } catch (err) {
        showToast(err.message, "error");
      }
    };
  }

  function showCreateGroupPanel() {
    const secPanel = document.getElementById("auth-secondary-panel");
    secPanel.classList.remove("hidden");
    secPanel.innerHTML = `
      <form id="create-group-form" class="form-stack">
        <div class="form-group">
          <label class="form-label" for="cg-name">Yeni Grup Adı</label>
          <input id="cg-name" class="input" type="text" placeholder="Örn: Ev Arkadaşları" required />
        </div>
        <div class="form-group">
          <label class="form-label" for="cg-members">Kişi İsimleri (virgülle ayır)</label>
          <input id="cg-members" class="input" type="text" placeholder="Örn: Ali, Veli, Ayşe" required />
        </div>
        <button type="submit" class="btn btn-primary btn-block">Grup Oluştur</button>
      </form>
    `;
    document.getElementById("create-group-form").onsubmit = async (e) => {
      e.preventDefault();
      const members = document.getElementById("cg-members").value
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      try {
        const res = await window.API.post("/api/auth/groups", {
          group_name: document.getElementById("cg-name").value.trim(),
          member_names: members,
        });
        if (res.token) window.API.setSessionToken(res.token);
        state.user = res.user;
        state.group = res.group;
        showToast("Yeni grup oluşturuldu!", "success");
        showAppShell();
      } catch (err) {
        showToast(err.message, "error");
      }
    };
  }

  function bindGlobalEvents() {
    document.getElementById("btn-open-drawer").onclick = openDrawer;
    document.getElementById("btn-close-drawer").onclick = closeDrawer;
    drawerBackdrop.onclick = closeDrawer;
    document.getElementById("btn-switch-profile-drawer").onclick = logoutToPicker;
    document.getElementById("btn-header-profile").onclick = () => {
      state.viewingProfileId = state.user.id;
      navigate("profile");
    };
    document.getElementById("btn-complete-checked").onclick = openCompleteCheckedModal;

    document.querySelectorAll("[data-view]").forEach((btn) => {
      btn.addEventListener("click", () => navigate(btn.dataset.view));
    });

    document.getElementById("btn-toggle-join").onclick = showJoinPanel;
    document.getElementById("btn-toggle-create-group").onclick = showCreateGroupPanel;
    document.getElementById("btn-back-default-group").onclick = () => loadAuthProfiles(null);

    window.API.setUnauthorizedHandler(() => {
      const hadUser = Boolean(state.user);
      state.user = null;
      if (hadUser) {
        showToast("Oturum doğrulaması yenilenmeli. Lütfen profilini seç.", "error");
      }
      showAuthScreen(null);
    });

    let refreshTimer = null;
    window.API.setSyncHandlers(
      (eventType) => {
        if (!state.user) return;
        // Skip silent reload while user is actively typing in an open modal
        const modalOpen = !document.getElementById("modal-root").classList.contains("hidden");
        const activeTag = (document.activeElement && document.activeElement.tagName) || "";
        const isTyping = activeTag === "INPUT" || activeTag === "TEXTAREA";
        if (modalOpen || isTyping) return;

        clearTimeout(refreshTimer);
        refreshTimer = setTimeout(() => {
          if (eventType === "members_updated") {
            syncCurrentUser().catch(() => {});
          }
          const relevant =
            eventType === "poll_refresh" ||
            eventType === "members_updated" ||
            (eventType === "shopping_updated" && ["home", "shopping"].includes(state.currentView)) ||
            (eventType === "purchases_updated" && ["home", "purchased", "history", "debts", "profile"].includes(state.currentView)) ||
            (eventType === "balances_updated" && ["home", "debts", "purchased", "profile"].includes(state.currentView)) ||
            (eventType === "notes_updated" && ["home", "notes"].includes(state.currentView));
          if (relevant) refresh({ silent: true });
        }, 250);
      },
      (connected) => {
        const dot = document.getElementById("sync-dot");
        const lbl = document.getElementById("sync-label");
        if (dot) dot.classList.toggle("offline", !connected);
        if (lbl) lbl.textContent = connected ? "Canlı senkron" : "Yeniden bağlanıyor...";
      }
    );

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        window.Modals.close();
        closeDrawer();
      }
    });
  }

  async function init() {
    bindGlobalEvents();
    renderIcons();
    try {
      const me = await window.API.get("/api/auth/me");
      state.user = me.user;
      state.group = me.group;
      showAppShell();
    } catch {
      showAuthScreen(null);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
