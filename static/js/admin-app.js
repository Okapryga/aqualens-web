const adminNavBtns = document.querySelectorAll(".admin-nav-btn");
const adminTabPanels = document.querySelectorAll(".admin-tab-panel");
const adminMainScroll = document.getElementById("adminMainScroll");

function switchAdminTab(tabId) {
  adminTabPanels.forEach((p) => {
    p.classList.toggle("hidden", p.id !== `tab-${tabId}`);
  });
  adminNavBtns.forEach((b) => {
    const active = b.dataset.adminTab === tabId;
    b.className = active
      ? "admin-nav-btn flex items-center gap-2.5 px-3 py-2.5 rounded bg-primary-container text-on-primary-container text-sm font-semibold text-left transition-colors"
      : "admin-nav-btn flex items-center gap-2.5 px-3 py-2.5 rounded text-on-surface-variant hover:bg-surface-container-low hover:text-on-surface text-sm font-semibold text-left transition-colors";
  });
  if (adminMainScroll) adminMainScroll.scrollTop = 0;
}

adminNavBtns.forEach((b) => {
  b.addEventListener("click", () => switchAdminTab(b.dataset.adminTab));
});

const kpiTotal = document.getElementById("kpiTotal");
const kpiFreshRate = document.getElementById("kpiFreshRate");
const kpiAgreement = document.getElementById("kpiAgreement");
const kpiArucoRate = document.getElementById("kpiArucoRate");
const kpiAvgLength = document.getElementById("kpiAvgLength");
const kpiLatency = document.getElementById("kpiLatency");
const kpiDevice = document.getElementById("kpiDevice");

const dailyTrendContainer = document.getElementById("dailyTrendContainer");
const distSegarTxt = document.getElementById("distSegarTxt");
const distSegarBar = document.getElementById("distSegarBar");
const distKurangTxt = document.getElementById("distKurangTxt");
const distKurangBar = document.getElementById("distKurangBar");
const distBusukTxt = document.getElementById("distBusukTxt");
const distBusukBar = document.getElementById("distBusukBar");

const sizeKecilCount = document.getElementById("sizeKecilCount");
const sizeSedangCount = document.getElementById("sizeSedangCount");
const sizeBesarCount = document.getElementById("sizeBesarCount");

const skinHealthMeta = document.getElementById("skinHealthMeta");
const eyeHealthMeta = document.getElementById("eyeHealthMeta");
const arucoHealthMeta = document.getElementById("arucoHealthMeta");

const setSkinEngine = document.getElementById("setSkinEngine");
const setEyeEngine = document.getElementById("setEyeEngine");
const settingsForm = document.getElementById("settingsForm");
const settingsSavedMsg = document.getElementById("settingsSavedMsg");

const adminLogsBody = document.getElementById("adminLogsBody");
const adminUsersBody = document.getElementById("adminUsersBody");
const dbBackendBadge = document.getElementById("dbBackendBadge");
const btnRefreshAnalytics = document.getElementById("btnRefreshAnalytics");

function badge(label, conf) {
  if (!label) return '<span class="text-on-surface-variant">-</span>';
  const map = {
    segar: ["Segar", "bg-success-container text-on-success-container"],
    kurang_segar: ["Kurang Segar", "bg-warning-container text-on-warning-container"],
    busuk: ["Busuk", "bg-error-container text-on-error-container"],
  };
  const [txt, cls] = map[label] || [label, "bg-surface-container-low text-on-surface"];
  const c = conf != null ? ` (${conf}%)` : "";
  return `<span class="inline-flex px-2 py-0.5 rounded-full text-[11px] font-semibold ${cls} tabular-nums">${txt}${c}</span>`;
}

