const healthLabels = {
  steps:["Passi","Steps","walk","#53e1ff"],
  distance:["Distanza","Distance","map-marker-distance","#62caff"],
  active_energy:["Calorie attive","Active energy","fire","#ff9c64"],
  exercise:["Allenamento","Exercise","run","#64e7ae"],
  heart_rate:["Frequenza cardiaca","Heart rate","heart-pulse","#ff7795"],
  sleep:["Sonno","Sleep","weather-night","#b59bff"],
  resting_heart_rate:["Battito a riposo","Resting heart rate","heart-outline","#ff7795"],
  hrv:["Variabilità cardiaca","HRV","pulse","#ff89b0"],
  oxygen_saturation:["Saturazione","Oxygen saturation","water-percent","#62caff"],
  respiratory_rate:["Respirazione","Respiratory rate","lungs","#53e1ff"],
  resting_energy:["Calorie a riposo","Resting energy","fire","#ffbe70"],
  weight:["Peso","Weight","scale-bathroom","#64e7ae"],
  bmi:["Indice massa corporea","BMI","human","#64e7ae"],
  body_fat:["Massa grassa","Body fat","percent","#64e7ae"],
  lean_mass:["Massa magra","Lean mass","arm-flex","#64e7ae"],
  vo2_max:["VO₂ max","VO₂ max","run-fast","#62caff"],
  body_temperature:["Temperatura","Temperature","thermometer","#ff9c64"],
  sleep_core:["Sonno leggero","Core sleep","sleep","#b59bff"],
  sleep_deep:["Sonno profondo","Deep sleep","sleep","#ac95ff"],
  sleep_rem:["Sonno REM","REM sleep","weather-night","#ceabff"],
  sleep_awake:["Veglia","Awake","weather-sunny","#ffbe70"]
};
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
    this.config = config; this.days = config.days || 30; this.rows = []; this.loaded = false;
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
        label.append(box, this.text(...healthLabels[metric])); list.append(label, document.createElement("br"));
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
      ha-card{display:block;background:#091831;color:#f5f9ff;padding:14px;border:0;border-radius:20px}
      .grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr));gap:10px}
      @media(min-width:650px){.grid{grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr))}}
      .metric{background:linear-gradient(145deg,#193557,#102442);border:1px solid #284463;border-radius:18px;padding:14px;min-width:0;overflow-wrap:anywhere}
      h2{font-size:22px;letter-spacing:-.6px;margin:0 0 12px}
      h3{display:flex;align-items:center;font-size:14px;gap:6px;min-height:32px;margin:0 0 6px}
      ha-icon{color:var(--accent);--mdc-icon-size:21px;flex-shrink:0}
      .value{font-size:clamp(23px,6.6vw,32px);letter-spacing:-.8px;font-variant-numeric:tabular-nums}
      small,span,.stats{font-size:12px;color:#b8cce4}small{display:block;margin:4px 0}
      svg{color:var(--accent);height:auto;touch-action:pan-y;cursor:crosshair;display:block;margin:10px 0}
      circle{fill:currentColor;stroke:#102442;stroke-width:1}
      button,select{background:#183452;border:0;color:#e3f3ff;font-size:14px;min-height:42px}
      nav{display:flex;background:#112745;border-radius:14px;padding:4px;margin-bottom:14px}
      nav:empty,.error:empty{display:none}
      nav button{flex:1;background:transparent;margin:0;padding:2px;font-size:13px;border-radius:11px}
      nav button[aria-pressed=true]{background:#74e4ff;color:#061a30;font-weight:bold}
      .metric button{color:var(--accent);width:100%;margin:12px 0 -6px;border-radius:0;background:none;border-top:1px solid #ffffff20;padding:0;text-align:left}
      footer{margin-top:14px}dialog input[type=range]{width:100%;margin:18px 0}
      </style><ha-card><h2>Health Sync</h2><p class="error" role="status"></p><nav></nav><div class="grid"></div><details><summary></summary><div class="admin"></div></details></ha-card>`;
    this.shadowRoot.querySelector(".error").textContent = this.error || "";
    const nav = this.shadowRoot.querySelector("nav");
    const grid = this.shadowRoot.querySelector(".grid");
    const shared = this.access.shared;
    const tools = document.createElement("footer");
    grid.after(tools);
    if (!this.config.panel) this.button(tools,this.text("Aggiorna","Refresh"),()=>this.load());
    if (this.access.owner) this.button(tools,this.text("Famiglia","Family"),()=>this.sharing());
    if (this.access.admin || this.access.owner) this.button(tools,this.text("Associa dispositivo","Pair device"),()=>this.pairing());
    this.shadowRoot.querySelector("h2").textContent = this.config.panel ?
      (shared ? this.text("Valori condivisi","Shared values") : this.text("Riepilogo","Overview")) : this.config.title || "Health Sync";
    if (!shared && !this.error) for (const n of [7,30,90,365]) {
      this.button(nav,n+this.text(" giorni"," days"),()=>{this.days=n;this.draw()});
      nav.lastChild.setAttribute("aria-pressed",String(n===this.days));
    }
    const now = new Date();
    const end = Date.UTC(now.getFullYear(),now.getMonth(),now.getDate());
    const day = 86400000;
    const start = end-(this.days-1)*day;
    const fmt = new Intl.NumberFormat(this._hass.language,{maximumFractionDigits:2});
    const date = new Intl.DateTimeFormat(this._hass.language,{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
    for (const [key,[it,en,icon,color]] of Object.entries(healthLabels)) {
      const rows = this.rows.filter(r=>r.metric===key && (shared || (Date.parse(r.date)>=start && Date.parse(r.date)<=end)));
      if (!rows.length) continue;
      const tile = document.createElement("section");
      tile.className="metric";
      tile.style.setProperty("--accent",color);
      const name=this.text(it,en);
      const unit=key==="steps"?this.text("passi","steps"):this.access.units?.[key]||"";
      const values=rows.map(r=>r.value);
      const low=Math.min(...values), high=Math.max(...values);
      const avg=values.reduce((a,b)=>a+b,0)/rows.length;
      const render=(box,index)=>{
        const row=rows[index];
        box.querySelector(".value").textContent=fmt.format(row.value);
        box.querySelector("small").textContent=date.format(Date.parse(row.date));
        box.querySelectorAll("circle").forEach(dot=>dot.remove());
        if (!shared) {
          const dot=document.createElementNS("http://www.w3.org/2000/svg","circle");
          dot.setAttribute("cx",x(row));dot.setAttribute("cy",y(row));dot.setAttribute("r",3);
          box.querySelector("svg").append(dot);
        }
      };
      const x=r=>5+170*(Date.parse(r.date)-start)/(end-start);
      const y=r=>high===low?35:61-52*(r.value-low)/(high-low);
      tile.innerHTML=`<h3><ha-icon icon="mdi:${icon}"></ha-icon>${name}</h3><strong class="value"></strong> <span></span><small></small>`;
      tile.querySelector("span").textContent=unit;
      if (!shared) {
        const path=rows.map((r,i)=>(i && Date.parse(r.date)-Date.parse(rows[i-1].date)===day?"L":"M")+x(r)+" "+y(r)).join(" ");
        const points=rows.map(r=>"M"+x(r)+" "+y(r)+"h0.01").join(" ");
        tile.insertAdjacentHTML("beforeend",`<svg viewBox="0 0 180 70" role="img" aria-label="${name}"><path d="M5 10H175 M5 35H175 M5 60H175" stroke="#ffffff22" stroke-dasharray="3 4"/><path d="${path} ${points}" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/></svg>
        <div class="stats">${this.text("Media","Avg")} <b>${fmt.format(avg)}</b> · ${rows.length}/${this.days}</div>`);
        const bind=box=>{
          const svg=box.querySelector("svg");
          const pick=e=>{
            const rect=svg.getBoundingClientRect();
            const px=90+(e.clientX-rect.left-rect.width/2)/Math.min(rect.width/180,rect.height/70);
            const nearest=rows.reduce((a,b)=>Math.abs(x(a)-px)<Math.abs(x(b)-px)?a:b);
            render(box,rows.indexOf(nearest));
          };
          svg.onpointerdown=pick;
          svg.onpointermove=e=>{if(e.buttons)pick(e)};
        };
        bind(tile);
        this.button(tile,this.text("Dettagli","Details")+" ›",()=>{
          const dialog=document.createElement("dialog");
          const detail=tile.cloneNode(true);
          detail.querySelector("button").remove();
          detail.querySelector(".stats").textContent+= " · Min "+fmt.format(low)+" · Max "+fmt.format(high);
          const slider=document.createElement("input");
          slider.type="range";slider.min=0;slider.max=rows.length-1;slider.value=slider.max;
          slider.setAttribute("aria-label",name);
          slider.oninput=()=>render(detail,Number(slider.value));
          detail.append(slider);
          render(detail,rows.length-1);
          dialog.append(detail);
          this.button(dialog,this.text("Chiudi","Close"),()=>dialog.close());
          dialog.onclose=()=>dialog.remove();
          this.shadowRoot.append(dialog);dialog.showModal();
        });
      }
      render(tile,rows.length-1);
      grid.append(tile);
    }
    if (!grid.children.length && !this.error) grid.textContent=this.text("Nessun dato disponibile.","No data available.");
    if (!this.access.admin) {
      this.shadowRoot.querySelector("details").remove();
      if (this.access.owner) this.button(tools,this.text("Esporta dati","Export data"),()=>this.exportData());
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
      :host{display:block;height:100%;overflow:auto;background:#061329;color:white}
      header{position:sticky;top:0;z-index:1;display:flex;align-items:center;gap:12px;padding:6px 12px;background:#071e42;color:white}
      h1{font-size:20px;margin:0;flex:1}button{background:none;color:inherit;border:none;cursor:pointer;width:44px;height:44px}
      main,p{max-width:1120px;margin:16px auto;padding:0 12px}health-sync-card{margin-bottom:20px}
      ha-icon[icon="mdi:heart-pulse"]{color:#47eeff}
      p:empty{display:none}select{font:inherit;font-weight:600;background:#163657;color:#fff;border:1px solid #335677;border-radius:14px;width:100%;padding:12px;margin-bottom:12px}
      main{padding:0 6px 48px}header{background:#091831}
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
    } else for (const card of this.main.querySelectorAll("health-sync-card")) card.hass = value;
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
      const picker = document.createElement("select");
      picker.setAttribute("aria-label",it?"Persona":"Person");
      const container = document.createElement("div");
      const previous = this.main.querySelector("select")?.value;
      let days = this.main.querySelector("health-sync-card")?.days || 30;
      for (const [i,profile] of profiles.entries()) {
        const duplicate = profiles.some(p => p !== profile && p.title === profile.title);
        const title = profile.title + (duplicate ? " · "+(i+1) : "") +
          (profile.shared ? (it ? " · Condiviso" : " · Shared") : "");
        picker.add(new Option(title,profile.entry_id));
      }
      if (profiles.some(p=>p.entry_id===previous)) picker.value = previous;
      const show = () => {
        days = container.firstChild?.days || days;
        container.replaceChildren();
        if (!picker.value) return;
        const card = document.createElement("health-sync-card");
        card.setConfig({entry_id:picker.value,panel:true,days});
        container.append(card);
        card.hass = this.context;
      };
      picker.onchange = show;
      this.main.replaceChildren();
      if (profiles.length) {
        this.main.append(picker,container);
        show();
      }
      this.signature = signature;
      this.message.textContent = profiles.length ? "" : (it ? "Nessun profilo disponibile per questo account." : "No profiles available for this account.");
    } catch {
      if (serial !== this.serial) return;
      this.reset();
      this.message.textContent = it ? "Profili non disponibili. Riprova." : "Profiles unavailable. Try again.";
    }
  }
}
if (!customElements.get("health-sync-panel")) customElements.define("health-sync-panel", HealthSyncPanel);
