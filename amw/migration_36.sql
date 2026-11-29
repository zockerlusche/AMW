-- Schema 35 → 36 (A2323, D2386; TH159 F6 Motor 3): paket.motor – womit ein p-Paket arbeitet: cli (claude -p) oder sdk (Claude
-- Agent SDK über amw-sdk-arbeiter.py); leer = Vorgabe p_motor des Projekts. Wie migration_34: Tabelle neu anlegen, alle Zeilen
-- kopieren, alte ersetzen – so läuft die Migration auch ein zweites Mal ohne Fehler (ALTER TABLE ADD COLUMN ginge nur einmal).
-- Auf paket liegen keine Indizes, Trigger oder Sichten. Läuft in der Transaktion von db.migrieren.
CREATE TABLE paket_neu (
  aufgabe_id        INTEGER PRIMARY KEY REFERENCES aufgabe(id),
  art               TEXT NOT NULL DEFAULT 'agent' CHECK (art IN ('agent', 'sitzung', 'p')),
  gewicht           TEXT CHECK (gewicht IN ('leicht', 'schwer')),
  ressourcen        TEXT,                          -- JSON ["gpu", "bildschirm"]
  modell            TEXT,
  effort            TEXT CHECK (effort IN ('low', 'medium', 'high')),
  pakettyp          TEXT CHECK (pakettyp IN ('normal', 'test-schreiben', 'test-ergaenzen')),
  nie_gleichzeitig  TEXT,                          -- JSON [Aufgaben-Nummern]
  gleiche_ressource TEXT,
  zustand           TEXT CHECK (zustand IN ('entwurf', 'startklar', 'laeuft', 'abgegeben', 'abnahme', 'merge_reihe', 'gemergt',
                                            'fertig', 'blockiert', 'unklar', 'wartet_interaktiv', 'abgebrochen', 'zurueckgestellt')),
  zustand_utc       TEXT,
  herkunft          TEXT NOT NULL DEFAULT '',
  geaendert_utc     TEXT NOT NULL,
  motor             TEXT CHECK (motor IN ('cli', 'sdk'))
);
INSERT INTO paket_neu (aufgabe_id, art, gewicht, ressourcen, modell, effort, pakettyp, nie_gleichzeitig, gleiche_ressource, zustand,
                       zustand_utc, herkunft, geaendert_utc)
  SELECT aufgabe_id, art, gewicht, ressourcen, modell, effort, pakettyp, nie_gleichzeitig, gleiche_ressource, zustand,
         zustand_utc, herkunft, geaendert_utc FROM paket;
DROP TABLE paket;
ALTER TABLE paket_neu RENAME TO paket;
