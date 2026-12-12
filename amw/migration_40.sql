-- Schema 39 → 40 (A2867, TH195 Punkt 5 und 15): Richtlinien mit Fassung und Verlauf. Reiner Zuwachs, IF NOT EXISTS (läuft auch,
-- wo es die Tabellen schon gibt): zwei Tabellen, zwei Indizes, zwei Trigger (der Verlauf wird nie überschrieben oder gelöscht).
-- Gleicher Wortlaut wie in schema.sql. Läuft in der Transaktion von db.migrieren (sichert vorher). Den Wortlaut übernimmt
-- richtlinien_db.importieren() – keine Daten in der Migration.
CREATE TABLE IF NOT EXISTS richtlinie (
  id            INTEGER PRIMARY KEY,
  projekt_id    INTEGER REFERENCES projekt(id),     -- leer = gilt für alle Projekte (Grundregeln, Auftrags-Regelsätze)
  art           TEXT NOT NULL CHECK (art IN ('kr', 'grundregel', 'auftrag')),
  kennung       TEXT NOT NULL,                      -- KR9, G9, AP1
  titel         TEXT,
  text          TEXT NOT NULL,                      -- Wortlaut der geltenden Fassung
  fassung       INTEGER NOT NULL DEFAULT 1,
  quelle        TEXT,                               -- woher der erste Wortlaut kam (G9/7, grundregelwerk.de.json/7, auftrag_p.md)
  stand_utc     TEXT NOT NULL,
  herkunft      TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS richtlinie_kennung ON richtlinie (ifnull(projekt_id, 0), kennung);
CREATE TABLE IF NOT EXISTS richtlinie_fassung (     -- Verlauf: je Fassung eine Zeile; überschrieben oder gelöscht wird sie nie
  id             INTEGER PRIMARY KEY,
  richtlinie_id  INTEGER NOT NULL REFERENCES richtlinie(id),
  fassung        INTEGER NOT NULL,
  titel          TEXT,
  text           TEXT NOT NULL,
  von            TEXT NOT NULL,
  grund          TEXT,
  stand_utc      TEXT NOT NULL,
  herkunft       TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS richtlinie_fassung_nr ON richtlinie_fassung (richtlinie_id, fassung);
CREATE TRIGGER IF NOT EXISTS richtlinie_fassung_nie_aendern BEFORE UPDATE ON richtlinie_fassung
  BEGIN SELECT RAISE(ABORT, 'Richtlinien: eine Fassung im Verlauf wird nie überschrieben – aendern() legt eine neue an'); END;
CREATE TRIGGER IF NOT EXISTS richtlinie_fassung_nie_loeschen BEFORE DELETE ON richtlinie_fassung
  BEGIN SELECT RAISE(ABORT, 'Richtlinien: eine Fassung im Verlauf wird nie gelöscht'); END;
