-- Schema 42 → 43 (A2925, TH200): ein Meilenstein kann „zurueckgestellt“ sein. Der CHECK auf bogen.status lässt sich in SQLite nicht
-- ändern – wie migration_34/36/37: Tabelle neu anlegen (gleicher Wortlaut wie in schema.sql), alle Zeilen mit ihrer id kopieren,
-- alte ersetzen. Fremdschlüssel anderer Tabellen nennen „bogen“ beim Namen und gelten nach dem Umbenennen weiter (db.migrieren:
-- foreign_keys aus, danach foreign_key_check). Auf bogen gibt es keine Trigger und keine eigenen Indizes außer dem für uid (UNIQUE).
-- Läuft in der Transaktion von db.migrieren (sichert vorher, KR17).
CREATE TABLE bogen_neu (
  id               INTEGER PRIMARY KEY,
  projekt_id       INTEGER NOT NULL REFERENCES projekt(id),
  nr               INTEGER NOT NULL,                -- Reihenfolge
  titel            TEXT NOT NULL,
  ziel             TEXT,
  abnahme          TEXT,                            -- prüfbares Kriterium (Gate)
  status           TEXT NOT NULL DEFAULT 'geplant' CHECK (status IN ('geplant', 'aktiv', 'fertig', 'verworfen', 'zurueckgestellt')),
  zieldatum        TEXT,                            -- JJJJ-MM-TT
  federfuehrend    TEXT,                            -- Kennung: nimmt Prüfergebnisse, Merge-Bitten, Fragen zum Bogen an
  baseline_datum   TEXT,
  baseline_grund   TEXT,
  angelegt_von     TEXT NOT NULL,
  angelegt_utc     TEXT NOT NULL,
  fertig_utc       TEXT,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
INSERT INTO bogen_neu (id, projekt_id, nr, titel, ziel, abnahme, status, zieldatum, federfuehrend, baseline_datum, baseline_grund, angelegt_von, angelegt_utc, fertig_utc, uid, herkunft, geaendert_utc)
  SELECT id, projekt_id, nr, titel, ziel, abnahme, status, zieldatum, federfuehrend, baseline_datum, baseline_grund, angelegt_von, angelegt_utc, fertig_utc, uid, herkunft, geaendert_utc FROM bogen;
DROP TABLE bogen;
ALTER TABLE bogen_neu RENAME TO bogen;
