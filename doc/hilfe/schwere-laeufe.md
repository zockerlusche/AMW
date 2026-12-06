# Schwere Läufe: Tests und Builds über die Warteschlange

Mehrere Projekte teilen sich einen PC. Starten Test-Suiten, Builds oder Bild-Läufe gleichzeitig, reicht der Arbeitsspeicher nicht und alle scheitern. Die AMW reiht solche Läufe deshalb in eine Warteschlange für den ganzen Rechner ein – von selbst, ohne dass ein Agent daran denken muss.

## Du brauchst
- Agenten-Ordner, die die AMW eingerichtet hat (`amw einrichten agenten-ordner <ordner>`).
- Den Schalter „Schwere Befehle über die Warteschlange“ unter Einstellungen › Dieser PC (ist ab Werk an).

## Schritte
1. **Ordner auf den neuen Stand bringen** Für jeden Agenten-Ordner einmal `amw einrichten agenten-ordner <ordner>` ausführen. Das ergänzt den Hook; laufende Sitzungen übernehmen ihn nach wenigen Sekunden.
2. **So läuft es dann** Startet ein Agent einen schweren Befehl direkt (zum Beispiel die ganze Test-Suite), wird der Befehl nicht ausgeführt. Der Agent bekommt stattdessen den fertigen Ersatz: `amw lauf ausfuehren --leicht --beschreibung "Test-Suite" -- <sein Befehl>`. Der wartet, bis der Rechner frei ist, läuft dann und gibt das Ergebnis zurück. Steht derselbe Befehl nur als Text in Anführungszeichen (etwa in einer Nachricht oder einer Commit-Beschreibung) oder in einem Heredoc, gilt das nicht – geprüft wird nur, was wirklich läuft; nach `cmd /c "…"`, `bash -c '…'`, `iex "…"`, `Start-Process … -ArgumentList "…"`, `start "" "…"` oder `& "…"` zählt der Inhalt als Befehl.
3. **Leicht oder schwer – immer angeben** `--leicht` für normales Bauen und Testen: läuft parallel (Einstellungen › Dieser PC › „Gleichzeitige leichte Läufe“) und wartet nie auf schwere Läufe. `--schwer` für KI, Grafikkarte, Fenster oder viel Speicher: läuft einzeln. Fehlt beides, lehnt die AMW den Lauf mit dieser Erklärung ab; ein Rezept bringt seine Art mit. Ein Agent rechnet nie zwei Läufe zugleich – beide im selben Ordner gingen schief.
   Ein leichter Lauf rechnet auch neben einem Gesamtlauf. Ein schwerer Lauf wartet, bis der Gesamtlauf zu Ende ist – außer er ist kurz (`--dauer` bis 10 Minuten, etwa die Bilder eines Pakets); ein solcher Lauf wird nach 20 Minuten beendet. Zwei Gesamtläufe rechnen nie zugleich.
   Ein Testlauf bekommt beim Start feste Kerne – höchstens die Hälfte der physischen, ein Gesamtlauf alle freien –, sodass alle Läufe zusammen nie mehr belegen, als der Rechner hat; `amw lauf zeige <nr>` nennt sie.
4. **Eigene Befehle ergänzen** Unter Einstellungen › Projekt › „Weitere schwere Befehle“ je Zeile einen Eintrag `Name = Muster` eintragen, zum Beispiel `Karten rechnen = karten\.py`.
5. **Bedarf nennen** Wer weiß, was ein Lauf braucht, gibt es an: `--braucht-gb 4` (Arbeitsspeicher), wahlweise `--braucht-vram-gb` (Grafikspeicher) und `--braucht-platte-gb` (freier Platz). Ohne Angabe nimmt die AMW, was gleiche Läufe desselben Agenten zuletzt wirklich gebraucht haben (gemessen, mit etwas Zuschlag) – beim ersten Mal die Speicher-Grenze des Projekts. Schätzen muss niemand.
6. **Nachsehen** Leitstand › Steuerung › „Rechner“ zeigt, wie viele Läufe laufen und warten und wann der Rechner voraussichtlich frei ist.

