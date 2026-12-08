-- Schema 37 → 38 (A2673, B3034, TH157 F12 GRUNDSATZ; Marcels Wort W2489 über TL #43067): Nachrichten-Art „abgelehnt“ – darf/kann ich
-- nicht. Eine Ablehnung ist eine Warnung: sie weckt den Absender immer (amw/ablehnung.py). Reiner Zuwachs in der Nachschlagetabelle,
-- OR IGNORE: läuft auch auf einer Datenbank, die die Zeile schon hat. Läuft in der Transaktion von db.migrieren.
INSERT OR IGNORE INTO nachricht_art (art, weckt, beschreibung) VALUES
  ('abgelehnt', 1, 'Ablehnung eines Auftrags (darf/kann ich nicht) – Warnung, weckt den Absender immer');
