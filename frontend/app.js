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

// Kaestchen am Zeilenanfang: abgewaehlt = Eintrag ausgegraut. Der Zustand wird gespeichert.
function toggleCell(art, row) {
  return `<td class="no-print col-toggle"><input type="checkbox" class="row-toggle" data-art="${art}" data-key="${escapeAttr(row.key)}"
    ${row.ausgeblendet ? "" : "checked"} aria-label="Eintrag anzeigen" title="Abwählen, um den Eintrag auszugrauen"></td>`;
}

function rowClass(row) {
  return row.ausgeblendet ? ' class="greyed"' : "";
}

function setupRowToggles() {
  document.addEventListener("change", async (ev) => {
    const box = ev.target.closest(".row-toggle");
    if (!box) return;
    const row = box.closest("tr");
    row.classList.toggle("greyed", !box.checked);
    applyFilter();
    try {
      const res = await window.pywebview.api.set_hidden(box.dataset.art, box.dataset.key, !box.checked);
      if (!res.ok) throw new Error(res.error);
    } catch (err) {
      box.checked = !box.checked;  // Speichern fehlgeschlagen: alten Zustand wiederherstellen
      row.classList.toggle("greyed", !box.checked);
      applyFilter();
      showToast(`Der Zustand konnte nicht gespeichert werden: ${err.message || err}`);
    }
  });
}

const FILTERED_BODIES = ["documentsBody", "diagnosesBody", "medicationsBody", "therapiesOpenBody", "therapiesDoneBody"];

function rowText(tr) {
  return [...tr.cells].filter((c) => !c.classList.contains("no-print")).map((c) => c.textContent).join(" ").toLowerCase();
}

// Zeigt nur Zeilen, die alle Suchwoerter enthalten (und ggf. keine ausgegrauten).
function applyFilter() {
  const terms = document.getElementById("filterInput").value.toLowerCase().split(/\s+/).filter(Boolean);
  const hideGreyed = document.getElementById("hideGreyed").checked;
  for (const id of FILTERED_BODIES) {
    for (const tr of document.getElementById(id).rows) {
      const text = rowText(tr);
      tr.hidden = !terms.every((t) => text.includes(t)) || (hideGreyed && tr.classList.contains("greyed"));
    }
  }
  updateFilterCount();
}

function updateFilterCount() {
  const active = document.querySelector(".tab-content.active");
  const rows = active ? [...active.querySelectorAll("tbody")].filter((b) => FILTERED_BODIES.includes(b.id)).flatMap((b) => [...b.rows]) : [];
  const shown = rows.filter((r) => !r.hidden).length;
  const filtering = rows.length !== shown;
  const el = document.getElementById("filterCount");
  el.textContent = !rows.length ? "" : filtering ? (shown ? `${shown} von ${rows.length} Einträgen` : "Keine Treffer") : `${rows.length} Einträge`;
}

function setupFilter() {
  document.getElementById("filterInput").addEventListener("input", applyFilter);
  document.getElementById("hideGreyed").addEventListener("change", applyFilter);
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
      document.getElementById("toolbar").hidden = btn.dataset.tab === "chat" || btn.dataset.tab === "export";
      updateFilterCount();
      if (btn.dataset.tab === "export") loadExport();
    });
  });

  document.getElementById("printBtn").addEventListener("click", () => window.print());
  window.addEventListener("beforeprint", preparePrint);
}

function duplicateNote(d) {
  if (!d.duplikat_von) return "";
  return `<div class="dup-note">Duplikat von ${escapeHtml(d.duplikat_von_name || "?")} <button type="button" class="link-btn not-dup" data-id="${d.id}">Kein Duplikat</button></div>`;
}