## Diese Werte trägst du ein
| Feld in der AMW | Woher |
|---|---|
| Schwere Befehle über die Warteschlange (Dieser PC) | an lassen; aus heißt: Agenten starten alles direkt |
| Vorrang der Projekte (Dieser PC) | je Projekt hoch, normal oder niedrig, Vorgabe normal |
| Aufrücken nach Wartezeit (Dieser PC) | nach so vielen Minuten Warten eine Stufe höher, Vorgabe 30, 0 = aus |
| Platz freihalten für Vorrang (Dieser PC) | an lassen; aus heißt: andere Läufe starten, auch wenn danach der Speicher für den Vorrang-Lauf fehlt |
| Arbeitsspeicher-Reserve (Dieser PC) | so viel bleibt für dich frei, Vorgabe 3 GB |
| Dauerhaft belegt anzeigen ab (Dieser PC) | ab so viel Arbeitsspeicher erscheint ein Programm außerhalb der Warteschlange in der Steuerung, Vorgabe 4 GB, 0 = aus |
| Weitere schwere Befehle (Projekt) | Name = Muster, ein Eintrag je Zeile; das Muster ist ein regulärer Ausdruck |

## Typische Fehler
- **Ein Agent startet Tests weiter direkt** – Sein Ordner hat den Hook noch nicht: `amw einrichten agenten-ordner <ordner>` ausführen.
- **Ein Lauf wartet lange** – In der Steuerung steht, warum: der Rechner ist belegt, es ist zu wenig Arbeitsspeicher frei oder ein Lauf davor wartet – dann steht dabei, wie viel Arbeitsspeicher er braucht und wie viel nutzbar ist. Der Mensch oder der Co-Entwickler kann einen Lauf vorziehen – in der Rechner-Kachel mit „Vorziehen“ oder mit `amw lauf vorziehen <nr>`; der Lauf steht dann ganz vorn, vor jeder Vorrang-Stufe. Ein Lead kann nur innerhalb seines Projekts vorziehen: vor die anderen Läufe des Projekts, nicht vor Läufe anderer Projekte. In der Liste steht deshalb „vom Entwickler vorgezogen“ oder „im Projekt vorgezogen“.
- **Ein Gesamtlauf zählt nicht für die Auslieferung** – Ein Lauf merkt sich beim Start den Stand des Ordners, in den sein Befehl mit `cd` wechselt, sonst den des Ordners, aus dem du ihn einreihst. Wechselt erst ein Skript den Ordner, sieht die AMW das nicht: Befehl mit `cd /d <Ordner> &&` beginnen oder aus dem Arbeitsbaum einreihen, den er prüft. Den gemerkten Stand zeigt die Zeile „# Stand …“ oben in der Ausgabe.
- **Ein Gesamtlauf hängt** – Ein Gesamtlauf hat keine feste Zeit. Jeder Testprozess meldet jeden Test; dauert ein Test länger, kommt spätestens alle 5 Minuten ein Lebenszeichen („lebt: …“). Bleibt es aus, wartet der Gesamtlauf noch 5 Minuten (Gnadenfrist). Beide Zeiten stellst du unter Einstellungen › Läufe ein (Lebenszeichen, Gnadenfrist; gelten für alle Läufe dieses PCs). Erst nach Lebenszeichen und Gnadenfrist ohne jede Zeile beendet er diesen einen Testprozess samt Browser, zeigt das Modul mit dem Test als rot („Kein Lebenszeichen“) und läuft mit den übrigen Modulen weiter. Ein langsamer Test, der sich meldet, läuft weiter. Eine feste Frist gibt es nur, wenn das Projekt sie einstellt (Projekt-Einstellung `gesamtlauf_frist_min`, Vorgabe 0 = keine); dann schreibt er vorher unter „Läuft gerade“, welcher Test zuletzt lief, und der Lead bekommt eine Meldung.
- **Ein Test ist rot** – Lass ihn einmal neu laufen, bevor du nachbesserst. Ist er dabei grün, war es ein Wackler: notieren, nicht umbauen. Der Gesamtlauf wiederholt rote Module selbst einmal und nennt sie unter „~~ wackelt“. Bei einem Headless-Paket wiederholt die AMW eine rote Abnahme ebenso einmal; grün dabei heißt angenommen, mit der Notiz „Wackler“.
- **„!! Baum während des Laufs geändert“** – Während des Gesamtlaufs hat sich im geprüften Ordner etwas geändert (ein neuer Commit oder geänderte Dateien, ohne `daten/`), zum Beispiel weil dort gebaut wurde. Der Lauf endet dann mit FAILED und gilt nicht als Beleg. Baue in einem anderen Ordner und starte den Lauf neu.
- **Ein einzelner kurzer Test wird abgewiesen** – Das Muster ist zu weit gefasst. Einzelne Test-Module bleiben frei; eigene Muster enger fassen.
- **„Muster ungültig“** – Das Muster ist kein gültiger regulärer Ausdruck, zum Beispiel fehlt eine Klammer.

