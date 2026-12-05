-- Schema 36 → 37 (A2395, Marcel 04.12. 15:41/15:43, TL #39450/#39453): agent.rufname – wie der Agent in der Oberfläche heißt
-- (leer = Kennung). Die Kennung bleibt Schlüssel für Nachrichten, Pakete, Läufe, Rechte und Connector; kein Bezug wird umgeschrieben.
-- Wie migration_34/36: Tabelle neu anlegen, alle Zeilen kopieren, alte ersetzen – so läuft die Migration auch auf einer Datenbank,
-- die die Spalte schon hat (Tests mit älterer Version), ohne Fehler. Fremdschlüssel anderer Tabellen nennen „agent“ beim Namen und
-- gelten nach dem Umbenennen weiter (db.migrieren: foreign_keys aus, danach foreign_key_check). Der Trigger kommt neu dazu.
-- Danach die Rolle geradeziehen (Fachgebiet): „SDK“ ist die Arbeitsweise, keine Rolle → Coder; der Co-Entwickler des Projekts
-- (Einstellung co_entwickler) bekommt Co-Dev. Läuft in der Transaktion von db.migrieren.
CREATE TABLE agent_neu (
  id               INTEGER PRIMARY KEY,
  projekt_id       INTEGER NOT NULL REFERENCES projekt(id),
  kennung          TEXT NOT NULL,                -- z. B. TL, CC1, CCamw
  rolle            TEXT,
  grenzen          TEXT,                         -- unbenutzt seit Schema 22 (→ zustaendig); fällt mit der nächsten Schemaänderung weg (A1612)
  startbefehl      TEXT,
  soll             TEXT NOT NULL DEFAULT 'an' CHECK (soll IN ('an', 'aus', 'ruht')),
  empfaengt_rund   INTEGER NOT NULL DEFAULT 1,   -- bekommt Rundschreiben („alle“)
  puls_grenze_s    INTEGER NOT NULL DEFAULT 120,
  ordner           TEXT,                         -- Profil zum Starten (→ amw/steuerung.py)
  zusatzordner     TEXT,                         -- JSON-Liste (--add-dir)
  denkstufe        TEXT,
  modell           TEXT,
  startsatz        TEXT,
  rechte           TEXT,                         -- vorgabe | auto | umgehen
  fernsteuerung    INTEGER NOT NULL DEFAULT 1,
  neustart_auto    INTEGER NOT NULL DEFAULT 0,
  alias            TEXT,                         -- frühere Kennungen nach dem Umbenennen (Schema 12)
  rufname          TEXT,                         -- Anzeige in der Oberfläche, leer = Kennung (Schema 37, A2395)
  fachgebiet       TEXT,                         -- Grafik, Code, Prüfen … (Schema 22; rolle ist nur noch „lead“ oder leer)
  arbeitsweise     TEXT CHECK (arbeitsweise IN ('terminal', 'desktop', 'chat')),   -- nur „terminal“ startet die AMW selbst
  zustaendig       TEXT,                         -- wofür er zuständig ist
  fasst_nicht_an   TEXT,                         -- was er nicht anfasst
  angelegt_utc     TEXT NOT NULL,
  entfernt_utc     TEXT,                         -- entfernt: stillgelegt und ausgeblendet, Verlauf bleibt (Schema 28)
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (projekt_id, kennung)
);
INSERT INTO agent_neu (id, projekt_id, kennung, rolle, grenzen, startbefehl, soll, empfaengt_rund, puls_grenze_s, ordner, zusatzordner, denkstufe, modell, startsatz, rechte, fernsteuerung, neustart_auto, alias, fachgebiet, arbeitsweise, zustaendig, fasst_nicht_an, angelegt_utc, entfernt_utc, uid, herkunft, geaendert_utc)
  SELECT id, projekt_id, kennung, rolle, grenzen, startbefehl, soll, empfaengt_rund, puls_grenze_s, ordner, zusatzordner, denkstufe, modell, startsatz, rechte, fernsteuerung, neustart_auto, alias, fachgebiet, arbeitsweise, zustaendig, fasst_nicht_an, angelegt_utc, entfernt_utc, uid, herkunft, geaendert_utc FROM agent;
DROP TABLE agent;
ALTER TABLE agent_neu RENAME TO agent;
CREATE TRIGGER agent_geaendert     AFTER UPDATE ON agent     BEGIN UPDATE agent     SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
UPDATE agent SET fachgebiet = 'Coder' WHERE fachgebiet = 'SDK';
UPDATE agent SET fachgebiet = 'Co-Dev'
  WHERE coalesce(rolle, '') <> 'lead' AND coalesce(fachgebiet, '') <> 'Co-Dev'
    AND kennung = (SELECT json_extract(p.einstellungen, '$.co_entwickler') FROM projekt p WHERE p.id = agent.projekt_id);
