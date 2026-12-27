window.Utils = (() => {
  const MONTHS_TR = [
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
  ];

  const AVATAR_PALETTE = [
    "#48A6B8", "#52B788", "#5B9BD5", "#4CA89E", "#6B8CAE", "#75C5D0",
  ];

  function esc(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function initials(name) {
    const parts = String(name || "?").trim().split(/\s+/).filter(Boolean);
    if (parts.length === 0) return "?";
    if (parts.length === 1) return parts[0].slice(0, 2).toLocaleUpperCase("tr-TR");
    return (parts[0][0] + parts[parts.length - 1][0]).toLocaleUpperCase("tr-TR");
  }

  function formatTL(kurus) {
    const num = Number(kurus || 0);
    const sign = num < 0 ? "-" : "";
    const abs = Math.abs(Math.round(num));
    const tl = Math.floor(abs / 100);
    const rem = abs % 100;
    const tlFormatted = tl.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    if (rem === 0) return `${sign}${tlFormatted} TL`;
    return `${sign}${tlFormatted},${String(rem).padStart(2, "0")} TL`;
  }

  function kurusToInput(kurus) {
    if (kurus === null || kurus === undefined) return "";
    const abs = Math.round(Number(kurus));
    const tl = Math.floor(abs / 100);
    const rem = abs % 100;
    if (rem === 0) return String(tl);
    return `${tl},${String(rem).padStart(2, "0")}`;
  }

  function parseTLToKurus(raw) {
    let s = String(raw || "").replace(/₺|TL|tl/g, "").replace(/\s+/g, "").trim();
    if (!s) return NaN;
    if (s.includes(",") && s.includes(".")) {
      if (s.lastIndexOf(",") > s.lastIndexOf(".")) {
        s = s.replace(/\./g, "").replace(",", ".");
      } else {
        s = s.replace(/,/g, "");
      }
    } else if (s.includes(",")) {
      const parts = s.split(",");
      if (parts.length === 2 && parts[1].length <= 2) {
        s = s.replace(",", ".");
      } else {
        s = s.replace(/,/g, "");
      }
    }
    const val = Number(s);
    if (!Number.isFinite(val) || val < 0) return NaN;
    return Math.round(val * 100);
  }

  function splitKurusPreview(totalKurus, participantIds, paidById) {
    const unique = [...new Set(participantIds.filter(Boolean))];
    if (unique.length === 0 || !Number.isFinite(totalKurus)) return [];
    const others = unique.filter((id) => id !== paidById).sort();
    const ordered = unique.includes(paidById) ? [paidById, ...others] : [...unique].sort();
    const base = Math.floor(totalKurus / ordered.length);
    const rem = totalKurus % ordered.length;
    return ordered.map((id, idx) => ({
      user_id: id,
      share_kurus: base + (idx < rem ? 1 : 0),
    }));
  }

  function formatDateTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString("tr-TR", {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatShortDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleDateString("tr-TR", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function formatRemainingHours(expiresAtIso) {
    if (!expiresAtIso) return "";
    const exp = new Date(expiresAtIso).getTime();
    const diffMs = exp - Date.now();
    if (diffMs <= 0) return "Süre doldu";
    const totalMin = Math.floor(diffMs / 60000);
    const hours = Math.floor(totalMin / 60);
    const mins = totalMin % 60;
    if (hours >= 1) return `${hours} sa ${mins} dk`;
    return `${Math.max(1, mins)} dk`;
  }

  function monthLabel(yearMonthStr) {
    if (!yearMonthStr || !yearMonthStr.includes("-")) return yearMonthStr || "";
    const [y, m] = yearMonthStr.split("-").map(Number);
    return `${MONTHS_TR[(m || 1) - 1]} ${y}`;
  }

  function formatDayHeading(dateStr) {
    if (!dateStr || !/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return dateStr || "";
    const [y, m, d] = dateStr.split("-").map(Number);
    const label = `${d} ${MONTHS_TR[(m || 1) - 1]} ${y}`;
    const now = new Date();
    const todayStr = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const yest = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    const yestStr = `${yest.getFullYear()}-${String(yest.getMonth() + 1).padStart(2, "0")}-${String(yest.getDate()).padStart(2, "0")}`;
    if (dateStr === todayStr) return `Bugün · ${label}`;
    if (dateStr === yestStr) return `Dün · ${label}`;
    return label;
  }

  function avatarHtml(name, color, size = "sm") {
    const bg = color || "#48A6B8";
    return `<span class="avatar ${size}" style="background:${esc(bg)}">${esc(initials(name))}</span>`;
  }

  function renderIcons() {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  function showToast(message, type = "info") {
    const container = document.getElementById("toast-container");
    if (!container) return;
    const iconMap = {
      success: "check-circle-2",
      error: "alert-circle",
      info: "info",
    };
    const el = document.createElement("div");
    el.className = `toast toast-${type}`;
    el.innerHTML = `<i data-lucide="${iconMap[type] || "info"}"></i><span>${esc(message)}</span>`;
    container.appendChild(el);
    renderIcons();
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(-6px)";
      el.style.transition = "opacity 0.2s ease, transform 0.2s ease";
      setTimeout(() => el.remove(), 220);
    }, 3200);
  }

  return {
    MONTHS_TR,
    AVATAR_PALETTE,
    esc,
    initials,
    formatTL,
    kurusToInput,
    parseTLToKurus,
    splitKurusPreview,
    formatDateTime,
    formatShortDate,
    formatRemainingHours,
    monthLabel,
    formatDayHeading,
    avatarHtml,
    renderIcons,
    showToast,
  };
})();