- **Der Rechner ist frei, trotzdem startet nichts** – Ein Programm außerhalb der Warteschlange belegt den Arbeitsspeicher, zum Beispiel ein lokaler KI-Server oder eine virtuelle Maschine. In der Steuerung steht unter „Rechner“, welches Programm das ist, wie viel es belegt und seit wann. Beende es selbst, wenn du es nicht mehr brauchst – die AMW beendet nichts.

## Danach
- Als schwer gelten ab Werk: ganze Test-Suiten, Browser-Tests, Builds und der Abzug des Web-Zweigs.
- Über Läufe eines anderen Projekts sieht man nur, dass der Rechner belegt ist und bis wann – nie, was dort läuft.
- Jeder Rechner hat seine eigene Warteschlange.

## Häufige Fragen
### Wie bekommt ein Projekt Vorrang?
Unter Einstellungen › Dieser PC › „Vorrang der Projekte“ stellst du je Projekt hoch, normal oder niedrig ein. Wartende Läufe kommen dann in dieser Reihenfolge dran: zuerst, was du selbst vorgezogen hast, dann „hoch“, dann „normal“, dann „niedrig“ – innerhalb einer Stufe der Reihe nach. Ein Lauf, der schon läuft, wird nie abgebrochen. Der Wartegrund nennt den Vorrang; im Zeitstrahl „Rechner – heute“ sind Vorrang-Läufe mit ▲ markiert, in der Steuerung steht die Liste kurz. Die Einstellung gehört dem PC, nicht einem Projekt – Namen anderer Projekte siehst du nur am PC. Innerhalb derselben Stufe kommt danach die Rangfolge der Projekte (`amw pc einstellen projekt_rang=AMW,GlassWorld,LayerIT`, nur du; nicht genannte Projekte danach), erst dann die Ankunft.

### Kann ein Projekt schwere Läufe nur zu bestimmten Zeiten rechnen?
Ja: `amw projekt einstellen lauf_fenster=18:00-07:00` (du oder der Lead; Ortszeit, auch über Mitternacht; leer = jederzeit). Schwere Läufe dieses Projekts starten dann nur in diesem Fenster. Außerhalb steht beim Lauf „wartet auf das Zeitfenster ab 18:00“, und er hält niemanden auf – andere Läufe ziehen vorbei. Leichte Läufe und KI-Aufträge (die haben ihr eigenes KI-Fenster) sind nicht betroffen; ein Lauf, der schon läuft, wird nie abgebrochen. Grafikkarte und Bildschirm rechnet auf dem ganzen PC immer nur ein Lauf zur Zeit.

