-- Schema 46 → 47 (A3021, B3091 3/3, Marcel W2720, Lead F5744 A): Funktions-Schalter gleich für alle Projekte.
-- Die Vorgabe steht im Code (kern.PROJEKT_WAHL, erster Wert; kern.GLEICH_FUER_ALLE); die bisher je Projekt gesetzten Werte dieser Schalter
-- fallen weg, dazu der Altwert thema_pflicht (seit A2930 ungelesen, KR28). Echte Projektwerte (ordner, platz_wurzel, schalter, plaetze,
-- takt_min, Fristen, Grenzen, co_entwickler, sdk_python, merge_dienst, farbe, sprache …) bleiben unberührt. Nur Daten, keine Tabelle.
-- Vorher sichert db.migrieren die Datenbank (KR17).
UPDATE projekt SET einstellungen = json_remove(einstellungen, '$.abnahme_kette', '$.buendel_ausliefern', '$.verteilen',
    '$.meilenstein_fertig', '$.versionen', '$.veroeffentlichen', '$.merge_blick', '$.merge_aussen_pruefung', '$.pruefstufen',
    '$.release_takt', '$.spec_frei', '$.p_motor', '$.thema_freigabe', '$.thema_pflicht')
  WHERE einstellungen IS NOT NULL AND json_valid(einstellungen);
