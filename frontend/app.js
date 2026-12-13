function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str ?? "";
  return div.innerHTML;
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
        <td>${escapeHtml(d.filename)}</td>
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
        <td>${r.quellen.map(escapeHtml).join("<br>")}</td>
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
        <td>${escapeHtml(r.quelle)}</td>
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
        <td>${r.quellen.map(escapeHtml).join("<br>")}</td>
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
        <td>${r.quellen.map(escapeHtml).join("<br>")}</td>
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

function setupImport() {
  document.getElementById("importBtn").addEventListener("click", async () => {
    setStatus("Importiere und analysiere Dokumente...");
    try {
      const result = await window.pywebview.api.import_documents();
      const okCount = result.imported.length;
      const errCount = result.errors.length;
      if (okCount === 0 && errCount === 0) {
        setStatus("");
        return;
      }
      let msg = okCount ? `${okCount} Dokument(e) erfolgreich importiert.` : "";
      if (errCount) {
        msg += ` Fehler bei: ${result.errors.map((e) => `${e.filename} (${e.error})`).join(", ")}`;
      }
      setStatus(msg, errCount > 0 && okCount === 0);
      await refreshAll();
    } catch (err) {
      setStatus(`Fehler: ${err}`, true);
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
  setupImport();
  setupChat();
  setupSettings().then(() => checkForUpdate(false));
  showWhatsNew();
  refreshAll();
});