Damit nichts verhungert, rückt ein wartender Lauf je 30 Minuten Wartezeit eine Stufe höher (einstellbar, 0 = aus). Stehen zwei Läufe dadurch auf derselben Stufe, kommt zuerst der, dessen Projekt diese Stufe selbst hat – ein echtes „hoch“ vor einem aufgerückten. Wartet ein Lauf mit „hoch“, startet ein anderer nur, wenn danach noch genug Arbeitsspeicher für ihn frei bleibt. Wartet er trotzdem länger als 20 Minuten, bekommst du eine Meldung mit dem Grund – vorziehen kannst nur du. Passt ein Lauf nicht einmal bei leerer Schlange, hält er niemanden auf: Die anderen ziehen vorbei, bis außerhalb der Schlange genug Speicher frei wird. Dasselbe gilt für Grafikspeicher: Fehlt er, obwohl kein Lauf auf der Grafikkarte rechnet, ziehen Läufe mit Fenster vorbei, und der Lauf startet, sobald genug frei ist. Der Wartegrund nennt dann, wie viel die Karte hat, wie viel außerhalb der Schlange belegt ist und von welchen Programmen – Programme, die die AMW nicht selbst gestartet hat, schließt nur der Mensch. Wer weniger braucht, meldet den Lauf mit kleinerem `--braucht-vram-gb` oder ohne `--gpu` neu an; schon beim Einreihen steht ein Hinweis, wenn er so nie passt.

Öffnet ein Lauf, der ohne `--schirm` angemeldet ist, doch ein Fenster, merkt die AMW das: Ab dann gilt er als Lauf mit Fenster, sein Agent und der Lead erfahren es, und ist der Bildschirm belegt, wird der Agent gebeten, ihn zu beenden (die AMW beendet nichts selbst). Denselben Lauf nimmt die Schlange danach 7 Tage lang nur noch mit `--schirm` an – ebenso, wenn ein Lauf ohne `--schirm` bei belegtem Bildschirm von außen geschlossen wurde. Ohne Fenster starten (etwa mit `--headless`) gilt als anderer Lauf. Als Fenster zählt auch ein neues Konsolenfenster (etwa wenn ein Konsolenprogramm ohne eigene Konsole gestartet wird und Windows ihm eine öffnet) – solche Programme startest du unsichtbar, z. B. in PowerShell mit `Start-Process … -NoNewWindow` oder `-WindowStyle Hidden`. Die AMW sieht dabei nur, welches Programm ein Fenster hat, nie den Fenstertitel.

**Dauerlauf:** Ein Lauf, der lange läuft, kopflos und ohne KI, Grafikkarte oder Fenster (etwa eine Spielsimulation), meldest du mit `--dauerlauf --braucht-gb <GB>` an. Er läuft neben dem schweren Lauf, seine Grenze zählt in die Vormerkung (andere Läufe rechnen damit), und unter „Rechner“ steht, wie viel er gerade belegt. Belegt er mehr als seine Grenze oder wird der Arbeitsspeicher knapp, bittet die AMW seinen Agenten, ihn zu beenden, und sagt es dem Lead – beenden tut sie ihn nicht selbst.

### Wie lange darf ein eigener schwerer Lauf eines Agenten dauern?
Tagsüber höchstens so lange wie ein Kurztest (Projekt-Einstellung `kurztest_min`, Vorgabe 5 Minuten). Beim Anmelden steht die Frist da; an der Frist endet der Lauf, und was noch nicht fertig war, steht mit Namen in der Ausgabe. Länger nur mit `--nacht` – dann startet der Lauf erst nachts (im KI-Fenster, sonst 22–06 Uhr) – oder wenn du ihn vorziehst. Kurztest, Gesamtlauf und die Läufe der AMW selbst sind ausgenommen.

### Was passiert, wenn das Fenster des Agenten den wartenden Befehl beendet?
Nichts geht verloren. `amw lauf ausfuehren` merkt sich beim Einreihen Befehl, Ordner und Ergebnis-Datei. Ist der Lauf dran und der wartende Befehl im Fenster lebt nicht mehr, startet der Dienst genau diesen Befehl im selben Ordner und schreibt die Ausgabe in die Ergebnis-Datei; der Agent bekommt am Ende eine Meldung mit dem Rückgabewert. Läufe mit Fenster (Bildschirm) startet der Dienst nicht selbst.