async function loadAnalytics() {
  try {
    const res = await fetch("/api/admin/analytics?days=7");
    if (res.status === 401 || res.status === 403) {
      window.location.href = "/login";
      return;
    }
    const rawText = await res.text();
    let data = {};
    try { data = JSON.parse(rawText); } catch { throw new Error("Respons server tidak valid."); }
    if (!res.ok) throw new Error(data.detail || "Gagal memuat data.");

    const k = data.kpis || {};
    kpiTotal.textContent = k.total_inspections ?? 0;
    kpiFreshRate.textContent = `${k.fresh_rate_pct ?? 0}%`;
    kpiAgreement.textContent = k.skin_eye_pairs ? `Kulit-Mata: ${k.skin_eye_agreement_pct}%` : "Kulit-Mata: -";
    kpiArucoRate.textContent = `${k.aruco_success_pct ?? 0}%`;
    kpiAvgLength.textContent = `Rata-rata: ${k.avg_length_cm ?? 0} cm`;
    kpiLatency.textContent = `${k.avg_latency_ms ?? 0} ms`;

    const h = data.models_health || {};
    kpiDevice.textContent = String(h.device || "cpu").toUpperCase();
    skinHealthMeta.textContent = `${h.skin_finetune_folds || 0} fold DenseNet121 • Hybrid SVM ${h.skin_hybrid_ready ? "Siap" : "Tidak"}`;
    eyeHealthMeta.textContent = `${(h.eye_models || []).length} arsitektur (${(h.eye_models || []).join(", ") || "-"})`;

    // Freshness distribution
    const f = data.freshness_distribution || {};
    const fTotal = (f.segar || 0) + (f.kurang_segar || 0) + (f.busuk || 0);
    const pct = (n) => (fTotal > 0 ? Math.round((n / fTotal) * 100) : 0);
    distSegarTxt.textContent = `${f.segar || 0} (${pct(f.segar || 0)}%)`;
    distSegarBar.style.width = `${pct(f.segar || 0)}%`;
    distKurangTxt.textContent = `${f.kurang_segar || 0} (${pct(f.kurang_segar || 0)}%)`;
    distKurangBar.style.width = `${pct(f.kurang_segar || 0)}%`;
    distBusukTxt.textContent = `${f.busuk || 0} (${pct(f.busuk || 0)}%)`;
    distBusukBar.style.width = `${pct(f.busuk || 0)}%`;

    // Size distribution
    const s = data.size_distribution || {};
    sizeKecilCount.textContent = s.Kecil || 0;
    sizeSedangCount.textContent = s.Sedang || 0;
    sizeBesarCount.textContent = s.Besar || 0;

    // Daily trend bar chart
    const trend = data.daily_trend || [];
    if (!trend.length) {
      dailyTrendContainer.innerHTML = '<span class="text-xs text-on-surface-variant">Belum ada data inspeksi harian. Jalankan pemeriksaan di /app untuk melihat grafik.</span>';
    } else {
      const maxVal = Math.max(1, ...trend.map((d) => d.total || 0));
      dailyTrendContainer.innerHTML = trend.map((d) => {
        const hPct = Math.max(10, Math.round((d.total / maxVal) * 100));
        return `
          <div class="flex-1 flex flex-col items-center gap-1.5">
            <span class="text-[11px] font-bold text-on-surface tabular-nums">${d.total}</span>
            <div class="w-full max-w-[44px] h-32 bg-surface-container-low rounded-t flex items-end overflow-hidden border border-outline">
              <div style="height:${hPct}%" class="w-full bg-gradient-to-t from-primary to-secondary rounded-t"></div>
            </div>
            <span class="text-[10px] text-on-surface-variant tabular-nums">${d.date.slice(5)}</span>
          </div>
        `;
      }).join("");
    }

    // Settings
    const cfg = data.settings || {};
    if (cfg.default_skin_engine && setSkinEngine) setSkinEngine.value = cfg.default_skin_engine;
    if (cfg.default_eye_engine && setEyeEngine) setEyeEngine.value = cfg.default_eye_engine;
    arucoHealthMeta.textContent = "Deteksi Otomatis Aktif";

    const isSuperAdmin = data.current_role === "super_admin";
    const currentAdminInfo = document.getElementById("currentAdminInfo");
    if (currentAdminInfo && data.current_admin) {
      currentAdminInfo.textContent = `${data.current_admin_name || data.current_admin} (${data.current_admin})`;
      currentAdminInfo.classList.remove("hidden");
    }
    const sidebarRoleBadge = document.getElementById("sidebarRoleBadge");
    if (sidebarRoleBadge) {
      sidebarRoleBadge.textContent = isSuperAdmin ? "SUPER ADMIN" : "ADMIN";
      sidebarRoleBadge.className = isSuperAdmin
        ? "px-2 py-0.5 rounded bg-primary text-on-primary text-[10px] font-bold"
        : "px-2 py-0.5 rounded bg-on-surface text-surface-container text-[11px] font-bold";
    }
    const addAdminWrap = document.getElementById("addAdminWrap");
    if (addAdminWrap) {
      addAdminWrap.classList.toggle("hidden", !isSuperAdmin);
    }

    // Database backend & Users table
    if (dbBackendBadge) {
      dbBackendBadge.textContent = data.db_backend === "mysql_laragon"
        ? "Database: MySQL Laragon (aqualens)"
        : "Database: SQLite Lokal";
    }
    if (adminUsersBody) {
      const esc = (v) => String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
      const users = data.users || [];
      if (!users.length) {
        adminUsersBody.innerHTML = '<tr><td colspan="7" class="py-6 text-center text-on-surface-variant">Belum ada akun terdaftar.</td></tr>';
      } else {
        adminUsersBody.innerHTML = users.map((u) => {
          let roleBadge = '<span class="px-2 py-0.5 rounded-full bg-primary-container text-on-primary-container text-[11px] font-semibold">user</span>';
          if (u.role === "super_admin") {
            roleBadge = '<span class="px-2 py-0.5 rounded-full bg-primary text-on-primary text-[11px] font-semibold">super_admin</span>';
          } else if (u.role === "admin") {
            roleBadge = '<span class="px-2 py-0.5 rounded-full bg-on-surface text-surface-container text-[11px] font-semibold">admin</span>';
          }
          const prov = u.auth_provider === "google" ? "Google" : "Lokal";
          const nextRole = u.role === "admin" ? "user" : "admin";
          const actionLabel = u.role === "admin" ? "Jadikan User" : "Jadikan Admin";
          let actionBtn = '<span class="text-[11px] text-on-surface-variant">Hanya Super Admin</span>';
          if (u.role === "super_admin") {
            actionBtn = '<span class="text-[11px] font-semibold text-primary">Super Admin (1)</span>';
          } else if (isSuperAdmin && (u.email || u.username) !== data.current_admin) {
            actionBtn = `<button type="button" onclick="toggleUserRole(${Number(u.id)}, '${nextRole}')" class="px-2.5 py-1 rounded border border-outline-strong text-[11px] font-semibold hover:bg-surface-container-low">${actionLabel}</button>`;
          }
          return `
            <tr class="hover:bg-surface-container-low">
              <td class="py-2.5 px-4 font-semibold tabular-nums">#${Number(u.id)}</td>
              <td class="py-2.5 px-4 font-semibold text-on-surface">${esc(u.email || u.username)}</td>
              <td class="py-2.5 px-4">${esc(u.full_name || "-")}</td>
              <td class="py-2.5 px-4">${roleBadge}</td>
              <td class="py-2.5 px-4">${prov}</td>
              <td class="py-2.5 px-4 text-right font-semibold tabular-nums">${Number(u.total_scans ?? 0)}</td>
              <td class="py-2.5 px-4 text-right">${actionBtn}</td>
            </tr>
          `;
        }).join("");
      }
    }

    // Logs table
    const logs = data.recent_logs || [];
    const escLog = (v) => String(v ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
    if (!logs.length) {
      adminLogsBody.innerHTML = '<tr><td colspan="10" class="py-6 text-center text-on-surface-variant">Belum ada log inspeksi.</td></tr>';
    } else {
      adminLogsBody.innerHTML = logs.map((r) => {
        const dt = escLog((r.created_at || "").replace("T", " ").slice(0, 16));
        const userCell = r.user_id != null
          ? `<div class="font-semibold text-on-surface">${escLog(r.user_full_name || r.user_username || "Pengguna")}</div><div class="text-[11px] text-on-surface-variant">${escLog(r.user_email || r.user_username || "-")}</div>`
          : '<span class="inline-flex px-2 py-0.5 rounded-full bg-surface-container-low border border-outline text-[11px] font-semibold text-on-surface-variant">Tamu</span>';
        const fileCell = escLog(r.filename || "-");
        const sizeTxt = r.length_cm != null
          ? `${Number(r.length_cm)} x ${Number(r.width_cm)} cm ${r.aruco_detected ? `<span class="text-success font-semibold">(ArUco #${Number(r.aruco_id)})</span>` : '<span class="text-on-surface-variant">(Nampan)</span>'}`
          : "-";
        return `
          <tr class="hover:bg-surface-container-low">
            <td class="py-2.5 px-4 font-semibold tabular-nums">#${Number(r.id)}</td>
            <td class="py-2.5 px-4">${userCell}</td>
            <td class="py-2.5 px-4 max-w-[160px] truncate text-on-surface-variant" title="${fileCell}">${fileCell}</td>
            <td class="py-2.5 px-4 tabular-nums text-on-surface-variant whitespace-nowrap">${dt}</td>
            <td class="py-2.5 px-4">${escLog(r.mode)}</td>
            <td class="py-2.5 px-4">${badge(r.overall_label, r.overall_confidence)}</td>
            <td class="py-2.5 px-4">${badge(r.skin_label, r.skin_confidence)}</td>
            <td class="py-2.5 px-4">${badge(r.eye_label, r.eye_confidence)}</td>
            <td class="py-2.5 px-4 tabular-nums">${sizeTxt}</td>
            <td class="py-2.5 px-4 text-right tabular-nums">${Number(r.processing_ms ?? 0)} ms</td>
          </tr>
        `;
      }).join("");
    }
  } catch (err) {
    const safeMsg = String(err.message || "Kesalahan jaringan").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    adminLogsBody.innerHTML = `<tr><td colspan="10" class="py-6 text-center text-error">Gagal memuat analitik: ${safeMsg}</td></tr>`;
  }
}

settingsForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    default_skin_engine: setSkinEngine.value,
    default_eye_engine: setEyeEngine.value,
  };
  const res = await fetch("/api/admin/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    settingsSavedMsg.classList.remove("hidden");
    setTimeout(() => settingsSavedMsg.classList.add("hidden"), 2500);
    loadAnalytics();
  }
});

