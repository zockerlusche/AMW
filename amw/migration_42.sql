-- Schema 41 → 42 (A2922, TH200 B3/B4): Verknüpfungen Meilenstein↔Thema (mit Stufe) und Arbeitsgang↔Thema. Reiner Zuwachs,
-- IF NOT EXISTS (läuft auch, wo es die Tabellen schon gibt). Gleicher Wortlaut wie in schema.sql. Läuft in der Transaktion von
-- db.migrieren (sichert vorher, KR17).
CREATE TABLE IF NOT EXISTS bogen_thema (
  id            INTEGER PRIMARY KEY,
  bogen_id      INTEGER NOT NULL REFERENCES bogen(id),
  thema_id      INTEGER NOT NULL REFERENCES thema(id),
  stufe         INTEGER NOT NULL DEFAULT 1 CHECK (stufe >= 1),   -- die wievielte Stufe des Themas dieser Meilenstein ist (B1)
  angelegt_von  TEXT NOT NULL,
  angelegt_utc  TEXT NOT NULL,
  herkunft      TEXT NOT NULL DEFAULT '',
  UNIQUE (bogen_id, thema_id)
);
CREATE INDEX IF NOT EXISTS bogen_thema_thema ON bogen_thema (thema_id);
CREATE TABLE IF NOT EXISTS aufgabe_thema (
  id            INTEGER PRIMARY KEY,
  aufgabe_id    INTEGER NOT NULL REFERENCES aufgabe(id),      -- der Meilenstein des Arbeitsgangs steht nur in aufgabe.bogen_id (B4)
  thema_id      INTEGER NOT NULL REFERENCES thema(id),
  angelegt_von  TEXT NOT NULL,
  angelegt_utc  TEXT NOT NULL,
  herkunft      TEXT NOT NULL DEFAULT '',
  UNIQUE (aufgabe_id, thema_id)
);
CREATE INDEX IF NOT EXISTS aufgabe_thema_thema ON aufgabe_thema (thema_id);
