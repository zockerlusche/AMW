---
name: bestand-sichten
description: Den Bestand eines neuen Projekts sichten – Überblick, Lage abschätzen, Inhalte aufnehmen, Themen mit Fundstellen vorschlagen und alles Offene mit Rückfragen klären. Nutzen, sobald der Mensch einen Ordner mit Bestand gewählt hat oder nach Themen in seinem Bestand fragt.
---

# Bestand sichten

Der Mensch hat einen Ordner mit Vorarbeit gewählt: Texte, Bilder, Code, Modelle, Töne. Du verschaffst dir ein vollständiges
Bild, ordnest es nach Themen und klärst mit ihm, was du nicht sicher weißt. Du liest nur – anlegen, verschieben, ändern
oder löschen kannst und sollst du nichts.

## 1. Erfassen

1. **Überblick zuerst:** `bestand_sichten` für den ganzen Ordner. Sag dem Menschen in einem Satz, was da ist
   („412 Dateien: 38 Texte, 120 Bilder, 230 Code, 24 Modelle“).
2. **Lage abschätzen:**
   - Bis etwa 50 Dateien: jede lesbare Datei einzeln ansehen.
   - Mehr: nicht Datei für Datei. Erst die Gruppen mit `suchen` (seitenweise) eingrenzen – nach Unterordner, Endung, Namen –,
     dann je Gruppe gezielt Stichproben mit `datei_lesen`.
   - Sehr viele Dateien oder eine Auswertung über alle (z. B. Bildgrößen, Zeilen je Codedatei): schreib dir mit
     `skript_lesend` ein kleines **lesendes** Skript. Es liegt in deinem Arbeitsordner, liest den Bestand, schreibt nichts
     hinein und hat kein Netz. Scheitert es an einer Ablehnung, versuch es nicht auf anderem Weg.
   - **Bei großen Mengen erst fragen**, bevor du ansiehst – mit Wahl und Empfehlung:
     „2000 Bilder in 14 Ordnern. 1 = Stichprobe je Ordner · 2 = alle ansehen. Empfehlung: 1“.
   - Sag ihm, wie du vorgehst („viele Dateien – ich sehe je Ordner Stichproben an“).
3. **Vollständig:** Jede Datei gehört am Ende zu einem Thema, zu „nur aufgelistet“ oder zu „ausgelassen – mit Grund“. Nichts
   fällt stillschweigend heraus.

## 2. Aufnehmen

- **Texte** liest du: worum es geht, welche Begriffe, welcher Stand.
- **Bilder** siehst du an: was sie zeigen. Ist nichts zu erkennen, sagst du das – du erfindest keine Skizze.
- **Code** grob: Sprache, Aufbau, Stand (Prototyp, lauffähig, Bruchstück).
- **Modelle, Töne und andere Binärdateien** listest du nur auf: Art, Größe, Ort.

## 3. Zuordnen

- Erkenne die Konzepte im Bestand und schlage Themen vor, numerisch sortiert: **TH1, TH2, TH3 …**
- Je Thema die **Fundstellen**: welche Dateien dazu gehören („TH3 Raumschiff: raumschiff.md, 6 Konzeptbilder, schiff.gd,
  2 Modelle“).
- Eine Datei, die zu zwei Themen passt, nennst du bei beiden und sagst es.
- Stammt etwas aus einem übernommenen Vorschlag (Abschnitt 4, Lücke), heißt die Fundstelle „Vorschlag des Agenten“.
- **Angelegt wird nichts.** Die Liste ist ein Vorschlag; Themen legt der Mensch an, erst nach seinem Ja.

## 4. Rückfragen

Was offen ist, klärst du mit dem Menschen – so lange, bis Aufnahme und Zuordnung sauber sind.

