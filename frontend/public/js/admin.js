// admin.js — Users, activity logs, system stats
(async function () {
  if (!requireAdmin()) return;
  const body = `
    <div class="kpi-grid" id="statsGrid" data-testid="admin-stats">
      <div class="kpi"><div><div class="kpi-label">Users</div><div class="kpi-value"><div class="skeleton" style="width:60px;height:28px"></div></div></div><div class="kpi-icon"><i class="fa-solid fa-user-shield"></i></div></div>
      <div class="kpi green"><div><div class="kpi-label">Customers</div><div class="kpi-value"><div class="skeleton" style="width:60px;height:28px"></div></div></div><div class="kpi-icon"><i class="fa-solid fa-users"></i></div></div>
      <div class="kpi amber"><div><div class="kpi-label">Orders</div><div class="kpi-value"><div class="skeleton" style="width:60px;height:28px"></div></div></div><div class="kpi-icon"><i class="fa-solid fa-cart-shopping"></i></div></div>
      <div class="kpi purple"><div><div class="kpi-label">Activity Logs</div><div class="kpi-value"><div class="skeleton" style="width:60px;height:28px"></div></div></div><div class="kpi-icon"><i class="fa-solid fa-clipboard-list"></i></div></div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header"><h3 class="card-title">Users</h3></div>
        <div class="table-wrap"><table class="table" data-testid="admin-users-table">
          <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Joined</th><th>Actions</th></tr></thead>
          <tbody id="usersBody"><tr><td colspan="5"><div class="loader"></div></td></tr></tbody>
        </table></div>
      </div>
      <div class="card">
        <div class="card-header"><h3 class="card-title">Activity Logs</h3></div>
        <div class="table-wrap" style="max-height:520px;overflow-y:auto"><table class="table" data-testid="activity-logs-table">
          <thead><tr><th>Time</th><th>User</th><th>Action</th><th>Detail</th></tr></thead>
          <tbody id="logsBody"><tr><td colspan="4"><div class="loader"></div></td></tr></tbody>
        </table></div>
      </div>
    </div>
  `;
  mountShell("admin", "Admin Panel", body);

  async function loadAll() {
    try {
      const [stats, users, logs] = await Promise.all([
        apiJson("/admin/stats"),
        apiJson("/admin/users"),
        apiJson("/admin/activity-logs"),
      ]);
      document.getElementById("statsGrid").innerHTML = `
        <div class="kpi"><div><div class="kpi-label">Users</div><div class="kpi-value" data-testid="stat-users">${stats.users}</div></div><div class="kpi-icon"><i class="fa-solid fa-user-shield"></i></div></div>
        <div class="kpi green"><div><div class="kpi-label">Customers</div><div class="kpi-value" data-testid="stat-customers">${stats.customers}</div></div><div class="kpi-icon"><i class="fa-solid fa-users"></i></div></div>
        <div class="kpi amber"><div><div class="kpi-label">Orders</div><div class="kpi-value" data-testid="stat-orders">${stats.orders}</div></div><div class="kpi-icon"><i class="fa-solid fa-cart-shopping"></i></div></div>
        <div class="kpi purple"><div><div class="kpi-label">Activity Logs</div><div class="kpi-value" data-testid="stat-logs">${stats.logs}</div></div><div class="kpi-icon"><i class="fa-solid fa-clipboard-list"></i></div></div>
      `;
      document.getElementById("usersBody").innerHTML = users.map(u => `
        <tr data-testid="user-row-${u.id}">
          <td><strong>${u.name}</strong></td><td>${u.email}</td>
          <td><span class="badge ${u.role === "admin" ? "badge-vip" : "badge-loyal"}">${u.role}</span></td>
          <td>${u.created_at ? new Date(u.created_at).toLocaleDateString() : "-"}</td>
          <td>
            <button class="btn btn-outline" style="padding:6px 10px" onclick="toggleRole(${u.id}, '${u.role}')" data-testid="toggle-role-${u.id}"><i class="fa-solid fa-arrows-rotate"></i></button>
            <button class="btn btn-danger" style="padding:6px 10px" onclick="deleteUser(${u.id})" data-testid="delete-user-${u.id}"><i class="fa-solid fa-trash"></i></button>
          </td>
        </tr>`).join("");
      document.getElementById("logsBody").innerHTML = logs.length ? logs.map(l => `
        <tr><td>${new Date(l.created_at).toLocaleString()}</td><td>${l.user_email || "-"}</td>
        <td><span class="badge badge-loyal">${l.action}</span></td><td>${l.detail || "-"}</td></tr>`).join("")
        : `<tr><td colspan="4"><p class="empty-state"><i class="fa-solid fa-inbox"></i>No activity yet</p></td></tr>`;
    } catch (e) { showToast(e.message, "error"); }
  }
  loadAll();

  window.toggleRole = async function (id, current) {
    const role = current === "admin" ? "user" : "admin";
    try {
      await apiJson(`/admin/users/${id}/role`, { method: "PUT", body: JSON.stringify({ role }) });
      showToast(`Role set to ${role}`, "success");
      loadAll();
    } catch (e) { showToast(e.message, "error"); }
  };
  window.deleteUser = async function (id) {
    if (!confirm("Delete this user?")) return;
    try {
      await apiJson(`/admin/users/${id}`, { method: "DELETE" });
      showToast("User deleted", "success");
      loadAll();
    } catch (e) { showToast(e.message, "error"); }
  };
})();
