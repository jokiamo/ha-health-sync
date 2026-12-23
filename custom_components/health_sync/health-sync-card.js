class HealthSyncCard extends HTMLElement {
  connectedCallback() {
    clearInterval(this.refreshTimer);
    this.refreshTimer = setInterval(() => {
      if (this.access?.shared && this.isConnected) this.load();
    }, 30000);
    if (this.loaded && this.access?.shared) this.load();
  }
  disconnectedCallback() {
    clearInterval(this.refreshTimer);
    if (this.access?.shared) {
      this.version++;
      this.rows = []; this.access = {}; this.loaded = false;
      this.shadowRoot.replaceChildren();
    }
  }
  setConfig(config) {
    if (!/^[A-Za-z0-9_-]+$/.test(config.entry_id || "")) throw new Error("Health Sync: entry_id required");
    this.version = (this.version || 0) + 1; this.access = {};
    this.shadowRoot?.replaceChildren();
    this.config = config; this.days = 30; this.rows = []; this.loaded = false;
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
  }
  set hass(hass) {
    if (this._hass?.user?.id !== hass.user?.id) {
      this.setConfig(this.config);
    }
    this._hass = hass;
    if (!this.loaded) { this.loaded = true; this.load(); }
  }
  text(it, en) { return this._hass.language.startsWith("it") ? it : en; }
  async api(method, action, data) { return this._hass.callApi(method, `health_sync/${this.config.entry_id}/${action}`, data); }
  async load() {
    const version = ++this.version;
    try {
      const result = await this.api("GET", "history");
      if (version !== this.version) return;
      this.access = result; this.rows = result.records; this.error = "";
    } catch {
      if (version !== this.version) return;
      this.rows = []; this.access = {};
      this.error = this.text("Profilo non disponibile o accesso negato.", "Profile unavailable or access denied.");
    }
    this.draw();
  }
  button(parent, label, action) {
    const b = document.createElement("button"); b.textContent = label;
    b.onclick = async () => { b.disabled = true; try { await action(); } catch { alert(this.text("Operazione non riuscita.", "Operation failed.")); } finally { b.disabled = false; } };
    parent.append(b);
  }
  async pairing() {
    const version = this.version;
    const response = await this._hass.fetchWithAuth(`/api/health_sync/${this.config.entry_id}/qr`);
    if (version !== this.version) return;
    if (!response.ok) throw new Error("QR unavailable");
    const objectURL = URL.createObjectURL(await response.blob());
    const dialog = document.createElement("dialog"); const img = document.createElement("img");
    const p = document.createElement("p"); p.textContent = this.text("Scansiona con Health Sync. Il QR dà accesso in scrittura a questo profilo: non condividerlo.", "Scan with Health Sync. This QR grants write access to this profile: do not share it.");
    img.src = objectURL; img.alt = this.text("QR di associazione privata", "Private pairing QR"); img.style.maxWidth = "100%";
    dialog.append(p, img); this.button(dialog, this.text("Chiudi", "Close"), () => dialog.close());
    dialog.addEventListener("close", () => { URL.revokeObjectURL(objectURL); dialog.remove(); }, {once: true});
    this.shadowRoot.append(dialog); dialog.showModal();
  }
  async sharing() {
    const version = this.version;
    const {people, shares, metrics} = await this.api("GET", "sharing");
    if (version !== this.version) return;
    const dialog = document.createElement("dialog");
    const title = document.createElement("h3");
    title.textContent = this.text("Condividi gli ultimi valori", "Share latest values");
    const select = document.createElement("select");
    select.add(new Option(this.text("Scegli una persona", "Choose a person"), ""));
    for (const [person, id] of Object.entries(people)) select.add(new Option(person, id));
    for (const id of Object.keys(shares)) {
      if (!Object.values(people).includes(id)) select.add(new Option(this.text("Revoca account ", "Revoke account ") + id.slice(-6), id));
    }
    const list = document.createElement("div");
    select.onchange = () => {
      list.replaceChildren();
      if (!select.value) return;
      for (const metric of metrics) {
        const label = document.createElement("label");
        const box = document.createElement("input");
        box.type = "checkbox"; box.value = metric;
        box.checked = shares[select.value]?.includes(metric) || false;
        label.append(box, metric.replaceAll("_"," ")); list.append(label, document.createElement("br"));
      }
    };
    dialog.append(title, select, list);
    const save = async revoke => {
      if (!select.value || version !== this.version) return;
      const chosen = revoke ? [] : [...list.querySelectorAll(":checked")].map(b => b.value);
      if (!confirm(select.selectedOptions[0].text + " • " + (chosen.join(", ") || this.text("Revoca", "Revoke")))) return;
      await this.api("POST","sharing",{user:select.value,metrics:chosen}); dialog.close();
    };
    this.button(dialog,this.text("Salva","Save"),()=>save(false));
    this.button(dialog,this.text("Revoca","Revoke"),()=>save(true));
    this.button(dialog,this.text("Chiudi","Close"),()=>dialog.close());
    dialog.onclose = () => dialog.remove();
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
      .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}.metric{border:1px solid var(--divider-color);border-radius:10px;padding:12px}.value{font-size:24px}svg{width:100%;height:80px;color:var(--primary-color)}small{color:var(--secondary-text-color)}dialog::backdrop{background:rgba(0,8,24,.82)}dialog{box-sizing:border-box;max-height:85dvh;overflow:auto;max-width:min(400px,94vw);color:#fff;background:#11243e;border:1px solid var(--divider-color);border-radius:12px}dialog img{display:block;margin:12px auto}dialog button,dialog select{background:#203956;color:#fff}summary{cursor:pointer;margin-top:16px}
      </style><ha-card><h2>Health Sync</h2><p class="error" role="status"></p><nav></nav><div class="grid"></div><details><summary></summary><div class="admin"></div></details></ha-card>`;
    this.shadowRoot.querySelector(".error").textContent = this.error || "";
    const nav = this.shadowRoot.querySelector("nav");
    const select = document.createElement("select"); select.setAttribute("aria-label", this.text("Periodo", "Period"));
    [7,30,90,365].forEach(n => { const o = document.createElement("option"); o.value = n; o.textContent = `${n} ${this.text("giorni", "days")}`; o.selected = n === this.days; select.append(o); });
    select.onchange = () => { this.days = Number(select.value); this.draw(); }; nav.append(select);
    this.button(nav, this.text("Aggiorna", "Refresh"), () => this.load());
    if (this.access.owner) this.button(nav, this.text("Famiglia", "Family"), () => this.sharing());
    if (this.access.admin || this.access.owner) this.button(nav, this.text("Associa dispositivo", "Pair device"), () => this.pairing());
    const start = new Date(); start.setDate(start.getDate() - this.days + 1);
    const boundary = `${start.getFullYear()}-${String(start.getMonth()+1).padStart(2,"0")}-${String(start.getDate()).padStart(2,"0")}`;
    if (this.access.shared) select.remove();
    this.shadowRoot.querySelector("h2").textContent = this.config.title || "Health Sync";
    const metrics = [...new Set(this.rows.map(r => r.metric))].sort();
    for (const metric of metrics) {
      const rows = this.rows.filter(r => r.metric === metric && (this.access.shared || r.date >= boundary));
      if (!rows.length) continue;
      const tile = document.createElement("section"); tile.className = "metric";
      const title = document.createElement("h3"); title.textContent = metric.replaceAll("_", " ");
      const last = rows[rows.length-1]; const value = document.createElement("div"); value.className = "value"; value.textContent = new Intl.NumberFormat(this._hass.language, {maximumFractionDigits:2}).format(last.value) + " " + (this.access.units?.[metric] || "");
      const date = document.createElement("small"); date.textContent = `${last.date} · ${rows.length}/${this.days} ${this.text("giorni", "days")}`;
      if (this.access.shared) {
        date.textContent = last.date;
        tile.append(title, value, date); this.shadowRoot.querySelector(".grid").append(tile); continue;
      }
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); svg.setAttribute("viewBox", "0 0 180 80"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", `${title.textContent}: ${value.textContent}, ${last.date}`);
      const low = Math.min(...rows.map(r => r.value)), high = Math.max(...rows.map(r => r.value));
      const firstDay = Date.parse(rows[0].date), span = Date.parse(last.date)-firstDay || 86400000;
      const path = document.createElementNS(svg.namespaceURI, "path");
      path.setAttribute("d", rows.map((r,i) => `${i === 0 || Date.parse(r.date)-Date.parse(rows[i-1].date)>86400000 ? "M" : "L"}${5+(Date.parse(r.date)-firstDay)*170/span},${70-(r.value-low)*60/(high-low||1)}`).join(" "));
      path.setAttribute("fill", "none"); path.setAttribute("stroke", "currentColor"); path.setAttribute("stroke-width", "2"); svg.append(path);
      tile.append(title, value, date, svg); this.shadowRoot.querySelector(".grid").append(tile);
    }
    if (!this.access.admin) {
      this.shadowRoot.querySelector("details").remove();
      if (this.access.owner) this.button(nav,this.text("Esporta dati","Export data"),()=>this.exportData());
      return;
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

// HA loads the same module directly for the sidebar, without Lovelace resources.
class HealthSyncPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.shadowRoot.innerHTML = `<style>
      :host{display:block;height:100%;overflow:auto;background:var(--primary-background-color);color:var(--primary-text-color)}
      header{position:sticky;top:0;z-index:1;display:flex;align-items:center;gap:12px;padding:calc(8px + env(safe-area-inset-top)) 12px 8px;background:#071e42;color:white}
      h1{font-size:20px;margin:0;flex:1}button{background:none;color:inherit;border:none;cursor:pointer;width:44px;height:44px}
      main,p{max-width:1120px;margin:16px auto;padding:0 12px}health-sync-card{margin-bottom:20px}
      ha-icon[icon="mdi:heart-pulse"]{color:#47eeff}
    </style><header><button id="menu" aria-label="Menu"><ha-icon icon="mdi:menu"></ha-icon></button>
      <ha-icon icon="mdi:heart-pulse"></ha-icon><h1>Health Sync</h1>
      <button id="refresh"><ha-icon icon="mdi:refresh"></ha-icon></button></header>
      <p role="status"></p><main></main>`;
    this.main = this.shadowRoot.querySelector("main");
    this.message = this.shadowRoot.querySelector("p");
    this.shadowRoot.querySelector("#menu").onclick = () => this.dispatchEvent(
      new CustomEvent("hass-toggle-menu",{bubbles:true,composed:true}));
    this.shadowRoot.querySelector("#refresh").onclick = () => this.refresh(true);
    this.serial = 0;
  }
  connectedCallback() {
    this.refresh();
    this.timer = setInterval(() => this.refresh(), 30000);
  }
  disconnectedCallback() {
    clearInterval(this.timer);
    this.reset();
  }
  reset() {
    this.serial++;
    this.main.replaceChildren();
    this.message.textContent = "";
    this.signature = null;
  }
  set hass(value) {
    const changed = this.account !== value.user?.id || this.lang !== value.language;
    this.account = value.user?.id;
    this.lang = value.language;
    this.context = value;
    if (changed) {
      this.reset();
      this.refresh();
    } else for (const card of this.main.children) card.hass = value;
  }
  async refresh(force=false) {
    if (!this.account || !this.isConnected) return;
    const serial = ++this.serial;
    const it = this.lang?.startsWith("it");
    this.shadowRoot.querySelector("#refresh").ariaLabel = it ? "Aggiorna" : "Refresh";
    try {
      const profiles = await this.context.callApi("GET","health_sync/profiles");
      if (serial !== this.serial) return;
      const signature = JSON.stringify(profiles);
      if (!force && signature === this.signature) return;
      const cards = profiles.map(profile => {
        const card = document.createElement("health-sync-card");
        card.setConfig({entry_id:profile.entry_id, title:profile.title +
          (profile.shared ? (it ? " · Condiviso" : " · Shared") : "")});
        card.hass = this.context;
        return card;
      });
      this.main.replaceChildren(...cards);
      this.signature = signature;
      this.message.textContent = cards.length ? "" : (it ? "Nessun profilo disponibile per questo account." : "No profiles available for this account.");
    } catch {
      if (serial !== this.serial) return;
      this.reset();
      this.message.textContent = it ? "Profili non disponibili. Riprova." : "Profiles unavailable. Try again.";
    }
  }
}
if (!customElements.get("health-sync-panel")) customElements.define("health-sync-panel", HealthSyncPanel);
