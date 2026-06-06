// reports.js — Generate and download PDF / Excel reports
(async function () {
  if (!requireAuth()) return;
  const body = `
    <div class="grid-2">
      <div class="card" data-testid="card-pdf">
        <div class="card-header"><h3 class="card-title"><i class="fa-solid fa-file-pdf" style="color:var(--danger)"></i> PDF Report</h3></div>
        <p class="section-subtitle">A multi-section executive PDF with charts, segmentation, top customers and recommendations.</p>
        <ul style="color:var(--text-2);font-size:13px;line-height:1.8">
          <li>Executive Summary KPIs</li>
          <li>Monthly Sales Trend Chart</li>
          <li>Customer Segmentation Pie</li>
          <li>Sales-by-Category Bar Chart</li>
          <li>Top Customers (CLV)</li>
          <li>Business Recommendations</li>
        </ul>
        <button class="btn btn-danger btn-block" onclick="generateReport('pdf')" data-testid="generate-pdf-button">
          <i class="fa-solid fa-download"></i> Generate PDF Report
        </button>
      </div>

      <div class="card" data-testid="card-excel">
        <div class="card-header"><h3 class="card-title"><i class="fa-solid fa-file-excel" style="color:var(--success)"></i> Excel Report</h3></div>
        <p class="section-subtitle">A multi-sheet workbook with formatted tables and dashboard charts.</p>
        <ul style="color:var(--text-2);font-size:13px;line-height:1.8">
          <li>Executive Summary sheet</li>
          <li>Monthly Sales (with line chart)</li>
          <li>Segmentation (with pie chart)</li>
          <li>Categories (with bar chart)</li>
          <li>Top Customers</li>
          <li>Recommendations</li>
        </ul>
        <button class="btn btn-success btn-block" onclick="generateReport('excel')" data-testid="generate-excel-button">
          <i class="fa-solid fa-download"></i> Generate Excel Report
        </button>
      </div>
    </div>

    <div class="card" data-testid="card-history">
      <div class="card-header"><h3 class="card-title">Recent Generations</h3></div>
      <div id="history" data-testid="report-history">
        <p class="empty-state"><i class="fa-solid fa-clock-rotate-left"></i>No reports generated in this session yet.</p>
      </div>
    </div>
  `;
  mountShell("reports", "Reports", body);

  const history = [];

  window.generateReport = async function (type) {
    const url = type === "pdf" ? "/reports/generate-pdf" : "/reports/generate-excel";
    const btnSelector = type === "pdf" ? "[data-testid='generate-pdf-button']" : "[data-testid='generate-excel-button']";
    const btn = document.querySelector(btnSelector);
    const original = btn.innerHTML;
    btn.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> Generating…`;
    btn.disabled = true;
    try {
      const res = await apiFetch(url, { method: "POST" });
      if (!res.ok) {
        const t = await res.text();
        throw new Error(t || "Failed to generate report");
      }
      const blob = await res.blob();
      const link = document.createElement("a");
      const downloadUrl = URL.createObjectURL(blob);
      link.href = downloadUrl;
      const ts = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
      link.download = `buylytics_report_${ts}.${type === "pdf" ? "pdf" : "xlsx"}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(downloadUrl);
      history.unshift({ type, time: new Date().toLocaleString() });
      renderHistory();
      showToast(`${type.toUpperCase()} report downloaded`, "success");
    } catch (e) {
      showToast(e.message, "error");
    } finally {
      btn.innerHTML = original;
      btn.disabled = false;
    }
  };

  function renderHistory() {
    if (!history.length) return;
    document.getElementById("history").innerHTML = `
      <div class="table-wrap"><table class="table">
        <thead><tr><th>Type</th><th>Generated At</th></tr></thead>
        <tbody>${history.map(h => `<tr><td><span class="badge ${h.type === "pdf" ? "badge-atrisk" : "badge-regular"}">${h.type.toUpperCase()}</span></td><td>${h.time}</td></tr>`).join("")}</tbody>
      </table></div>`;
  }
})();
