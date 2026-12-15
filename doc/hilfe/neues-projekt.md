# Neues Projekt – Schritt für Schritt

Ein Projekt ist für sich: eigene Agenten, Regeln, Aufgaben und Dokumente. Von Hand legst du nur den Projektordner an – alles andere macht die AMW.

## Du brauchst
- Anlegen geht nur am PC (Workbench auf dem Rechner, auf dem die AMW läuft). Hier kannst du die Schritte lesen.

## Schritte
1. **Projektordner anlegen** Im Explorer, z. B. F:\webshop. Darin arbeiten die Agenten (meist das Repository). Ein Ordner gehört zu genau einem Projekt.
2. **„+ Neues Projekt“ öffnen** Workbench am PC › oben in der Navigation die Projekt-Auswahl › „+ Neues Projekt“ (auch unter Einstellungen › Projekt). ![„+ Neues Projekt“ öffnen](np-auswahl)
3. **Ausfüllen und anlegen** Name, Projektordner, Lead (leer, wenn du selbst leitest), Agenten, Rechte, Regelwerk (das mitgelieferte Grund-Regelwerk – Regeln einzeln abhaken und anpassen –, die Kopie eines anderen Projekts oder ohne) und Farbe. „Anlegen“ richtet den Ordner ein (Hooks, Projekt-Name, amw-Befehl ohne Rückfrage), legt Lead und Agenten mit Profil und Startanweisung an und schreibt ein eigenes Startskript. Das neue Projekt steht danach pausiert (Projekt-Schalter aus): kein Agent, kein Paket, bis du es nach dem Einrichten einschaltest. ![Ausfüllen und anlegen](np-dialog) ![Ausfüllen und anlegen](np-fertig)
4. **Vor dem ersten Start: Leitbild und erste Aufgabe** „Konzept mit dem Co durchgehen“ wechselt ins Projekt; Einstellungen › Projekt › Leitbild: Ziel, Nicht-Ziele, Prinzipien. Dann eine erste Aufgabe (Arbeit) oder einen Meilenstein (Planung) – sonst findet der Agent nichts zu tun. Projektwissen (Technik, Build, Stil) schreibst du in eine CLAUDE.md im Projektordner; die legt die AMW nicht an. ![Vor dem ersten Start: Leitbild und erste Aufgabe](np-leitbild)
5. **Agent starten** Leitstand › Kachel des Agenten › „Starten“. Es öffnet sich ein Tab „CC1 · Projektname“. Beim allerersten Start in einem neuen Ordner fragt Claude Code einmal, ob du dem Ordner vertraust – im Tab mit „Yes, proceed“ bestätigen; vorher läuft nichts an. Danach steht im Fenster „AMW: als CC1 angemeldet“. ![Agent starten](np-start)
6. **Erste Nachricht** Der Agent liest Regeln und Nachrichten, holt seine Arbeit und meldet sich. Seine Nachrichten siehst du unter Start, im Verlauf und in der Kachel (Gespräch). ![Erste Nachricht](np-nachricht)

## Häufige Fragen
### Woher weiß der erste Agent alles?
Startanweisung – der erste Satz jeder neuen Sitzung, im Profil des Agenten (Kachel › Profil, dort änderbar): wer er ist, wie er die AMW aufruft und womit er anfängt (Lead: planen und verteilen, Agent: Arbeit holen). Startinformationen – bei jedem Start, Fortsetzen und Verdichten gibt der Start-Hook ihm: Befehl und Kurzanleitung, Ziel, Nicht-Ziele und Prinzipien aus dem Leitbild, aktive Meilensteine, das Konzept zum Lesen (das Einstiegs-Thema, `amw projekt einstellen konzept_einstieg=TH1`, und nur das Thema seines laufenden Pakets – keine Konzept-Dokumente), seine Aufgabenliste, offene Nachrichten und Regeln. Projektwissen – deine CLAUDE.md im Projektordner liest Claude Code selbst.

### Braucht ein neues Projekt MCP?
Nein. Agenten arbeiten über die Hooks und den amw-Befehl; beides richtet „Anlegen“ im Projektordner ein. Nur ein Lead ohne direkten Zugriff (z. B. in Cowork oder einer VM) nutzt den Dateiaustausch: Einstellungen › Dieser PC › Dateiaustausch an; Befehle in eingang-<projekt>\befehle im AMW-Ordner, Lese-Kopie daten\lesen-<projekt>.db – dafür muss der AMW-Ordner in der Desktop-App verbunden sein.

### Muss ich den Dienst kopieren?
Nein. Ein Dienst je PC benachrichtigt die Agenten jedes Projekts für sich. Keine zweite AMW-Installation anlegen.

### Was lege ich von Hand an?
Nur den Projektordner (und, wenn du willst, eine CLAUDE.md darin). Projekt, Agenten, Profile, Hooks und Startskript legt die AMW an.

### Wie wähle ich den Projektordner?
Mit „Ordner wählen …“ neben dem Feld: Die AMW öffnet auf dem PC das normale Windows-Fenster „Ordner auswählen“ – einmal hineinklicken, Ordner wählen. Abbrechen ändert nichts; den Pfad kannst du auch eintippen.

