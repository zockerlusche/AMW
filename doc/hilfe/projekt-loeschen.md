# Ein Projekt löschen
Entfernt ein Projekt mit allem, was dazugehört, aus der AMW – andere Projekte bleiben vollständig.

## Du brauchst
- Die Workbench am PC oder dein eigenes Terminal. Online und aus einer Agenten-Sitzung geht es nicht.
- Mindestens ein zweites Projekt. Das Projekt **AMW** lässt sich nicht löschen.

## Schritte
1. **Karte öffnen** Einstellungen › Projekt › „Projekt löschen“ – im Terminal: `amw projekt loeschen <name> --von Entwickler`.
2. **Vorschau lesen** Die AMW zeigt, wie viele Einträge wegfallen, was online mit wegfällt („auch online: Verzeichnis-Eintrag, n Datensätze“) und was auf der Platte bleibt.
3. **Namen eintippen** Zum Bestätigen tippst du den Projektnamen genau ein; erst dann wird der rote Knopf frei. Liegt das Projekt auch online, wählst du dabei „1 = nur auf diesem Rechner“ (der Online-Eintrag bleibt, etwa weil ein anderer Rechner das Projekt führt) oder „2 = überall“ – bei nur einem Rechner ist 2 vorgewählt, bei mehreren 1; ist der Online-Speicher gerade nicht erreichbar, ist nichts vorgewählt und du wählst selbst.
4. **Löschen** Vorher sichert die AMW die ganze Datenbank und, was online zum Projekt liegt, als Datei daneben; die Pfade stehen in der Meldung.
5. **Weiter** Die Workbench lädt neu und zeigt ein anderes Projekt.

## Typische Fehler
- **„Das Projekt AMW lässt sich nicht löschen“** – Gewollt: die AMW selbst bleibt immer.
- **„Das einzige Projekt lässt sich nicht löschen“** – Erst ein anderes Projekt anlegen.
- **„… angemeldet oder laufend – erst abwarten oder abbrechen“** – Ein Lauf des Projekts wartet oder läuft; danach noch einmal.
- **„Löschen abgebrochen, nichts geändert“** – Die Prüfung am Ende hat etwas Verwaistes gefunden; die Datenbank ist unverändert. Die Meldung an den Lead weitergeben.
- **Der Knopf bleibt grau** – Der eingetippte Name weicht ab (Groß- und Kleinschreibung zählt).
- **„Online nicht entfernt …“** – Der Online-Speicher war nicht erreichbar. Lokal ist das Projekt gelöscht; der Rest steht danach in der Projektwahl als „Rest eines gelöschten Projekts – nur noch online“ mit dem Knopf „Entfernen“. Draufklicken, Namen eintippen, „Reste entfernen“.

## Danach
- Zurück geht es nur über die Sicherung aus der Meldung.
- Weg ist alles des Projekts in der Datenbank: Themen, Meilensteine, Pakete, Nachrichten, Läufe, Fragen, Beschlüsse, Dokument-Verweise, Einstellungen, Termine, Planverlauf – auch was nur über eine Aufgabe, einen Lauf oder ein Thema daran hing. Nichts bleibt verwaist.
- Einträge der Lead-Runde, die nur an dieses Projekt gingen, fallen mit weg.
- Zeigte in einem anderen Projekt etwas auf das gelöschte (z. B. eine Sitzung auf eine seiner Aufgaben), bleibt der Eintrag und verliert nur den Verweis.
- Online fällt mit weg: der Eintrag im Verzeichnis der Projekte, seine Ansichten, sein Briefkasten und die Zuordnung seiner Dateien.
- Steht in der Projektwahl ein Projekt dieses Rechners, das es hier nicht mehr gibt (ohne ↗, „Rest …“ mit Knopf „Entfernen“, nur am PC), ist es ein Rest von früher – entfernen geht wie Löschen: Namen eintippen, vorher wird gesichert.
- Auf der Platte bleibt alles: Projektordner und Dokument-Ablage. Nur der MCP-Schlüssel des Projekts fällt weg.