async function refreshDocuments() {
  const docs = await window.pywebview.api.get_documents();
  const body = document.getElementById("documentsBody");
  body.innerHTML = docs
    .map(
      (d) => `
      <tr${d.duplikat_von ? ' class="duplicate"' : rowClass(d)}>
        ${d.duplikat_von ? '<td class="no-print col-toggle"></td>' : toggleCell("dokumente", d)}
        <td>${escapeHtml(d.upload_date)}</td>
        <td${d.originalname && d.originalname !== d.filename ? ` title="Originalname: ${escapeAttr(d.originalname)}"` : ""}>${docLink(d.filename)}${duplicateNote(d)}</td>
        <td>${escapeHtml(d.filetype)}</td>
        <td class="no-print">${d.duplikat_von ? "Duplikate" : `<input class="cat-input" type="text" list="categoryList" data-id="${d.id}" value="${escapeAttr(d.kategorie || "")}" placeholder="–" />`}</td>
        <td>${escapeHtml(d.zusammenfassung)}</td>
        <td class="no-print"><button class="link-btn delete-doc" data-id="${d.id}">Loeschen</button></td>
      </tr>`
    )
    .join("");

  body.querySelectorAll(".delete-doc").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await window.pywebview.api.delete_document(parseInt(btn.dataset.id, 10));
      exportLoaded = false;
      await refreshAll();
    });
  });
  body.querySelectorAll(".not-dup").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      await window.pywebview.api.restore_duplicate(parseInt(btn.dataset.id, 10));
      await refreshAll();
    });
  });
  const known = [...new Set(docs.map((d) => d.kategorie).filter((k) => k && k !== "Duplikate"))].sort();
  document.getElementById("categoryList").innerHTML = known.map((k) => `<option value="${escapeAttr(k)}"></option>`).join("");
  body.querySelectorAll(".cat-input").forEach((input) => {
    input.addEventListener("change", async () => {
      await window.pywebview.api.set_document_category(parseInt(input.dataset.id, 10), input.value);
      exportLoaded = false;
      await refreshDocuments();
    });
  });
  applyFilter();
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
      <tr${rowClass(r)}>
        ${toggleCell("diagnosen", r)}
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
  applyFilter();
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
      <tr${rowClass(r)}>
        ${toggleCell("medikation", r)}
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
  applyFilter();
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
      <tr${rowClass(r)}>
        ${toggleCell("therapien", r)}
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
      <tr${rowClass(r)}>
        ${toggleCell("therapien", r)}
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
  applyFilter();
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
  exportLoaded = false;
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

let jobKind = "import"; // "import" oder "duplikate"

function showImportProgress(p) {
  const dialog = document.getElementById("importDialog");
  document.getElementById("importBar").style.width = `${p.percent}%`;
  document.getElementById("importPercent").textContent = `${Math.round(p.percent)} %`;
  document.querySelector("#importDialog .progress").setAttribute("aria-valuenow", Math.round(p.percent));

  if (p.phase === "zusammenfuehren") {
    document.getElementById("importFile").textContent = "Diagnosen, Medikation und Therapien werden zusammengeführt ...";
  } else {
    const count = p.total > 1 ? `Datei ${p.index} von ${p.total}: ` : "";
    const verb = jobKind === "duplikate" ? "wird geprüft" : "wird analysiert";
    document.getElementById("importFile").textContent = `${count}${p.filename} ${verb} ...`;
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
  document.getElementById("importTitle").textContent = jobKind === "duplikate" ? "Duplikate werden gesucht" : "Dokumente werden importiert";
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
    document.getElementById("importFile").textContent = "Wird abgebrochen ...";
    await window.pywebview.api.cancel_import();
  });

  const importBtn = document.getElementById("importBtn");
  const dupBtn = document.getElementById("dupBtn");
  importBtn.addEventListener("click", () => runJob("import", () => window.pywebview.api.import_documents()));
  dupBtn.addEventListener("click", () => runJob("duplikate", () => window.pywebview.api.find_duplicates()));
}

function duplicateText(results) {
  const found = results.filter((r) => r.duplikat_von);
  if (!found.length) return "";
  const list = found.map((r) => `${r.filename} (wie ${r.duplikat_von})`).join(", ");
  return `${found.length} Duplikat(e) nach documents\\duplikate gelegt: ${list}`;
}

function summaryText(kind, results) {
  const duplicates = duplicateText(results);
  if (kind === "duplikate") {
    return `${results.length} Dokument(e) geprüft. ${duplicates || "Keine Duplikate gefunden."}`;
  }
  const fresh = results.length - results.filter((r) => r.duplikat_von).length;
  return [fresh ? `${fresh} Dokument(e) erfolgreich importiert.` : "", duplicates].filter(Boolean).join(" ");
}

