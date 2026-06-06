// auth.js — token + user storage and helpers
const TOKEN_KEY = "buylytics_token";
const USER_KEY = "buylytics_user";

function saveAuth(token, user) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}
function getToken() { return localStorage.getItem(TOKEN_KEY); }
function getUser() {
  try { return JSON.parse(localStorage.getItem(USER_KEY) || "null"); }
  catch { return null; }
}
function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}
function getAuthHeaders() {
  const token = getToken();
  return {
    "Content-Type": "application/json",
    "Authorization": `Bearer ${token}`,
  };
}
function requireAuth() {
  if (!getToken()) {
    window.location.href = "/login.html";
    return false;
  }
  return true;
}
function requireAdmin() {
  if (!requireAuth()) return false;
  const u = getUser();
  if (!u || u.role !== "admin") {
    showToast("Admin access required", "error");
    setTimeout(() => (window.location.href = "/dashboard.html"), 800);
    return false;
  }
  return true;
}
async function apiFetch(path, options = {}) {
  const res = await fetch(window.API_URL + path, {
    ...options,
    headers: {
      ...getAuthHeaders(),
      ...(options.headers || {}),
    },
  });
  if (res.status === 401) {
    clearAuth();
    window.location.href = "/login.html";
    throw new Error("Unauthorized");
  }
  return res;
}
async function apiJson(path, options = {}) {
  const res = await apiFetch(path, options);
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    const msg = (data && data.msg) || `Request failed (${res.status})`;
    throw new Error(msg);
  }
  return data;
}

function showToast(msg, type = "info", duration = 3000) {
  let container = document.querySelector(".toast-container");
  if (!container) {
    container = document.createElement("div");
    container.className = "toast-container";
    container.setAttribute("data-testid", "toast-container");
    document.body.appendChild(container);
  }
  const t = document.createElement("div");
  t.className = `toast ${type}`;
  t.textContent = msg;
  t.setAttribute("data-testid", `toast-${type}`);
  container.appendChild(t);
  setTimeout(() => t.remove(), duration);
}

function logout() {
  // best effort
  fetch(window.API_URL + "/logout", { method: "POST", headers: getAuthHeaders() })
    .catch(() => {})
    .finally(() => {
      clearAuth();
      window.location.href = "/login.html";
    });
}

// Sidebar rendering shared across pages
function renderSidebar(activeKey) {
  const user = getUser() || { name: "User", role: "user" };
  const isAdmin = user.role === "admin";
  const items = [
    { key: "dashboard", label: "Dashboard", href: "/dashboard.html", icon: "fa-chart-line" },
    { key: "customers", label: "Customers", href: "/customers.html", icon: "fa-users" },
    { key: "predictions", label: "ML Predictions", href: "/predictions.html", icon: "fa-brain" },
    { key: "reports", label: "Reports", href: "/reports.html", icon: "fa-file-lines" },
  ];
  if (isAdmin) items.push({ key: "admin", label: "Admin Panel", href: "/admin.html", icon: "fa-shield-halved" });

  const sidebar = `
    <aside class="sidebar" data-testid="sidebar">
      <div class="sidebar-brand">
        <div class="sidebar-brand-icon">B</div>
        <div class="sidebar-brand-name">Buylytics</div>
      </div>
      <nav class="sidebar-nav" data-testid="sidebar-nav">
        ${items.map(i => `
          <a href="${i.href}" class="${activeKey === i.key ? "active" : ""}" data-testid="nav-${i.key}">
            <i class="fa-solid ${i.icon}"></i><span>${i.label}</span>
          </a>
        `).join("")}
      </nav>
      <div class="sidebar-footer">
        <div class="sidebar-user" data-testid="sidebar-user-name">${user.name || "User"}</div>
        <div>${user.email || ""}</div>
      </div>
    </aside>
  `;
  return sidebar;
}

function renderTopbar(title) {
  const user = getUser() || {};
  return `
    <header class="topbar">
      <h1 class="page-title" data-testid="page-title">${title}</h1>
      <div class="topbar-actions">
        <div class="user-chip" data-testid="user-chip">
          <i class="fa-solid fa-user"></i>
          <span data-testid="user-chip-name">${user.name || "User"}</span>
          <span class="role-badge ${user.role === "admin" ? "" : "user"}" data-testid="user-chip-role">${user.role || "user"}</span>
        </div>
        <button class="btn btn-outline" onclick="logout()" data-testid="logout-button">
          <i class="fa-solid fa-arrow-right-from-bracket"></i> Logout
        </button>
      </div>
    </header>
  `;
}

function mountShell(activeKey, title, bodyHtml) {
  document.getElementById("app").innerHTML = `
    <div class="app">
      ${renderSidebar(activeKey)}
      <div class="main">
        ${renderTopbar(title)}
        <div class="content" data-testid="page-content">${bodyHtml}</div>
      </div>
    </div>
  `;
}

function formatCurrency(n) {
  if (n == null || isNaN(n)) return "$0.00";
  return "$" + Number(n).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}
function formatNumber(n) {
  if (n == null || isNaN(n)) return "0";
  return Number(n).toLocaleString();
}
function segmentBadgeClass(seg) {
  if (!seg) return "badge-new";
  const s = seg.toLowerCase();
  if (s.includes("vip")) return "badge-vip";
  if (s.includes("loyal")) return "badge-loyal";
  if (s.includes("regular")) return "badge-regular";
  if (s.includes("risk")) return "badge-atrisk";
  return "badge-new";
}
