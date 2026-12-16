(async function initNavAuth() {
  const slot = document.getElementById("navUserSlot");
  if (!slot) return;

  const { escapeHtml } = window.AquaUtils;

  try {
    const res = await fetch("/api/auth/me");
    const data = await res.json();
    const isAuth = Boolean(data.authenticated && data.user);
    const isAdminRole = isAuth && (data.user.role === "admin" || data.user.role === "super_admin");

    document.querySelectorAll("[data-auth-guest-only]").forEach((el) => {
      el.classList.toggle("hidden", isAuth);
    });
    document.querySelectorAll("[data-auth-user-only]").forEach((el) => {
      el.classList.toggle("hidden", !isAuth);
    });
    document.querySelectorAll("[data-auth-admin-only]").forEach((el) => {
      el.classList.toggle("hidden", !isAdminRole);
    });

    if (!isAuth) {
      slot.innerHTML = `
        <a href="/login" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border border-outline-strong bg-surface-container text-xs font-semibold text-on-surface hover:bg-surface-container-low transition-colors">
          <span class="material-symbols-outlined text-base text-primary" aria-hidden="true">account_circle</span>
          <span>Masuk / Daftar</span>
        </a>
      `;
      return;
    }

    const u = data.user;
    const safeName = escapeHtml(u.full_name || u.username);
    const safeEmail = escapeHtml(u.email || u.username);
    const roleLabel = u.role === "super_admin" ? "Super Admin" : u.role === "admin" ? "Admin" : "Pengguna";
    const isAdmin = u.role === "admin" || u.role === "super_admin";
    const dashLabel = u.role === "super_admin" ? "Dashboard Super Admin" : "Dashboard Admin";
    const safeAvatar = u.avatar_url && /^(\/|https:\/\/)/.test(u.avatar_url) ? escapeHtml(u.avatar_url) : "";

    const avatarHtml = safeAvatar
      ? `<img src="${safeAvatar}" alt="Foto Profil" class="w-9 h-9 rounded-full object-cover border border-outline-strong shadow-sm" />`
      : `<span class="w-9 h-9 rounded-full bg-primary text-on-primary flex items-center justify-center shadow-sm"><span class="material-symbols-outlined text-xl" aria-hidden="true">person</span></span>`;

    slot.innerHTML = `
      <div class="relative" id="profileMenuWrap">
        <button type="button" id="profileMenuBtn" aria-expanded="false" aria-label="Menu Profil" title="${safeName}" class="rounded-full focus:outline-none focus:ring-2 focus:ring-primary hover:opacity-90 transition-opacity">
          ${avatarHtml}
        </button>

        <div id="profileDropdown" class="hidden absolute right-0 mt-2 w-60 rounded-lg bg-surface-container border border-outline shadow-lg py-2 z-50">
          <div class="px-4 py-2 border-b border-outline">
            <div class="text-xs font-bold text-on-surface truncate">${safeName}</div>
            <div class="text-[11px] text-on-surface-variant truncate">${safeEmail}</div>
            <span class="inline-flex mt-1 px-2 py-0.5 rounded-full bg-primary-container text-on-primary-container text-[10px] font-semibold">${roleLabel}</span>
          </div>
          <div class="py-1">
            <a href="/profile" class="flex items-center gap-2.5 px-4 py-2 text-xs font-semibold text-on-surface hover:bg-surface-container-low">
              <span class="material-symbols-outlined text-base text-primary" aria-hidden="true">edit</span>
              <span>Edit Profil</span>
            </a>
            ${isAdmin ? `
            <a href="/admin" class="flex items-center gap-2.5 px-4 py-2 text-xs font-semibold text-on-surface hover:bg-surface-container-low">
              <span class="material-symbols-outlined text-base text-primary" aria-hidden="true">dashboard</span>
              <span>${dashLabel}</span>
            </a>` : ""}
          </div>
          <div class="border-t border-outline pt-1">
            <button type="button" id="navLogoutBtn" class="w-full text-left flex items-center gap-2.5 px-4 py-2 text-xs font-semibold text-error hover:bg-error-container">
              <span class="material-symbols-outlined text-base" aria-hidden="true">logout</span>
              <span>Keluar</span>
            </button>
          </div>
        </div>
      </div>
    `;

    const btn = document.getElementById("profileMenuBtn");
    const menu = document.getElementById("profileDropdown");
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const open = !menu.classList.contains("hidden");
      menu.classList.toggle("hidden", open);
      btn.setAttribute("aria-expanded", open ? "false" : "true");
    });
    document.addEventListener("click", () => {
      menu.classList.add("hidden");
      btn.setAttribute("aria-expanded", "false");
    });
    document.getElementById("navLogoutBtn").addEventListener("click", async () => {
      await fetch("/api/auth/logout", { method: "POST" });
      window.location.href = "/";
    });
  } catch {
    // ignore
  }
})();
