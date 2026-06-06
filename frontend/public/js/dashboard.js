// dashboard.js — analytics overview
(async function () {
  if (!requireAuth()) return;
  const body = `
    <div class="kpi-grid" id="kpiGrid" data-testid="kpi-grid">
      ${["primary", "green", "amber", "purple"].map(c => `
        <div class="kpi ${c === "primary" ? "" : c}"><div><div class="kpi-label"><div class="skeleton" style="width:120px"></div></div><div class="kpi-value"><div class="skeleton" style="width:80px;height:28px"></div></div></div><div class="kpi-icon"><i class="fa-solid fa-circle-notch fa-spin"></i></div></div>
      `).join("")}
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header"><h3 class="card-title">Monthly Sales Trend</h3><span class="muted">Last 12 months</span></div>
        <div class="chart-wrap"><canvas id="salesChart" data-testid="sales-chart"></canvas></div>
      </div>
      <div class="card">
        <div class="card-header"><h3 class="card-title">Customer Age Distribution</h3></div>
        <div class="chart-wrap"><canvas id="ageChart" data-testid="age-chart"></canvas></div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <div class="card-header"><h3 class="card-title">Sales by Category</h3></div>
        <div class="chart-wrap"><canvas id="categoryChart" data-testid="category-chart"></canvas></div>
      </div>
      <div class="card">
        <div class="card-header"><h3 class="card-title">Top Products</h3></div>
        <div id="topProducts" data-testid="top-products"></div>
      </div>
    </div>

    <div class="card">
      <div class="card-header"><h3 class="card-title">Recent Customers</h3><a href="/customers.html">View all</a></div>
      <div class="table-wrap">
        <table class="table" data-testid="recent-customers-table">
          <thead><tr><th>Name</th><th>Email</th><th>City</th><th>Segment</th><th>Joined</th></tr></thead>
          <tbody id="recentCustomersBody"><tr><td colspan="5"><div class="loader"></div></td></tr></tbody>
        </table>
      </div>
    </div>
  `;
  mountShell("dashboard", "Dashboard", body);

  try {
    const data = await apiJson("/analytics/dashboard");
    renderKpis(data.kpis);
    renderSalesChart(data.monthly_sales);
    renderAgeChart(data.age_distribution);
    renderCategoryChart(data.category_sales);
    renderTopProducts(data.top_products);
    renderRecentCustomers(data.recent_customers);
  } catch (e) {
    showToast(e.message, "error");
  }

  function renderKpis(k) {
    document.getElementById("kpiGrid").innerHTML = `
      <div class="kpi" data-testid="kpi-customers"><div><div class="kpi-label">Total Customers</div><div class="kpi-value" data-testid="kpi-customers-value">${formatNumber(k.total_customers)}</div></div><div class="kpi-icon"><i class="fa-solid fa-users"></i></div></div>
      <div class="kpi green" data-testid="kpi-orders"><div><div class="kpi-label">Total Orders</div><div class="kpi-value" data-testid="kpi-orders-value">${formatNumber(k.total_orders)}</div></div><div class="kpi-icon"><i class="fa-solid fa-cart-shopping"></i></div></div>
      <div class="kpi amber" data-testid="kpi-sales"><div><div class="kpi-label">Total Sales</div><div class="kpi-value" data-testid="kpi-sales-value">${formatCurrency(k.total_sales)}</div></div><div class="kpi-icon"><i class="fa-solid fa-dollar-sign"></i></div></div>
      <div class="kpi purple" data-testid="kpi-avg"><div><div class="kpi-label">Avg Purchase Value</div><div class="kpi-value" data-testid="kpi-avg-value">${formatCurrency(k.avg_purchase)}</div></div><div class="kpi-icon"><i class="fa-solid fa-brain"></i></div></div>
    `;
  }
  function renderSalesChart(monthly) {
    const ctx = document.getElementById("salesChart");
    new Chart(ctx, {
      type: "line",
      data: {
        labels: monthly.map(m => m.month),
        datasets: [{
          label: "Sales ($)",
          data: monthly.map(m => m.sales),
          borderColor: "#2563EB", backgroundColor: "rgba(37,99,235,0.15)",
          fill: true, tension: 0.35, borderWidth: 2, pointRadius: 3,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: { y: { ticks: { callback: v => "$" + v.toLocaleString() } } },
      },
    });
  }
  function renderAgeChart(ages) {
    const ctx = document.getElementById("ageChart");
    new Chart(ctx, {
      type: "bar",
      data: { labels: ages.map(a => a.range),
        datasets: [{ label: "Customers", data: ages.map(a => a.count),
          backgroundColor: ["#2563EB", "#10B981", "#F59E0B", "#8B5CF6", "#EF4444"] }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
    });
  }
  function renderCategoryChart(categories) {
    const ctx = document.getElementById("categoryChart");
    new Chart(ctx, {
      type: "doughnut",
      data: { labels: categories.map(c => c.category),
        datasets: [{ data: categories.map(c => c.sales),
          backgroundColor: ["#2563EB","#10B981","#F59E0B","#8B5CF6","#EF4444","#0EA5E9","#F472B6","#22C55E","#A78BFA","#F97316"] }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: "right" } } },
    });
  }
  function renderTopProducts(items) {
    const el = document.getElementById("topProducts");
    if (!items || !items.length) { el.innerHTML = `<p class="empty-state"><i class="fa-solid fa-box"></i>No products yet</p>`; return; }
    el.innerHTML = `<div class="table-wrap"><table class="table"><thead><tr><th>Product</th><th>Orders</th><th>Sales</th></tr></thead><tbody>
      ${items.map(p => `<tr><td>${p.name}</td><td>${p.orders}</td><td><strong>${formatCurrency(p.sales)}</strong></td></tr>`).join("")}
    </tbody></table></div>`;
  }
  function renderRecentCustomers(rows) {
    const tbody = document.getElementById("recentCustomersBody");
    if (!rows.length) { tbody.innerHTML = `<tr><td colspan="5"><p class="empty-state"><i class="fa-solid fa-user-plus"></i>No customers yet</p></td></tr>`; return; }
    tbody.innerHTML = rows.map(c => `
      <tr><td><strong>${c.name}</strong></td><td>${c.email}</td><td>${c.city || "-"}</td>
      <td><span class="badge ${segmentBadgeClass(c.segment)}">${c.segment || "New"}</span></td>
      <td>${c.created_at ? new Date(c.created_at).toLocaleDateString() : "-"}</td></tr>
    `).join("");
  }
})();
