window.Modals = (() => {
  const { esc, formatTL, kurusToInput, parseTLToKurus, splitKurusPreview, avatarHtml, renderIcons, AVATAR_PALETTE, showToast } = window.Utils;

  const root = () => document.getElementById("modal-root");
  const sheet = () => document.getElementById("modal-sheet");
  const backdrop = () => document.getElementById("modal-backdrop");

  let activeCloseHandler = null;

  function open({ title, bodyHtml, footerHtml = "", onMount, onClose }) {
    const r = root();
    const s = sheet();
    activeCloseHandler = onClose || null;
    s.innerHTML = `
      <div class="modal-header">
        <h2 class="modal-title">${esc(title)}</h2>
        <button type="button" class="icon-btn sm" data-modal-close aria-label="Kapat">
          <i data-lucide="x"></i>
        </button>
      </div>
      <div class="modal-body">${bodyHtml}</div>
      ${footerHtml ? `<div class="modal-footer">${footerHtml}</div>` : ""}
    `;
    r.classList.remove("hidden");
    document.body.style.overflow = "hidden";
    renderIcons();

    s.querySelectorAll("[data-modal-close]").forEach((btn) => {
      btn.addEventListener("click", close);
    });
    backdrop().onclick = close;

    if (typeof onMount === "function") onMount(s);
  }

  function close() {
    const r = root();
    if (r.classList.contains("hidden")) return;
    r.classList.add("hidden");
    sheet().innerHTML = "";
    document.body.style.overflow = "";
    if (typeof activeCloseHandler === "function") {
      const fn = activeCloseHandler;
      activeCloseHandler = null;
      fn();
    }
  }

  function confirm({ title, message, confirmText = "Sil", danger = true, onConfirm }) {
    open({
      title,
      bodyHtml: `<p class="text-secondary" style="margin:0; line-height:1.55;">${esc(message)}</p>`,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn ${danger ? "btn-danger-solid" : "btn-primary"}" id="modal-confirm-btn">${esc(confirmText)}</button>
      `,
      onMount(s) {
        const btn = s.querySelector("#modal-confirm-btn");
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          try {
            await onConfirm();
            close();
          } catch (err) {
            showToast(err.message || "İşlem başarısız.", "error");
            btn.disabled = false;
          }
        });
      },
    });
  }

  function promptPin({ profileName, onSubmit }) {
    open({
      title: `${profileName} — PIN Doğrulama`,
      bodyHtml: `
        <form id="pin-prompt-form" class="form-stack">
          <p class="muted" style="margin:0; font-size:13.5px;">Bu profil için belirlenen 4 haneli PIN kodunu gir.</p>
          <div class="form-group">
            <label class="form-label" for="pin-input">4 Haneli PIN</label>
            <input id="pin-input" class="input" type="password" inputmode="numeric" maxlength="4" pattern="\\d{4}" placeholder="••••" autocomplete="off" required />
          </div>
          <p id="pin-error" class="text-danger hidden" style="margin:0; font-size:13px;"></p>
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>İptal</button>
        <button type="button" class="btn btn-primary" id="pin-submit-btn">Giriş Yap</button>
      `,
      onMount(s) {
        const input = s.querySelector("#pin-input");
        const errEl = s.querySelector("#pin-error");
        const btn = s.querySelector("#pin-submit-btn");
        const form = s.querySelector("#pin-prompt-form");
        setTimeout(() => input.focus(), 60);

        const submit = async () => {
          errEl.classList.add("hidden");
          btn.disabled = true;
          try {
            await onSubmit(input.value.trim());
            close();
          } catch (err) {
            errEl.textContent = err.message || "PIN hatalı.";
            errEl.classList.remove("hidden");
            btn.disabled = false;
            input.select();
          }
        };
        btn.addEventListener("click", submit);
        form.addEventListener("submit", (e) => { e.preventDefault(); submit(); });
      },
    });
  }

  function shoppingItemForm({ item = null, onSaved }) {
    const isEdit = Boolean(item);
    open({
      title: isEdit ? "Ürünü Düzenle" : "Ürün Ekle",
      bodyHtml: `
        <form id="shopping-item-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="si-name">Ürün Adı *</label>
            <input id="si-name" class="input" type="text" maxlength="120" placeholder="Örn: Süt, Yumurta, Deterjan" value="${esc(item ? item.name : "")}" required />
          </div>
          <div class="form-group">
            <label class="form-label" for="si-qty">Miktar (isteğe bağlı)</label>
            <input id="si-qty" class="input" type="text" maxlength="60" placeholder="Örn: 2 litre, 1 paket" value="${esc(item && item.quantity ? item.quantity : "")}" />
          </div>
          <div class="form-group">
            <label class="form-label" for="si-desc">Açıklama (isteğe bağlı)</label>
            <textarea id="si-desc" class="textarea" maxlength="300" placeholder="Örn: Yarım yağlı olsun">${esc(item && item.description ? item.description : "")}</textarea>
          </div>
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="si-save-btn">${isEdit ? "Güncelle" : "Listeye Ekle"}</button>
      `,
      onMount(s) {
        const nameEl = s.querySelector("#si-name");
        const qtyEl = s.querySelector("#si-qty");
        const descEl = s.querySelector("#si-desc");
        const btn = s.querySelector("#si-save-btn");
        const form = s.querySelector("#shopping-item-form");
        setTimeout(() => nameEl.focus(), 60);

        const save = async () => {
          const name = nameEl.value.trim();
          if (!name) {
            showToast("Ürün adı boş olamaz.", "error");
            return;
          }
          btn.disabled = true;
          try {
            if (isEdit) {
              await window.API.patch(`/api/shopping-items/${item.id}`, {
                name,
                quantity: qtyEl.value.trim(),
                description: descEl.value.trim(),
              });
              showToast("Ürün güncellendi.", "success");
            } else {
              await window.API.post("/api/shopping-items", {
                name,
                quantity: qtyEl.value.trim() || null,
                description: descEl.value.trim() || null,
              });
              showToast("Ürün alınacaklara eklendi.", "success");
            }
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            btn.disabled = false;
          }
        };
        btn.addEventListener("click", save);
        form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
      },
    });
  }

  function purchaseForm({ checkedItems = [], members = [], currentUserId, onSaved }) {
    const activeMembers = members.filter((m) => Number(m.is_active) === 1);
    const hasItems = checkedItems.length > 0;
    const defaultTitle = hasItems
      ? (checkedItems.length === 1 ? checkedItems[0].name : `Market Alışverişi (${checkedItems.length} ürün)`)
      : "Market Alışverişi";
    const todayStr = new Date().toISOString().slice(0, 10);
    const selectedParticipants = new Set(activeMembers.map((m) => m.id));
    let paidById = currentUserId || (activeMembers[0] && activeMembers[0].id);

    const itemsSection = hasItems
      ? `
        <div class="form-group">
          <label class="form-label">Seçilen Ürünler (isteğe bağlı tekil fiyat gir)</label>
          <div class="purchase-items-box" style="gap:9px;">
            ${checkedItems.map((it) => `
              <div style="display:flex; align-items:center; gap:8px;">
                <div style="flex:1; min-width:0;">
                  <div style="font-size:13.5px; font-weight:600;" class="truncate">${esc(it.name)}</div>
                  ${it.quantity ? `<div class="muted" style="font-size:11.5px;">${esc(it.quantity)}</div>` : ""}
                </div>
                <input
                  type="text"
                  inputmode="decimal"
                  class="input item-price-input"
                  data-item-id="${esc(it.id)}"
                  placeholder="TL"
                  style="width:94px; min-height:38px; padding:6px 10px; text-align:right;"
                />
              </div>
            `).join("")}
          </div>
        </div>
      `
      : "";

    open({
      title: hasItems ? "Alışverişi Tamamla" : "Harcama Ekle",
      bodyHtml: `
        <form id="purchase-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="pf-title">Alışveriş / Harcama Başlığı *</label>
            <input id="pf-title" class="input" type="text" maxlength="120" value="${esc(defaultTitle)}" required />
          </div>
          <div class="form-row-2">
            <div class="form-group">
              <label class="form-label" for="pf-total">Toplam Tutar (TL) *</label>
              <input id="pf-total" class="input money" type="text" inputmode="decimal" placeholder="Örn: 900" required />
            </div>
            <div class="form-group">
              <label class="form-label" for="pf-date">Tarih</label>
              <input id="pf-date" class="input" type="date" value="${todayStr}" />
            </div>
          </div>
          ${itemsSection}
          <div class="form-group">
            <label class="form-label" for="pf-payer">Ödemeyi Yapan Kişi</label>
            <select id="pf-payer" class="select">
              ${activeMembers.map((m) => `<option value="${esc(m.id)}" ${m.id === paidById ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Bu Harcama Kaç Kişi Arasında Bölünsün?</label>
            <div class="participant-checks" id="pf-participants">
              ${activeMembers.map((m) => `
                <button type="button" class="participant-toggle selected" data-uid="${esc(m.id)}">
                  ${avatarHtml(m.name, m.avatar_color, "xs")}
                  <span class="truncate">${esc(m.name)}</span>
                </button>
              `).join("")}
            </div>
          </div>
          <div id="pf-split-preview" class="split-preview"></div>
          <label style="display:flex; align-items:flex-start; gap:10px; font-size:13.5px; color:var(--text-secondary); cursor:pointer; background:var(--bg-main); border:1px solid var(--border); border-radius:var(--radius-sm); padding:10px 12px;">
            <input id="pf-merge-same-day" type="checkbox" checked style="width:18px; height:18px; margin-top:2px; accent-color:var(--accent-primary); flex-shrink:0;" />
            <span>Aynı gün aynı kişi tarafından yapılan hesap varsa <strong>tek günlük hesapta topla</strong></span>
          </label>
          <div class="form-group">
            <label class="form-label" for="pf-notes">Not (isteğe bağlı)</label>
            <input id="pf-notes" class="input" type="text" maxlength="500" placeholder="Market adı veya açıklama" />
          </div>
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="pf-save-btn">Kaydet</button>
      `,
      onMount(s) {
        const totalEl = s.querySelector("#pf-total");
        const titleEl = s.querySelector("#pf-title");
        const dateEl = s.querySelector("#pf-date");
        const payerEl = s.querySelector("#pf-payer");
        const notesEl = s.querySelector("#pf-notes");
        const mergeEl = s.querySelector("#pf-merge-same-day");
        const previewEl = s.querySelector("#pf-split-preview");
        const saveBtn = s.querySelector("#pf-save-btn");
        const form = s.querySelector("#purchase-form");
        const priceInputs = s.querySelectorAll(".item-price-input");

        const memberById = Object.fromEntries(activeMembers.map((m) => [m.id, m]));

        const updatePreview = () => {
          const totalKurus = parseTLToKurus(totalEl.value);
          const pIds = [...selectedParticipants];
          if (!Number.isFinite(totalKurus) || totalKurus <= 0 || pIds.length === 0) {
            previewEl.innerHTML = `<div class="muted" style="font-size:13px;">Bölüşüm önizlemesi için toplam tutar ve en az 1 kişi seç.</div>`;
            return;
          }
          const shares = splitKurusPreview(totalKurus, pIds, paidById);
          const payerName = (memberById[paidById] && memberById[paidById].name) || "—";
          previewEl.innerHTML = `
            <div style="font-size:12px; color:var(--accent-secondary); font-weight:700; margin-bottom:2px;">
              Kişi Başı Otomatik Bölüşüm (${pIds.length} kişi)
            </div>
            ${shares.map((sh) => {
              const m = memberById[sh.user_id];
              const isPayer = sh.user_id === paidById;
              return `
                <div class="split-preview-row">
                  <span>${esc(m ? m.name : "?")} ${isPayer ? `<span class="muted">(ödedi)</span>` : `<span class="muted">→ ${esc(payerName)}</span>`}</span>
                  <strong class="money">${formatTL(sh.share_kurus)}</strong>
                </div>
              `;
            }).join("")}
          `;
        };

        priceInputs.forEach((inp) => {
          inp.addEventListener("input", () => {
            let sum = 0;
            let anyFilled = false;
            priceInputs.forEach((other) => {
              const val = parseTLToKurus(other.value);
              if (Number.isFinite(val) && other.value.trim() !== "") {
                sum += val;
                anyFilled = true;
              }
            });
            if (anyFilled) {
              totalEl.value = kurusToInput(sum);
              updatePreview();
            }
          });
        });

        s.querySelectorAll(".participant-toggle").forEach((btn) => {
          btn.addEventListener("click", () => {
            const uid = btn.dataset.uid;
            if (selectedParticipants.has(uid)) {
              if (selectedParticipants.size === 1) {
                showToast("En az bir katılımcı seçili olmalı.", "info");
                return;
              }
              selectedParticipants.delete(uid);
              btn.classList.remove("selected");
            } else {
              selectedParticipants.add(uid);
              btn.classList.add("selected");
            }
            updatePreview();
          });
        });

        payerEl.addEventListener("change", () => {
          paidById = payerEl.value;
          updatePreview();
        });
        totalEl.addEventListener("input", updatePreview);
        updatePreview();
        setTimeout(() => totalEl.focus(), 60);

        const save = async () => {
          const title = titleEl.value.trim();
          if (!title) { showToast("Başlık boş olamaz.", "error"); return; }
          const totalKurus = parseTLToKurus(totalEl.value);
          if (!Number.isFinite(totalKurus) || totalKurus <= 0) {
            showToast("Geçerli bir toplam tutar gir.", "error");
            return;
          }
          const itemPrices = {};
          priceInputs.forEach((inp) => {
            if (inp.value.trim() !== "") itemPrices[inp.dataset.itemId] = inp.value.trim();
          });

          saveBtn.disabled = true;
          try {
            const res = await window.API.post("/api/purchases", {
              title,
              total_tl: totalEl.value.trim(),
              paid_by: paidById,
              participant_ids: [...selectedParticipants],
              shopping_item_ids: checkedItems.map((i) => i.id),
              item_prices: itemPrices,
              notes: notesEl.value.trim() || null,
              purchased_at: dateEl.value || null,
              merge_same_day: mergeEl ? mergeEl.checked : true,
            });
            showToast(
              res.merged
                ? `Bugünkü hesaba eklendi (Yeni toplam: ${formatTL(res.total_kurus)}).`
                : "Alışveriş ve kişi başı borçlar kaydedildi.",
              "success"
            );
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            saveBtn.disabled = false;
          }
        };

        saveBtn.addEventListener("click", save);
        form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
      },
    });
  }

  function paymentForm({ members = [], currentUserId, prefill = null, onSaved }) {
    const activeMembers = members.filter((m) => Number(m.is_active) === 1);
    const defaultFrom = (prefill && prefill.from_user_id) || currentUserId || (activeMembers[0] && activeMembers[0].id);
    const otherMember = activeMembers.find((m) => m.id !== defaultFrom);
    const defaultTo = (prefill && prefill.to_user_id) || (otherMember && otherMember.id) || defaultFrom;
    const defaultAmount = prefill && prefill.amount_kurus ? kurusToInput(prefill.amount_kurus) : "";
    const todayStr = new Date().toISOString().slice(0, 10);

    open({
      title: "Ödeme Ekle",
      bodyHtml: `
        <form id="payment-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="pay-from">Ödeme Yapan Kişi</label>
            <select id="pay-from" class="select">
              ${activeMembers.map((m) => `<option value="${esc(m.id)}" ${m.id === defaultFrom ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label" for="pay-to">Ödeme Alan Kişi</label>
            <select id="pay-to" class="select">
              ${activeMembers.map((m) => `<option value="${esc(m.id)}" ${m.id === defaultTo ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-row-2">
            <div class="form-group">
              <label class="form-label" for="pay-amount">Tutar (TL) *</label>
              <input id="pay-amount" class="input money" type="text" inputmode="decimal" placeholder="Örn: 100" value="${esc(defaultAmount)}" required />
            </div>
            <div class="form-group">
              <label class="form-label" for="pay-date">Tarih</label>
              <input id="pay-date" class="input" type="date" value="${todayStr}" />
            </div>
          </div>
          <p class="muted" style="margin:0; font-size:12.5px;">Kısmi ödeme yapabilirsin. Örneğin 300 TL borç için 100 TL girildiğinde kalan borç 200 TL olur.</p>
          <div class="form-group">
            <label class="form-label" for="pay-note">Açıklama (isteğe bağlı)</label>
            <input id="pay-note" class="input" type="text" maxlength="250" placeholder="Örn: Havale / Nakit" />
          </div>
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="pay-save-btn">Ödemeyi Kaydet</button>
      `,
      onMount(s) {
        const fromEl = s.querySelector("#pay-from");
        const toEl = s.querySelector("#pay-to");
        const amountEl = s.querySelector("#pay-amount");
        const dateEl = s.querySelector("#pay-date");
        const noteEl = s.querySelector("#pay-note");
        const saveBtn = s.querySelector("#pay-save-btn");
        const form = s.querySelector("#payment-form");
        setTimeout(() => amountEl.focus(), 60);

        const save = async () => {
          if (fromEl.value === toEl.value) {
            showToast("Ödeme yapan ve alan kişi aynı olamaz.", "error");
            return;
          }
          const k = parseTLToKurus(amountEl.value);
          if (!Number.isFinite(k) || k <= 0) {
            showToast("Geçerli bir ödeme tutarı gir.", "error");
            return;
          }
          saveBtn.disabled = true;
          try {
            await window.API.post("/api/payments", {
              from_user_id: fromEl.value,
              to_user_id: toEl.value,
              amount_tl: amountEl.value.trim(),
              note: noteEl.value.trim() || null,
              paid_at: dateEl.value || null,
            });
            showToast("Ödeme kaydedildi, borçlar güncellendi.", "success");
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            saveBtn.disabled = false;
          }
        };
        saveBtn.addEventListener("click", save);
        form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
      },
    });
  }

  function noteForm({ note = null, onSaved }) {
    const isEdit = Boolean(note);
    open({
      title: isEdit ? "Notu Düzenle" : "Not Ekle",
      bodyHtml: `
        <form id="note-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="nt-title">Başlık (isteğe bağlı)</label>
            <input id="nt-title" class="input" type="text" maxlength="120" placeholder="Örn: Ev Kuralları, Market Notu" value="${esc(note && note.title ? note.title : "")}" />
          </div>
          <div class="form-group">
            <label class="form-label" for="nt-content">Not İçeriği *</label>
            <textarea id="nt-content" class="textarea" style="min-height:130px;" maxlength="4000" placeholder="Notunu buraya yaz..." required>${esc(note ? note.content : "")}</textarea>
          </div>
          <label style="display:flex; align-items:center; gap:10px; font-size:14px; color:var(--text-secondary); cursor:pointer;">
            <input id="nt-pinned" type="checkbox" ${note && note.is_pinned ? "checked" : ""} style="width:18px; height:18px; accent-color:var(--accent-primary);" />
            <span>Bu notu üstte sabitle</span>
          </label>
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="nt-save-btn">${isEdit ? "Güncelle" : "Kaydet"}</button>
      `,
      onMount(s) {
        const titleEl = s.querySelector("#nt-title");
        const contentEl = s.querySelector("#nt-content");
        const pinnedEl = s.querySelector("#nt-pinned");
        const saveBtn = s.querySelector("#nt-save-btn");
        const form = s.querySelector("#note-form");
        setTimeout(() => contentEl.focus(), 60);

        const save = async () => {
          const content = contentEl.value.trim();
          if (!content) { showToast("Not içeriği boş olamaz.", "error"); return; }
          saveBtn.disabled = true;
          try {
            if (isEdit) {
              await window.API.patch(`/api/notes/${note.id}`, {
                title: titleEl.value.trim(),
                content,
                is_pinned: pinnedEl.checked,
              });
              showToast("Not güncellendi.", "success");
            } else {
              await window.API.post("/api/notes", {
                title: titleEl.value.trim() || null,
                content,
                is_pinned: pinnedEl.checked,
              });
              showToast("Not eklendi.", "success");
            }
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            saveBtn.disabled = false;
          }
        };
        saveBtn.addEventListener("click", save);
        form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
      },
    });
  }

  function memberForm({ member = null, onSaved }) {
    const isEdit = Boolean(member);
    let selectedColor = (member && member.avatar_color) || AVATAR_PALETTE[0];
    open({
      title: isEdit ? "Kişiyi Düzenle" : "Yeni Kişi Ekle",
      bodyHtml: `
        <form id="member-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="mb-name">Kişi Adı *</label>
            <input id="mb-name" class="input" type="text" maxlength="40" placeholder="Örn: Deniz" value="${esc(member ? member.name : "")}" required />
          </div>
          <div class="form-group">
            <label class="form-label">Profil Vurgu Rengi</label>
            <div class="color-swatches">
              ${AVATAR_PALETTE.map((c) => `
                <button type="button" class="color-swatch ${c.toLowerCase() === selectedColor.toLowerCase() ? "selected" : ""}" data-color="${c}" style="background:${c};" aria-label="${c}"></button>
              `).join("")}
            </div>
          </div>
          ${!isEdit ? `<p class="muted" style="margin:0; font-size:12.5px;">Yeni eklenen kişiler geçmiş harcamalara otomatik dahil edilmez; sadece yeni alışverişlerde seçilebilir.</p>` : ""}
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="mb-save-btn">${isEdit ? "Güncelle" : "Ekle"}</button>
      `,
      onMount(s) {
        const nameEl = s.querySelector("#mb-name");
        const saveBtn = s.querySelector("#mb-save-btn");
        const form = s.querySelector("#member-form");
        s.querySelectorAll(".color-swatch").forEach((sw) => {
          sw.addEventListener("click", () => {
            s.querySelectorAll(".color-swatch").forEach((o) => o.classList.remove("selected"));
            sw.classList.add("selected");
            selectedColor = sw.dataset.color;
          });
        });
        setTimeout(() => nameEl.focus(), 60);

        const save = async () => {
          const name = nameEl.value.trim();
          if (!name) { showToast("Kişi adı boş olamaz.", "error"); return; }
          saveBtn.disabled = true;
          try {
            if (isEdit) {
              await window.API.patch(`/api/members/${member.id}`, {
                name,
                avatar_color: selectedColor,
              });
              showToast("Kişi güncellendi.", "success");
            } else {
              await window.API.post("/api/members", {
                name,
                avatar_color: selectedColor,
              });
              showToast(`${name} gruba eklendi.`, "success");
            }
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            saveBtn.disabled = false;
          }
        };
        saveBtn.addEventListener("click", save);
        form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
      },
    });
  }

  function pinSettingsForm({ hasPin, onSaved }) {
    open({
      title: hasPin ? "PIN Değiştir / Kaldır" : "4 Haneli PIN Oluştur",
      bodyHtml: `
        <form id="pin-set-form" class="form-stack">
          ${hasPin ? `
            <div class="form-group">
              <label class="form-label" for="ps-current">Mevcut PIN *</label>
              <input id="ps-current" class="input" type="password" inputmode="numeric" maxlength="4" placeholder="••••" required />
            </div>
          ` : ""}
          <div class="form-group">
            <label class="form-label" for="ps-new">Yeni 4 Haneli PIN ${hasPin ? "(kaldırmak için boş bırak)" : "*"}</label>
            <input id="ps-new" class="input" type="password" inputmode="numeric" maxlength="4" placeholder="••••" />
          </div>
        </form>
      `,
      footerHtml: `
        ${hasPin ? `<button type="button" class="btn btn-danger" id="ps-remove-btn" style="margin-right:auto;">PIN Kaldır</button>` : ""}
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="ps-save-btn">Kaydet</button>
      `,
      onMount(s) {
        const curEl = s.querySelector("#ps-current");
        const newEl = s.querySelector("#ps-new");
        const saveBtn = s.querySelector("#ps-save-btn");
        const removeBtn = s.querySelector("#ps-remove-btn");

        const sendUpdate = async (newPinVal) => {
          const res = await window.API.post("/api/auth/pin", {
            current_pin: curEl ? curEl.value.trim() : null,
            new_pin: newPinVal,
          });
          showToast(res.has_pin ? "PIN kaydedildi." : "PIN kaldırıldı.", "success");
          close();
          if (onSaved) await onSaved(res.has_pin);
        };

        saveBtn.addEventListener("click", async () => {
          saveBtn.disabled = true;
          try {
            await sendUpdate(newEl.value.trim() || null);
          } catch (err) {
            showToast(err.message, "error");
            saveBtn.disabled = false;
          }
        });

        if (removeBtn) {
          removeBtn.addEventListener("click", async () => {
            removeBtn.disabled = true;
            try {
              await sendUpdate(null);
            } catch (err) {
              showToast(err.message, "error");
              removeBtn.disabled = false;
            }
          });
        }
      },
    });
  }

  function editPurchaseForm({ purchase, members = [], onSaved }) {
    const memberPool = members.filter((m) => Number(m.is_active) === 1 || purchase.participants.some((pp) => pp.user_id === m.id) || m.id === purchase.paid_by);
    const dateStr = String(purchase.purchased_at || "").slice(0, 10) || new Date().toISOString().slice(0, 10);
    const selectedParticipants = new Set((purchase.participants || []).map((pp) => pp.user_id));
    let paidById = purchase.paid_by;

    open({
      title: "Alışverişi Düzenle",
      bodyHtml: `
        <form id="edit-purchase-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="ep-title">Başlık *</label>
            <input id="ep-title" class="input" type="text" maxlength="120" value="${esc(purchase.title)}" required />
          </div>
          <div class="form-row-2">
            <div class="form-group">
              <label class="form-label" for="ep-total">Toplam Tutar (TL) *</label>
              <input id="ep-total" class="input money" type="text" inputmode="decimal" value="${esc(kurusToInput(purchase.total_kurus))}" required />
            </div>
            <div class="form-group">
              <label class="form-label" for="ep-date">Tarih</label>
              <input id="ep-date" class="input" type="date" value="${esc(dateStr)}" />
            </div>
          </div>
          <div class="form-group">
            <label class="form-label" for="ep-payer">Ödemeyi Yapan Kişi</label>
            <select id="ep-payer" class="select">
              ${memberPool.map((m) => `<option value="${esc(m.id)}" ${m.id === paidById ? "selected" : ""}>${esc(m.name)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label class="form-label">Katılımcılar</label>
            <div class="participant-checks">
              ${memberPool.map((m) => `
                <button type="button" class="participant-toggle ${selectedParticipants.has(m.id) ? "selected" : ""}" data-uid="${esc(m.id)}">
                  ${avatarHtml(m.name, m.avatar_color, "xs")}
                  <span class="truncate">${esc(m.name)}</span>
                </button>
              `).join("")}
            </div>
          </div>
          <div id="ep-split-preview" class="split-preview"></div>
          <div class="form-group">
            <label class="form-label" for="ep-notes">Not</label>
            <input id="ep-notes" class="input" type="text" maxlength="500" value="${esc(purchase.notes || "")}" />
          </div>
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="ep-save-btn">Güncelle</button>
      `,
      onMount(s) {
        const titleEl = s.querySelector("#ep-title");
        const totalEl = s.querySelector("#ep-total");
        const dateEl = s.querySelector("#ep-date");
        const payerEl = s.querySelector("#ep-payer");
        const notesEl = s.querySelector("#ep-notes");
        const previewEl = s.querySelector("#ep-split-preview");
        const saveBtn = s.querySelector("#ep-save-btn");
        const form = s.querySelector("#edit-purchase-form");
        const memberById = Object.fromEntries(memberPool.map((m) => [m.id, m]));

        const updatePreview = () => {
          const totalKurus = parseTLToKurus(totalEl.value);
          const pIds = [...selectedParticipants];
          if (!Number.isFinite(totalKurus) || totalKurus <= 0 || pIds.length === 0) {
            previewEl.innerHTML = `<div class="muted" style="font-size:13px;">Geçerli tutar ve en az 1 kişi seç.</div>`;
            return;
          }
          const shares = splitKurusPreview(totalKurus, pIds, paidById);
          const payerName = (memberById[paidById] && memberById[paidById].name) || "—";
          previewEl.innerHTML = `
            <div style="font-size:12px; color:var(--accent-secondary); font-weight:700; margin-bottom:2px;">
              Güncel Bölüşüm (${pIds.length} kişi)
            </div>
            ${shares.map((sh) => {
              const m = memberById[sh.user_id];
              const isPayer = sh.user_id === paidById;
              return `
                <div class="split-preview-row">
                  <span>${esc(m ? m.name : "?")} ${isPayer ? `<span class="muted">(ödedi)</span>` : `<span class="muted">→ ${esc(payerName)}</span>`}</span>
                  <strong class="money">${formatTL(sh.share_kurus)}</strong>
                </div>
              `;
            }).join("")}
          `;
        };

        s.querySelectorAll(".participant-toggle").forEach((btn) => {
          btn.addEventListener("click", () => {
            const uid = btn.dataset.uid;
            if (selectedParticipants.has(uid)) {
              if (selectedParticipants.size === 1) {
                showToast("En az bir katılımcı seçili olmalı.", "info");
                return;
              }
              selectedParticipants.delete(uid);
              btn.classList.remove("selected");
            } else {
              selectedParticipants.add(uid);
              btn.classList.add("selected");
            }
            updatePreview();
          });
        });

        payerEl.addEventListener("change", () => {
          paidById = payerEl.value;
          updatePreview();
        });
        totalEl.addEventListener("input", updatePreview);
        updatePreview();

        const save = async () => {
          const title = titleEl.value.trim();
          if (!title) { showToast("Başlık boş olamaz.", "error"); return; }
          const totalKurus = parseTLToKurus(totalEl.value);
          if (!Number.isFinite(totalKurus) || totalKurus <= 0) {
            showToast("Geçerli bir toplam tutar gir.", "error");
            return;
          }
          saveBtn.disabled = true;
          try {
            await window.API.patch(`/api/purchases/${purchase.id}`, {
              title,
              total_tl: totalEl.value.trim(),
              paid_by: paidById,
              participant_ids: [...selectedParticipants],
              notes: notesEl.value.trim(),
              purchased_at: dateEl.value || null,
            });
            showToast("Alışveriş ve borçlar güncellendi.", "success");
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            saveBtn.disabled = false;
          }
        };
        saveBtn.addEventListener("click", save);
        form.addEventListener("submit", (e) => { e.preventDefault(); save(); });
      },
    });
  }

  function editPurchaseItemForm({ purchase, item, onSaved }) {
    open({
      title: "Ürünü Düzenle",
      bodyHtml: `
        <form id="edit-pitem-form" class="form-stack">
          <div class="form-group">
            <label class="form-label" for="epi-name">Ürün Adı *</label>
            <input id="epi-name" class="input" type="text" maxlength="120" value="${esc(item.name)}" required />
          </div>
          <div class="form-row-2">
            <div class="form-group">
              <label class="form-label" for="epi-qty">Miktar</label>
              <input id="epi-qty" class="input" type="text" maxlength="60" placeholder="Örn: 2 lt" value="${esc(item.quantity || "")}" />
            </div>
            <div class="form-group">
              <label class="form-label" for="epi-price">Fiyat (TL)</label>
              <input id="epi-price" class="input money" type="text" inputmode="decimal" placeholder="Örn: 120" value="${item.price_kurus !== null && item.price_kurus !== undefined ? esc(kurusToInput(item.price_kurus)) : ""}" />
            </div>
          </div>
          <div class="form-group">
            <label class="form-label" for="epi-desc">Açıklama</label>
            <input id="epi-desc" class="input" type="text" maxlength="300" placeholder="İsteğe bağlı" value="${esc(item.description || "")}" />
          </div>
          <label style="display:flex; align-items:flex-start; gap:10px; font-size:13.5px; color:var(--text-secondary); cursor:pointer;">
            <input id="epi-adjust" type="checkbox" checked style="width:18px; height:18px; margin-top:2px; accent-color:var(--accent-primary); flex-shrink:0;" />
            <span>Fiyat değişikliğini alışveriş toplamına ve borçlara otomatik yansıt</span>
          </label>
        </form>
      `,
      footerHtml: `
        <button type="button" class="btn btn-danger btn-sm" id="epi-delete-btn" style="margin-right:auto;">Kaldır</button>
        <button type="button" class="btn btn-secondary" data-modal-close>Vazgeç</button>
        <button type="button" class="btn btn-primary" id="epi-save-btn">Kaydet</button>
      `,
      onMount(s) {
        const nameEl = s.querySelector("#epi-name");
        const qtyEl = s.querySelector("#epi-qty");
        const priceEl = s.querySelector("#epi-price");
        const descEl = s.querySelector("#epi-desc");
        const adjustEl = s.querySelector("#epi-adjust");
        const saveBtn = s.querySelector("#epi-save-btn");
        const delBtn = s.querySelector("#epi-delete-btn");
        const form = s.querySelector("#edit-pitem-form");
        setTimeout(() => nameEl.focus(), 60);

        const save = async () => {
          const name = nameEl.value.trim();
          if (!name) { showToast("Ürün adı boş olamaz.", "error"); return; }
          saveBtn.disabled = true;
          try {
            await window.API.patch(`/api/purchases/${purchase.id}/items/${item.id}`, {
              name,
              quantity: qtyEl.value.trim(),
              description: descEl.value.trim(),
              price_tl: priceEl.value.trim() || null,
              adjust_purchase_total: adjustEl.checked,
            });
            showToast("Ürün güncellendi.", "success");
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            saveBtn.disabled = false;
          }
        };
        saveBtn.addEventListener("click", save);
        form.addEventListener("submit", (e) => { e.preventDefault(); save(); });

        delBtn.addEventListener("click", async () => {
          delBtn.disabled = true;
          try {
            const adjustParam = adjustEl.checked ? "true" : "false";
            await window.API.del(`/api/purchases/${purchase.id}/items/${item.id}?adjust_total=${adjustParam}`);
            showToast("Ürün alışverişten kaldırıldı.", "success");
            close();
            if (onSaved) await onSaved();
          } catch (err) {
            showToast(err.message, "error");
            delBtn.disabled = false;
          }
        });
      },
    });
  }

  return {
    open,
    close,
    confirm,
    promptPin,
    shoppingItemForm,
    purchaseForm,
    editPurchaseForm,
    editPurchaseItemForm,
    paymentForm,
    noteForm,
    memberForm,
    pinSettingsForm,
  };
})();