### Brauche ich ein Git-Repository?
Für die AMW nicht. Für Code empfohlen: Aufgaben schließt ein Agent mit einem Beleg ab – Commit, Datei:Zeile oder Folgeaufgabe.

### Mein Bestand liegt in einem anderen Ordner – was dann?
Wählst du „Aus vorhandenem Bestand“, schlägt die AMW den Projektordner neben dem Bestand vor (aus F:\Spiel-Work wird F:\Spiel). Ist er leer, steht rechts „Bestand übernehmen?“: Ein Klick auf „Ja, übernehmen“ kopiert die Dateien (der Bestand bleibt, wie er ist), legt ein Git-Repository an, setzt Name und E-Mail nur für dieses Repository (aus deinem Git-Profil, sonst trägst du sie im Kasten ein), legt .gitattributes für die Zeilenenden an, macht den ersten Commit und legt den leeren Arbeitsordner der Agenten an. Ein Projektordner, in dem schon etwas liegt, wird nie befüllt: Weicht er vom Bestand ab, fragt der Assistent, ob er schon das Projekt ist oder ob du einen anderen wählst.

### Was ist der Arbeitsordner der Agenten?
Ein eigener leerer Ordner neben dem Projektordner (Vorschlag: „<Projektordner>-Arbeit“). Darin legt die AMW die Arbeitsplätze der Agenten an. Er liegt nie im Bestand, nie im Projektordner und nie auf dem Systemlaufwerk.

### Was wird aus den Themen der Sichtung?
Die Themen, die der Agent beim Sichten mit dir bestätigt hat, legt die AMW beim Anlegen als Entwurf im Projekt an, mit Text und Fundstellen im Bestand. Freigeben tust du sie unter Projektweg › Themen.

### Gesamtlauf-Befehl, Versions- und CHANGELOG-Datei?
Ohne diese drei bleibt jede Auslieferung stehen. Wählst du „Aus dem Bestand“, schlägt die AMW sie rechts unter „Auslieferung“ vor – erkannt aus deinen Dateien (z. B. Godot aus tools/, Python-Tests mit unittest, VERSION oder project.godot, CHANGELOG.md) –; mit „Übernehmen“ gilt der Vorschlag. Gibt es VERSION oder CHANGELOG.md noch nicht, legt „Ja, übernehmen“ sie mit dem ersten Commit an. Fehlt einem Projekt mit Paketen später etwas davon, steht eine Frage in „Für dich“: Antwort A trägt den Vorschlag ein.

### Warum fragen die Agenten nie im eigenen Fenster?
Eine Auswahlfrage im Terminal hält die Sitzung an, und die AMW sieht sie nicht. Darum ist das Frage-Werkzeug von Claude Code in jedem Ordner gesperrt, den die AMW einrichtet (auch in schon eingerichteten – beim nächsten Start des Agenten). Fragen an dich kommen immer über „Für dich“.

### Live-Weg und Gesundheits-Check?
Unter „Live-Weg“ legst du fest, wer ausliefert (wie heute der Lead – oder die AMW selbst) und wann veröffentlicht wird (beim Meilenstein oder bei jeder Auslieferung). Optional kommt ein Live-Befehl dazu, der nach dem Tag live stellt, z. B. eine Seite hochlädt; leer heißt live: main mit Tag. Ebenfalls optional ist „Ansehen“: womit du den Live-Stand bei der Abnahme ansiehst – eine Adresse (https://…) oder ein Befehl, den die AMW im Projektordner startet (z. B. das Spiel); leer heißt kein Knopf „Ansehen“. Später änderst du es unter Einstellungen › Projekt. Unter „Nach dem Live“ steht der Gesundheits-Check – ein Befehl, der zeigt, ob das Projekt läuft (z. B. „Startet das Spiel?“) – und ob die AMW ein Paket bei rotem Check sofort zurücknimmt (Vorgabe: nein, erst entscheidet der Agent mit Frist). Die AMW schlägt die Werte aus deinen Dateien vor; mit „Übernehmen“ gilt ein Vorschlag. Mit „Probelauf“ läuft der Gesundheits-Check einmal im Projektordner (nie im Bestand) – als Lauf mit Fenster-Freigabe, er startet also erst, wenn der Bildschirm frei ist; das Ergebnis steht am Feld.

### Große Bilder im Bestand?
Bilder über 1,5 MB sieht der Agent verkleinert an. Dafür nutzt der Dienst die Bibliothek Pillow (Quelle: PyPI, Lizenz MIT-CMU/HPND), wenn sie im Python des Dienstes installiert ist. Fehlt sie, bleiben solche Bilder „nur aufgelistet“.

### Wo liegen die Claude-Code-Sitzungen?
Die Agenten arbeiten im Projektordner. Claude Code legt den Verlauf in deinem Benutzerordner unter .claude\projects ab, je Ordner. In der Workbench: Kachel › Gespräch.

### Dürfen die Agenten wie im anderen Projekt heißen?
Ja, CC1 darf es in jedem Projekt geben. Der Tab heißt dann „CC1 · Projektname“; jede Sitzung meldet sich nur in ihrem Projekt an.

### Projekt auf einen anderen Rechner?
amw sichern --projekt <name> schreibt das Projekt als eigene Datenbank samt Dokumenten (Anleitung „Mehrere Projekte“ in der Doku).
