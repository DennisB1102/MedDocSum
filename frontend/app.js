function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
}

function escapeAttr(str) {
  return escapeHtml(str).replace(/"/g, "&quot;");
}

// Quelle als Link, ein Klick oeffnet das Dokument im Standardprogramm.
function docLink(name) {
  if (!name) return "";
  // Umbruchmoeglichkeit nach jedem Unterstrich, damit lange Namen nicht mitten im Datum brechen.
  const label = escapeHtml(name).replace(/_/g, "_<wbr>");
  return `<a href="#" class="doc-link" data-doc="${escapeAttr(name)}">${label}</a>`;
}

let toastTimer = null;
function showToast(text) {
  const el = document.getElementById("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.hidden = true), 6000);
}

function setupDocLinks() {
  document.addEventListener("click", async (ev) => {
    const link = ev.target.closest(".doc-link");
    if (!link) return;
    ev.preventDefault();
    try {
      const res = await window.pywebview.api.open_document(link.dataset.doc);
      if (!res.ok) showToast(res.error);
    } catch (err) {
      showToast(`Fehler: ${err}`);
    }
  });
}

function preparePrint() {
  const active = document.querySelector(".tab-btn.active");
  document.getElementById("printTitle").textContent = active ? active.textContent : "";
  const now = new Date().toLocaleString("de-DE", { dateStyle: "long", timeStyle: "short" });
  document.getElementById("printMeta").textContent = `MedDocSum – gedruckt am ${now}`;
}

function setupTabs() {
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    });
  });

  document.getElementById("printBtn").addEventListener("click", () => window.print());
  window.addEventListener("beforeprint", preparePrint);
}

async function refreshDocuments() {
  const docs = await window.pywebview.api.get_documents();
  const body = document.getElementById("documentsBody");
  body.innerHTML = docs
    .map(
      (d) => `
      <tr>
        <td>${escapeHtml(d.upload_date)}</td>
        <td${d.originalname && d.originalname !== d.filename ? ` title="Originalname: ${escapeAttr(d.originalname)}"` : ""}>${docLink(d.filename)}</td>
        <td>${escapeHtml(d.filetype)}</td>
        <td>${escapeHtml(d.zusammenfassung)}</td>
        <td class="no-print"><button class="link-btn" data-id="${d.id}">Loeschen</button></td>
      </tr>`
    )
    .join("");

  body.querySelectorAll(".link-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await window.pywebview.api.delete_document(parseInt(btn.dataset.id, 10));
      await refreshAll();
    });
  });
}

async function refreshDiagnoses() {
  const body = document.getElementById("diagnosesBody");
  const excluded = document.getElementById("diagExcluded");
  body.innerHTML = "";
  excluded.hidden = true;
  setStatusOn("diagStatus", "Diagnosen werden zusammengeführt ...");

  const res = await window.pywebview.api.get_diagnoses();
  setStatusOn("diagStatus", res.error || "", !!res.error);
  body.innerHTML = res.diagnosen
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(r.diagnose)}</td>
        <td>${escapeHtml(r.icd_code)}</td>
        <td>${escapeHtml(r.datum)}</td>
        <td>${escapeHtml(r.status)}</td>
        <td>${escapeHtml(r.anmerkung)}</td>
        <td>${r.quellen.map(docLink).join("<br>")}</td>
      </tr>`
    )
    .join("");

  document.getElementById("diagExcludedTitle").textContent =
    `Nicht als Diagnose geführt (${res.nicht_uebernommen.length})`;
  document.getElementById("diagExcludedBody").innerHTML = res.nicht_uebernommen
    .map((r) => `<tr><td>${escapeHtml(r.diagnose)}</td><td>${escapeHtml(r.grund)}</td></tr>`)
    .join("");
  excluded.hidden = res.nicht_uebernommen.length === 0;
}

async function refreshMedications() {
  const body = document.getElementById("medicationsBody");
  const excluded = document.getElementById("medExcluded");
  body.innerHTML = "";
  excluded.hidden = true;
  setStatusOn("medStatus", "Dauermedikation wird ermittelt ...");

  const res = await window.pywebview.api.get_medications();
  setStatusOn("medStatus", res.error || "", !!res.error);
  body.innerHTML = res.dauermedikation
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(r.wirkstoff)}</td>
        <td>${escapeHtml(r.medikament)}</td>
        <td>${escapeHtml(r.dosierung)}</td>
        <td>${escapeHtml(r.einnahme)}</td>
        <td>${escapeHtml(r.anmerkung)}</td>
        <td>${escapeHtml(r.stand)}</td>
        <td>${docLink(r.quelle)}</td>
      </tr>`
    )
    .join("");

  document.getElementById("medExcludedTitle").textContent =
    `Nicht in der Dauermedikation (${res.nicht_uebernommen.length})`;
  document.getElementById("medExcludedBody").innerHTML = res.nicht_uebernommen
    .map((r) => `<tr><td>${escapeHtml(r.medikament)}</td><td>${escapeHtml(r.grund)}</td></tr>`)
    .join("");
  excluded.hidden = res.nicht_uebernommen.length === 0;
}