async function runJob(kind, startJob) {
  const dialog = document.getElementById("importDialog");
  const buttons = [document.getElementById("importBtn"), document.getElementById("dupBtn")];
  buttons.forEach((b) => (b.disabled = true));
  try {
    const start = await startJob();
    if (!start.ok) {
      setStatus(start.error, true);
      return;
    }
    if (!start.started) {
      if (kind === "duplikate") setStatus("Alle Dokumente sind bereits auf Duplikate geprüft.");
      return;
    }

    jobKind = kind;
    setStatus("");
    const result = await runImportProgress();
    const errCount = result.errors.length;
    const label = kind === "duplikate" ? "Suche" : "Import";

    if (result.cancelled) {
      dialog.close();
      await refreshAll();
      setStatus(`${label} abgebrochen. ${summaryText(kind, result.imported) || "Es wurde nichts importiert."}`);
      return;
    }

    document.getElementById("importBar").style.width = "100%";
    await refreshAll();

    let msg = summaryText(kind, result.imported);
    if (errCount) {
      document.getElementById("importTitle").textContent = `${label} abgeschlossen`;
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
    setStatus(msg, errCount > 0 && result.imported.length === 0);
  } catch (err) {
    dialog.close();
    setStatus(`Fehler: ${err}`, true);
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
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

let exportLoaded = false;
let exportPath = "";

async function loadExport() {
  if (exportLoaded) return;
  setStatusOn("exportStatus", "Kategorien werden ermittelt ...");
  const box = document.getElementById("exportCategories");
  const options = await window.pywebview.api.get_export_options();
  if (options.error) {
    box.innerHTML = "";
    setStatusOn("exportStatus", options.error, true);
    return;
  }
  const checked = new Set([...box.querySelectorAll("input:checked")].map((i) => i.value));
  const first = box.children.length === 0;
  box.innerHTML = options.kategorien
    .map((k) => {
      const on = first ? k.name !== "Duplikate" : checked.has(k.name);
      return `<label class="check"><input type="checkbox" value="${escapeAttr(k.name)}"${on ? " checked" : ""} /> ${escapeHtml(k.name)} (${k.anzahl})</label>`;
    })
    .join("");
  const name = document.getElementById("exportName");
  const born = document.getElementById("exportBorn");
  if (!name.value) name.value = options.patient_name || "";
  if (!born.value) born.value = options.geburtsdatum || "";
  setStatusOn("exportStatus", "");
  exportLoaded = true;
  refreshDocuments();
}

function setupExport() {
  const setAll = (on) => document.querySelectorAll("#exportCategories input").forEach((i) => (i.checked = on));
  document.getElementById("exportAll").addEventListener("click", () => setAll(true));
  document.getElementById("exportNone").addEventListener("click", () => setAll(false));
  document.getElementById("exportOpen").addEventListener("click", () => window.pywebview.api.open_export(exportPath));

  document.getElementById("exportBtn").addEventListener("click", async () => {
    const button = document.getElementById("exportBtn");
    const layout = document.querySelector('input[name="exportLayout"]:checked').value;
    const opts = {
      layout,
      kategorien: [...document.querySelectorAll("#exportCategories input:checked")].map((i) => i.value),
      medikation: document.getElementById("exportMed").checked,
      diagnosen: document.getElementById("exportDiag").checked,
      therapien: document.getElementById("exportTher").checked,
      ausgeblendete: document.getElementById("exportHidden").checked,
      patient_name: document.getElementById("exportName").value,
      geburtsdatum: document.getElementById("exportBorn").value,
    };
    button.disabled = true;
    document.getElementById("exportOpen").hidden = true;
    setStatusOn("exportStatus", layout === "bericht" ? "Bericht wird formuliert und erstellt ..." : "PDF wird erstellt ...");
    try {
      const res = await window.pywebview.api.export_summary(opts);
      if (!res.ok) setStatusOn("exportStatus", res.error, true);
      else if (res.cancelled) setStatusOn("exportStatus", "");
      else {
        exportPath = res.path;
        setStatusOn("exportStatus", `Gespeichert: ${res.path}`);
        document.getElementById("exportOpen").hidden = false;
      }
    } catch (err) {
      setStatusOn("exportStatus", `Fehler beim Export: ${err}`, true);
    } finally {
      button.disabled = false;
    }
  });
}

window.addEventListener("pywebviewready", () => {
  setupTabs();
  setupExport();
  setupDocLinks();
  setupRowToggles();
  setupFilter();
  setupImport();
  setupChat();
  setupSettings().then(() => checkForUpdate(false));
  showWhatsNew();
  refreshAll();
});