### Was passiert mit Läufen, wenn der Rechner neu startet?
Die AMW erkennt beim nächsten Start, welche Läufe dabei abgebrochen wurden, gibt ihren Platz frei und sagt dem Agenten und dem Lead, wie weit sie waren – mit dem fertigen Befehl zum Neustart. Die bisherige Ausgabe bleibt erhalten. Einen Gesamtlauf startet die AMW einmal selbst neu, wenn der Ordner sauber auf demselben Stand steht; alles andere startet der Agent. Wartet eine Aufgabe auf einen abgebrochenen Lauf, bleibt sie wartend, bis ein Ersatz genannt ist. Programme beendet die AMW dabei nicht.

### Wann wird ausgeliefert?
In der nächsten Minute nach dem GRÜN. Der Weg: Kurztest auf genau dem Stand (`amw test kurz`), Prüfbitte, GRÜN des Leads – die Bündel-Runde der AMW läuft jede Minute und liefert das Paket selbst aus: auf main, Version, Tag, bei der AMW Dienst neu. Kein zweiter Testlauf: der grüne Kurztest auf dem Paket-Stand ist der Beleg; fehlt er, rechnet die AMW nur die Tests der Änderung. Werden mehrere Pakete in derselben Minute grün, gehen sie gemeinsam live (eine Version, ein Neustart). Lässt sich ein Paket nicht auf das aktuelle main setzen (Konflikt), bekommt sein Agent den Befund und setzt neu auf. Die Paket-Tests (`tests/test_a<Nummer>_…`) gehen beim Live-Gang aus dem Bestand – in Git bleiben sie. Ist die Abnahme-Kette an (`abnahme_kette=an`), wartet das Paket auf das Merge-OK des Merge-Dienstes. Laufen bei der AMW gerade p-Pakete, wartet das grüne Paket, bis sie fertig sind – solange startet die AMW keine neuen. Einmal je Nacht rechnet die AMW auf main alle Tests (Einstellung „Volltest nachts um“, `klick_nacht`, Vorgabe 02:00) und meldet rote Module. Ein Bündel von Hand startest nur du (`amw paket ausliefern-buendel --von Entwickler`); Agenten und Lead können es nicht.

### Wie geht ein dringender Fix live?
Wie jedes Paket: Kurztest, Prüfbitte, GRÜN – die AMW liefert es in der nächsten Minute aus. Ein Fix-OK braucht es dafür nicht mehr; `amw freigabe fix A<Nummer>` gibt es weiter, ändert am Weg aber nichts.

### Was passiert, wenn der Volltest rot ist?
Rechnet ein Bündel Tests (nur, wenn einem Paket der grüne Kurztest fehlt) und sind sie rot, teilt die AMW das Bündel in Hälften, bis das schuldige Paket feststeht. Die Hälften rechnen nur die Testmodule, die im Volltest rot waren – kein zweiter Volltest. Das schuldige Paket bleibt draußen, sein Bauer bekommt den Befund; der Rest geht live. Der Lead bekommt eine Übersicht („Bündel geteilt: A… raus, Rest live“) mit den Modulen. Ein Modul, das nur im ersten Durchgang rot war und bei der Wiederholung grün, zählt nicht als rot.