async function refreshTherapies() {
  const openBody = document.getElementById("therapiesOpenBody");
  const doneBody = document.getElementById("therapiesDoneBody");
  const excluded = document.getElementById("therExcluded");
  openBody.innerHTML = "";
  doneBody.innerHTML = "";
  excluded.hidden = true;
  setStatusOn("therStatus", "Therapien werden zusammengeführt ...");

  const res = await window.pywebview.api.get_therapies();
  setStatusOn("therStatus", res.error || "", !!res.error);
  openBody.innerHTML = res.offen
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(r.massnahme)}</td>
        <td>${escapeHtml(r.art)}</td>
        <td>${escapeHtml(r.datum)}</td>
        <td>${escapeHtml(r.status)}</td>
        <td>${escapeHtml(r.anmerkung)}</td>
        <td>${escapeHtml(r.stand)}</td>
        <td>${r.quellen.map(docLink).join("<br>")}</td>
      </tr>`
    )
    .join("");
  doneBody.innerHTML = res.durchgefuehrt
    .map(
      (r) => `
      <tr>
        <td>${escapeHtml(r.datum)}</td>
        <td>${escapeHtml(r.massnahme)}</td>
        <td>${escapeHtml(r.art)}</td>
        <td>${escapeHtml(r.anmerkung)}</td>
        <td>${r.quellen.map(docLink).join("<br>")}</td>
      </tr>`
    )
    .join("");

  document.getElementById("therExcludedTitle").textContent =
    `Nicht aufgeführt (${res.nicht_uebernommen.length})`;
  document.getElementById("therExcludedBody").innerHTML = res.nicht_uebernommen
    .map((r) => `<tr><td>${escapeHtml(r.massnahme)}</td><td>${escapeHtml(r.grund)}</td></tr>`)
    .join("");
  excluded.hidden = res.nicht_uebernommen.length === 0;
}

async function refreshChat() {
  const history = await window.pywebview.api.get_chat_history();
  const log = document.getElementById("chatLog");
  log.innerHTML = history
    .map(
      (m) => `
      <div class="chat-msg ${m.role}">
        <div class="role">${m.role === "user" ? "Du" : "Assistent"}</div>
        <div class="bubble">${escapeHtml(m.content)}</div>
      </div>`
    )
    .join("");
  log.scrollTop = log.scrollHeight;
}

async function refreshAll() {
  await Promise.all([refreshDocuments(), refreshDiagnoses(), refreshMedications(), refreshTherapies(), refreshChat()]);
}

function setStatusOn(id, text, isError = false) {
  const el = document.getElementById(id);
  el.textContent = text;
  el.classList.toggle("error", isError);
}

function setStatus(text, isError = false) {
  setStatusOn("importStatus", text, isError);
}

async function setupSettings() {
  const panel = document.getElementById("settingsPanel");
  document.getElementById("settingsBtn").addEventListener("click", () => {
    panel.hidden = !panel.hidden;
  });

  document.getElementById("keyForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const input = document.getElementById("apiKeyInput");
    try {
      const res = await window.pywebview.api.save_api_key(input.value);
      if (res.ok) {
        input.value = "";
        setStatusOn("settingsStatus", "API-Key gespeichert.");
      } else {
        setStatusOn("settingsStatus", res.error, true);
      }
    } catch (err) {
      setStatusOn("settingsStatus", `Fehler: ${err}`, true);
    }
  });

  document.getElementById("checkUpdateBtn").addEventListener("click", () => checkForUpdate(true));
  document.getElementById("updateBtn").addEventListener("click", installUpdate);

  const info = await window.pywebview.api.get_app_info();
  document.getElementById("appVersion").textContent = info.version;
  if (!info.has_api_key) {
    panel.hidden = false;
    setStatusOn("settingsStatus", "Bitte zuerst den API-Key eintragen, bevor Dokumente importiert werden.", true);
  }
}

async function showWhatsNew() {
  let info;
  try {
    info = await window.pywebview.api.get_whats_new();
  } catch (err) {
    return;
  }
  if (!info) return;
  document.getElementById("whatsNewTitle").textContent = `Aktualisiert auf Version ${info.version}`;
  document.getElementById("whatsNewNotes").textContent = info.notes;
  document.getElementById("whatsNewDialog").showModal();
}

async function checkForUpdate(manual) {
  let info;
  try {
    info = await window.pywebview.api.check_update();
  } catch (err) {
    info = { available: false, error: `Fehler: ${err}` };
  }
  if (info.available) {
    document.getElementById("updateText").textContent = `Neue Version ${info.version} verfügbar.`;
    document.getElementById("updateBtn").hidden = !info.can_install;
    document.getElementById("updateBanner").hidden = false;
    if (manual) setStatusOn("settingsStatus", "");
  } else if (manual) {
    setStatusOn("settingsStatus", info.error || "Die aktuelle Version ist installiert.", !!info.error);
  }
}

async function installUpdate() {
  const btn = document.getElementById("updateBtn");
  btn.disabled = true;
  setStatusOn("updateStatus", "Update wird geladen ...");
  try {
    const res = await window.pywebview.api.apply_update();
    if (res.ok) {
      setStatusOn("updateStatus", "Update installiert. Die App startet neu ...");
    } else {
      setStatusOn("updateStatus", res.error, true);
      btn.disabled = false;
    }
  } catch (err) {
    setStatusOn("updateStatus", `Fehler: ${err}`, true);
    btn.disabled = false;
  }
}

function formatRemaining(seconds) {
  if (seconds < 5) return "gleich fertig";
  const s = Math.round(seconds / 5) * 5;
  if (s < 60) return `ca. ${s} Sek.`;
  return `ca. ${Math.floor(s / 60)} Min. ${String(s % 60).padStart(2, "0")} Sek.`;
}

function showImportProgress(p) {
  const dialog = document.getElementById("importDialog");
  document.getElementById("importBar").style.width = `${p.percent}%`;
  document.getElementById("importPercent").textContent = `${Math.round(p.percent)} %`;
  document.querySelector("#importDialog .progress").setAttribute("aria-valuenow", Math.round(p.percent));

  if (p.phase === "zusammenfuehren") {
    document.getElementById("importFile").textContent = "Diagnosen, Medikation und Therapien werden zusammengeführt ...";
  } else {
    const count = p.total > 1 ? `Datei ${p.index} von ${p.total}: ` : "";
    document.getElementById("importFile").textContent = `${count}${p.filename} wird analysiert ...`;
  }
  document.getElementById("importRemaining").textContent = `Verbleibend: ${formatRemaining(p.remaining_seconds)}`;
  return dialog;
}

async function runImportProgress() {
  const dialog = document.getElementById("importDialog");
  document.getElementById("importErrors").textContent = "";
  document.getElementById("importClose").hidden = true;
  document.getElementById("importCancel").hidden = false;
  document.getElementById("importCancel").disabled = false;
  document.getElementById("importTitle").textContent = "Dokumente werden importiert";
  showImportProgress({ percent: 0, phase: "datei", index: 1, total: 1, filename: "", remaining_seconds: 60 });
  dialog.showModal();

  let p;
  do {
    await new Promise((resolve) => setTimeout(resolve, 400));
    p = await window.pywebview.api.get_import_progress();
    if (p && !p.finished) showImportProgress(p);
  } while (p && !p.finished);
  return p;
}

function setupImport() {
  const dialog = document.getElementById("importDialog");
  // Waehrend des Imports laesst sich das Fenster nicht mit Esc schliessen, nur ueber "Abbrechen".
  dialog.addEventListener("cancel", (ev) => {
    if (!document.getElementById("importClose").hidden) return;
    ev.preventDefault();
  });

  document.getElementById("importCancel").addEventListener("click", async () => {
    document.getElementById("importCancel").disabled = true;
    document.getElementById("importFile").textContent = "Import wird abgebrochen ...";
    await window.pywebview.api.cancel_import();
  });

  const btn = document.getElementById("importBtn");
  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      const start = await window.pywebview.api.import_documents();
      if (!start.ok) {
        setStatus(start.error, true);
        return;
      }
      if (!start.started) return;

      setStatus("");
      const result = await runImportProgress();
      const okCount = result.imported.length;
      const errCount = result.errors.length;

      if (result.cancelled) {
        dialog.close();
        await refreshAll();
        setStatus(
          okCount
            ? `Import abgebrochen. ${okCount} Dokument(e) wurden bereits importiert.`
            : "Import abgebrochen. Es wurde nichts importiert."
        );
        return;
      }

      document.getElementById("importBar").style.width = "100%";
      await refreshAll();

      let msg = okCount ? `${okCount} Dokument(e) erfolgreich importiert.` : "";
      if (errCount) {
        document.getElementById("importTitle").textContent = "Import abgeschlossen";
        document.getElementById("importFile").textContent = msg;
        document.getElementById("importPercent").textContent = "100 %";
        document.getElementById("importRemaining").textContent = "";
        document.getElementById("importErrors").textContent =
          "Fehler bei: " + result.errors.map((e) => `${e.filename} (${e.error})`).join(", ");
        document.getElementById("importCancel").hidden = true;
        document.getElementById("importClose").hidden = false;
        msg += ` Fehler bei ${errCount} Datei(en).`;
      } else {
        dialog.close();
      }
      setStatus(msg, errCount > 0 && okCount === 0);
    } catch (err) {
      dialog.close();
      setStatus(`Fehler: ${err}`, true);
    } finally {
      btn.disabled = false;
    }
  });
}

function setupChat() {
  document.getElementById("chatForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const input = document.getElementById("chatInput");
    const question = input.value.trim();
    if (!question) return;
    input.value = "";
    input.disabled = true;
    await refreshChat();
    try {
      await window.pywebview.api.send_chat_message(question);
    } finally {
      input.disabled = false;
      input.focus();
      await refreshChat();
    }
  });
}

window.addEventListener("pywebviewready", () => {
  setupTabs();
  setupDocLinks();
  setupImport();
  setupChat();
  setupSettings().then(() => checkForUpdate(false));
  showWhatsNew();
  refreshAll();
});
