// customers.js — CRUD + search/filter
(async function () {
  if (!requireAuth()) return;
  const body = `
    <div class="toolbar">
      <div class="search">
        <i class="fa-solid fa-magnifying-glass"></i>
        <input id="searchInput" placeholder="Search by name, email, or city…" data-testid="search-input" />
      </div>
      <select id="segmentFilter" class="search" style="min-width:160px;max-width:200px;padding:8px 12px" data-testid="segment-filter">
        <option value="">All segments</option>
        <option value="VIP">VIP</option>
        <option value="Loyal">Loyal</option>
        <option value="Regular">Regular</option>
        <option value="At Risk">At Risk</option>
        <option value="New">New</option>
      </select>
      <div class="spacer"></div>
      <button class="btn btn-outline" onclick="document.getElementById('csvFile').click()" data-testid="import-csv-button">
        <i class="fa-solid fa-file-import"></i> Import CSV
      </button>
      <input type="file" id="csvFile" accept=".csv" style="display:none" data-testid="csv-file-input" />
      <button class="btn btn-primary" onclick="openModal()" data-testid="add-customer-button">
        <i class="fa-solid fa-plus"></i> Add Customer
      </button>
    </div>

    <div class="card">
      <div class="table-wrap">
        <table class="table" data-testid="customers-table">
          <thead><tr>
            <th>Name</th><th>Email</th><th>Age</th><th>City</th><th>Segment</th>
            <th>Orders</th><th>Total Spent</th><th>Actions</th>
          </tr></thead>
          <tbody id="customersBody"><tr><td colspan="8"><div class="loader"></div></td></tr></tbody>
        </table>
      </div>
    </div>

    <div class="modal-backdrop" id="modalBackdrop">
      <div class="modal" data-testid="customer-modal">
        <h3 id="modalTitle">Add Customer</h3>
        <input type="hidden" id="cId" />
        <div class="field"><label>Name *</label><input id="cName" data-testid="customer-name-input" /></div>
        <div class="field"><label>Email *</label><input id="cEmail" type="email" data-testid="customer-email-input" /></div>
        <div class="grid-2" style="gap:12px">
          <div class="field"><label>Phone</label><input id="cPhone" data-testid="customer-phone-input" /></div>
          <div class="field"><label>Age</label><input id="cAge" type="number" min="0" data-testid="customer-age-input" /></div>
        </div>
        <div class="grid-2" style="gap:12px">
          <div class="field"><label>Gender</label>
            <select id="cGender" data-testid="customer-gender-input">
              <option value="">—</option><option>Male</option><option>Female</option><option>Other</option>
            </select>
          </div>
          <div class="field"><label>Segment</label>
            <select id="cSegment" data-testid="customer-segment-input">
              <option value="New">New</option><option>VIP</option><option>Loyal</option><option>Regular</option><option>At Risk</option>
            </select>
          </div>
        </div>
        <div class="grid-2" style="gap:12px">
          <div class="field"><label>City</label><input id="cCity" data-testid="customer-city-input" /></div>
          <div class="field"><label>Country</label><input id="cCountry" data-testid="customer-country-input" /></div>
        </div>
        <div style="display:flex;gap:10px;justify-content:flex-end;margin-top:10px">
          <button class="btn btn-outline" onclick="closeModal()" data-testid="modal-cancel-button">Cancel</button>
          <button class="btn btn-primary" onclick="saveCustomer()" data-testid="modal-save-button">Save</button>
        </div>
      </div>
    </div>
  `;
  mountShell("customers", "Customer Management", body);

  let all = [];
  let debounce;
  document.getElementById("searchInput").addEventListener("input", () => { clearTimeout(debounce); debounce = setTimeout(load, 250); });
  document.getElementById("segmentFilter").addEventListener("change", load);

  async function load() {
    const q = document.getElementById("searchInput").value.trim();
    const seg = document.getElementById("segmentFilter").value;
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (seg) params.set("segment", seg);
    try {
      all = await apiJson("/customers?" + params.toString());
      render();
    } catch (e) { showToast(e.message, "error"); }
  }
  function render() {
    const tbody = document.getElementById("customersBody");
    if (!all.length) { tbody.innerHTML = `<tr><td colspan="8"><p class="empty-state"><i class="fa-solid fa-users-slash"></i>No customers found</p></td></tr>`; return; }
    tbody.innerHTML = all.map(c => `
      <tr data-testid="customer-row-${c.id}">
        <td><a href="/customer-detail.html?id=${c.id}" data-testid="customer-link-${c.id}"><strong>${c.name}</strong></a></td><td>${c.email}</td><td>${c.age ?? "-"}</td>
        <td>${c.city || "-"}</td>
        <td><span class="badge ${segmentBadgeClass(c.segment)}">${c.segment || "New"}</span></td>
        <td>${c.order_count ?? 0}</td>
        <td><strong>${formatCurrency(c.total_spent || 0)}</strong></td>
        <td>
          <button class="btn btn-outline" style="padding:6px 10px" onclick='editCustomer(${c.id})' data-testid="edit-customer-${c.id}"><i class="fa-solid fa-pen"></i></button>
          <button class="btn btn-danger" style="padding:6px 10px" onclick='deleteCustomer(${c.id})' data-testid="delete-customer-${c.id}"><i class="fa-solid fa-trash"></i></button>
        </td>
      </tr>`).join("");
  }
  load();

  // CSV import
  document.getElementById("csvFile").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      showToast("Uploading CSV…", "info");
      const res = await fetch(window.API_URL + "/customers/import-csv", {
        method: "POST",
        headers: { "Authorization": "Bearer " + getToken() },
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.msg || "Import failed");
      showToast(`Imported ${data.created} customers (${data.skipped_duplicates} duplicates skipped)`, "success");
      if (data.errors && data.errors.length) {
        console.warn("Import errors:", data.errors);
      }
      load();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      e.target.value = "";
    }
  });

  window.openModal = function () {
    document.getElementById("modalTitle").textContent = "Add Customer";
    ["cId", "cName", "cEmail", "cPhone", "cAge", "cCity", "cCountry"].forEach(i => document.getElementById(i).value = "");
    document.getElementById("cGender").value = "";
    document.getElementById("cSegment").value = "New";
    document.getElementById("modalBackdrop").classList.add("active");
  };
  window.closeModal = function () { document.getElementById("modalBackdrop").classList.remove("active"); };
  window.editCustomer = function (id) {
    const c = all.find(x => x.id === id);
    if (!c) return;
    document.getElementById("modalTitle").textContent = "Edit Customer";
    document.getElementById("cId").value = c.id;
    document.getElementById("cName").value = c.name || "";
    document.getElementById("cEmail").value = c.email || "";
    document.getElementById("cPhone").value = c.phone || "";
    document.getElementById("cAge").value = c.age || "";
    document.getElementById("cCity").value = c.city || "";
    document.getElementById("cCountry").value = c.country || "";
    document.getElementById("cGender").value = c.gender || "";
    document.getElementById("cSegment").value = c.segment || "New";
    document.getElementById("modalBackdrop").classList.add("active");
  };
  window.saveCustomer = async function () {
    const payload = {
      name: document.getElementById("cName").value.trim(),
      email: document.getElementById("cEmail").value.trim(),
      phone: document.getElementById("cPhone").value.trim(),
      age: parseInt(document.getElementById("cAge").value) || null,
      gender: document.getElementById("cGender").value || null,
      city: document.getElementById("cCity").value.trim() || null,
      country: document.getElementById("cCountry").value.trim() || null,
      segment: document.getElementById("cSegment").value,
    };
    if (!payload.name || !payload.email) { showToast("Name and email required", "error"); return; }
    const id = document.getElementById("cId").value;
    try {
      if (id) await apiJson("/customers/" + id, { method: "PUT", body: JSON.stringify(payload) });
      else await apiJson("/customers", { method: "POST", body: JSON.stringify(payload) });
      showToast("Customer saved", "success");
      closeModal(); load();
    } catch (e) { showToast(e.message, "error"); }
  };
  window.deleteCustomer = async function (id) {
    if (!confirm("Delete this customer?")) return;
    try {
      await apiJson("/customers/" + id, { method: "DELETE" });
      showToast("Customer deleted", "success");
      load();
    } catch (e) { showToast(e.message, "error"); }
  };
})();
