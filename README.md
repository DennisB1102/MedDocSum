# MedDocSum

Lokale Desktop-Anwendung zur Verwaltung medizinischer Unterlagen. Liest Dokumente
(PDF, gescannte PDFs/Bilder, DOCX, TXT) mit der Anthropic API (Claude) aus, listet
Diagnosen und Therapien/weitere Verfahrensweisen tabellarisch auf und bietet ein
Freitextfeld, um Fragen zu den erfassten Unterlagen zu stellen.

Alle Daten (Dokumente, extrahierte Diagnosen/Therapien, Chat-Verlauf) werden
ausschliesslich lokal in `data/` gespeichert (SQLite-Datenbank + Kopien der
importierten Dateien). Fuer die inhaltliche Analyse wird der jeweilige Dokumentinhalt
an die Anthropic API uebertragen.

## Release bauen und weitergeben

1. Version in `app/version.py` erhoehen.
2. `build_exe.bat` ausfuehren. Ergebnis: `dist/MedDocSum.exe` und
   `release/MedDocSum-<version>.zip` (Zip enthaelt nur `MedDocSum.exe` und
   `LIES-MICH.txt`, nie einen API-Key).
3. Code committen und pushen, dann auf GitHub unter *Releases* ein neues Release
   anlegen: Tag `v<version>` (z.B. `v1.1.0`) und `dist/MedDocSum.exe` als Datei
   anhaengen. **Der Dateiname muss exakt `MedDocSum.exe` lauten**, sonst findet die
   App das Update nicht. Optional zusaetzlich die Zip anhaengen. Der Text im Feld
   "Describe this release" wird nach dem Update einmalig als Versionshinweis-Popup
   angezeigt (kurz halten, Aufzaehlung mit `- ` funktioniert gut).

Die gebaute exe speichert Datenbank, importierte Dokumente und den API-Key in
`%APPDATA%\MedDocSum`. Der API-Key wird beim ersten Start unter "Einstellungen"
eingetragen. Schema-Aenderungen der Datenbank laufen kuenftig ueber
`PRAGMA user_version` (aktuell 1, siehe `db.py`).

## Automatische Updates

Beim Start fragt die App `releases/latest` des Repos `DennisB1102/MedDocSum` ab
(`app/updater.py`). Ist der Tag neuer als `app/version.py`, erscheint ein Banner mit
"Jetzt aktualisieren": Die App laedt `MedDocSum.exe` aus dem Release, prueft die
SHA256-Summe, benennt die laufende exe in `.old` um, legt die neue an ihre Stelle und
startet neu. Das Repo muss oeffentlich bleiben, damit der Download ohne Zugangsdaten
funktioniert.

## Einrichtung (aus dem Quellcode starten)

1. Python-Abhaengigkeiten installieren:

   ```bash
   pip install -r requirements.txt
   ```

2. API-Key hinterlegen:

   ```bash
   cp .env.example .env
   ```

   und in `.env` den eigenen `ANTHROPIC_API_KEY` eintragen.

3. App starten:

   ```bash
   python app/main.py
   ```

## Funktionen

- **Dokumente importieren**: Ueber den Button oben rechts einen nativen Datei-Dialog
  oeffnen (Mehrfachauswahl moeglich). Jedes Dokument wird an Claude geschickt, das
  Diagnosen und Therapien strukturiert extrahiert.
- **Dokumentenablage**: Importierte Originale werden im Ordner `documents` neben der exe
  abgelegt und nach Datum, Art, Einrichtung und Thema benannt. Ein Klick auf eine Quelle
  in den Tabellen oeffnet das Dokument. Der Import laesst sich abbrechen.
- **Ausblenden und Filtern**: Einzelne Zeilen lassen sich per Kaestchen ausgrauen (der Zustand
  bleibt gespeichert); ein Suchfeld filtert alle Tabellen. Ausgegraute und gefilterte Zeilen
  werden nicht gedruckt.
- **Export**: Reiter zum Erstellen einer PDF-Zusammenfassung (`app/summary.py`,
  `app/export_pdf.py`, Bibliothek reportlab). Layout "Uebersicht" (Tabellen je Kategorie, Links
  zu den Originalen) oder "Bericht" (aufgebaut wie ein Entlassbericht, Texte von Claude). Auswahl
  von Kategorien, Medikation, Diagnosen, Therapien und ausgeblendeten Inhalten. Die Kategorie
  je Dokument wird automatisch bestimmt (inklusive Erkennung von Zweitkopien) und ist aenderbar.
- **Duplikate** (`app/duplicates.py`): Erkennung am Inhalt (Dateiinhalt, dann Text, bei Scans mit
  gleichem Dokumentdatum ein Vergleich durch Claude). Duplikate werden nach `documents/duplikate`
  verschoben und zaehlen in keiner Liste mit; "Kein Duplikat" holt sie zurueck.
- **Sparsame Abfragen**: Nach einem Import werden nur die neuen Unterlagen in die bestehenden
  Listen einsortiert (vollstaendig neu nur nach dem Loeschen eines Dokuments oder bei geaenderten
  Regeln). Die KI-Anfrage schickt nur eine Uebersicht mit; einzelne Dokumente sucht und liest
  Claude bei Bedarf selbst (`app/chat.py`).
- **Diagnosen**: Jede Erkrankung einmal, ueber alle Dokumente zusammengefuehrt, mit
  ICD-Code, Datum, Status und Quellen. Eingriffe werden getrennt ausgewiesen.
- **Medikation**: Nur die Dauermedikation, je Wirkstoff einmal, mit Dosierung und
  Einnahmeschema. Ausgeschlossene Medikamente stehen mit Begruendung darunter.
- **Therapie / Verfahrensweise**: Behandlungen und Empfehlungen ohne Wiederholungen,
  getrennt nach "Aktuell und offen" und "Durchgefuehrt".
- **KI-Anfrage**: Freitext-Chat, der ausschliesslich auf Basis der bisher importierten
  Unterlagen antwortet (kein eigenstaendiges medizinisches Wissen/Beratung).

## Hinweise

- Gescannte PDFs und Bilder werden ueber die Bildfaehigkeiten von Claude ausgewertet,
  eine lokale OCR-Software ist nicht erforderlich.
- Die App verwaltet aktuell eine einzelne Akte (alle importierten Dokumente gehoeren
  zum selben Patienten).
