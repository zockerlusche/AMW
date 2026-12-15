-- AMW – Agentenmanagement Workbench · Datenmodell Stufe 1 (→ doc/architektur.md)
-- Schema-Version steht in PRAGMA user_version (kein eigener Meta-Tisch).
--
-- Gemeinsame Spalten jeder Tabelle (Abgleich-fähig):
--   uid           global eindeutig, wird beim Anlegen erzeugt
--   herkunft      Rechner, auf dem die Zeile entstand (setzt die Datenzugriffs-Schicht)
--   geaendert_utc letzte Änderung, Trigger hält sie aktuell
-- Zeiten immer UTC im Format 2026-11-01T08:00:00Z.
-- Verlaufs-Tabellen (nachricht, wortlaut, beschluss, aufgabe, frage, lauf, pruefung, release) werden nie gelöscht.

PRAGMA foreign_keys = ON;

CREATE TABLE projekt (
  id            INTEGER PRIMARY KEY,
  name          TEXT NOT NULL UNIQUE,
  beschreibung  TEXT,
  pfad_repo     TEXT,
  pfad_arbeit   TEXT,
  einstellungen TEXT NOT NULL DEFAULT '{}',      -- JSON
  leitbild         TEXT,                         -- JSON (→ amw/planung.py)
  dod              TEXT,                         -- JSON-Liste
  angelegt_utc  TEXT NOT NULL,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE agent (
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

-- Eine Claude-Code-Sitzung eines Agenten. Der Weck-Schlüssel steht NIE hier, nur der Pfad der
-- geschützten Datei, in die der SessionStart-Hook Pipe-Pfad und Schlüssel schreibt.
CREATE TABLE sitzung (
  id                INTEGER PRIMARY KEY,
  agent_id          INTEGER NOT NULL REFERENCES agent(id),
  claude_sitzung    TEXT,                         -- Sitzungs-ID von Claude Code
  claude_version    TEXT,
  arbeitsordner     TEXT,
  schluessel_datei  TEXT,
  gestartet_utc     TEXT NOT NULL,
  letzter_puls_utc  TEXT,
  zustand           TEXT NOT NULL DEFAULT 'aktiv' CHECK (zustand IN ('aktiv', 'ruht', 'beendet', 'tot')),
  taetigkeit        TEXT,
  taetigkeit_utc    TEXT,                         -- wann taetigkeit gesetzt wurde (Alter)
  aufgabe_id        INTEGER REFERENCES aufgabe(id),
  beendet_utc       TEXT,
  kontext_prozent   REAL,
  limit_5h          REAL,
  limit_5h_reset_utc TEXT,
  limit_7t          REAL,
  limit_7t_reset_utc TEXT,
  kosten_usd        REAL,
  modell            TEXT,
  denkstufe         TEXT,
  status_utc        TEXT,
  ereignis          TEXT,
  ereignis_text     TEXT,
  ereignis_utc      TEXT,
  claude_pid        INTEGER,
  fenster_pid       INTEGER,
  uid               TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft          TEXT NOT NULL DEFAULT '',
  geaendert_utc     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Die EINE Liste der Nachrichten-Arten. weckt: 1 = Empfänger wird geweckt,
-- 0 = bleibt liegen bis zum nächsten Lesen.
CREATE TABLE nachricht_art (
  art           TEXT PRIMARY KEY,
  weckt         INTEGER NOT NULL CHECK (weckt IN (0, 1)),
  beschreibung  TEXT NOT NULL
);

CREATE TABLE nachricht (
  id            INTEGER PRIMARY KEY,
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  zeit_utc      TEXT NOT NULL,
  von           TEXT NOT NULL,
  art           TEXT NOT NULL REFERENCES nachricht_art(art),
  kurz          TEXT NOT NULL,
  text          TEXT,
  antwort_auf   INTEGER REFERENCES nachricht(id),
  aufgabe_id    INTEGER REFERENCES aufgabe(id),
  anhang_id     INTEGER REFERENCES anhang(id),
  dokument_id   INTEGER REFERENCES dokument(id),           -- Kommentar/Auftrag zu einem Dokument
  bis           TEXT,                            -- erledigt sich von selbst: leitbild | aufgabe | A<nr> | F<nr> (Schema 20)
  benutzer      TEXT,                              -- welcher Mensch (Schema 27; leer = der am PC)
  bezug         TEXT,                              -- worum es geht: A/F/D/M/P/L/T/B<nr> oder @Kennung (Schema 29)
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX nachricht_zeit ON nachricht (projekt_id, zeit_utc);
CREATE INDEX nachricht_bezug ON nachricht (projekt_id, bezug);
CREATE INDEX nachricht_antwort ON nachricht (antwort_auf);
CREATE INDEX nachricht_aufgabe ON nachricht (aufgabe_id, id);                  -- Schema 35 (A2090)

CREATE TABLE empfang (
  nachricht_id  INTEGER NOT NULL REFERENCES nachricht(id),
  agent         TEXT NOT NULL,
  status        TEXT NOT NULL DEFAULT 'offen' CHECK (status IN ('offen', 'gelesen', 'erledigt')),
  gelesen_utc   TEXT,
  erledigt_utc  TEXT,
  geweckt_utc   TEXT,                             -- wann der Dienst den Empfänger geweckt hat
  bemerkung     TEXT,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (nachricht_id, agent)
);
CREATE INDEX empfang_offen ON empfang (agent, status);

-- Bogen = Meilenstein mit prüfbarem Abnahmekriterium; Zieldatum wird beim Aktivieren als Baseline eingefroren.
CREATE TABLE bogen (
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

-- Spezifikation je Bogen in drei Teilen, jeder mit Freigabe durch den Menschen.
CREATE TABLE spezifikation (
  id               INTEGER PRIMARY KEY,
  bogen_id         INTEGER NOT NULL REFERENCES bogen(id),
  teil             TEXT NOT NULL CHECK (teil IN ('anforderungen', 'entwurf', 'schritte')),
  text             TEXT NOT NULL DEFAULT '',
  status           TEXT NOT NULL DEFAULT 'entwurf' CHECK (status IN ('entwurf', 'vorgelegt', 'frei', 'zurueck')),
  version          INTEGER NOT NULL DEFAULT 1,
  kommentar        TEXT,                            -- Rückmeldung des Menschen
  geschrieben_von  TEXT,
  freigabe_utc     TEXT,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (bogen_id, teil)
);

CREATE TABLE aufgabe (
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
CREATE INDEX aufgabe_offen ON aufgabe (projekt_id, status, agent);
CREATE INDEX aufgabe_bogen ON aufgabe (bogen_id);                              -- Schema 35 (A2090)

CREATE TABLE abhaengigkeit (
  vor              INTEGER NOT NULL REFERENCES aufgabe(id),
  nach             INTEGER NOT NULL REFERENCES aufgabe(id),
  art              TEXT NOT NULL DEFAULT 'FS' CHECK (art IN ('FS', 'SS', 'FF')),
  extern           TEXT,                            -- Beschreibung einer Abhängigkeit außerhalb des Projekts
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (vor, nach)
);

CREATE TABLE risiko (
  id               INTEGER PRIMARY KEY,
  projekt_id       INTEGER NOT NULL REFERENCES projekt(id),
  bogen_id         INTEGER REFERENCES bogen(id),
  titel            TEXT NOT NULL,
  ursache          TEXT,
  wirkung          TEXT,
  wahrscheinlichkeit INTEGER NOT NULL DEFAULT 3 CHECK (wahrscheinlichkeit BETWEEN 1 AND 5),
  auswirkung       INTEGER NOT NULL DEFAULT 3 CHECK (auswirkung BETWEEN 1 AND 5),
  strategie        TEXT CHECK (strategie IN ('vermeiden', 'mindern', 'uebertragen', 'akzeptieren')),
  massnahme        TEXT,
  verantwortlich   TEXT,
  ausloeser        TEXT,
  status           TEXT NOT NULL DEFAULT 'offen' CHECK (status IN ('offen', 'eingetreten', 'erledigt')),
  angelegt_von     TEXT NOT NULL,
  angelegt_utc     TEXT NOT NULL,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Protokoll der Planung: Freigaben, Statuswechsel, Baseline-Änderungen (Grundlage für Verlauf und Statusbericht).
CREATE TABLE plan_ereignis (
  id               INTEGER PRIMARY KEY,
  projekt_id       INTEGER NOT NULL REFERENCES projekt(id),
  zeit_utc         TEXT NOT NULL,
  von              TEXT NOT NULL,
  art              TEXT NOT NULL,                   -- z. B. bogen_status, spec_vorgelegt, spec_frei, spec_zurueck, plan_frei, baseline
  bogen_id         INTEGER,
  aufgabe_id       INTEGER,
  text             TEXT,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX plan_ereignis_zeit ON plan_ereignis (projekt_id, zeit_utc);
CREATE INDEX plan_ereignis_aufgabe ON plan_ereignis (aufgabe_id, art, id);     -- Schema 35 (A2090)
CREATE INDEX plan_ereignis_bogen ON plan_ereignis (bogen_id, art, id);

CREATE TABLE rueckblick (
  id               INTEGER PRIMARY KEY,
  projekt_id       INTEGER NOT NULL REFERENCES projekt(id),
  bogen_id         INTEGER REFERENCES bogen(id),
  art              TEXT NOT NULL CHECK (art IN ('gut', 'schlecht', 'massnahme', 'gelernt')),
  text             TEXT NOT NULL,
  von              TEXT NOT NULL,
  zeit_utc         TEXT NOT NULL,
  aufgabe_id       INTEGER REFERENCES aufgabe(id),      -- Maßnahme wurde zur Aufgabe
  beschluss_id     INTEGER REFERENCES beschluss(id),    -- … oder zum Beschluss
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Fragen an den Entwickler oder an den TL, festes Format.
CREATE TABLE frage (
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  an             TEXT NOT NULL CHECK (an IN ('entwickler', 'tl')),
  von            TEXT NOT NULL,
  zeit_utc       TEXT NOT NULL,
  kurz           TEXT NOT NULL,                   -- die Frage in einem Satz
  worum          TEXT,                            -- worum es geht
  optionen       TEXT NOT NULL DEFAULT '[]',      -- JSON-Liste [{"kenn":"A","text":"…"}]
  empfehlung     TEXT,                            -- Kennung der empfohlenen Option
  grund          TEXT,
  fundstellen    TEXT,
  aufgabe_id     INTEGER REFERENCES aufgabe(id),
  blockiert      INTEGER NOT NULL DEFAULT 0,
  folge_von      INTEGER REFERENCES frage(id),
  status         TEXT NOT NULL DEFAULT 'offen' CHECK (status IN ('offen', 'beantwortet', 'verworfen')),
  antwort_art    TEXT CHECK (antwort_art IN ('option', 'text', 'rueckfrage')),
  antwort        TEXT,
  antwort_utc    TEXT,
  antwort_kanal  TEXT,                            -- seite, chat, cli
  geparkt_utc    TEXT,                            -- geparkt: offen, aber nicht in der offenen Liste (Schema 10)
  geparkt_von    TEXT,
  geprueft       TEXT,                            -- was vorher in der Datenbank geprüft wurde (Schema 12)
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Worauf eine Aufgabe wartet (Schema 12): je Grund eine Zeile, erledigt_utc gesetzt = Grund weg.
CREATE TABLE wartegrund (
  id            INTEGER PRIMARY KEY,
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  aufgabe_id    INTEGER NOT NULL REFERENCES aufgabe(id),
  art           TEXT NOT NULL CHECK (art IN ('frage', 'aufgabe', 'lauf', 'agent', 'entwickler', 'monitor')),
  bezug         TEXT NOT NULL,                    -- F12, A120, L7, CC2, Entwickler, Monitor:<was>
  angelegt_utc  TEXT NOT NULL,
  angelegt_von  TEXT NOT NULL,
  erledigt_utc  TEXT,
  erledigt_durch TEXT,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX wartegrund_offen ON wartegrund (projekt_id, art, bezug) WHERE erledigt_utc IS NULL;
CREATE INDEX wartegrund_aufgabe ON wartegrund (aufgabe_id);

CREATE TABLE wortlaut (
  id            INTEGER PRIMARY KEY,
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  zeit_utc      TEXT NOT NULL,
  text          TEXT NOT NULL,
  kanal         TEXT NOT NULL,                    -- chat-tl, chat-<agent>, seite
  erfasst_von   TEXT NOT NULL,
  erfasst_utc   TEXT NOT NULL,
  bemerkung     TEXT,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE beschluss (
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  zeit_utc       TEXT NOT NULL,                   -- Pflicht
  thema          TEXT,
  stichwort      TEXT NOT NULL,
  regel          TEXT NOT NULL,
  quelle         TEXT NOT NULL,
  status         TEXT NOT NULL DEFAULT 'gilt' CHECK (status IN ('gilt', 'ueberholt', 'unklar')),
  ersetzt_durch  INTEGER REFERENCES beschluss(id),
  wortlaut_ids   TEXT,
  aufgabe_ids    TEXT,
  angelegt_von   TEXT NOT NULL,
  angelegt_utc   TEXT NOT NULL,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Arbeitsregeln (ebene arbeit, KR) und Projektregeln (PR) – beide je Projekt (Schema 19: Projekte völlig getrennt).
-- Nur der gültige Text; Änderungen über beschluss belegt.
CREATE TABLE regel (
  id            INTEGER PRIMARY KEY,
  ebene         TEXT NOT NULL CHECK (ebene IN ('arbeit', 'projekt')),
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  nr            INTEGER NOT NULL,
  teil          TEXT,
  text          TEXT NOT NULL,
  beleg         TEXT,
  vorlage       TEXT,                             -- „G7/1“: aus dem Grund-Regelwerk (Regel/Fassung); leer = projekteigen (Schema 23)
  stand_utc     TEXT NOT NULL,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE UNIQUE INDEX regel_nr ON regel (projekt_id, ebene, nr);

CREATE TABLE rezept (
  id                   INTEGER PRIMARY KEY,
  projekt_id           INTEGER NOT NULL REFERENCES projekt(id),
  name                 TEXT NOT NULL,
  beschreibung         TEXT,
  befehl               TEXT NOT NULL,
  braucht_schirm       INTEGER NOT NULL DEFAULT 0,
  braucht_speicher_gb  REAL NOT NULL DEFAULT 0,
  schwer               INTEGER NOT NULL DEFAULT 1,  -- schwere Läufe: höchstens einer zur Zeit
  gpu                  INTEGER NOT NULL DEFAULT 0,  -- belegt die Grafikkarte (Schema 17)
  stand_utc            TEXT NOT NULL,
  uid                  TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft             TEXT NOT NULL DEFAULT '',
  geaendert_utc        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (projekt_id, name)
);

CREATE TABLE lauf (
  id                INTEGER PRIMARY KEY,
  projekt_id        INTEGER NOT NULL REFERENCES projekt(id),
  agent             TEXT NOT NULL,
  rezept_id         INTEGER REFERENCES rezept(id),
  beschreibung      TEXT NOT NULL,
  schwer            INTEGER NOT NULL DEFAULT 1,
  schirm            INTEGER NOT NULL DEFAULT 0,
  status            TEXT NOT NULL DEFAULT 'angemeldet' CHECK (status IN ('angemeldet', 'laeuft', 'fertig', 'abgebrochen')),
  angemeldet_utc    TEXT NOT NULL,
  start_utc         TEXT,
  ende_utc          TEXT,
  rc                INTEGER,
  speicher_frei_gb  REAL,
  ergebnis          TEXT,
  aufgabe_id        INTEGER REFERENCES aufgabe(id),
  rang              INTEGER NOT NULL DEFAULT 0,      -- Warteschlange: > 0 = vorgezogen (Lead/Entwickler)
  erwartet_min      REAL,                            -- erwartete Dauer; doppelt so lang → Warnung
  gpu               INTEGER NOT NULL DEFAULT 0,      -- belegt die Grafikkarte: PC-weit ein Lauf zur Zeit (Schema 17)
  braucht_gb        REAL,                            -- geschätzter Arbeitsspeicher dieses Laufs (Schema 24; sonst Rezept, sonst Grenze des Projekts)
  braucht_vram_gb   REAL,                            -- Grafikspeicher (leer = nicht geprüft)
  braucht_platte_gb REAL,                            -- freier Platz auf dem Laufwerk des Projekts (leer = nicht geprüft)
  rechner           TEXT,                            -- PC, auf dem der Lauf angemeldet wurde; leer = dieser Rechner
  befehl            TEXT,                            -- Schema 31 (A1640): JSON-Liste, was „amw lauf ausfuehren“ ausführt
  ordner            TEXT,                            -- Arbeitsordner beim Einreihen
  ergebnis_datei    TEXT,                            -- wohin die Ausgabe geht
  frist_min         REAL,                            -- --frist
  waechter          INTEGER,                         -- PID des Warte-Prozesses
  ausfuehrer        TEXT CHECK (ausfuehrer IN ('agent', 'dienst')),   -- wer den Befehl gestartet hat
  spitze_gb         REAL,                            -- gemessene Spitze des Prozessbaums (A1641: Bedarf lernen)
  uid               TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft          TEXT NOT NULL DEFAULT '',
  geaendert_utc     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE pruefung (
  id              INTEGER PRIMARY KEY,
  projekt_id      INTEGER NOT NULL REFERENCES projekt(id),
  aufgabe_id      INTEGER REFERENCES aufgabe(id),
  zweig           TEXT NOT NULL,
  sha             TEXT NOT NULL,
  bauer           TEXT NOT NULL,
  pruefer         TEXT NOT NULL,
  punkte          TEXT,
  ergebnis        TEXT NOT NULL DEFAULT 'offen' CHECK (ergebnis IN ('offen', 'gruen', 'rot')),
  bemerkung       TEXT,
  angefragt_utc   TEXT NOT NULL,
  ergebnis_utc    TEXT,
  uid             TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft        TEXT NOT NULL DEFAULT '',
  geaendert_utc   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Schirm-Schalter (Schema 11): darf gerade ein Lauf am Bildschirm laufen? Eine Zeile je Wechsel, die jüngste
-- gilt; keine Zeile = zu. PC-weit (ein Bildschirm), deshalb ohne projekt_id.
CREATE TABLE schirm (
  id            INTEGER PRIMARY KEY,
  frei          INTEGER NOT NULL CHECK (frei IN (0, 1)),
  seit_utc      TEXT NOT NULL,
  bis_utc       TEXT,                             -- nur bei frei: geht dann von selbst zu
  grund         TEXT NOT NULL,
  von           TEXT NOT NULL,
  quelle        TEXT NOT NULL CHECK (quelle IN ('workbench', 'netz', 'cli', 'bruecke', 'automatik')),
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Anweisungen, die für einen Agenten oder alle gelten (z. B. „keine Rechen-Jobs“).
-- art 'halt' = Halt: Dienst stellt sofort ein STOPP zu und weckt danach nur noch für
-- stopp/freigabe; amw verweigert neue Läufe und Aufgaben-Starts; gilt über Neustarts hinweg bis aufgehoben.
CREATE TABLE sperre (
  id              INTEGER PRIMARY KEY,
  projekt_id      INTEGER NOT NULL REFERENCES projekt(id),
  art             TEXT NOT NULL DEFAULT 'hinweis' CHECK (art IN ('hinweis', 'halt')),
  gilt_fuer       TEXT NOT NULL,                  -- Agent-Kennung oder 'alle'
  von             TEXT NOT NULL,
  text            TEXT NOT NULL,
  seit_utc        TEXT NOT NULL,
  bis_utc         TEXT,
  aufgehoben_utc  TEXT,
  uid             TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft        TEXT NOT NULL DEFAULT '',
  geaendert_utc   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Messpunkte für den Verbrauch je Agent und Tag (der Wächter schreibt höchstens alle 5 Minuten einen je Sitzung).
CREATE TABLE verbrauch (
  id               INTEGER PRIMARY KEY,
  sitzung_id       INTEGER NOT NULL REFERENCES sitzung(id),
  agent            TEXT NOT NULL,
  zeit_utc         TEXT NOT NULL,
  kosten_usd       REAL,
  kontext_prozent  REAL,
  limit_5h         REAL,
  limit_7t         REAL,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX verbrauch_agent_zeit ON verbrauch (agent, zeit_utc);

-- Push-Benachrichtigungen: was wann an wen ging (schluessel verhindert Doppelte).
CREATE TABLE push_versand (
  id               INTEGER PRIMARY KEY,
  projekt_id       INTEGER NOT NULL REFERENCES projekt(id),        -- je Projekt (Schema 18)
  zeit_utc         TEXT NOT NULL,
  ereignis         TEXT NOT NULL,                  -- frage | nachricht | warnung | eingabe | halt | rueckblick | probe
  schluessel       TEXT NOT NULL,
  titel            TEXT NOT NULL,
  text             TEXT,
  prioritaet       INTEGER NOT NULL DEFAULT 3,     -- 1 (leise) … 5 (dringend)
  sicht            TEXT,                           -- Ansicht, die der Link öffnet
  kanaele          TEXT,                           -- ntfy,pushover,telegram
  buendel          INTEGER,                        -- gemeinsam gesendet: id des ersten Eintrags
  ergebnis         TEXT NOT NULL DEFAULT 'offen' CHECK (ergebnis IN ('offen', 'gesendet', 'teilweise', 'fehler', 'unterdrueckt')),
  fehler           TEXT,
  versuche         INTEGER NOT NULL DEFAULT 0,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (projekt_id, schluessel)
);

-- Projekt-Server, die der Wächter überwacht (Port antwortet?) und auf Wunsch neu startet (→ amw/ueberwachung.py).
-- Startbefehl nur über die Kommandozeile am PC, nie über Brücke oder Online-Seite.
CREATE TABLE server (
  id                   INTEGER PRIMARY KEY,
  projekt_id           INTEGER NOT NULL REFERENCES projekt(id),
  name                 TEXT NOT NULL,
  port                 INTEGER NOT NULL,
  startbefehl          TEXT,
  ordner               TEXT,
  neustart             INTEGER NOT NULL DEFAULT 0,
  zustaendig           TEXT NOT NULL,              -- wird bei Ausfall benachrichtigt (dazu die Leads)
  aktiv                INTEGER NOT NULL DEFAULT 1,
  zustand              TEXT NOT NULL DEFAULT 'unbekannt' CHECK (zustand IN ('unbekannt', 'laeuft', 'aus')),
  seit_utc             TEXT,
  geprueft_utc         TEXT,
  ausfaelle            INTEGER NOT NULL DEFAULT 0,
  neustarts            TEXT,                       -- JSON: Zeitpunkte der Neustarts der letzten Stunde
  letzter_neustart_utc TEXT,
  angelegt_utc         TEXT NOT NULL,
  uid                  TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft             TEXT NOT NULL DEFAULT '',
  geaendert_utc        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (projekt_id, name)
);

CREATE TABLE release (
  id                   INTEGER PRIMARY KEY,
  projekt_id           INTEGER NOT NULL REFERENCES projekt(id),
  art                  TEXT NOT NULL CHECK (art IN ('merge', 'version')),
  version              TEXT,                      -- leer bei merge, bis eine Version ihn aufnimmt
  zeit_utc             TEXT NOT NULL,
  commit_sha           TEXT,
  titel                TEXT NOT NULL,
  text_intern          TEXT,
  text_oeffentlich     TEXT,
  aufgaben             TEXT,
  freigabe_utc         TEXT,
  veroeffentlicht_utc  TEXT,
  eingetragen_von      TEXT NOT NULL,
  uid                  TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft             TEXT NOT NULL DEFAULT '',
  geaendert_utc        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Gepflegte Notizen (heute tl_stand), je Projekt ein Schlüssel einmal.
CREATE TABLE notiz (
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  schluessel    TEXT NOT NULL,
  wert          TEXT NOT NULL,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  PRIMARY KEY (projekt_id, schluessel)
);

CREATE TABLE frage_verlauf (                    -- Gespräch zu einer Frage: Rückfragen, Nachträge, Antwort
  id            INTEGER PRIMARY KEY,
  frage_id      INTEGER NOT NULL REFERENCES frage(id),
  zeit_utc      TEXT NOT NULL,
  von           TEXT NOT NULL,
  art           TEXT NOT NULL CHECK (art IN ('rueckfrage', 'nachtrag', 'antwort')),
  text          TEXT NOT NULL,
  nachricht_id  INTEGER REFERENCES nachricht(id),  -- die Benachrichtigung dazu (Antwort darauf = Nachtrag)
  benutzer      TEXT,                              -- welcher Mensch (Schema 27; leer = der am PC)
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX frage_verlauf_frage ON frage_verlauf (frage_id, id);
CREATE INDEX frage_verlauf_nachricht ON frage_verlauf (nachricht_id);
CREATE TRIGGER frage_verlauf_nie_loeschen BEFORE DELETE ON frage_verlauf BEGIN SELECT RAISE(ABORT, 'Verlauf: frage_verlauf wird nicht gelöscht'); END;

CREATE TABLE anhang (
  id            INTEGER PRIMARY KEY,
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  pfad          TEXT NOT NULL,
  sha256        TEXT,
  groesse       INTEGER,
  beschreibung  TEXT,
  angelegt_utc  TEXT NOT NULL,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Dokumente (Schema 9): Ergebnisse der Agenten mit Versionen; Dateien im Datenordner unter dokumente/.
CREATE TABLE dokument (
  id               INTEGER PRIMARY KEY,
  projekt_id       INTEGER NOT NULL REFERENCES projekt(id),
  titel            TEXT NOT NULL,
  art              TEXT NOT NULL CHECK (art IN ('ergebnis', 'bericht', 'entwurf', 'mockup', 'bild', 'quelle')),
  bezug_art        TEXT CHECK (bezug_art IN ('bogen', 'aufgabe', 'frage', 'beschluss')),
  bezug_id         INTEGER,
  status           TEXT NOT NULL DEFAULT 'aktuell' CHECK (status IN ('aktuell', 'archiviert', 'geloescht')),
  online           INTEGER NOT NULL DEFAULT 0,          -- Datei auch online zeigen (Texte sind immer online)
  angelegt_von     TEXT NOT NULL,
  angelegt_utc     TEXT NOT NULL,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX dokument_bezug ON dokument (projekt_id, bezug_art, bezug_id);

CREATE TABLE dokument_version (
  id               INTEGER PRIMARY KEY,
  dokument_id      INTEGER NOT NULL REFERENCES dokument(id),
  nr               INTEGER NOT NULL,
  sha256           TEXT NOT NULL,
  endung           TEXT NOT NULL,
  groesse          INTEGER NOT NULL,
  notiz            TEXT,
  von              TEXT NOT NULL,
  zeit_utc         TEXT NOT NULL,
  suchtext         TEXT,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (dokument_id, nr)
);

-- Nachrichten-Arten: Weck-Wirkung an EINER Stelle.
INSERT INTO nachricht_art (art, weckt, beschreibung) VALUES
  ('auftrag',   1, 'Arbeit für den Empfänger'),
  ('frage',     1, 'Frage, die eine Antwort braucht'),
  ('antwort',   1, 'Antwort auf eine Frage oder Nachricht'),
  ('korrektur', 1, 'Korrektur eines früheren Auftrags'),
  ('stopp',     1, 'Sofort anhalten'),
  ('freigabe',  1, 'Freigabe, z. B. Push oder Werte'),
  ('pruefbitte',1, 'Bitte um Prüfung (Datensatz in pruefung)'),
  ('meldung',   1, 'Ergebnis oder Befund an einen bestimmten Empfänger'),
  ('takt',      1, 'Regelmäßiger Takt des Dienstes an den Lead (Zusammenfassung seit dem letzten Takt)'),
  ('abgelehnt', 1, 'Ablehnung eines Auftrags (darf/kann ich nicht) – Warnung, weckt den Absender immer'),
  ('info',      0, 'Zur Kenntnis, weckt nicht');

-- geaendert_utc aktuell halten (eine Zeile je Tabelle; recursive_triggers ist aus).
CREATE TRIGGER projekt_geaendert   AFTER UPDATE ON projekt   BEGIN UPDATE projekt   SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER agent_geaendert     AFTER UPDATE ON agent     BEGIN UPDATE agent     SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER sitzung_geaendert   AFTER UPDATE ON sitzung   BEGIN UPDATE sitzung   SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER nachricht_geaendert AFTER UPDATE ON nachricht BEGIN UPDATE nachricht SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER empfang_geaendert   AFTER UPDATE ON empfang   BEGIN UPDATE empfang   SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE nachricht_id = NEW.nachricht_id AND agent = NEW.agent; END;
CREATE TRIGGER aufgabe_geaendert   AFTER UPDATE ON aufgabe   BEGIN UPDATE aufgabe   SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER frage_geaendert     AFTER UPDATE ON frage     BEGIN UPDATE frage     SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER wortlaut_geaendert  AFTER UPDATE ON wortlaut  BEGIN UPDATE wortlaut  SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER beschluss_geaendert AFTER UPDATE ON beschluss BEGIN UPDATE beschluss SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER regel_geaendert     AFTER UPDATE ON regel     BEGIN UPDATE regel     SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER rezept_geaendert    AFTER UPDATE ON rezept    BEGIN UPDATE rezept    SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER lauf_geaendert      AFTER UPDATE ON lauf      BEGIN UPDATE lauf      SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER pruefung_geaendert  AFTER UPDATE ON pruefung  BEGIN UPDATE pruefung  SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER sperre_geaendert    AFTER UPDATE ON sperre    BEGIN UPDATE sperre    SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER release_geaendert   AFTER UPDATE ON release   BEGIN UPDATE release   SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER notiz_geaendert     AFTER UPDATE ON notiz     BEGIN UPDATE notiz     SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE projekt_id = NEW.projekt_id AND schluessel = NEW.schluessel; END;
CREATE TRIGGER wartegrund_geaendert AFTER UPDATE ON wartegrund BEGIN UPDATE wartegrund SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER anhang_geaendert    AFTER UPDATE ON anhang    BEGIN UPDATE anhang    SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;

-- Verlauf wird nie gelöscht, nur über Status geführt.
CREATE TRIGGER nachricht_nie_loeschen BEFORE DELETE ON nachricht BEGIN SELECT RAISE(ABORT, 'Verlauf: nachricht wird nicht gelöscht'); END;
CREATE TRIGGER wortlaut_nie_loeschen  BEFORE DELETE ON wortlaut  BEGIN SELECT RAISE(ABORT, 'Verlauf: wortlaut wird nicht gelöscht'); END;
CREATE TRIGGER beschluss_nie_loeschen BEFORE DELETE ON beschluss BEGIN SELECT RAISE(ABORT, 'Verlauf: beschluss wird nicht gelöscht'); END;
CREATE TRIGGER aufgabe_nie_loeschen   BEFORE DELETE ON aufgabe   BEGIN SELECT RAISE(ABORT, 'Verlauf: aufgabe wird nicht gelöscht'); END;
CREATE TRIGGER frage_nie_loeschen     BEFORE DELETE ON frage     BEGIN SELECT RAISE(ABORT, 'Verlauf: frage wird nicht gelöscht'); END;
CREATE TRIGGER lauf_nie_loeschen      BEFORE DELETE ON lauf      BEGIN SELECT RAISE(ABORT, 'Verlauf: lauf wird nicht gelöscht'); END;
CREATE TRIGGER pruefung_nie_loeschen  BEFORE DELETE ON pruefung  BEGIN SELECT RAISE(ABORT, 'Verlauf: pruefung wird nicht gelöscht'); END;
CREATE TRIGGER release_nie_loeschen   BEFORE DELETE ON release   BEGIN SELECT RAISE(ABORT, 'Verlauf: release wird nicht gelöscht'); END;
CREATE TRIGGER wartegrund_nie_loeschen BEFORE DELETE ON wartegrund BEGIN SELECT RAISE(ABORT, 'Verlauf: wartegrund wird nicht gelöscht'); END;
CREATE TRIGGER schirm_nie_loeschen    BEFORE DELETE ON schirm    BEGIN SELECT RAISE(ABORT, 'Verlauf: schirm wird nicht gelöscht'); END;

-- Wortlaut bleibt unverändert.
CREATE TRIGGER wortlaut_unveraendert BEFORE UPDATE OF text ON wortlaut BEGIN SELECT RAISE(ABORT, 'Wortlaut wird nicht geändert'); END;

-- Fertig/verworfen nur mit Beleg (→ KR26 heute, 02 §4).
CREATE TRIGGER aufgabe_beleg BEFORE UPDATE OF status ON aufgabe
  WHEN NEW.status IN ('fertig', 'verworfen') AND coalesce(trim(NEW.beleg), '') = ''
  BEGIN SELECT RAISE(ABORT, 'fertig/verworfen nur mit Beleg'); END;
CREATE TRIGGER dokument_geaendert AFTER UPDATE ON dokument BEGIN UPDATE dokument SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER dokument_nie_loeschen BEFORE DELETE ON dokument BEGIN SELECT RAISE(ABORT, 'Verlauf: dokument wird nicht gelöscht (Status geloescht)'); END;
CREATE TRIGGER dokument_version_nie_loeschen BEFORE DELETE ON dokument_version BEGIN SELECT RAISE(ABORT, 'Verlauf: dokument_version wird nicht gelöscht'); END;

-- Terminplaner (Schema 15): Testtermine, Fristen, Schirm-Fenster; je Vorkommen „bereit“ (Testbuild) oder abgesagt
CREATE TABLE termin (
  id            INTEGER PRIMARY KEY,
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  titel         TEXT NOT NULL,
  art           TEXT NOT NULL CHECK (art IN ('test', 'frist', 'schirm', 'sonstig')),
  beginn_utc    TEXT NOT NULL,                    -- erstes Vorkommen
  dauer_min     INTEGER,
  woechentlich  INTEGER NOT NULL DEFAULT 0 CHECK (woechentlich IN (0, 1)),
  bis_datum     TEXT,                             -- letzte Woche der Wiederholung (JJJJ-MM-TT), leer = ohne Ende
  vorlauf_h     REAL,                             -- test: „Testbuild fertig“ so viele Stunden vorher
  bogen_id      INTEGER REFERENCES bogen(id),     -- Ampel: Prognose dieses Bogens gegen die Frist
  notiz         TEXT,
  status        TEXT NOT NULL DEFAULT 'geplant' CHECK (status IN ('geplant', 'abgesagt')),
  angelegt_von  TEXT NOT NULL,
  angelegt_utc  TEXT NOT NULL,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TRIGGER termin_geaendert AFTER UPDATE ON termin BEGIN UPDATE termin SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER termin_nie_loeschen BEFORE DELETE ON termin BEGIN SELECT RAISE(ABORT, 'Verlauf: termin wird nicht gelöscht'); END;
CREATE TABLE termin_meldung (                   -- je Vorkommen: Testbuild bereit (mit Kurzliste) oder nur dieses abgesagt
  id            INTEGER PRIMARY KEY,
  termin_id     INTEGER NOT NULL REFERENCES termin(id),
  am_utc        TEXT NOT NULL,                    -- Beginn des Vorkommens
  art           TEXT NOT NULL CHECK (art IN ('bereit', 'abgesagt')),
  von           TEXT NOT NULL,
  zeit_utc      TEXT NOT NULL,
  text          TEXT,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (termin_id, am_utc, art)
);
CREATE TRIGGER termin_meldung_nie_loeschen BEFORE DELETE ON termin_meldung BEGIN SELECT RAISE(ABORT, 'Verlauf: termin_meldung wird nicht gelöscht'); END;

-- Design-Dokument je Thema (Schema 16): Pfleger, Zusammenfassung „gilt jetzt“ (Fassungen), Bilder; ein Thema kann der Stil sein
CREATE TABLE thema (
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
CREATE UNIQUE INDEX thema_name ON thema (projekt_id, name COLLATE NOCASE);
CREATE TRIGGER thema_geaendert AFTER UPDATE ON thema BEGIN UPDATE thema SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER thema_nie_loeschen BEFORE DELETE ON thema BEGIN SELECT RAISE(ABORT, 'Verlauf: thema wird nicht gelöscht'); END;
CREATE TABLE thema_fassung (                    -- Zusammenfassung „gilt jetzt“, jede Fassung bleibt
  id             INTEGER PRIMARY KEY,
  thema_id       INTEGER NOT NULL REFERENCES thema(id),
  nr             INTEGER NOT NULL,
  text           TEXT NOT NULL,
  von            TEXT NOT NULL,
  zeit_utc       TEXT NOT NULL,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (thema_id, nr)
);
CREATE TRIGGER thema_fassung_nie_loeschen BEFORE DELETE ON thema_fassung BEGIN SELECT RAISE(ABORT, 'Verlauf: thema_fassung wird nicht gelöscht'); END;
CREATE TABLE thema_dokument (                   -- Bilder/Referenzen zur Seite (z. B. Stil: Farben, Figuren, Maßstab)
  thema_id       INTEGER NOT NULL REFERENCES thema(id),
  dokument_id    INTEGER NOT NULL REFERENCES dokument(id),
  von            TEXT NOT NULL,
  zeit_utc       TEXT NOT NULL,
  PRIMARY KEY (thema_id, dokument_id)
);

-- Lokale KIs (Schema 17): PC-weit ki, ki_modell; je Projekt ki_vorlage (Schema 19), ki_recht; Aufträge als Läufe (Platz gpu), Herkunft
CREATE TABLE ki (
  id             INTEGER PRIMARY KEY,
  name           TEXT NOT NULL,                   -- z. B. ollama, comfyui
  art            TEXT NOT NULL CHECK (art IN ('sprache', 'bild', 'ton', '3d', 'video', 'sonstig')),
  schnittstelle  TEXT NOT NULL CHECK (schnittstelle IN ('ollama', 'comfyui', 'befehl')),
  endpunkt       TEXT NOT NULL,                   -- nur 127.0.0.1 / localhost / ::1
  version        TEXT,                            -- Programm-Version (die AMW liest sie bei jedem Auftrag neu)
  lizenz         TEXT,                            -- Lizenz des Programms
  ablage         TEXT,                            -- Ordner der Installation bzw. der Modelle
  startbefehl    TEXT,                            -- nur am PC (Kommandozeile), nie über Brücke oder Online-Seite
  ordner         TEXT,                            -- Arbeitsordner für den Startbefehl
  vram_gb        REAL,                            -- Richtwert
  aktiv          INTEGER NOT NULL DEFAULT 1,
  zustand        TEXT NOT NULL DEFAULT 'unbekannt' CHECK (zustand IN ('unbekannt', 'an', 'aus', 'belegt', 'gestoert')),
  zustand_text   TEXT,
  geladen        TEXT,                            -- JSON: Modelle gerade im Grafikspeicher (soweit die Schnittstelle es sagt)
  geprueft_utc   TEXT,
  angelegt_von   TEXT NOT NULL,
  angelegt_utc   TEXT NOT NULL,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE UNIQUE INDEX ki_name ON ki (name COLLATE NOCASE);
CREATE TRIGGER ki_geaendert AFTER UPDATE ON ki BEGIN UPDATE ki SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER ki_nie_loeschen BEFORE DELETE ON ki BEGIN SELECT RAISE(ABORT, 'Verlauf: ki wird nicht gelöscht (aktiv = 0)'); END;
CREATE TABLE ki_modell (
  id              INTEGER PRIMARY KEY,
  ki_id           INTEGER NOT NULL REFERENCES ki(id),
  name            TEXT NOT NULL,                  -- Ollama: Modellname (qwen3.5:9b); ComfyUI: Kurzname
  datei           TEXT,                           -- ComfyUI: Dateiname, wie er in Vorlagen steht
  version         TEXT,
  sha256          TEXT,                           -- Prüfsumme bzw. Digest
  quelle          TEXT,                           -- URL
  lizenz          TEXT,
  nutzungsregeln  INTEGER NOT NULL DEFAULT 0 CHECK (nutzungsregeln IN (0, 1)),   -- z. B. Open RAIL++-M
  kommerziell     TEXT NOT NULL DEFAULT 'unklar' CHECK (kommerziell IN ('ja', 'nein', 'registrierung', 'unklar')),
  freigabe        TEXT NOT NULL DEFAULT 'offen' CHECK (freigabe IN ('offen', 'frei', 'gesperrt')),
  freigabe_grund  TEXT,
  freigabe_von    TEXT,
  freigabe_utc    TEXT,
  vram_gb         REAL,                           -- Probe
  sekunden        REAL,                           -- Probe: Sekunden je Auftrag (Schätzung für die Reihe)
  notiz           TEXT,
  angelegt_von    TEXT NOT NULL,
  angelegt_utc    TEXT NOT NULL,
  uid             TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft        TEXT NOT NULL DEFAULT '',
  geaendert_utc   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (ki_id, name)
);
CREATE TRIGGER ki_modell_geaendert AFTER UPDATE ON ki_modell BEGIN UPDATE ki_modell SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER ki_modell_nie_loeschen BEFORE DELETE ON ki_modell BEGIN SELECT RAISE(ABORT, 'Verlauf: ki_modell wird nicht gelöscht (Freigabe gesperrt)'); END;
CREATE TABLE ki_vorlage (                       -- benannter Workflow (ComfyUI: API-JSON) mit Platzhaltern {prompt} {seed} …
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  ki_id          INTEGER NOT NULL REFERENCES ki(id),
  name           TEXT NOT NULL,
  beschreibung   TEXT,
  inhalt         TEXT NOT NULL,
  sha256         TEXT NOT NULL,
  von            TEXT NOT NULL,
  stand_utc      TEXT NOT NULL,
  aktiv          INTEGER NOT NULL DEFAULT 1,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (projekt_id, ki_id, name)
);
CREATE TRIGGER ki_vorlage_geaendert AFTER UPDATE ON ki_vorlage BEGIN UPDATE ki_vorlage SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TABLE ki_recht (                         -- wer im Projekt beauftragen darf (Lead und Entwickler immer)
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  ki_id          INTEGER NOT NULL REFERENCES ki(id),
  wer            TEXT NOT NULL,                   -- 'alle' | 'rolle:<rolle>' | Kennung
  von            TEXT NOT NULL,
  seit_utc       TEXT NOT NULL,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  UNIQUE (projekt_id, ki_id, wer)
);
CREATE TABLE ki_auftrag (                       -- gehört zu genau einem Lauf (Platz gpu); der Dienst führt ihn aus
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  lauf_id        INTEGER NOT NULL UNIQUE REFERENCES lauf(id),
  ki_id          INTEGER NOT NULL REFERENCES ki(id),
  modell_id      INTEGER REFERENCES ki_modell(id),
  vorlage_id     INTEGER REFERENCES ki_vorlage(id),
  vorlage_sha256 TEXT,                            -- Stand der Vorlage beim Auftrag
  auftraggeber   TEXT NOT NULL,
  aufgabe_id     INTEGER REFERENCES aufgabe(id),
  titel          TEXT,
  prompt         TEXT NOT NULL,
  negativ        TEXT,
  seed           INTEGER NOT NULL,
  anzahl         INTEGER NOT NULL DEFAULT 1,
  breite         INTEGER,
  hoehe          INTEGER,
  eingabe        TEXT,                            -- JSON: Eingabe-Dokumente (D-Nummern)
  parameter      TEXT,                            -- JSON: weitere Angaben (z. B. temperature)
  zustand        TEXT NOT NULL DEFAULT 'wartet' CHECK (zustand IN ('wartet', 'laeuft', 'fertig', 'fehler', 'abgebrochen')),
  fortschritt    TEXT,
  extern         TEXT,                            -- JSON: Kennungen bei der KI (ComfyUI prompt_id) – nach Neustart weiter abholen
  dokumente      TEXT,                            -- JSON: abgelegte Dokumente (D-Nummern)
  fehler         TEXT,
  start_utc      TEXT,
  ende_utc       TEXT,
  dauer_s        REAL,
  vram_spitze_gb REAL,
  angelegt_utc   TEXT NOT NULL,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX ki_auftrag_zustand ON ki_auftrag (zustand);
CREATE TRIGGER ki_auftrag_geaendert AFTER UPDATE ON ki_auftrag BEGIN UPDATE ki_auftrag SET geaendert_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END;
CREATE TRIGGER ki_auftrag_nie_loeschen BEFORE DELETE ON ki_auftrag BEGIN SELECT RAISE(ABORT, 'Verlauf: ki_auftrag wird nicht gelöscht'); END;
CREATE TABLE ki_herkunft (                      -- je Dokument-Version, die eine KI erzeugt hat; schreibt nur die AMW
  id               INTEGER PRIMARY KEY,
  dokument_version_id INTEGER NOT NULL UNIQUE REFERENCES dokument_version(id),
  auftrag_id       INTEGER NOT NULL REFERENCES ki_auftrag(id),
  lauf_id          INTEGER NOT NULL REFERENCES lauf(id),
  ki               TEXT NOT NULL,
  ki_version       TEXT,
  ki_lizenz        TEXT,
  modell           TEXT,
  modell_datei     TEXT,
  modell_sha256    TEXT,
  modell_lizenz    TEXT,
  modelle          TEXT,                          -- JSON: alle beteiligten Modelle (Datei, Lizenz) – z. B. VAE, Text-Encoder
  vorlage          TEXT,
  vorlage_sha256   TEXT,
  prompt           TEXT NOT NULL,
  negativ          TEXT,
  seed             INTEGER,
  parameter        TEXT,                          -- JSON
  eingabe          TEXT,                          -- JSON: D-Nummern
  dauer_s          REAL,
  vram_spitze_gb   REAL,
  gegenprobe       TEXT,                          -- z. B. Seed im PNG gefunden
  zeit_utc         TEXT NOT NULL,
  uid              TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft         TEXT NOT NULL DEFAULT '',
  geaendert_utc    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TRIGGER ki_herkunft_nie_loeschen BEFORE DELETE ON ki_herkunft BEGIN SELECT RAISE(ABORT, 'Verlauf: ki_herkunft wird nicht gelöscht'); END;
CREATE TRIGGER ki_herkunft_unveraenderlich BEFORE UPDATE ON ki_herkunft BEGIN SELECT RAISE(ABORT, 'Verlauf: ki_herkunft wird nicht geändert'); END;
-- Vermerke an KI-Ergebnissen (Schema 21): ausgewählt / verworfen / nachbearbeitet – neue Zeile je Vermerk, nie geändert
CREATE TABLE ki_vermerk (
  id             INTEGER PRIMARY KEY,
  projekt_id     INTEGER NOT NULL REFERENCES projekt(id),
  dokument_id    INTEGER NOT NULL REFERENCES dokument(id),
  version_nr     INTEGER NOT NULL,                -- die Fassung, die beim Vermerk gezeigt war
  art            TEXT NOT NULL CHECK (art IN ('ausgewaehlt', 'verworfen', 'nachbearbeitet')),
  text           TEXT,                            -- nachbearbeitet: was von Hand geändert wurde (Pflicht); sonst Grund
  von            TEXT NOT NULL,
  kanal          TEXT NOT NULL CHECK (kanal IN ('cli', 'workbench', 'netz', 'bruecke')),
  zeit_utc       TEXT NOT NULL,
  uid            TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft       TEXT NOT NULL DEFAULT '',
  geaendert_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX ki_vermerk_dokument ON ki_vermerk (dokument_id);
CREATE TRIGGER ki_vermerk_nie_loeschen BEFORE DELETE ON ki_vermerk BEGIN SELECT RAISE(ABORT, 'Verlauf: ki_vermerk wird nicht gelöscht'); END;
CREATE TRIGGER ki_vermerk_unveraenderlich BEFORE UPDATE ON ki_vermerk BEGIN SELECT RAISE(ABORT, 'Verlauf: ki_vermerk wird nicht geändert – neuer Vermerk'); END;

-- Größe der Ordner (Schema 25), gemessen vom Dienst einmal am Tag
CREATE TABLE ordner_messung (
  id            INTEGER PRIMARY KEY,
  zeit_utc      TEXT NOT NULL,
  rechner       TEXT,
  projekt_id    INTEGER REFERENCES projekt(id),
  ordner        TEXT NOT NULL,
  art           TEXT NOT NULL CHECK (art IN ('projekt', 'ablage', 'worktree', 'sicherungen')),
  bytes         INTEGER NOT NULL,
  dateien       INTEGER,
  zuletzt_utc   TEXT,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX ordner_messung_ordner ON ordner_messung (ordner, zeit_utc);

-- Mehrere Benutzer (Schema 27): Rolle global, Projekte je Benutzer; nie Passwörter oder Geheimnisse
CREATE TABLE benutzer (
  id            INTEGER PRIMARY KEY,
  name          TEXT NOT NULL UNIQUE,
  anzeige       TEXT,
  email         TEXT,
  rolle         TEXT CHECK (rolle IN ('leser', 'bearbeiter', 'projekt_admin', 'system_admin')),   -- leer = wartet auf Freigabe
  gesperrt      INTEGER NOT NULL DEFAULT 0,
  angelegt_utc  TEXT NOT NULL,
  angelegt_von  TEXT NOT NULL,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TABLE benutzer_projekt (
  benutzer_id   INTEGER NOT NULL REFERENCES benutzer(id),
  projekt_id    INTEGER NOT NULL REFERENCES projekt(id),
  PRIMARY KEY (benutzer_id, projekt_id)
);

-- Lead-Runde (Schema 32): nur Leads, nur Information (info/frage), nie Befehle an fremde Projekte
CREATE TABLE runde (
  id            INTEGER PRIMARY KEY,
  von_projekt_id INTEGER NOT NULL REFERENCES projekt(id),
  von           TEXT NOT NULL,                    -- Lead (Kennung im eigenen Projekt) oder Entwickler
  an_projekt_id INTEGER REFERENCES projekt(id),   -- direkte Anrede (--an): Info ins Postfach des Leads dort
  art           TEXT NOT NULL CHECK (art IN ('info', 'frage')),
  kurz          TEXT NOT NULL,
  text          TEXT,
  antwort_auf   INTEGER REFERENCES runde(id),
  zeit_utc      TEXT NOT NULL,
  uid           TEXT NOT NULL UNIQUE DEFAULT (lower(hex(randomblob(16)))),
  herkunft      TEXT NOT NULL DEFAULT '',
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE TRIGGER runde_nie_loeschen BEFORE DELETE ON runde BEGIN SELECT RAISE(ABORT, 'Lead-Runde: Einträge werden nicht gelöscht'); END;
CREATE TABLE runde_gelesen (
  projekt_id    INTEGER PRIMARY KEY REFERENCES projekt(id),   -- bis wohin der Lead dieses Projekts gelesen hat
  bis_id        INTEGER NOT NULL,
  geaendert_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Arbeitspakete für den Mischbetrieb (Schema 33, A1845): keine Zeile = Art agent mit Standardwerten; Zustände nur bei Art p
CREATE TABLE paket (
  aufgabe_id        INTEGER PRIMARY KEY REFERENCES aufgabe(id),
  art               TEXT NOT NULL DEFAULT 'agent' CHECK (art IN ('agent', 'sitzung', 'p')),
  gewicht           TEXT CHECK (gewicht IN ('leicht', 'schwer')),
  ressourcen        TEXT,                          -- JSON ["gpu", "bildschirm"]
  modell            TEXT,
  effort            TEXT CHECK (effort IN ('low', 'medium', 'high')),
  pakettyp          TEXT CHECK (pakettyp IN ('normal', 'test-schreiben', 'test-ergaenzen')),   -- Schema 34: test-ergaenzen (A1898)
  nie_gleichzeitig  TEXT,                          -- JSON [Aufgaben-Nummern]
  gleiche_ressource TEXT,
  zustand           TEXT CHECK (zustand IN ('entwurf', 'startklar', 'laeuft', 'abgegeben', 'abnahme', 'merge_reihe', 'gemergt',
                                            'fertig', 'blockiert', 'unklar', 'wartet_interaktiv', 'abgebrochen', 'zurueckgestellt')),
  zustand_utc       TEXT,
  herkunft          TEXT NOT NULL DEFAULT '',
  geaendert_utc     TEXT NOT NULL,
  motor             TEXT CHECK (motor IN ('cli', 'sdk'))   -- Schema 36 (A2323): leer = Vorgabe p_motor des Projekts
);

-- Schema 35 (A2090): nach Aufgabe suchen, ohne die ganze Tabelle zu lesen
CREATE INDEX lauf_aufgabe ON lauf (aufgabe_id, id);
CREATE INDEX pruefung_aufgabe ON pruefung (aufgabe_id, id);
CREATE INDEX frage_aufgabe ON frage (aufgabe_id);

-- Schema 39 (A2866, TH195 Punkt 6–8): Skill-Sammlung – Skill, Fassungen (nie überschrieben), Zuordnung zu Projekten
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

-- Schema 40 (A2867, TH195 Punkt 5 und 15): Richtlinien (KR, Grundregeln, Auftrags-Regelsätze) mit Fassung und Verlauf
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

-- A2874 (TH195 Kern 4): Nachladen eines weiteren Skills ist die Ausnahme – die AMW merkt sich den Hinweis (amw/skill_nachladen.py).
-- Gemerkte Hinweise werden nie geändert. Schema 41 (migration_41.sql, gleicher Wortlaut).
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

-- A2922 (TH200 B3/B4): Meilenstein↔Thema (mit Stufe) und Arbeitsgang↔Thema, fest gespeichert (amw/verknuepfung.py). Ein
-- Arbeitsgang gehört zu genau einem Meilenstein: aufgabe.bogen_id. Schema 42 (migration_42.sql, gleicher Wortlaut).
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
