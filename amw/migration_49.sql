-- A3077 (Marcel 16.12., ein Kern für alle Projekte, Teil 2): was die Kette bisher nur beim Live der AMW tat, sind Projekt-Einstellungen
-- (kern.PROJEKT_WAHL, Vorgabe aus). Das Projekt, dessen Ordner der AMW-Ordner ist, bekommt sie an – es liefert weiter genau so aus wie
-- bisher: Wartungsmodus und Warten auf p-Pakete, Sicherung von Datenbank und Dokumenten, Dienst-Neustart mit Datenbank-Prüfung,
-- Web-Abzug. Die anderen Projekte behalten die Vorgabe (nichts geschrieben). amw_ordner() setzt db.migrieren (vorher gesichert, KR17).
UPDATE projekt SET einstellungen = json_set(einstellungen, '$.release_sicherung', 'an', '$.live_wartung', 'an', '$.live_neustart', 'an',
                                            '$.live_web', 'an')
WHERE einstellungen IS NOT NULL AND json_valid(einstellungen) AND amw_ordner(json_extract(einstellungen, '$.ordner')) = 1;
