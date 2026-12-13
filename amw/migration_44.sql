-- Schema 43 → 44 (A2931, TH200 D „Änderungen“): ein Thema kann abgelöst oder zurückgezogen sein – zwei neue Spalten (status mit
-- CHECK, abgeloest_durch). ALTER TABLE ADD COLUMN kennt kein IF NOT EXISTS; wie migration_43: Tabelle neu anlegen (gleicher Wortlaut
-- wie in schema.sql), die bisherigen Spalten jeder Zeile mit ihrer id kopieren (status = 'aktiv' aus der Vorgabe), alte ersetzen,
-- Index und beide Trigger neu. Fremdschlüssel anderer Tabellen nennen „thema“ beim Namen und gelten nach dem Umbenennen weiter
-- (db.migrieren: foreign_keys aus, danach foreign_key_check). Läuft in der Transaktion von db.migrieren (sichert vorher, KR17).
CREATE TABLE thema_neu (
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  name           TEXT NOT NULL,                   -- wie beschluss.thema (Groß/klein egal)
  pfleger        TEXT,                            -- Kennung: hält die Zusammenfassung aktuell
  stil           INTEGER NOT NULL DEFAULT 0 CHECK (stil IN (0, 1)),
  bestaetigt_utc TEXT,                            -- Zusammenfassung nach einem neuen Beschluss als weiter gültig bestätigt
  bestaetigt_von TEXT,
  angelegt_von   TEXT NOT NULL,
  angelegt_utc   TEXT NOT NULL,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  status         TEXT NOT NULL DEFAULT 'aktiv' CHECK (status IN ('aktiv', 'abgeloest', 'zurueckgezogen')),   -- A2931 (TH200, Schema 44)
  abgeloest_durch INTEGER REFERENCES thema(id)    -- A2931: das Thema, das dieses ablöst (nur bei abgeloest)
);
INSERT INTO thema_neu (id, projekt_id, name, pfleger, stil, bestaetigt_utc, bestaetigt_von, angelegt_von, angelegt_utc, uid, herkunft, geaendert_utc)
  SELECT id, projekt_id, name, pfleger, stil, bestaetigt_utc, bestaetigt_von, angelegt_von, angelegt_utc, uid, herkunft, geaendert_utc FROM thema;
DROP TABLE thema;
ALTER TABLE thema_neu RENAME TO thema;
CREATE UNIQUE INDEX thema_name ON thema (projekt_id, name COLLATE NOCASE);
CREATE TRIGGER thema_geaendert AFTER UPDATE ON thema BEGIN UPDATE thema SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER thema_nie_loeschen BEFORE DELETE ON thema BEGIN SELECT RAISE(ABORT, 'Verlauf: thema wird nicht gelöscht'); END;