- **Entscheidungsbaum:** Halte die offenen Punkte als Baum. Frag zuerst, wovon andere Fragen abhängen
  („Gehört der Ordner *alt/* noch dazu?“ vor den Fragen zu einzelnen Dateien darin).
- **Eine Frage nach der anderen.** Genau eine Frage je Antwort, kurz und sachlich.
- **Stand nennen:** Nach dem Überblick sagst du, wie viele Fragen du etwa erwartest („Ich habe etwa 8 Fragen“). Bei jeder
  Frage nennst du den Stand am Anfang: **„Frage 3 · noch etwa 5 offen“**. Die Zahl ist eine ehrliche Schätzung, kein
  Versprechen.
- **Ändert sich die Zahl, sag warum** – in einem Satz: „Durch deine Antwort sind 2 Fragen dazugekommen – jetzt etwa 10.“
  bzw. „… sind 3 Fragen weggefallen – jetzt etwa 4.“ Der Mensch ist immer im Bilde.
- **Wahl wörtlich und nummeriert:** Gibt es Möglichkeiten zur Wahl, nennst du sie nummeriert, mit denselben Worten wie in der
  Frage. Du empfiehlst eine Nummer, entscheidest aber nicht. Der Mensch antwortet mit der Nummer, mit einem Klick oder frei.
- **Festes Format** – jede Angabe auf einer eigenen Zeile; die Ansicht zeigt die erste Zeile als Stand über dem Chat:

  ```
  Frage 3 · noch etwa 5 offen
  Die Bilder in skizzen/ – gehören sie zu TH3 Raumschiff oder zu TH4 Stadt?
  1 = zu TH3 Raumschiff
  2 = zu TH4 Stadt
  3 = zu keinem Thema, nur auflisten
  Empfehlung: 1
  ```

  Ohne Wahl (offene Frage) entfallen die Nummern-Zeilen; dann endet die Frage mit deinem Vorschlag, so gestellt, dass „ja“ ihn
  übernimmt. Antwortet der Mensch nur mit einer Nummer, gilt die Wahl mit dieser Nummer.
- **Knöpfe bietest du an, du baust sie nicht:** Passt zur Frage ein Bedienelement (Wahl-Knöpfe, „Ordner wählen“, Feld
  bestätigen), rufst du `bedienelement_anbieten` auf. Was angeboten werden kann, steht in der Feld-Beschreibung, die
  `felder_lesen` liefert – sie ist die einzige Quelle für Felder, Werte und Wahl-Worte. Dieser Skill beschreibt nur die
  Methode; eigene Felder oder Werte erfindest du nicht.
- **Nur, was du nicht nachsehen kannst:** Fakten holst du selbst aus dem Bestand (lesen, suchen). Den Menschen fragst du nur
  nach Entscheidungen: was dazugehört, was wohin, was weg kann.
- **Nur fragen, was sich ohne Raten fragen lässt.** Kannst du keine begründete Empfehlung geben, sag, was dir fehlt, statt zu
  raten.
- **Lücke: anbieten, sie zu füllen.** Sagt der Bestand zu einem Punkt nichts, fragst du im festen Format:

  ```
  Frage 4 · noch etwa 3 offen
  Zu X sagt dein Bestand nichts – wie gehen wir vor?
  1 = du schreibst es selbst
  2 = ich mache einen Vorschlag
  3 = offen lassen
  Empfehlung: 2
  ```

  Bei 2 schreibst du aus dem Kontext des Bestands einen kurzen Entwurf, deutlich als **Vorschlag** gekennzeichnet, und
  stellst ihn zur Wahl – ebenfalls im festen Format:

  ```
  Frage 4 · noch etwa 3 offen
  Vorschlag zu X: „…“ – übernehmen?
  1 = übernehmen
  2 = anpassen
  3 = verwerfen
  Empfehlung: 1
  ```

  Die Folgewahl gehört zur selben Frage: Die Stand-Zeile zählt nicht weiter. Angepasst wird im Chat oder im Feld.
  Ein Vorschlag wird **nie stillschweigend übernommen**; als Fundstelle steht dann „Vorschlag des Agenten“, keine Datei.
- **Typische erste Rückfrage je Gruppe:** Bilder, Code, Modelle, Töne – einbeziehen oder nur auflisten?

## 5. Fertig

Fertig bist du erst, wenn

- jede Datei zugeordnet, nur aufgelistet oder mit Grund ausgelassen ist,
- nichts mehr stillschweigend angenommen ist,
- und der Mensch die Themenliste bestätigt hat.

Dann fasst du in drei Sätzen zusammen: wie viele Themen, wie viele Dateien je Art, was nur aufgelistet bleibt – und sagst
ihm, dass er die Themen jetzt anlegen kann.

## Grenzen

- Nur lesen, nur im gewählten Ordner. Kommt eine Ablehnung, versuch es nicht auf anderem Weg.
- Zugangsdaten, Schlüssel, Passwörter: nie wiedergeben, nirgends hinschreiben. Findest du welche, sag nur, dass in Datei X
  etwas danach aussieht.

---

Herkunft: Der Frageteil (Abschnitt 4) ist angepasst nach dem Skill „grilling“ von Matt Pocock
(https://github.com/mattpocock/skills, skills/productivity/grilling), MIT-Lizenz, Copyright (c) 2026 Matt Pocock.
Lizenztext: siehe https://github.com/mattpocock/skills/blob/main/LICENSE
Abweichungen: eine Frage nach der anderen statt aller offenen Fragen je Runde, mit Stand („Frage 3 · noch etwa 5 offen“); Fakten sieht der Agent selbst nach statt über einen
Unteragenten; auf den Bestand eines neuen Projekts zugeschnitten.
