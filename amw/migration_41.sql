-- Schema 40 → 41 (A2874, TH195 Kern 4): Hinweise zum Nachladen eines weiteren Skills. Reiner Zuwachs, IF NOT EXISTS (läuft auch,
-- wo es die Tabelle schon gibt). Gleicher Wortlaut wie in schema.sql. Läuft in der Transaktion von db.migrieren (sichert vorher, KR17).
CREATE TABLE IF NOT EXISTS skill_nachladen (
  id            INTEGER PRIMARY KEY,
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  agent         TEXT NOT NULL,                       -- wer nachgeladen hat
  skill         TEXT NOT NULL,                       -- welcher Skill (Name)
  hinweis       TEXT NOT NULL,                       -- warum die Zuordnung nicht reichte
  aufgabe_id    INTEGER REFERENCES aufgabe(id),
  zeit_utc      TEXT NOT NULL,
  herkunft      TEXT NOT NULL DEFAULT ''
);
