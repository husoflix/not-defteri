window.Views = (() => {
  const {
    esc,
    formatTL,
    formatDateTime,
    formatShortDate,
    formatRemainingHours,
    monthLabel,
    formatDayHeading,
    MONTHS_TR,
    avatarHtml,
    renderIcons,
    showToast,
  } = window.Utils;

  function renderLoading() {
    return `<div class="loading-block"><div class="spinner"></div><span>Yükleniyor...</span></div>`;
  }

  function renderEmpty(icon, title, desc, ctaHtml = "") {
    return `
      <div class="empty-state">
        <div class="empty-icon"><i data-lucide="${icon}"></i></div>
        <h3 class="empty-title">${esc(title)}</h3>
        <p class="empty-desc">${esc(desc)}</p>
        ${ctaHtml}
      </div>
    `;
  }

  function purchaseCardHtml(p, { showDelete = true, showItemEdit = true } = {}) {
    const itemRows = (p.items || []).map((it) => `
      <div class="purchase-item-row">
        <div style="min-width:0; flex:1;">
          <strong>${esc(it.name)}</strong>
          ${it.quantity ? `<span class="muted"> · ${esc(it.quantity)}</span>` : ""}
          ${it.description ? `<div class="muted" style="font-size:12px;">${esc(it.description)}</div>` : ""}
        </div>
        <div class="purchase-item-right">
          ${it.price_kurus !== null && it.price_kurus !== undefined ? `<span class="money text-secondary">${formatTL(it.price_kurus)}</span>` : ""}
          ${showItemEdit ? `
            <button type="button" class="item-edge-edit" data-edit-pitem="${esc(it.id)}" data-purchase-id="${esc(p.id)}" aria-label="Ürünü düzenle" title="Ürünü düzenle">
              <i data-lucide="pencil"></i>
            </button>
          ` : ""}
        </div>
      </div>
    `).join("");

    const shareChips = (p.participants || []).map((pp) => `
      <span class="share-chip">
        ${avatarHtml(pp.name, pp.avatar_color, "xs")}
        <span>${esc(pp.name)}:</span>
        <strong>${formatTL(pp.share_kurus)}</strong>
      </span>
    `).join("");

    return `
      <article class="purchase-card">
        <div class="purchase-head">
          <div class="purchase-head-left">
            ${avatarHtml(p.payer_name, p.payer_avatar_color, "md")}
            <div style="min-width:0;">
              <div class="purchase-title">${esc(p.title)}</div>
              <div class="purchase-sub">${esc(p.payer_name)} · ${formatShortDate(p.purchased_at)}</div>
            </div>
          </div>
          <div class="purchase-amount">${formatTL(p.total_kurus)}</div>
        </div>

        ${p.notes ? `<div class="muted" style="font-size:13px;">${esc(p.notes)}</div>` : ""}

        ${itemRows ? `<div class="purchase-items-box">${itemRows}</div>` : ""}

        <div class="purchase-shares">${shareChips}</div>

        <div class="purchase-foot">
          <span class="muted" style="font-size:12px;">
            ${p.participant_count} kişi · Kişi başı ort. <strong class="money text-secondary">${formatTL(p.per_person_approx_kurus)}</strong>
          </span>
          ${showDelete ? `
            <div class="purchase-foot-actions">
              <button type="button" class="btn btn-secondary btn-sm" data-edit-purchase="${esc(p.id)}" aria-label="Alışverişi düzenle">
                <i data-lucide="pencil"></i>
                <span>Düzenle</span>
              </button>
              <button type="button" class="btn btn-danger btn-sm" data-delete-purchase="${esc(p.id)}" data-title="${esc(p.title)}">
                <i data-lucide="trash-2"></i>
                <span>Sil</span>
              </button>
            </div>
          ` : ""}
        </div>
      </article>
    `;
  }

  function renderDailyPurchaseGroups(dailyGroups, { showDelete = true, showItemEdit = true } = {}) {
    if (!dailyGroups || !dailyGroups.length) return "";
    return `
      <div class="day-groups">
        ${dailyGroups.map((g) => `
          <section class="day-group">
            <div class="day-group-header">
              <div class="day-group-left">
                <i data-lucide="calendar-days" style="width:16px;height:16px;color:var(--accent-secondary);flex-shrink:0;"></i>
                <div>
                  <div class="day-group-title">${esc(formatDayHeading(g.date))}</div>
                  <div class="day-group-meta">${g.purchase_count} hesap${g.item_count ? ` · ${g.item_count} ürün` : ""}</div>
                </div>
              </div>
              <div class="day-group-right">
                ${g.can_merge ? `
                  <button type="button" class="btn btn-secondary btn-sm" data-merge-day="${esc(g.date)}" title="Aynı günkü hesapları tek hesapta topla">
                    <i data-lucide="merge"></i>
                    <span>Topla</span>
                  </button>
                ` : ""}
                <span class="day-total-pill">Toplam: ${formatTL(g.total_kurus)}</span>
              </div>
            </div>
            <div class="purchase-list">
              ${(g.purchases || []).map((p) => purchaseCardHtml(p, { showDelete, showItemEdit })).join("")}
            </div>
          </section>
        `).join("")}
      </div>
    `;
  }

  // ==================== 1. ANA SAYFA ====================
  async function renderHome(container, ctx) {
    const data = await window.API.get("/api/dashboard");
    ctx.setShoppingBadge(data.active_shopping_count + data.checked_shopping_count);

    const recentPurchasesHtml = data.recent_purchases.length
      ? data.recent_purchases.map((p) => `
          <div class="compact-row">
            <div class="compact-row-left">
              ${avatarHtml(p.payer_name, p.payer_avatar_color, "sm")}
              <div style="min-width:0;">
                <div class="compact-row-title">${esc(p.title)}</div>
                <div class="compact-row-sub">${esc(p.payer_name)} · ${formatShortDate(p.purchased_at)}</div>
              </div>
            </div>
            <div class="money text-accent" style="font-weight:700; font-size:14.5px;">${formatTL(p.total_kurus)}</div>
          </div>
        `).join("")
      : `<div class="muted" style="font-size:13.5px; padding:8px 0;">Henüz kayıtlı alışveriş yok.</div>`;

    const recentNotesHtml = data.recent_notes.length
      ? data.recent_notes.map((n) => `
          <div class="compact-row">
            <div class="compact-row-left">
              ${avatarHtml(n.author_name, n.author_color, "sm")}
              <div style="min-width:0;">
                <div class="compact-row-title">${esc(n.title || n.content.slice(0, 40))}</div>
                <div class="compact-row-sub">${esc(n.author_name)} · ${formatShortDate(n.updated_at)}</div>
              </div>
            </div>
            ${n.is_pinned ? `<span class="badge badge-accent"><i data-lucide="pin"></i></span>` : ""}
          </div>
        `).join("")
      : `<div class="muted" style="font-size:13.5px; padding:8px 0;">Henüz ortak not eklenmedi.</div>`;

    container.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">Aktif Alınacak</span>
            <span class="kpi-icon"><i data-lucide="shopping-cart"></i></span>
          </div>
          <div class="kpi-value">${data.active_shopping_count + data.checked_shopping_count}</div>
          <div class="kpi-sub">${data.checked_shopping_count > 0 ? `${data.checked_shopping_count} ürün seçildi` : (data.archived_shopping_count > 0 ? `${data.archived_shopping_count} arşivde` : "Liste güncel")}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">Bu Ay Harcama</span>
            <span class="kpi-icon"><i data-lucide="receipt"></i></span>
          </div>
          <div class="kpi-value">${formatTL(data.current_month_spent_kurus)}</div>
          <div class="kpi-sub">${MONTHS_TR[data.current_month - 1]} ${data.current_year}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">Kişi Başı</span>
            <span class="kpi-icon"><i data-lucide="users"></i></span>
          </div>
          <div class="kpi-value">${formatTL(data.current_month_per_person_kurus)}</div>
          <div class="kpi-sub">Bu ay ortalama</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-top">
            <span class="kpi-label">Ödenmemiş Borç</span>
            <span class="kpi-icon ${data.total_unpaid_debt_kurus > 0 ? "danger" : "positive"}">
              <i data-lucide="${data.total_unpaid_debt_kurus > 0 ? "wallet" : "check-circle-2"}"></i>
            </span>
          </div>
          <div class="kpi-value ${data.total_unpaid_debt_kurus > 0 ? "text-danger" : "text-positive"}">${formatTL(data.total_unpaid_debt_kurus)}</div>
          <div class="kpi-sub">${data.my_remaining_debt_kurus > 0 ? `Senin: ${formatTL(data.my_remaining_debt_kurus)}` : (data.my_remaining_receivable_kurus > 0 ? `Alacağın: ${formatTL(data.my_remaining_receivable_kurus)}` : "Borcun yok")}</div>
        </div>
      </div>

      <div>
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="zap"></i><span>Hızlı İşlemler</span></h2>
        </div>
        <div class="quick-actions">
          <button type="button" class="quick-action-btn" id="qa-add-item">
            <span class="quick-action-icon"><i data-lucide="plus"></i></span>
            <span>Ürün Ekle</span>
          </button>
          <button type="button" class="quick-action-btn" id="qa-add-expense">
            <span class="quick-action-icon"><i data-lucide="shopping-bag"></i></span>
            <span>Harcama Ekle</span>
          </button>
          <button type="button" class="quick-action-btn" id="qa-add-payment">
            <span class="quick-action-icon"><i data-lucide="arrow-left-right"></i></span>
            <span>Ödeme Ekle</span>
          </button>
          <button type="button" class="quick-action-btn" id="qa-add-note">
            <span class="quick-action-icon"><i data-lucide="sticky-note"></i></span>
            <span>Not Ekle</span>
          </button>
        </div>
      </div>

      <section class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="package-check"></i><span>Son Yapılan Alışverişler</span></h2>
          <button type="button" class="btn-link" data-nav="purchased">Tümünü Gör</button>
        </div>
        <div class="compact-list">${recentPurchasesHtml}</div>
      </section>

      <section class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="sticky-note"></i><span>Son Eklenen Notlar</span></h2>
          <button type="button" class="btn-link" data-nav="notes">Tümünü Gör</button>
        </div>
        <div class="compact-list">${recentNotesHtml}</div>
      </section>
    `;
    renderIcons();

    container.querySelector("#qa-add-item").onclick = () =>
      window.Modals.shoppingItemForm({ onSaved: () => ctx.refresh() });
    container.querySelector("#qa-add-expense").onclick = async () => {
      await ctx.ensureMembers();
      window.Modals.purchaseForm({
        checkedItems: [],
        members: ctx.state.members,
        currentUserId: ctx.state.user.id,
        onSaved: () => ctx.refresh(),
      });
    };
    container.querySelector("#qa-add-payment").onclick = async () => {
      await ctx.ensureMembers();
      window.Modals.paymentForm({
        members: ctx.state.members,
        currentUserId: ctx.state.user.id,
        onSaved: () => ctx.refresh(),
      });
    };
    container.querySelector("#qa-add-note").onclick = () =>
      window.Modals.noteForm({ onSaved: () => ctx.refresh() });

    container.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", () => ctx.navigate(el.dataset.nav));
    });
  }

  // ==================== 2. ALINACAKLAR ====================
  async function renderShopping(container, ctx) {
    const data = await window.API.get("/api/shopping-items");
    ctx.state.shopping = data;
    ctx.setShoppingBadge(data.active.length + data.checked.length);
    const tab = ctx.state.shoppingTab || "active";

    const renderItem = (item, isArchived = false) => {
      const isChecked = item.status === "checked";
      return `
        <div class="shopping-item ${isChecked ? "checked" : ""} ${isArchived ? "archived" : ""}">
          ${!isArchived ? `
            <button type="button" class="check-touch-area ${isChecked ? "checked" : ""}" data-toggle-item="${esc(item.id)}" aria-label="İşaretle">
              <span class="custom-checkbox"><i data-lucide="check"></i></span>
            </button>
          ` : `
            <div class="check-touch-area" style="color:var(--text-muted);">
              <i data-lucide="archive"></i>
            </div>
          `}
          <div class="item-body">
            <div class="item-title">${esc(item.name)}</div>
            ${item.description ? `<div class="item-desc">${esc(item.description)}</div>` : ""}
            <div class="item-meta">
              ${item.quantity ? `<span class="badge badge-accent">${esc(item.quantity)}</span>` : ""}
              <span class="badge">
                ${avatarHtml(item.created_by_name, item.created_by_color, "xs").replace("width:26px", "")}
                <span>${esc(item.created_by_name)}</span>
              </span>
              ${isChecked ? `<span class="badge badge-positive"><i data-lucide="check"></i> ${esc(item.checked_by_name || "")} seçti</span>` : ""}
              ${!isChecked && !isArchived ? `<span class="badge"><i data-lucide="clock"></i> ${formatRemainingHours(item.expires_at)}</span>` : ""}
              ${isArchived ? `<span class="badge badge-danger"><i data-lucide="clock-alert"></i> Satın alınmadı · Arşivlendi</span>` : ""}
            </div>
          </div>
          <div class="item-actions">
            ${isArchived ? `
              <button type="button" class="btn btn-secondary btn-sm" data-restore-item="${esc(item.id)}" title="Geri Al">
                <i data-lucide="rotate-ccw"></i>
                <span>Geri Al</span>
              </button>
            ` : `
              <button type="button" class="icon-btn sm" data-edit-item="${esc(item.id)}" aria-label="Düzenle">
                <i data-lucide="pencil"></i>
              </button>
            `}
            <button type="button" class="icon-btn sm danger" data-delete-item="${esc(item.id)}" data-name="${esc(item.name)}" aria-label="Sil">
              <i data-lucide="trash-2"></i>
            </button>
          </div>
        </div>
      `;
    };

    const allItems = [...data.active, ...data.checked];
    let listHtml = "";
    if (tab === "active") {
      if (allItems.length === 0) {
        listHtml = renderEmpty(
          "shopping-cart",
          "Alınacaklar listesi boş",
          "Yukarıdaki kutudan saniyeler içinde yeni ürün ekleyebilirsin. Eklenen ürünler 24 saat içinde işaretlenmezse otomatik arşivlenir."
        );
      } else {
        listHtml = `
          ${data.active.length ? `<div class="shopping-list">${data.active.map((i) => renderItem(i, false)).join("")}</div>` : ""}
          ${data.checked.length ? `
            <div style="margin-top:8px;">
              <div class="section-header">
                <h3 class="section-title"><i data-lucide="check-circle-2"></i><span>Seçilen Ürünler (${data.checked.length})</span></h3>
                <button type="button" class="btn btn-primary btn-sm" id="btn-complete-inline">Alışverişi Tamamla</button>
              </div>
              <div class="shopping-list">${data.checked.map((i) => renderItem(i, false)).join("")}</div>
            </div>
          ` : ""}
        `;
      }
    } else {
      listHtml = `
        <div class="notice-banner">
          <i data-lucide="info"></i>
          <span>Bu bölümdeki ürünler 24 saat içinde işaretlenmediği için otomatik arşivlendi. <strong>Satın alınmış olarak sayılmazlar.</strong> İstediğin zaman listeye geri alabilirsin.</span>
        </div>
        ${data.archived.length
          ? `<div class="shopping-list">${data.archived.map((i) => renderItem(i, true)).join("")}</div>`
          : renderEmpty("archive", "Arşivlenmiş ürün yok", "24 saat boyunca işaretlenmemiş aktif ürün bulunmuyor.")}
      `;
    }

    container.innerHTML = `
      <form id="quick-add-form" class="quick-add-card">
        <div class="quick-add-row">
          <input id="qa-item-name" class="input" type="text" placeholder="Hızlı ürün ekle... (Örn: Ekmek, Süt)" maxlength="120" required />
          <button type="button" id="qa-toggle-details" class="icon-btn" aria-label="Detay ekle" title="Miktar ve açıklama ekle">
            <i data-lucide="sliders-horizontal"></i>
          </button>
          <button type="submit" class="btn btn-primary" style="padding:0 16px;">
            <i data-lucide="plus"></i>
            <span>Ekle</span>
          </button>
        </div>
        <div id="qa-extra-fields" class="form-row-2 hidden">
          <input id="qa-item-qty" class="input" type="text" placeholder="Miktar (isteğe bağlı)" maxlength="60" />
          <input id="qa-item-desc" class="input" type="text" placeholder="Açıklama (isteğe bağlı)" maxlength="300" />
        </div>
      </form>

      <div class="segmented-tabs">
        <button type="button" class="segmented-tab ${tab === "active" ? "active" : ""}" data-stab="active">
          Aktif Liste (${allItems.length})
        </button>
        <button type="button" class="segmented-tab ${tab === "archived" ? "active" : ""}" data-stab="archived">
          Arşivlenenler (${data.archived.length})
        </button>
      </div>

      ${listHtml}
    `;
    renderIcons();

    ctx.updateCheckedBar(tab === "active" ? data.checked : []);

    // Keep badge avatars tiny inside shopping item meta
    container.querySelectorAll(".item-meta .avatar").forEach((av) => {
      av.style.width = "18px";
      av.style.height = "18px";
      av.style.fontSize = "9px";
    });

    const extraBtn = container.querySelector("#qa-toggle-details");
    const extraFields = container.querySelector("#qa-extra-fields");
    extraBtn.onclick = () => extraFields.classList.toggle("hidden");

    const qaForm = container.querySelector("#quick-add-form");
    qaForm.onsubmit = async (e) => {
      e.preventDefault();
      const nameEl = container.querySelector("#qa-item-name");
      const qtyEl = container.querySelector("#qa-item-qty");
      const descEl = container.querySelector("#qa-item-desc");
      const name = nameEl.value.trim();
      if (!name) return;
      try {
        await window.API.post("/api/shopping-items", {
          name,
          quantity: qtyEl.value.trim() || null,
          description: descEl.value.trim() || null,
        });
        showToast("Ürün eklendi.", "success");
        ctx.state.shoppingTab = "active";
        await ctx.refresh();
      } catch (err) {
        showToast(err.message, "error");
      }
    };

    container.querySelectorAll("[data-stab]").forEach((btn) => {
      btn.onclick = () => {
        ctx.state.shoppingTab = btn.dataset.stab;
        renderShopping(container, ctx);
      };
    });

    const completeInline = container.querySelector("#btn-complete-inline");
    if (completeInline) {
      completeInline.onclick = () => ctx.openCompleteCheckedModal();
    }

    container.querySelectorAll("[data-toggle-item]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await window.API.post(`/api/shopping-items/${btn.dataset.toggleItem}/toggle-check`);
          await ctx.refresh();
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    });

    const mapById = Object.fromEntries([...data.active, ...data.checked, ...data.archived].map((i) => [i.id, i]));
    container.querySelectorAll("[data-edit-item]").forEach((btn) => {
      btn.onclick = () => window.Modals.shoppingItemForm({ item: mapById[btn.dataset.editItem], onSaved: () => ctx.refresh() });
    });

    container.querySelectorAll("[data-restore-item]").forEach((btn) => {
      btn.onclick = async () => {
        try {
          await window.API.post(`/api/shopping-items/${btn.dataset.restoreItem}/restore`);
          showToast("Ürün alınacaklar listesine geri alındı.", "success");
          await ctx.refresh();
        } catch (err) {
          showToast(err.message, "error");
        }
      };
    });

    container.querySelectorAll("[data-delete-item]").forEach((btn) => {
      btn.onclick = () => window.Modals.confirm({
        title: "Ürünü Sil",
        message: `"${btn.dataset.name}" ürünü listeden silinsin mi?`,
        onConfirm: async () => {
          await window.API.del(`/api/shopping-items/${btn.dataset.deleteItem}`);
          showToast("Ürün silindi.", "success");
          await ctx.refresh();
        },
      });
    });
  }

  // ==================== 3. ALINMIŞLAR ====================
  async function renderPurchased(container, ctx) {
    const f = ctx.state.purchasedFilter || { year: new Date().getFullYear(), month: new Date().getMonth() + 1 };
    const qs = new URLSearchParams();
    if (f.year && f.month) {
      qs.set("year", String(f.year));
      qs.set("month", String(f.month));
    }
    const data = await window.API.get(`/api/purchases?${qs.toString()}`);
    const ms = data.monthly_summary;

    const currentYear = f.year || new Date().getFullYear();
    const yearOptions = [currentYear - 1, currentYear, currentYear + 1];

    const monthChips = `
      <button type="button" class="filter-chip ${!f.month ? "active" : ""}" data-pmonth="">Tümü</button>
      ${MONTHS_TR.map((mName, idx) => `
        <button type="button" class="filter-chip ${f.month === idx + 1 ? "active" : ""}" data-pmonth="${idx + 1}">${mName}</button>
      `).join("")}
    `;

    const breakdownHtml = (ms.member_breakdown || []).map((mb) => `
      <div class="mini-stat" style="gap:4px;">
        <div style="display:flex; align-items:center; gap:6px;">
          ${avatarHtml(mb.name, mb.avatar_color, "xs")}
          <strong style="font-size:13px;" class="truncate">${esc(mb.name)}</strong>
        </div>
        <div style="font-size:12px;" class="muted">Ödediği: <strong class="money text-secondary">${formatTL(mb.paid_kurus)}</strong></div>
        <div style="font-size:12px;" class="muted">Kalan borç: <strong class="money ${mb.remaining_debt_kurus > 0 ? "text-danger" : "text-positive"}">${formatTL(mb.remaining_debt_kurus)}</strong></div>
      </div>
    `).join("");

    container.innerHTML = `
      <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
        <select id="purchased-year" class="select" style="width:110px; min-height:38px; padding:6px 10px;">
          ${yearOptions.map((y) => `<option value="${y}" ${y === currentYear ? "selected" : ""}>${y}</option>`).join("")}
        </select>
        <button type="button" class="btn btn-primary btn-sm" id="btn-add-purchase-direct">
          <i data-lucide="plus"></i>
          <span>Harcama Ekle</span>
        </button>
      </div>

      <div class="chip-scroll">${monthChips}</div>

      <div class="card">
        <div class="section-header" style="margin-bottom:12px;">
          <h2 class="section-title">
            <i data-lucide="calendar"></i>
            <span>${f.month ? `${MONTHS_TR[f.month - 1]} ${currentYear}` : "Tüm Zamanlar"} Özeti</span>
          </h2>
        </div>
        <div class="kpi-grid" style="grid-template-columns:repeat(3, minmax(0, 1fr));">
          <div class="mini-stat">
            <span class="mini-stat-label">Toplam Harcama</span>
            <span class="mini-stat-value text-accent">${formatTL(ms.total_spent_kurus)}</span>
          </div>
          <div class="mini-stat">
            <span class="mini-stat-label">Alınan Ürün</span>
            <span class="mini-stat-value">${ms.item_count} <span class="muted" style="font-size:11px;">(${ms.purchase_count} fiş)</span></span>
          </div>
          <div class="mini-stat">
            <span class="mini-stat-label">Kişi Başı</span>
            <span class="mini-stat-value">${formatTL(ms.per_person_avg_kurus)}</span>
          </div>
        </div>
        ${breakdownHtml ? `<div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(140px, 1fr)); gap:8px; margin-top:10px;">${breakdownHtml}</div>` : ""}
      </div>

      ${data.purchases.length
        ? renderDailyPurchaseGroups(data.daily_groups, { showDelete: true, showItemEdit: true })
        : renderEmpty("package-check", "Bu dönemde alışveriş kaydı yok", "Seçili ayda tamamlanmış bir market alışverişi veya harcama bulunmuyor.")}
    `;
    renderIcons();

    container.querySelector("#purchased-year").onchange = (e) => {
      ctx.state.purchasedFilter = { year: Number(e.target.value), month: f.month };
      renderPurchased(container, ctx);
    };
    container.querySelectorAll("[data-pmonth]").forEach((btn) => {
      btn.onclick = () => {
        ctx.state.purchasedFilter = { year: currentYear, month: btn.dataset.pmonth ? Number(btn.dataset.pmonth) : null };
        renderPurchased(container, ctx);
      };
    });
    container.querySelector("#btn-add-purchase-direct").onclick = async () => {
      await ctx.ensureMembers();
      window.Modals.purchaseForm({
        checkedItems: [],
        members: ctx.state.members,
        currentUserId: ctx.state.user.id,
        onSaved: () => ctx.refresh(),
      });
    };
    bindPurchaseActions(container, ctx, data.purchases);
  }

  function bindPurchaseActions(container, ctx, purchasesList = []) {
    const byId = Object.fromEntries(purchasesList.map((p) => [p.id, p]));

    container.querySelectorAll("[data-merge-day]").forEach((btn) => {
      btn.onclick = async () => {
        const dayStr = btn.dataset.mergeDay;
        btn.disabled = true;
        try {
          const res = await window.API.post("/api/purchases/merge-day", { date: dayStr });
          showToast(
            res.merged_purchases > 0
              ? `Günlük ${res.merged_purchases + res.merged_groups} hesap tek hesapta toplandı.`
              : "Bu günde birleştirilecek aynı kişili hesap bulunamadı.",
            "success"
          );
          await ctx.refresh();
        } catch (err) {
          showToast(err.message, "error");
          btn.disabled = false;
        }
      };
    });

    container.querySelectorAll("[data-edit-purchase]").forEach((btn) => {
      btn.onclick = async () => {
        const purchase = byId[btn.dataset.editPurchase];
        if (!purchase) return;
        await ctx.ensureMembers();
        window.Modals.editPurchaseForm({
          purchase,
          members: ctx.state.members,
          onSaved: () => ctx.refresh(),
        });
      };
    });

    container.querySelectorAll("[data-edit-pitem]").forEach((btn) => {
      btn.onclick = () => {
        const purchase = byId[btn.dataset.purchaseId];
        if (!purchase) return;
        const item = (purchase.items || []).find((it) => it.id === btn.dataset.editPitem);
        if (!item) return;
        window.Modals.editPurchaseItemForm({
          purchase,
          item,
          onSaved: () => ctx.refresh(),
        });
      };
    });

    container.querySelectorAll("[data-delete-purchase]").forEach((btn) => {
      btn.onclick = () => window.Modals.confirm({
        title: "Alışveriş Kaydını Sil",
        message: `"${btn.dataset.title}" kaydı ve bağlı borç hesaplamaları silinsin mi? Bu işlem geri alınamaz.`,
        onConfirm: async () => {
          await window.API.del(`/api/purchases/${btn.dataset.deletePurchase}`);
          showToast("Alışveriş silindi, borçlar güncellendi.", "success");
          await ctx.refresh();
        },
      });
    });
  }

  // ==================== 4. ÖDENECEKLER ====================
  async function renderDebts(container, ctx) {
    const data = await window.API.get("/api/payments");
    ctx.state.members = data.member_summaries;

    const pairwiseHtml = data.pairwise_debts.length
      ? data.pairwise_debts.map((d) => `
          <div class="debt-row">
            <div class="debt-flow">
              ${avatarHtml(d.from_user_name, d.from_avatar_color, "xs")}
              <div class="debt-text">
                <strong>${esc(d.from_user_name)}</strong>
                <span class="muted"> → </span>
                <strong>${esc(d.to_user_name)}</strong>
              </div>
            </div>
            <div class="debt-right">
              <strong class="money text-danger" style="font-size:15.5px;">${formatTL(d.amount_kurus)}</strong>
              <button type="button" class="btn btn-primary btn-sm"
                data-settle-from="${esc(d.from_user_id)}"
                data-settle-to="${esc(d.to_user_id)}"
                data-settle-amount="${d.amount_kurus}">
                Ödeme Yap
              </button>
            </div>
          </div>
        `).join("")
      : `<div class="notice-banner"><i data-lucide="check-circle-2"></i><span>Harika! Arkadaşlar arasında bekleyen herhangi bir borç yok.</span></div>`;

    const summaryCards = data.member_summaries.map((m) => `
      <div class="member-balance-card">
        <div class="member-balance-head">
          <div style="display:flex; align-items:center; gap:10px; min-width:0;">
            ${avatarHtml(m.name, m.avatar_color, "md")}
            <div style="min-width:0;">
              <div style="font-size:16px; font-weight:700;" class="truncate">${esc(m.name)}</div>
              <div class="muted" style="font-size:12px;">
                Net: <strong class="money ${m.net_balance_kurus >= 0 ? "text-positive" : "text-danger"}">${m.net_balance_kurus > 0 ? "+" : ""}${formatTL(m.net_balance_kurus)}</strong>
              </div>
            </div>
          </div>
        </div>
        <div class="member-balance-stats">
          <div class="mini-stat">
            <span class="mini-stat-label">Toplam Borç</span>
            <span class="mini-stat-value">${formatTL(m.total_debt_incurred_kurus)}</span>
          </div>
          <div class="mini-stat">
            <span class="mini-stat-label">Toplam Alacak</span>
            <span class="mini-stat-value text-positive">${formatTL(m.remaining_receivable_kurus)}</span>
          </div>
          <div class="mini-stat">
            <span class="mini-stat-label">Ödenmiş Tutar</span>
            <span class="mini-stat-value text-accent">${formatTL(m.total_payments_made_kurus)}</span>
          </div>
          <div class="mini-stat">
            <span class="mini-stat-label">Kalan Borç</span>
            <span class="mini-stat-value ${m.remaining_debt_kurus > 0 ? "text-danger" : "text-positive"}">${formatTL(m.remaining_debt_kurus)}</span>
          </div>
        </div>
      </div>
    `).join("");

    const paymentsHtml = data.payments.length
      ? data.payments.map((pay) => `
          <div class="compact-row">
            <div class="compact-row-left">
              ${avatarHtml(pay.from_user_name, pay.from_avatar_color, "sm")}
              <div style="min-width:0;">
                <div class="compact-row-title">${esc(pay.from_user_name)} → ${esc(pay.to_user_name)}</div>
                <div class="compact-row-sub">${formatShortDate(pay.paid_at)}${pay.note ? ` · ${esc(pay.note)}` : ""}</div>
              </div>
            </div>
            <div style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
              <strong class="money text-positive" style="font-size:14.5px;">${formatTL(pay.amount_kurus)}</strong>
              <button type="button" class="icon-btn sm danger" data-delete-payment="${esc(pay.id)}" aria-label="Ödemeyi sil">
                <i data-lucide="trash-2"></i>
              </button>
            </div>
          </div>
        `).join("")
      : `<div class="muted" style="font-size:13.5px; padding:6px 0;">Henüz kayıtlı ödeme yok.</div>`;

    container.innerHTML = `
      <div style="display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap;">
        <div>
          <div class="muted" style="font-size:12.5px;">Toplam Ödenmemiş Borç</div>
          <div class="money ${data.total_unpaid_debt_kurus > 0 ? "text-danger" : "text-positive"}" style="font-size:24px; font-weight:700;">${formatTL(data.total_unpaid_debt_kurus)}</div>
        </div>
        <button type="button" class="btn btn-primary" id="btn-new-payment">
          <i data-lucide="plus"></i>
          <span>Ödeme Ekle</span>
        </button>
      </div>

      <section>
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="arrow-left-right"></i><span>Kim Kime Ödeyecek?</span></h2>
        </div>
        <div class="compact-list">${pairwiseHtml}</div>
      </section>

      <section>
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="users"></i><span>Kişi Bazlı Özet</span></h2>
        </div>
        <div class="member-balance-grid">${summaryCards}</div>
      </section>

      <section class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="history"></i><span>Ödeme Geçmişi</span></h2>
        </div>
        <div class="compact-list">${paymentsHtml}</div>
      </section>
    `;
    renderIcons();

    container.querySelector("#btn-new-payment").onclick = () =>
      window.Modals.paymentForm({
        members: data.member_summaries,
        currentUserId: ctx.state.user.id,
        onSaved: () => ctx.refresh(),
      });

    container.querySelectorAll("[data-settle-from]").forEach((btn) => {
      btn.onclick = () => window.Modals.paymentForm({
        members: data.member_summaries,
        currentUserId: ctx.state.user.id,
        prefill: {
          from_user_id: btn.dataset.settleFrom,
          to_user_id: btn.dataset.settleTo,
          amount_kurus: Number(btn.dataset.settleAmount),
        },
        onSaved: () => ctx.refresh(),
      });
    });

    container.querySelectorAll("[data-delete-payment]").forEach((btn) => {
      btn.onclick = () => window.Modals.confirm({
        title: "Ödeme Kaydını Sil",
        message: "Bu ödeme kaydı silinip borçlar yeniden hesaplansın mı?",
        onConfirm: async () => {
          await window.API.del(`/api/payments/${btn.dataset.deletePayment}`);
          showToast("Ödeme silindi, borçlar güncellendi.", "success");
          await ctx.refresh();
        },
      });
    });
  }

  // ==================== 5. HARCAMA GEÇMİŞİ ====================
  async function renderHistory(container, ctx) {
    await ctx.ensureMembers();
    const f = ctx.state.historyFilter || { year: "", month: "", member_id: "", q: "" };
    const qs = new URLSearchParams();
    if (f.year) qs.set("year", f.year);
    if (f.month) qs.set("month", f.month);
    if (f.member_id) qs.set("member_id", f.member_id);
    if (f.q) qs.set("q", f.q);

    const data = await window.API.get(`/api/purchases?${qs.toString()}`);
    const totalFiltered = data.purchases.reduce((acc, p) => acc + Number(p.total_kurus || 0), 0);

    container.innerHTML = `
      <div class="card">
        <div class="form-stack" style="gap:10px;">
          <input id="hf-search" class="input" type="search" placeholder="Harcama, ürün veya kişi ara..." value="${esc(f.q || "")}" />
          <div class="form-row-2">
            <select id="hf-member" class="select">
              <option value="">Tüm Kişiler</option>
              ${ctx.state.members.map((m) => `<option value="${esc(m.id)}" ${f.member_id === m.id ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
            </select>
            <select id="hf-month" class="select">
              <option value="">Tüm Aylar</option>
              ${data.available_months.map((ym) => {
                const [y, mo] = ym.split("-");
                const selected = String(f.year) === y && String(f.month) === String(Number(mo));
                return `<option value="${esc(ym)}" ${selected ? "selected" : ""}>${monthLabel(ym)}</option>`;
              }).join("")}
            </select>
          </div>
          <div style="display:flex; justify-content:space-between; align-items:center; padding-top:4px; font-size:13.5px;">
            <span class="muted">${data.purchases.length} harcama kaydı</span>
            <strong class="money text-accent">Toplam: ${formatTL(totalFiltered)}</strong>
          </div>
        </div>
      </div>

      ${data.purchases.length
        ? renderDailyPurchaseGroups(data.daily_groups, { showDelete: true, showItemEdit: true })
        : renderEmpty("bar-chart-3", "Kayıt bulunamadı", "Filtrelere uygun harcama geçmişi yok.")}
    `;
    renderIcons();

    const apply = () => {
      const ym = container.querySelector("#hf-month").value;
      const [y, mo] = ym ? ym.split("-") : ["", ""];
      ctx.state.historyFilter = {
        q: container.querySelector("#hf-search").value.trim(),
        member_id: container.querySelector("#hf-member").value,
        year: y || "",
        month: mo ? String(Number(mo)) : "",
      };
      renderHistory(container, ctx);
    };

    container.querySelector("#hf-member").onchange = apply;
    container.querySelector("#hf-month").onchange = apply;
    let timer = null;
    container.querySelector("#hf-search").oninput = () => {
      clearTimeout(timer);
      timer = setTimeout(apply, 300);
    };
    bindPurchaseActions(container, ctx, data.purchases);
  }

  // ==================== 6. KİŞİLER ====================
  async function renderMembers(container, ctx) {
    const data = await window.API.get("/api/members");
    ctx.state.members = data.members;
    ctx.state.group = data.group;

    const cardsHtml = data.members.map((m) => `
      <div class="member-balance-card" style="border-left:4px solid ${esc(m.avatar_color)};">
        <div class="member-balance-head">
          <div style="display:flex; align-items:center; gap:11px; min-width:0;">
            ${avatarHtml(m.name, m.avatar_color, "md")}
            <div style="min-width:0;">
              <div style="font-size:16px; font-weight:700; display:flex; align-items:center; gap:6px;">
                <span class="truncate">${esc(m.name)}</span>
                ${m.has_pin ? `<i data-lucide="lock" style="width:13px;height:13px;color:var(--accent-secondary);"></i>` : ""}
              </div>
              <div class="muted" style="font-size:12px;">${m.role === "admin" ? "Grup yöneticisi" : "Grup üyesi"}</div>
            </div>
          </div>
          <div style="display:flex; gap:2px;">
            <button type="button" class="icon-btn sm" data-edit-member="${esc(m.id)}" aria-label="Düzenle">
              <i data-lucide="pencil"></i>
            </button>
            <button type="button" class="icon-btn sm danger" data-delete-member="${esc(m.id)}" data-name="${esc(m.name)}" aria-label="Sil">
              <i data-lucide="trash-2"></i>
            </button>
          </div>
        </div>
        <div class="member-balance-stats">
          <div class="mini-stat">
            <span class="mini-stat-label">Toplam Harcadığı</span>
            <span class="mini-stat-value text-accent">${formatTL(m.total_spent_kurus)}</span>
          </div>
          <div class="mini-stat">
            <span class="mini-stat-label">Kalan Borç</span>
            <span class="mini-stat-value ${m.remaining_debt_kurus > 0 ? "text-danger" : "text-positive"}">${formatTL(m.remaining_debt_kurus)}</span>
          </div>
        </div>
        <button type="button" class="btn btn-secondary btn-sm btn-block" data-view-member="${esc(m.id)}">
          <i data-lucide="user-circle"></i>
          <span>Profil Özetini Gör</span>
        </button>
      </div>
    `).join("");

    container.innerHTML = `
      <div class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="share-2"></i><span>Yeni Kişi Davet Et</span></h2>
        </div>
        <p class="muted" style="margin:0 0 10px; font-size:13px;">Arkadaşların giriş ekranındaki "Davet Kodu ile Gruba Katıl" bölümünden bu kodla katılabilir.</p>
        <div class="invite-code-box">
          <span class="invite-code-text">${esc(data.group.invite_code)}</span>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-copy-invite">
            <i data-lucide="copy"></i>
            <span>Kopyala</span>
          </button>
        </div>
      </div>

      <div style="display:flex; justify-content:space-between; align-items:center;">
        <h2 class="section-title"><i data-lucide="users"></i><span>Grup Üyeleri (${data.members.length})</span></h2>
        <button type="button" class="btn btn-primary btn-sm" id="btn-add-member">
          <i data-lucide="user-plus"></i>
          <span>Kişi Ekle</span>
        </button>
      </div>

      <div class="member-balance-grid">${cardsHtml}</div>
    `;
    renderIcons();

    container.querySelector("#btn-copy-invite").onclick = async () => {
      try {
        await navigator.clipboard.writeText(data.group.invite_code);
        showToast("Davet kodu kopyalandı.", "success");
      } catch {
        showToast(`Davet kodu: ${data.group.invite_code}`, "info");
      }
    };
    container.querySelector("#btn-add-member").onclick = () =>
      window.Modals.memberForm({ onSaved: () => ctx.refresh() });

    const byId = Object.fromEntries(data.members.map((m) => [m.id, m]));
    container.querySelectorAll("[data-edit-member]").forEach((btn) => {
      btn.onclick = () => window.Modals.memberForm({
        member: byId[btn.dataset.editMember],
        onSaved: async () => {
          await ctx.syncCurrentUser();
          await ctx.refresh();
        },
      });
    });

    container.querySelectorAll("[data-delete-member]").forEach((btn) => {
      btn.onclick = () => window.Modals.confirm({
        title: "Kişiyi Gruptan Çıkar",
        message: `"${btn.dataset.name}" aktif gruptan çıkarılsın mı? Geçmiş harcama ve borç kayıtları korunur.`,
        confirmText: "Çıkar",
        onConfirm: async () => {
          await window.API.del(`/api/members/${btn.dataset.deleteMember}`);
          showToast("Kişi gruptan çıkarıldı.", "success");
          if (btn.dataset.deleteMember === ctx.state.user.id) {
            ctx.logoutToPicker();
          } else {
            await ctx.refresh();
          }
        },
      });
    });

    container.querySelectorAll("[data-view-member]").forEach((btn) => {
      btn.onclick = () => {
        ctx.state.viewingProfileId = btn.dataset.viewMember;
        ctx.navigate("profile");
      };
    });
  }

  // ==================== 7. AYARLAR ====================
  async function renderSettings(container, ctx) {
    const me = ctx.state.user;
    const grp = ctx.state.group;
    container.innerHTML = `
      <section class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="user-circle"></i><span>Aktif Profil</span></h2>
        </div>
        <div class="settings-row">
          <div style="display:flex; align-items:center; gap:12px;">
            ${avatarHtml(me.name, me.avatar_color, "md")}
            <div>
              <div style="font-size:16px; font-weight:700;">${esc(me.name)}</div>
              <div class="muted" style="font-size:12.5px;">${me.has_pin ? "4 haneli PIN koruması aktif" : "Tek tıkla giriş aktif"}</div>
            </div>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" id="st-switch-profile">Profil Değiştir</button>
        </div>
        <div class="settings-row">
          <div>
            <div style="font-weight:600;">4 Haneli PIN Koruması</div>
            <div class="muted" style="font-size:12.5px;">İsteğe bağlı olarak profiline girişte PIN sor.</div>
          </div>
          <button type="button" class="btn btn-primary btn-sm" id="st-manage-pin">${me.has_pin ? "PIN Yönet" : "PIN Ekle"}</button>
        </div>
      </section>

      <section class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="users"></i><span>Grup Ayarları</span></h2>
        </div>
        <form id="st-group-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="st-group-name">Grup Adı</label>
            <div class="quick-add-row">
              <input id="st-group-name" class="input" type="text" maxlength="60" value="${esc(grp.name)}" />
              <button type="submit" class="btn btn-primary">Kaydet</button>
            </div>
          </div>
        </form>
        <div class="settings-row" style="margin-top:8px;">
          <div>
            <div style="font-weight:600;">Davet Kodu</div>
            <div class="invite-code-text" style="font-size:15px;">${esc(grp.invite_code)}</div>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" id="st-regen-code">Yenile</button>
        </div>
      </section>

      <section class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="clock"></i><span>Otomatik Sistem Bilgisi</span></h2>
        </div>
        <div class="muted" style="font-size:13.5px; line-height:1.55;">
          • Alınacaklar listesine eklenen ve işaretlenmeyen ürünler <strong>24 saat</strong> sonra sunucu tarafında otomatik olarak arşivlenir (satın alınmış sayılmaz).<br />
          • Tüm harcamalar kuruş bazında tam sayı olarak saklanır.<br />
          • Gerçek zamanlı senkronizasyon açıktır; arkadaşlarındaki değişiklikler otomatik yansır.
        </div>
      </section>
    `;
    renderIcons();

    container.querySelector("#st-switch-profile").onclick = () => ctx.logoutToPicker();
    container.querySelector("#st-manage-pin").onclick = () =>
      window.Modals.pinSettingsForm({
        hasPin: me.has_pin,
        onSaved: (newHasPin) => {
          ctx.state.user.has_pin = newHasPin;
          renderSettings(container, ctx);
        },
      });

    container.querySelector("#st-group-form").onsubmit = async (e) => {
      e.preventDefault();
      const val = container.querySelector("#st-group-name").value.trim();
      if (!val) return;
      try {
        const updated = await window.API.patch("/api/group", { name: val });
        ctx.state.group = updated;
        document.getElementById("sidebar-group-name").textContent = updated.name;
        showToast("Grup adı güncellendi.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    };

    container.querySelector("#st-regen-code").onclick = () => window.Modals.confirm({
      title: "Davet Kodunu Yenile",
      message: "Eski davet kodu geçersiz olacak. Yeni kod oluşturulsun mu?",
      confirmText: "Yenile",
      danger: false,
      onConfirm: async () => {
        const updated = await window.API.patch("/api/group", { regenerate_invite_code: true });
        ctx.state.group = updated;
        showToast("Davet kodu yenilendi.", "success");
        renderSettings(container, ctx);
      },
    });
  }

  // ==================== 8. ORTAK NOTLAR ====================
  async function renderNotes(container, ctx) {
    const data = await window.API.get("/api/notes");
    const cardsHtml = data.notes.map((n) => `
      <article class="note-card ${n.is_pinned ? "pinned" : ""}">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
          <div style="min-width:0;">
            ${n.title ? `<h3 class="note-title">${esc(n.title)}</h3>` : ""}
          </div>
          ${n.is_pinned ? `<span class="badge badge-accent"><i data-lucide="pin"></i> Sabit</span>` : ""}
        </div>
        <p class="note-content">${esc(n.content)}</p>
        <div class="note-footer">
          <div class="note-author">
            ${avatarHtml(n.author_name, n.author_color, "xs")}
            <span class="truncate">${esc(n.author_name)} · ${formatShortDate(n.updated_at)}</span>
          </div>
          <div style="display:flex; gap:2px;">
            <button type="button" class="icon-btn sm" data-edit-note="${esc(n.id)}" aria-label="Düzenle">
              <i data-lucide="pencil"></i>
            </button>
            <button type="button" class="icon-btn sm danger" data-delete-note="${esc(n.id)}" aria-label="Sil">
              <i data-lucide="trash-2"></i>
            </button>
          </div>
        </div>
      </article>
    `).join("");

    container.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <span class="muted" style="font-size:13.5px;">${data.notes.length} ortak not</span>
        <button type="button" class="btn btn-primary btn-sm" id="btn-add-note">
          <i data-lucide="plus"></i>
          <span>Not Ekle</span>
        </button>
      </div>
      ${data.notes.length
        ? `<div class="notes-grid">${cardsHtml}</div>`
        : renderEmpty("sticky-note", "Henüz not eklenmedi", "Evle veya marketle ilgili ortak hatırlatmaları buraya yazabilirsiniz.")}
    `;
    renderIcons();

    container.querySelector("#btn-add-note").onclick = () =>
      window.Modals.noteForm({ onSaved: () => ctx.refresh() });

    const byId = Object.fromEntries(data.notes.map((n) => [n.id, n]));
    container.querySelectorAll("[data-edit-note]").forEach((btn) => {
      btn.onclick = () => window.Modals.noteForm({ note: byId[btn.dataset.editNote], onSaved: () => ctx.refresh() });
    });
    container.querySelectorAll("[data-delete-note]").forEach((btn) => {
      btn.onclick = () => window.Modals.confirm({
        title: "Notu Sil",
        message: "Bu ortak not kalıcı olarak silinsin mi?",
        onConfirm: async () => {
          await window.API.del(`/api/notes/${btn.dataset.deleteNote}`);
          showToast("Not silindi.", "success");
          await ctx.refresh();
        },
      });
    });
  }

  // ==================== 9. PROFİLİM ====================
  async function renderProfile(container, ctx) {
    const targetId = ctx.state.viewingProfileId || ctx.state.user.id;
    const isMe = targetId === ctx.state.user.id;
    const data = await window.API.get(`/api/members/${targetId}/profile`);
    const m = data.member;

    const pendingHtml = data.pending_payments.length
      ? data.pending_payments.map((d) => {
          const iOwe = d.from_user_id === targetId;
          return `
            <div class="compact-row">
              <div class="compact-row-left">
                ${avatarHtml(iOwe ? d.to_user_name : d.from_user_name, iOwe ? d.to_avatar_color : d.from_avatar_color, "sm")}
                <div>
                  <div class="compact-row-title">${iOwe ? `${esc(d.to_user_name)} kişisine borç` : `${esc(d.from_user_name)} kişisinden alacak`}</div>
                </div>
              </div>
              <strong class="money ${iOwe ? "text-danger" : "text-positive"}">${formatTL(d.amount_kurus)}</strong>
            </div>
          `;
        }).join("")
      : `<div class="muted" style="font-size:13.5px;">Bekleyen ödeme bulunmuyor.</div>`;

    const recentHtml = data.recent_purchases.length
      ? data.recent_purchases.map((p) => purchaseCardHtml(p, { showDelete: false, showItemEdit: false })).join("")
      : `<div class="muted" style="font-size:13.5px;">Bu kişi henüz bir harcama kaydetmemiş.</div>`;

    container.innerHTML = `
      <div class="card" style="display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; border-left:4px solid ${esc(m.avatar_color)};">
        <div style="display:flex; align-items:center; gap:14px;">
          ${avatarHtml(m.name, m.avatar_color, "lg")}
          <div>
            <h2 style="margin:0; font-size:21px;">${esc(m.name)}</h2>
            <div class="muted" style="font-size:13px;">${isMe ? "Kendi profilin" : "Arkadaş profili"} · Net bakiye: <strong class="money ${m.net_balance_kurus >= 0 ? "text-positive" : "text-danger"}">${m.net_balance_kurus > 0 ? "+" : ""}${formatTL(m.net_balance_kurus)}</strong></div>
          </div>
        </div>
        ${isMe ? `
          <button type="button" class="btn btn-secondary btn-sm" id="pf-switch-btn">
            <i data-lucide="log-out"></i>
            <span>Profil Değiştir</span>
          </button>
        ` : `
          <button type="button" class="btn btn-secondary btn-sm" id="pf-back-members">
            <i data-lucide="arrow-left"></i>
            <span>Kişilere Dön</span>
          </button>
        `}
      </div>

      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Bu Ay Harcama</div>
          <div class="kpi-value text-accent">${formatTL(data.this_month_spent_kurus)}</div>
          <div class="kpi-sub">Bu ay payın: ${formatTL(data.this_month_share_kurus)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Toplam Ödediği</div>
          <div class="kpi-value">${formatTL(m.total_spent_kurus)}</div>
          <div class="kpi-sub">Tüm zamanlar</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Kalan Borç</div>
          <div class="kpi-value ${m.remaining_debt_kurus > 0 ? "text-danger" : "text-positive"}">${formatTL(m.remaining_debt_kurus)}</div>
          <div class="kpi-sub">Diğer arkadaşlara</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Toplam Alacak</div>
          <div class="kpi-value text-positive">${formatTL(m.remaining_receivable_kurus)}</div>
          <div class="kpi-sub">Diğer arkadaşlardan</div>
        </div>
      </div>

      <section class="card">
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="wallet"></i><span>Bekleyen Ödemeler</span></h2>
        </div>
        <div class="compact-list">${pendingHtml}</div>
      </section>

      <section>
        <div class="section-header">
          <h2 class="section-title"><i data-lucide="receipt"></i><span>Son Alışverişleri</span></h2>
        </div>
        <div class="purchase-list">${recentHtml}</div>
      </section>
    `;
    renderIcons();

    const switchBtn = container.querySelector("#pf-switch-btn");
    if (switchBtn) switchBtn.onclick = () => ctx.logoutToPicker();
    const backBtn = container.querySelector("#pf-back-members");
    if (backBtn) backBtn.onclick = () => {
      ctx.state.viewingProfileId = null;
      ctx.navigate("members");
    };
  }

  return {
    renderLoading,
    home: renderHome,
    shopping: renderShopping,
    purchased: renderPurchased,
    debts: renderDebts,
    history: renderHistory,
    members: renderMembers,
    settings: renderSettings,
    notes: renderNotes,
    profile: renderProfile,
  };
})();
