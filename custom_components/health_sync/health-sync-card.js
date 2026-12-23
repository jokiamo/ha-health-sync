class HealthSyncCard extends HTMLElement {
  setConfig(config) {
    if (!/^[A-Za-z0-9_-]+$/.test(config.entry_id || "")) throw new Error("Health Sync: entry_id required");
    this.config = config; this.days = 30; this.rows = []; this.loaded = false;
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
  }
  set hass(hass) {
    this._hass = hass;
    if (!this.loaded) { this.loaded = true; this.load(); }
  }
  text(it, en) { return this._hass.language.startsWith("it") ? it : en; }
  async api(method, action, data) { return this._hass.callApi(method, `health_sync/${this.config.entry_id}/${action}`, data); }
  async load() {
    try { this.rows = (await this.api("GET", "history")).records; this.error = ""; }
    catch { this.error = this.text("Accesso riservato agli amministratori; verifica il profilo.", "Administrator access required; check the profile."); }
    this.draw();
  }
  button(parent, label, action) {
    const b = document.createElement("button"); b.textContent = label;
    b.onclick = async () => { b.disabled = true; try { await action(); } catch { alert(this.text("Operazione non riuscita.", "Operation failed.")); } finally { b.disabled = false; } };
    parent.append(b);
  }
  async pairing() {
    const response = await this._hass.fetchWithAuth(`/api/health_sync/${this.config.entry_id}/qr`);
    if (!response.ok) throw new Error("QR unavailable");
    const objectURL = URL.createObjectURL(await response.blob());
    const dialog = document.createElement("dialog"); const img = document.createElement("img");
    const p = document.createElement("p"); p.textContent = this.text("Scansiona con Health Sync. Il QR dà accesso in scrittura a questo profilo: non condividerlo.", "Scan with Health Sync. This QR grants write access to this profile: do not share it.");
    img.src = objectURL; img.alt = this.text("QR di associazione privata", "Private pairing QR"); img.style.maxWidth = "100%";
    dialog.append(p, img); this.button(dialog, this.text("Chiudi", "Close"), () => dialog.close());
    dialog.addEventListener("close", () => { URL.revokeObjectURL(objectURL); dialog.remove(); }, {once: true});
    this.shadowRoot.append(dialog); dialog.showModal();
  }
  async exportData() {
    const result = await this.api("GET", "export");
    const url = URL.createObjectURL(new Blob([JSON.stringify(result)], {type: "application/json"}));
    const a = document.createElement("a"); a.href = url; a.download = "health-sync-export.json"; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  draw() {
    this.shadowRoot.innerHTML = `<style>
      :host{display:block}ha-card{padding:20px;color:var(--primary-text-color);background:var(--ha-card-background,var(--card-background-color));border-radius:var(--ha-card-border-radius,12px)}
      h2{margin-top:0}button,select{font:inherit;padding:10px;margin:4px;border:1px solid var(--divider-color);border-radius:8px;background:var(--secondary-background-color);color:var(--primary-text-color);cursor:pointer}button:focus-visible{outline:2px solid var(--primary-color)}button:disabled{opacity:.5}
      .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}.metric{border:1px solid var(--divider-color);border-radius:10px;padding:12px}.value{font-size:24px}svg{width:100%;height:80px;color:var(--primary-color)}small{color:var(--secondary-text-color)}dialog{max-width:min(400px,85vw);color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:12px}summary{cursor:pointer;margin-top:16px}
      </style><ha-card><h2>Health Sync</h2><p class="error" role="status"></p><nav></nav><div class="grid"></div><details><summary></summary><div class="admin"></div></details></ha-card>`;
    this.shadowRoot.querySelector(".error").textContent = this.error || "";
    const nav = this.shadowRoot.querySelector("nav");
    const select = document.createElement("select"); select.setAttribute("aria-label", this.text("Periodo", "Period"));
    [7,30,90,365].forEach(n => { const o = document.createElement("option"); o.value = n; o.textContent = `${n} ${this.text("giorni", "days")}`; o.selected = n === this.days; select.append(o); });
    select.onchange = () => { this.days = Number(select.value); this.draw(); }; nav.append(select);
    this.button(nav, this.text("Aggiorna", "Refresh"), () => this.load());
    this.button(nav, this.text("Associa iPhone", "Pair iPhone"), () => this.pairing());
    const start = new Date(); start.setDate(start.getDate() - this.days + 1);
    const boundary = `${start.getFullYear()}-${String(start.getMonth()+1).padStart(2,"0")}-${String(start.getDate()).padStart(2,"0")}`;
    const metrics = [...new Set(this.rows.map(r => r.metric))].sort();
    for (const metric of metrics) {
      const rows = this.rows.filter(r => r.metric === metric && r.date >= boundary);
      if (!rows.length) continue;
      const tile = document.createElement("section"); tile.className = "metric";
      const title = document.createElement("h3"); title.textContent = metric.replaceAll("_", " ");
      const last = rows[rows.length-1]; const value = document.createElement("div"); value.className = "value"; value.textContent = new Intl.NumberFormat(this._hass.language, {maximumFractionDigits:2}).format(last.value);
      const date = document.createElement("small"); date.textContent = `${last.date} · ${rows.length}/${this.days} ${this.text("giorni", "days")}`;
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 180 80"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", `${title.textContent}: ${value.textContent}, ${last.date}`);
      const low = Math.min(...rows.map(r => r.value)), high = Math.max(...rows.map(r => r.value));
      const firstDay = Date.parse(rows[0].date), span = Date.parse(last.date)-firstDay || 86400000;
      const path = document.createElementNS(svg.namespaceURI, "path");
      path.setAttribute("d", rows.map((r,i) => `${i === 0 || Date.parse(r.date)-Date.parse(rows[i-1].date)>86400000 ? "M" : "L"}${5+(Date.parse(r.date)-firstDay)*170/span},${70-(r.value-low)*60/(high-low||1)}`).join(" "));
      path.setAttribute("fill", "none"); path.setAttribute("stroke", "currentColor"); path.setAttribute("stroke-width", "2"); svg.append(path);
      tile.append(title, value, date, svg); this.shadowRoot.querySelector(".grid").append(tile);
    }
    const admin = this.shadowRoot.querySelector(".admin");
    this.shadowRoot.querySelector("summary").textContent = this.text("Amministrazione del profilo", "Profile administration");
    this.button(admin, this.text("Esporta dati", "Export data"), () => this.exportData());
    this.button(admin, this.text("Importa archivio precedente", "Import legacy archive"), async () => {
      if (!confirm(this.text("Importare apple_health.sqlite3 in questo profilo? Il file originale resta invariato. Esegui prima un backup.", "Import apple_health.sqlite3 into this profile? The source stays unchanged. Back up first."))) return;
      await this.api("POST", "import_legacy", {}); await this.load();
    });
    this.button(admin, this.text("Revoca associazione", "Revoke pairing"), async () => {
      if (confirm(this.text("Disconnettere tutti i dispositivi associati a questo profilo?", "Disconnect all devices paired to this profile?"))) await this.api("POST", "revoke", {});
    });
    this.button(admin, this.text("Elimina dati del profilo", "Delete profile data"), async () => {
      if (!confirm(this.text("Eliminare definitivamente tutti i dati e le ricevute di questo profilo? I backup restano separati. Revoca prima i dispositivi per evitare nuovi invii.", "Permanently delete all profile records and receipts? Backups remain separate. Revoke devices first to prevent new uploads."))) return;
      const response = await this._hass.fetchWithAuth(`/api/health_sync/${this.config.entry_id}/data`, {method:"DELETE",headers:{"X-Health-Sync-Confirm":this.config.entry_id}});
      if (!response.ok) throw new Error("Deletion failed"); await this.load();
    });
  }
  getCardSize() { return 8; }
}
if (!customElements.get("health-sync-card")) customElements.define("health-sync-card", HealthSyncCard);
