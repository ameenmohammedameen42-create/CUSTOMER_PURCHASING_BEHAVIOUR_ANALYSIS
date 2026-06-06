// customer-detail.js — Customer profile with stats, charts, order timeline
(async function () {
  if (!requireAuth()) return;
  const params = new URLSearchParams(window.location.search);
  const id = params.get("id");
  if (!id) { window.location.href = "/customers.html"; return; }

  const body = `
    <div style="margin-bottom:14px"><a href="/customers.html" data-testid="back-link"><i class="fa-solid fa-arrow-left"></i> Back to customers</a></div>
    <div id="header"></div>
    <div class="kpi-grid" id="stats"></div>
    <div class="grid-2">
      <div class="card"><div class="card-header"><h3 class="card-title">Monthly Spend</h3></div>
        <div class="chart-wrap"><canvas id="monthlyChart" data-testid="monthly-chart"></canvas></div></div>
      <div class="card"><div class="card-header"><h3 class="card-title">Category Breakdown</h3></div>
        <div class="chart-wrap"><canvas id="categoryChart" data-testid="category-chart"></canvas></div></div>
    </div>
    <div class="card"><div class="card-header"><h3 class="card-title">Order Timeline</h3></div>
      <div class="table-wrap"><table class="table" data-testid="timeline-table">
        <thead><tr><th>Date</th><th>Product</th><th>Category</th><th>Qty</th><th>Amount</th><th>Status</th></tr></thead>
        <tbody id="timelineBody"><tr><td colspan="6"><div class="loader"></div></td></tr></tbody>
      </table></div>
    </div>
  `;
  mountShell("customers", "Customer Profile", body);

  try {
    const d = await apiJson(`/customers/${id}/details`);
    const c = d.customer;
    document.getElementById("header").innerHTML = `
      <div class="card" data-testid="customer-header">
        <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap">
          <div style="width:56px;height:56px;border-radius:14px;background:var(--primary);color:#fff;display:grid;place-items:center;font-size:22px;font-weight:700">${c.name[0]}</div>
          <div style="flex:1;min-width:200px">
            <h2 style="margin:0 0 4px;font-size:22px" data-testid="customer-name">${c.name}</h2>
            <div class="muted">${c.email}${c.phone ? " • " + c.phone : ""}</div>
            <div style="margin-top:6px">
              <span class="badge ${segmentBadgeClass(c.segment)}">${c.segment || "New"}</span>
              ${c.city ? `<span class="badge badge-loyal" style="margin-left:6px">${c.city}, ${c.country || ""}</span>` : ""}
              ${c.age ? `<span class="badge badge-regular" style="margin-left:6px">Age ${c.age}</span>` : ""}
              ${c.gender ? `<span class="badge badge-new" style="margin-left:6px">${c.gender}</span>` : ""}
            </div>
          </div>
          <div class="muted">Joined ${c.created_at ? new Date(c.created_at).toLocaleDateString() : "-"}</div>
        </div>
      </div>`;
    document.getElementById("stats").innerHTML = `
      <div class="kpi"><div><div class="kpi-label">Total Spent</div><div class="kpi-value" data-testid="total-spent">${formatCurrency(d.stats.total_spent)}</div></div><div class="kpi-icon"><i class="fa-solid fa-dollar-sign"></i></div></div>
      <div class="kpi green"><div><div class="kpi-label">Orders</div><div class="kpi-value" data-testid="order-count">${d.stats.order_count}</div></div><div class="kpi-icon"><i class="fa-solid fa-cart-shopping"></i></div></div>
      <div class="kpi amber"><div><div class="kpi-label">Avg Order Value</div><div class="kpi-value">${formatCurrency(d.stats.avg_order_value)}</div></div><div class="kpi-icon"><i class="fa-solid fa-coins"></i></div></div>
      <div class="kpi purple"><div><div class="kpi-label">Last Order</div><div class="kpi-value" style="font-size:18px">${d.stats.last_order ? new Date(d.stats.last_order).toLocaleDateString() : "—"}</div></div><div class="kpi-icon"><i class="fa-solid fa-calendar"></i></div></div>
    `;
    if (d.monthly.length) {
      new Chart(document.getElementById("monthlyChart"), {
        type: "bar",
        data: { labels: d.monthly.map(m => m.month),
          datasets: [{ label: "Spend ($)", data: d.monthly.map(m => m.amount), backgroundColor: "#2563EB" }] },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
      });
    }
    if (d.categories.length) {
      new Chart(document.getElementById("categoryChart"), {
        type: "doughnut",
        data: { labels: d.categories.map(c => c.category),
          datasets: [{ data: d.categories.map(c => c.amount),
            backgroundColor: ["#2563EB","#10B981","#F59E0B","#8B5CF6","#EF4444","#0EA5E9","#F472B6","#22C55E","#A78BFA","#F97316"] }] },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "right" } } },
      });
    }
    const tbody = document.getElementById("timelineBody");
    if (!d.timeline.length) { tbody.innerHTML = `<tr><td colspan="6"><p class="empty-state"><i class="fa-solid fa-cart-shopping"></i>No orders yet</p></td></tr>`; return; }
    tbody.innerHTML = d.timeline.map(o => `
      <tr><td>${new Date(o.order_date).toLocaleDateString()}</td><td><strong>${o.product}</strong></td>
      <td>${o.category}</td><td>${o.quantity}</td>
      <td><strong>${formatCurrency(o.amount)}</strong></td>
      <td><span class="badge ${o.status === "completed" ? "badge-regular" : o.status === "refunded" ? "badge-atrisk" : "badge-medium"}">${o.status}</span></td></tr>
    `).join("");
  } catch (e) { showToast(e.message, "error"); }
})();
