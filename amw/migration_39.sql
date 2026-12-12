-- Schema 38 → 39 (A2866, TH195 Punkt 6–8): Skill-Sammlung. Reiner Zuwachs, IF NOT EXISTS (läuft auch, wo es die Tabellen schon gibt): drei neue Tabellen, ein Index, zwei Trigger (eine Fassung
-- wird nie überschrieben oder gelöscht). Gleicher Wortlaut wie in schema.sql. Läuft in der Transaktion von db.migrieren (sichert vorher).
CREATE TABLE IF NOT EXISTS skill (
  id            INTEGER PRIMARY KEY,
  name          TEXT NOT NULL UNIQUE,
  angelegt_utc  TEXT NOT NULL,
  herkunft      TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS skill_fassung (                     -- je Änderung eine neue Zeile; überschrieben oder gelöscht wird eine Fassung nie
  id            INTEGER PRIMARY KEY,
  skill_id      INTEGER NOT NULL REFERENCES skill(id),
  nr            INTEGER NOT NULL,
  wofuer        TEXT NOT NULL,                   -- ein Satz
  art           TEXT NOT NULL CHECK (art IN ('regel', 'fach')),
  inhalt        TEXT NOT NULL,
  kategorien    TEXT NOT NULL DEFAULT '{}',      -- JSON: taetigkeit, rolle, projektart – je eine Liste
  ebene         TEXT NOT NULL CHECK (ebene IN ('allgemein', 'projektart', 'projekt')),
  quelle        TEXT,
  lizenz        TEXT,
  lizenztext    TEXT,
  urheber       TEXT,
  stand         TEXT,                            -- Fassung oder Commit der Quelle (fest: zieht nie von selbst nach)
  angelegt_utc  TEXT NOT NULL,
  herkunft      TEXT NOT NULL DEFAULT '',
  CHECK (art != 'fach' OR (quelle IS NOT NULL AND stand IS NOT NULL)),
  UNIQUE (skill_id, nr)
);
CREATE TABLE IF NOT EXISTS skill_projekt (                     -- Zuordnung zu Projekten; fällt mit dem Projekt weg
  skill_id      INTEGER NOT NULL REFERENCES skill(id),
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  angelegt_utc  TEXT NOT NULL,
  herkunft      TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (skill_id, projekt_id)
);
CREATE INDEX IF NOT EXISTS skill_projekt_projekt ON skill_projekt (projekt_id);
CREATE TRIGGER IF NOT EXISTS skill_fassung_nie_aendern BEFORE UPDATE ON skill_fassung
  BEGIN SELECT RAISE(ABORT, 'Skill-Sammlung: eine Fassung wird nie überschrieben – aendern() legt eine neue an'); END;
CREATE TRIGGER IF NOT EXISTS skill_fassung_nie_loeschen BEFORE DELETE ON skill_fassung
  BEGIN SELECT RAISE(ABORT, 'Skill-Sammlung: eine Fassung wird nie gelöscht'); END;
