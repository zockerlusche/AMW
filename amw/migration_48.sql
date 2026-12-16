-- A3076 (Marcel 16.12., ein Kern für alle Projekte): die bisherigen Vorgaben der AMW für sich selbst (buendel.vorgaben_amw) werden
-- Projektwerte des Projekts, dessen Ordner der AMW-Ordner ist – nur, wo ein Wert fehlt oder leer ist. Danach liest jeder nur noch die
-- Projektwerte. Dazu dienst_meldungen = an: dorthin gehen die PC-weiten Meldungen des Dienstes (bisher nach dem Namen „AMW“).
-- amw_ordner() setzt db.migrieren (vorher gesichert, KR17).
UPDATE projekt SET einstellungen = json_set(einstellungen,
    '$.version_datei', CASE WHEN coalesce(json_extract(einstellungen, '$.version_datei'), '') = '' THEN 'amw/__init__.py'
                            ELSE json_extract(einstellungen, '$.version_datei') END,
    '$.changelog_datei', CASE WHEN coalesce(json_extract(einstellungen, '$.changelog_datei'), '') = '' THEN 'CHANGELOG.md'
                              ELSE json_extract(einstellungen, '$.changelog_datei') END,
    '$.buendel_schritt', CASE WHEN coalesce(json_extract(einstellungen, '$.buendel_schritt'), '') = ''
                              THEN '{"befehl": "python -X utf8 amw-cli.py web bauen", "dateien": ["web/inc/VERSION", "web/hilfe/*.json", "web/inc/seite.html"]}'
                              ELSE json_extract(einstellungen, '$.buendel_schritt') END,
    '$.dienst_meldungen', 'an',                         -- PC-weite Meldungen des Dienstes (dienst.dienst_projekt, Lead F5757 A)
    '$.gesamtlauf_befehl', CASE WHEN coalesce(json_extract(einstellungen, '$.gesamtlauf_befehl'), '') = '' THEN 'python -X utf8 -m amw.testlauf'
                                ELSE json_extract(einstellungen, '$.gesamtlauf_befehl') END)
WHERE einstellungen IS NOT NULL AND json_valid(einstellungen) AND amw_ordner(json_extract(einstellungen, '$.ordner')) = 1;