### Was passiert, wenn nach dem Live etwas kaputt ist?
Bei einem Projekt (nicht bei der AMW selbst) läuft nach jedem Live erst sein Live-Befehl, falls eingetragen (`live_befehl`, z. B. Seite hochladen – rot zählt wie ein roter Check), dann sein Gesundheits-Check (Projekt-Einstellung `gesundheit_befehl`, z. B. „Startet die App?“; ohne Check prüft die AMW nur, dass main auf der neuen Version steht). Ist er rot, bekommt der Agent jedes Pakets aus diesem Stand einen Auftrag mit Frist (`zurueck_frist_min`, Vorgabe 30 Minuten). Er entscheidet: reparieren – ein neues Paket auf demselben schnellen Weg – oder zurück und neu anpacken (`amw release entscheiden --aufgabe N --wahl reparieren|zurueck`). Entscheidet bis zur Frist niemand, nimmt die AMW das Paket per git revert als neue Version zurück; der Rest bleibt live. Mit `sofort_zurueck=an` geschieht das ohne Frist. Ist der Volltest der Nacht an (`nacht_volltest=an`) und rot, sucht die AMW über die Versions-Tags die erste rote Version (nur mit den roten Testmodulen) und geht für deren Pakete denselben Weg. Gelöscht wird nichts: Tags, Commits und der Zweig des Pakets bleiben. Die AMW selbst rollt nicht automatisch zurück – geht dort etwas kaputt, reparieren es Mensch, TL und Agenten.

### Rechnet der Gesamtlauf beim Bündel alle Klick-Tests?
Das Bündel der Nacht ja: es rechnet den Volltest mit allen Klick-Tests. Ein Fix rechnet nur die Tests seiner Änderung. Ein Bündel, das du von Hand startest, rechnet die schnellen Tests ganz und von den Klick-Tests (Tests im Browser) nur die, die die geänderten Bereiche der Pakete berühren. Welche das sind, sieht die AMW selbst: ein Modul der AMW über seinen Namen im Test, eine Seite der Workbench über die Seiten, die der Test besucht. Ändert ein Paket gemeinsame Bausteine der Seiten (Stil, Grundgerüst, Texte) oder die Testläufe selbst, laufen alle Klick-Tests. Welche nicht liefen, steht oben in der Ausgabe („Klick-Tests nur für geänderte Bereiche“). Nach einem roten Gesamtlauf und der Nachbesserung rechnet der nächste Lauf von den Klick-Tests nur die roten und die seit dem roten Stand geänderten Bereiche. Alle Klick-Tests laufen einmal in der Nacht; was dabei rot ist, bekommt der Lead am Morgen als eine Meldung.

### Was ist der Kurztest?
Der Test einer einzelnen Änderung: `amw test kurz --zweig <Zweig>` im Baum des Zweigs. Welche Testmodule laufen, wählt die AMW aus den geänderten Dateien (dazu immer die schnellen Wächter wie Sperrliste, Zeilenenden, Hilfe) – nicht der Agent. Tests im Browser (Klick-Tests) laufen dabei nie, auch nicht die eigenen des Pakets; sie rechnet der Test in der Nacht. Der Kurztest hat eine harte Grenze (Projekt-Einstellung `kurztest_min`, Vorgabe 5 Minuten): Immer laufen die Wächter, geänderte und neue Testmodule und die direkten Tests einer geänderten Datei (Tests, deren Name die Datei nennt, z. B. `test_kern` für `amw/kern.py`); die übrigen Tests, die ein geändertes Modul nur laden, kommen nach Dauer dazu, die schnellsten zuerst, solange die Zeit nach den gemessenen Laufzeiten reicht. Ist die Grenze erreicht, endet der Kurztest – das ist kein Fehler. Was nicht lief, steht mit Zahl in der ersten Zeile und mit Namen am Ende („Zeitgrenze … erreicht – … erst im Nachtlauf“); es läuft im nächtlichen Volltest, der alles rechnet. Ein Kurztest ist kein Gesamtlauf. Im Projekt AMW braucht jede Prüfbitte einen grünen Kurztest auf genau dem geprüften Stand.

### Wie lange läuft der Test in der Nacht?
Höchstens bis 06:00. Ab dann haben die Läufe des Tages Vorrang: Der Klick-Test der Nacht startet nicht mehr; steht er noch in der Warteschlange, startet er nicht; rechnet er noch, endet er um 06:00. Die Meldung am Morgen an den Lead sagt, wie weit er kam („… von … Modulen gerechnet“). Die Startzeit (`klick_nacht`) muss deshalb vor 06:00 liegen.