btnRefreshAnalytics.addEventListener("click", loadAnalytics);

window.toggleUserRole = async function (userId, nextRole) {
  const res = await fetch(`/api/admin/users/${userId}/role`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role: nextRole }),
  });
  if (res.status === 401 || res.status === 403) {
    window.location.href = "/login";
    return;
  }
  if (res.ok) loadAnalytics();
};

const addAdminForm = document.getElementById("addAdminForm");
const addAdminMsg = document.getElementById("addAdminMsg");
if (addAdminForm) {
  addAdminForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    addAdminMsg.classList.add("hidden");
    const res = await fetch("/api/admin/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: document.getElementById("newAdminEmail").value,
        full_name: document.getElementById("newAdminName").value,
        password: document.getElementById("newAdminPassword").value,
      }),
    });
    const rawText = await res.text();
    let data = {};
    try { data = JSON.parse(rawText); } catch { data = { detail: "Respons server tidak valid." }; }
    addAdminMsg.classList.remove("hidden");
    if (res.ok) {
      addAdminMsg.className = "mt-2 text-xs font-semibold text-success";
      addAdminMsg.textContent = `Admin ${data.user.email} berhasil ditambahkan.`;
      addAdminForm.reset();
      loadAnalytics();
    } else {
      addAdminMsg.className = "mt-2 text-xs font-semibold text-error";
      addAdminMsg.textContent = data.detail || "Gagal menambahkan admin.";
    }
  });
}

const btnAdminLogout = document.getElementById("btnAdminLogout");
if (btnAdminLogout) {
  btnAdminLogout.addEventListener("click", async () => {
    await fetch("/api/auth/logout", { method: "POST" });
    window.location.href = "/login";
  });
}
loadAnalytics();
// Cek live status sesi tiap 20 detik agar admin yang diturunkan ke user langsung keluar otomatis
setInterval(loadAnalytics, 20000);
