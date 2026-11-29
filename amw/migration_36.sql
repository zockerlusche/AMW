-- Schema 35 → 36 (A2323, D2386; TH159 F6 Motor 3): Motor eines p-Pakets – cli (claude -p, Vorgabe) oder sdk (Claude Agent SDK).
-- Leer = Vorgabe des Projekts (p_motor). Neue Spalte, keine Daten geändert.
ALTER TABLE paket ADD COLUMN motor TEXT CHECK (motor IN ('cli', 'sdk'));
