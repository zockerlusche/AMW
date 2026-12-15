-- Schema 45 → 46 (A3026, TH200 H5): Klickweg je Paket für die Prüfanleitung – wo der Mensch den Punkt findet (Seite › Menü › …).
-- Setzen: amw aufgabe klickweg A<nr> --text „…“ (Bearbeiter beim Abliefern, Lead, Mensch). Leer: der Klickweg entfällt im Punkt.
-- Bestand: leer. Läuft in der Transaktion von db.migrieren (sichert vorher, KR17).
ALTER TABLE aufgabe ADD COLUMN klickweg TEXT;