### Was passiert mit alten Paket-Tests?
Ein Paket-Test (`tests/test_a<Nummer>_….py`) ist Werkzeug zum Bauen. Ist sein Paket live und war er in drei Nachtläufen grün, löscht die AMW ihn mit dem Bündel der Nacht (eigener Commit „Paket-Tests gelöscht“, im Protokoll des Bündels mit Namen und Größe). In der Geschichte von Git bleibt er. Ein Paket-Test, den ein anderer Test oder die AMW selbst beim Namen nennt, bleibt. Was ein Paket-Test Wichtiges prüft, gehört vorher in den Test des Fachgebiets.

### Muss ein Agent die Warteschlange beobachten?
Nein. „ist dran“ und „läuft länger als erwartet“ wecken niemanden mehr – sie stehen nur in der Workbench. Wecken tut erst das Ergebnis. `amw lauf warte` schreibt den Grund nur, wenn er sich ändert. Läufe, die die AMW selbst ausführt und beendet (Gegenlesen, Planer, Negativprobe, Arbeiter, Bündel), schicken beim Start gar keine Meldung – nur ein Fehler am Ende wird gemeldet.

### Warum ist für einen laufenden Lauf Arbeitsspeicher vorgemerkt?
Ein Lauf braucht seinen Arbeitsspeicher oft erst nach und nach. Damit kein zweiter Lauf daneben startet, der ihm den Speicher wegnimmt, hält die Warteschlange seinen Bedarf frei. Hat er keinen Bedarf angegeben, gilt die Grenze seines Projekts – aber nur in den ersten 15 Minuten; danach zählt, was er wirklich belegt. Der Wartegrund nennt, für welchen Lauf wie viel vorgemerkt ist.

### Was passiert, wenn der Hook einmal nicht funktioniert?
Dann läuft der Befehl ganz normal – gesperrt wird bei einem Fehler nie. Der Fehler steht im Protokoll `%LOCALAPPDATA%\amw\hook-fehler.log` auf diesem PC; steht dort etwas, lohnt ein Blick, weil schwere Befehle dann wieder direkt starten.

### Was heißt „dauerhaft belegt“?
Ein Programm, das nicht über die Warteschlange läuft und seit mehr als 10 Minuten viel Arbeitsspeicher belegt. Die AMW liest dafür nur Name, Arbeitsspeicher und Startzeit der Prozesse – keine Befehlszeilen. Viele kleine Prozesse, etwa ein Browser, zählen nicht.

### Was tut die AMW, wenn die Festplatte voll wird?
Sie warnt: in der Steuerung unter „Rechner“ und mit einer Nachricht an Lead und dich, sobald auf einem Laufwerk mit der Datenbank oder einem Projektordner weniger als 15 % frei sind, und dringend unter 5 %. Unter Einstellungen › Dieser PC stehen die Laufwerke und die Aufräumvorschläge: alte Sicherungen mit Größe und Alter. Gelöscht wird nichts von selbst. Ist ein Archiv-Ordner eingetragen, verschiebst du alte Sicherungen mit einem Klick dorthin; jede Verschiebung steht in archiv-protokoll.txt.

Auch die Arbeitsordner der Claude-Sitzungen (%TEMP%\claude) misst die AMW – je Sitzung mit Agent und Projekt, unter Einstellungen › Dieser PC › „Claude-Ablagen“. Belegt eine Sitzung mehr als 10 GB, bekommen ihr Lead und du eine Meldung. Alte Arbeitskopien darin (Ordner mit .git, seit über einem Tag unverändert) stehen mit einem fertigen PowerShell-Befehl zum Entfernen da; die AMW führt ihn nie aus.

### Kann ich das für einen Rechner abschalten?
Ja: Einstellungen › Dieser PC › „Schwere Befehle über die Warteschlange“ ausschalten. Die Warteschlange selbst bleibt, nur das Abweisen entfällt.
