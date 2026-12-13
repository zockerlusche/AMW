-- Schema 44 → 45 (A2967, TH195 Fassung 10 Punkt 7/16): ein Skill gilt für die inhaltliche Art einer Aufgabe (aufgabe.art, die Liste
-- empfehlung.ARTEN: text, mechanisch, fehlersuche, oberflaeche, sicherheit, konzept), nicht mehr für den technischen Pakettyp
-- (normal, test-schreiben, test-ergaenzen). Kein Pakettyp entspricht eindeutig einer Art – umgezogen wird also nichts, entfernt wird:
-- 1. aus der Zuordnung je Projekt (projekt.einstellungen „skill_zuordnung“.taetigkeit) jeder Wert, der keine Art ist,
-- 2. aus der Kategorie Tätigkeit jedes Skills dieselben Werte – als neue Fassung (eine Fassung wird nie überschrieben).
-- Jeder entfernte Eintrag steht als eigenes plan_ereignis (Projekt, Skill, Wert) im Projekt (Zuordnung: im eigenen Projekt, Skill: in jedem Projekt, die Sammlung gilt für
-- alle). Kein neues Objekt im Schema. Läuft in der Transaktion von db.migrieren (sichert vorher, KR17). Die Liste der Arten steht
-- hier wörtlich, weil SQL Python nicht lesen kann – tests/test_skill_zuordnung prüft, dass sie gleich empfehlung.ARTEN ist.
INSERT INTO plan_ereignis (projekt_id, zeit_utc, von, art, text)
  SELECT p.id, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), 'AMW', 'skill_zuordnung_entfernt',
         'Skill-Zuordnung entfernt: Tätigkeit „' || j.key || '“ → Skill ' || COALESCE(s.name, '#' || j.value)
           || ' – ein Pakettyp, keine Art der Aufgabe (A2967)'
  FROM (SELECT id, einstellungen FROM projekt WHERE json_valid(einstellungen)) p,
       json_each(p.einstellungen, '$.skill_zuordnung.taetigkeit') j
  LEFT JOIN skill s ON s.id = j.value
  WHERE j.key NOT IN ('text', 'mechanisch', 'fehlersuche', 'oberflaeche', 'sicherheit', 'konzept')
  ORDER BY p.id, j.key;
UPDATE projekt SET einstellungen = json_set(einstellungen, '$.skill_zuordnung.taetigkeit', json(
    (SELECT json_group_object(j.key, j.value) FROM json_each(projekt.einstellungen, '$.skill_zuordnung.taetigkeit') j
     WHERE j.key IN ('text', 'mechanisch', 'fehlersuche', 'oberflaeche', 'sicherheit', 'konzept'))))
  WHERE json_valid(einstellungen) AND EXISTS (
    SELECT 1 FROM json_each(projekt.einstellungen, '$.skill_zuordnung.taetigkeit') j
    WHERE j.key NOT IN ('text', 'mechanisch', 'fehlersuche', 'oberflaeche', 'sicherheit', 'konzept'));
INSERT INTO plan_ereignis (projekt_id, zeit_utc, von, art, text)
  SELECT p.id, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), 'AMW', 'skill_taetigkeit_entfernt',
         'Skill ' || s.name || ': Tätigkeit „' || j.value || '“ entfernt – ein Pakettyp, keine Art der Aufgabe, neue Fassung '
           || (f.nr + 1) || ' (A2967)'
  FROM projekt p, skill s
  JOIN skill_fassung f ON f.skill_id = s.id AND f.nr = (SELECT MAX(nr) FROM skill_fassung g WHERE g.skill_id = s.id)
  JOIN json_each(f.kategorien, '$.taetigkeit') j
  WHERE json_valid(f.kategorien) AND j.value NOT IN ('text', 'mechanisch', 'fehlersuche', 'oberflaeche', 'sicherheit', 'konzept')
  ORDER BY p.id, s.name, j.key;
INSERT INTO skill_fassung (skill_id, nr, wofuer, art, inhalt, kategorien, ebene, quelle, lizenz, lizenztext, urheber, stand, angelegt_utc)
  SELECT f.skill_id, f.nr + 1, f.wofuer, f.art, f.inhalt,
         json_set(f.kategorien, '$.taetigkeit', json(
           (SELECT json_group_array(j.value) FROM (SELECT value FROM json_each(f.kategorien, '$.taetigkeit') ORDER BY key) j
            WHERE j.value IN ('text', 'mechanisch', 'fehlersuche', 'oberflaeche', 'sicherheit', 'konzept')))),
         f.ebene, f.quelle, f.lizenz, f.lizenztext, f.urheber, f.stand, strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
  FROM skill_fassung f
  WHERE f.nr = (SELECT MAX(nr) FROM skill_fassung g WHERE g.skill_id = f.skill_id) AND json_valid(f.kategorien)
    AND EXISTS (SELECT 1 FROM json_each(f.kategorien, '$.taetigkeit') j
      WHERE j.value NOT IN ('text', 'mechanisch', 'fehlersuche', 'oberflaeche', 'sicherheit', 'konzept'));
