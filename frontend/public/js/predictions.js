// predictions.js — ML predictions UI
(async function () {
  if (!requireAuth()) return;
  const body = `
    <div class="grid-2">
      <div class="card" data-testid="card-segmentation">
        <div class="card-header"><h3 class="card-title"><i class="fa-solid fa-layer-group" style="color:var(--info)"></i> Customer Segmentation</h3>
          <button class="btn btn-primary" onclick="runSegmentation()" data-testid="run-segmentation"><i class="fa-solid fa-play"></i> Run KMeans</button>
        </div>
        <p class="section-subtitle">Group customers into VIP / Loyal / Regular / At-Risk using purchase behavior.</p>
        <div class="chart-wrap"><canvas id="segChart" data-testid="segmentation-chart"></canvas></div>
        <div id="segSummary" style="margin-top:12px"></div>
      </div>

      <div class="card" data-testid="card-forecast">
        <div class="card-header"><h3 class="card-title"><i class="fa-solid fa-chart-line" style="color:var(--primary)"></i> Sales Forecast</h3>
          <button class="btn btn-primary" onclick="runForecast()" data-testid="run-forecast"><i class="fa-solid fa-play"></i> Predict</button>
        </div>
        <p class="section-subtitle">Next 3 months sales forecast via Linear Regression.</p>
        <div class="chart-wrap"><canvas id="forecastChart" data-testid="forecast-chart"></canvas></div>
      </div>
    </div>

    <div class="card" data-testid="card-churn">
      <div class="card-header"><h3 class="card-title"><i class="fa-solid fa-triangle-exclamation" style="color:var(--danger)"></i> Churn Prediction</h3>
        <button class="btn btn-primary" onclick="runChurn()" data-testid="run-churn"><i class="fa-solid fa-play"></i> Run RandomForest</button>
      </div>
      <p class="section-subtitle">Identify customers at risk of churning based on recency and order patterns.</p>
      <div id="churnSummary" class="grid-3"></div>
      <div class="table-wrap" style="margin-top:14px">
        <table class="table" data-testid="churn-table">
          <thead><tr><th>Customer</th><th>Email</th><th>Last Order (days)</th><th>Orders</th><th>Risk</th><th>Probability</th></tr></thead>
          <tbody id="churnBody"><tr><td colspan="6"><p class="empty-state"><i class="fa-solid fa-brain"></i>Run prediction to see results</p></td></tr></tbody>
        </table>
      </div>
    </div>

    <div class="card" data-testid="card-clv">
      <div class="card-header"><h3 class="card-title"><i class="fa-solid fa-gem" style="color:var(--info)"></i> Customer Lifetime Value (CLV)</h3>
        <button class="btn btn-primary" onclick="runCLV()" data-testid="run-clv"><i class="fa-solid fa-play"></i> Predict CLV</button>
      </div>
      <p class="section-subtitle">Predict future customer value tiers (Platinum / Gold / Silver / Bronze).</p>
      <div id="clvSummary" class="grid-3"></div>
      <div class="table-wrap" style="margin-top:14px">
        <table class="table" data-testid="clv-table">
          <thead><tr><th>Customer</th><th>Email</th><th>Historical</th><th>Predicted CLV</th><th>Tier</th></tr></thead>
          <tbody id="clvBody"><tr><td colspan="5"><p class="empty-state"><i class="fa-solid fa-brain"></i>Run prediction to see results</p></td></tr></tbody>
        </table>
      </div>
    </div>
  `;
  mountShell("predictions", "Machine Learning Predictions", body);

  let segChart, forecastChart;

  window.runSegmentation = async function () {
    try {
      showToast("Running KMeans…", "info");
      const data = await apiJson("/ml/segmentation", { method: "POST" });
      const labels = data.segments.map(s => s.name);
      const values = data.segments.map(s => s.count);
      if (segChart) segChart.destroy();
      segChart = new Chart(document.getElementById("segChart"), {
        type: "polarArea",
        data: { labels, datasets: [{ data: values, backgroundColor: ["#8B5CF6", "#2563EB", "#10B981", "#EF4444"] }] },
        options: { responsive: true, maintainAspectRatio: false },
      });
      document.getElementById("segSummary").innerHTML = data.segments.map(s =>
        `<span class="badge ${segmentBadgeClass(s.name)}" style="margin-right:8px">${s.name}: ${s.count}</span>`).join("");
      showToast(`Segmented ${data.total} customers into ${data.segments.length} groups`, "success");
    } catch (e) { showToast(e.message, "error"); }
  };

  window.runForecast = async function () {
    try {
      showToast("Forecasting…", "info");
      const data = await apiJson("/ml/purchase-prediction", { method: "POST" });
      const labels = [...data.history.map(h => h.month), ...data.forecast.map(f => f.month)];
      const hist = data.history.map(h => h.sales).concat(data.forecast.map(() => null));
      const fc = data.history.map(() => null).concat(data.forecast.map(f => f.sales));
      if (forecastChart) forecastChart.destroy();
      forecastChart = new Chart(document.getElementById("forecastChart"), {
        type: "line",
        data: { labels, datasets: [
          { label: "History", data: hist, borderColor: "#2563EB", backgroundColor: "rgba(37,99,235,0.15)", fill: true, tension: 0.3 },
          { label: "Forecast", data: fc, borderColor: "#8B5CF6", borderDash: [6,4], tension: 0.3 },
        ]},
        options: { responsive: true, maintainAspectRatio: false, scales: { y: { ticks: { callback: v => "$" + v.toLocaleString() } } } },
      });
      showToast("Forecast ready", "success");
    } catch (e) { showToast(e.message, "error"); }
  };

  window.runChurn = async function () {
    try {
      showToast("Running churn model…", "info");
      const data = await apiJson("/ml/churn", { method: "POST" });
      document.getElementById("churnSummary").innerHTML = `
        <div class="kpi"><div><div class="kpi-label">Total Analyzed</div><div class="kpi-value">${data.summary.total}</div></div><div class="kpi-icon"><i class="fa-solid fa-users"></i></div></div>
        <div class="kpi" style="border-left-color:var(--danger)"><div><div class="kpi-label">High Risk</div><div class="kpi-value">${data.summary.high}</div></div><div class="kpi-icon" style="background:rgba(239,68,68,0.1);color:var(--danger)"><i class="fa-solid fa-triangle-exclamation"></i></div></div>
        <div class="kpi green"><div><div class="kpi-label">Low Risk</div><div class="kpi-value">${data.summary.low}</div></div><div class="kpi-icon"><i class="fa-solid fa-shield"></i></div></div>
      `;
      document.getElementById("churnBody").innerHTML = data.top_risk.map(c => `
        <tr><td><strong>${c.name}</strong></td><td>${c.email}</td><td>${c.recency_days}</td><td>${c.orders}</td>
        <td><span class="badge badge-${c.risk.toLowerCase()}">${c.risk}</span></td>
        <td>${(c.churn_probability * 100).toFixed(1)}%</td></tr>`).join("");
      showToast("Churn analysis complete", "success");
    } catch (e) { showToast(e.message, "error"); }
  };

  window.runCLV = async function () {
    try {
      showToast("Predicting CLV…", "info");
      const data = await apiJson("/ml/clv", { method: "POST" });
      document.getElementById("clvSummary").innerHTML = data.tiers.map(t => `
        <div class="kpi ${t.name === "Platinum" ? "purple" : t.name === "Gold" ? "amber" : t.name === "Silver" ? "" : "green"}">
          <div><div class="kpi-label">${t.name}</div><div class="kpi-value">${t.count}</div></div>
          <div class="kpi-icon"><i class="fa-solid fa-gem"></i></div>
        </div>`).join("");
      document.getElementById("clvBody").innerHTML = data.top_customers.map(c => `
        <tr><td><strong>${c.name}</strong></td><td>${c.email}</td>
        <td>${formatCurrency(c.historical)}</td>
        <td><strong>${formatCurrency(c.predicted_clv)}</strong></td>
        <td><span class="badge ${c.tier === "Platinum" ? "badge-vip" : c.tier === "Gold" ? "badge-medium" : c.tier === "Silver" ? "badge-loyal" : "badge-regular"}">${c.tier}</span></td></tr>`).join("");
      showToast("CLV prediction complete", "success");
    } catch (e) { showToast(e.message, "error"); }
  };
})();
