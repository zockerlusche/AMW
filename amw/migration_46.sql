-- Schema 45 → 46 (A3026, TH200 H5): Klickweg je Paket für die Prüfanleitung – wo der Mensch den Punkt findet (Seite › Menü › …).
-- Setzen: amw aufgabe klickweg A<nr> --text „…“ (Bearbeiter beim Abliefern, Lead, Mensch). Leer: der Klickweg entfällt im Punkt.
-- ALTER TABLE ADD COLUMN kennt kein IF NOT EXISTS; wie migration_44: Tabelle neu anlegen (gleicher Wortlaut wie in schema.sql), die
-- bisherigen Spalten jeder Zeile mit ihrer id kopieren (klickweg leer), alte ersetzen, beide Indizes und die drei Trigger neu.
-- Fremdschlüssel anderer Tabellen nennen „aufgabe“ beim Namen und gelten nach dem Umbenennen weiter (db.migrieren: foreign_keys
-- aus, danach foreign_key_check). Läuft in der Transaktion von db.migrieren (sichert vorher, KR17).
CREATE TABLE aufgabe_neu (
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  titel          TEXT NOT NULL,
  auftrag        TEXT,
  agent          TEXT,                            -- Besitzer; nur er (oder TL) darf Status setzen
  pruefer        TEXT,
  federfuehrend  TEXT,                            -- vor der des Bogens; zuständig = diese › Bogen › Lead
  angelegt_von   TEXT NOT NULL,
  status         TEXT NOT NULL DEFAULT 'wartet' CHECK (status IN ('wartet', 'laeuft', 'blockiert', 'fertig', 'verworfen')),
  einstufung     TEXT NOT NULL DEFAULT 'aktiv' CHECK (einstufung IN ('aktiv', 'keine_prio', 'geparkt', 'pool')),
  rang           INTEGER NOT NULL DEFAULT 50,
  wartet_auf     TEXT,
  abhaengig_von  TEXT,                            -- Aufgaben-Nummern, Komma-getrennt
  phase          TEXT,                            -- nur Meilensteine
  beleg          TEXT,                            -- Commit, Datei:Zeile, Folgeaufgabe – Pflicht bei fertig/verworfen
  bemerkung      TEXT,
  angelegt_utc   TEXT NOT NULL,
  begonnen_utc   TEXT,
  fertig_utc     TEXT,
  geparkt_utc    TEXT,
  geparkt_von    TEXT,
  bogen_id       INTEGER REFERENCES bogen(id),
  kriterien      TEXT,
  schaetzung_h   REAL,
  komplexitaet   INTEGER,
  verantwortlich TEXT,
  pruefbefehl    TEXT,
  dateibereich   TEXT,
  plan           TEXT,
  plan_status    TEXT,
  zusammenfassung TEXT,
  anforderungen  TEXT,
  hinweis        TEXT,                              -- Satz für die Versionshinweise (Schema 26)
  hinweis_gruppe TEXT CHECK (hinweis_gruppe IN ('neu', 'verbessert', 'behoben')),
  groesse        TEXT CHECK (groesse IN ('S', 'M', 'L', 'XL')),       -- Größe und Art (Schema 30): Empfehlung
  art            TEXT CHECK (art IN ('text', 'mechanisch', 'fehlersuche', 'oberflaeche', 'sicherheit', 'konzept')),   -- Modell/Denkaufwand
  klickweg       TEXT,                              -- Prüfanleitung: wo der Punkt zu finden ist (Schema 46, A3026)
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
INSERT INTO aufgabe_neu (id, projekt_id, titel, auftrag, agent, pruefer, federfuehrend, angelegt_von, status, einstufung, rang, wartet_auf, abhaengig_von, phase, beleg, bemerkung, angelegt_utc, begonnen_utc, fertig_utc, geparkt_utc, geparkt_von, bogen_id, kriterien, schaetzung_h, komplexitaet, verantwortlich, pruefbefehl, dateibereich, plan, plan_status, zusammenfassung, anforderungen, hinweis, hinweis_gruppe, groesse, art, uid, herkunft, geaendert_utc)
  SELECT id, projekt_id, titel, auftrag, agent, pruefer, federfuehrend, angelegt_von, status, einstufung, rang, wartet_auf, abhaengig_von, phase, beleg, bemerkung, angelegt_utc, begonnen_utc, fertig_utc, geparkt_utc, geparkt_von, bogen_id, kriterien, schaetzung_h, komplexitaet, verantwortlich, pruefbefehl, dateibereich, plan, plan_status, zusammenfassung, anforderungen, hinweis, hinweis_gruppe, groesse, art, uid, herkunft, geaendert_utc FROM aufgabe;
DROP TABLE aufgabe;
ALTER TABLE aufgabe_neu RENAME TO aufgabe;
CREATE INDEX aufgabe_offen ON aufgabe (projekt_id, status, agent);
CREATE INDEX aufgabe_bogen ON aufgabe (bogen_id);
CREATE TRIGGER aufgabe_geaendert   AFTER UPDATE ON aufgabe   BEGIN UPDATE aufgabe   SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER aufgabe_nie_loeschen   BEFORE DELETE ON aufgabe   BEGIN SELECT RAISE(ABORT, 'Verlauf: aufgabe wird nicht gelöscht'); END;
CREATE TRIGGER aufgabe_beleg BEFORE UPDATE OF status ON aufgabe
  WHEN NEW.status IN ('fertig', 'verworfen') AND coalesce(trim(NEW.beleg), '') = ''
  BEGIN SELECT RAISE(ABORT, 'fertig/verworfen nur mit Beleg'); END;
