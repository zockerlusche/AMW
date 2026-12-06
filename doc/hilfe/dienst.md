# Den Dienst im Blick behalten

Der Dienst der AMW arbeitet in mehreren Teilen nebeneinander: die Hauptschleife (Benachrichtigen, Aufsicht, Warteschlange), der Dateiaustausch, die Synchronisierung mit dem Online-Speicher und der KI-Arbeiter. Jeder Teil meldet sich nach jeder Runde. Ein Aufpasser sieht nach, ob alle sich melden.

## Schritte
1. **Ansehen** Unter Betrieb › Dienst steht je Teil, ob er läuft, wann seine letzte Runde war, wie lange sie gedauert hat, wie oft er neu gestartet wurde und sein letzter Fehler.
2. **Auf die Farbe achten** Grün: alles in Ordnung. Gelb: die letzte Runde hatte einen Fehler, der Teil ist länger still als erlaubt oder wurde in der letzten Stunde neu gestartet. Rot: der Teil steht – dann zeigt auch der Leitstand ein Band.
3. **Nichts tun müssen** Steht ein Teil länger still als erlaubt, startet die AMW ihn selbst neu und schickt dir einmal eine Nachricht. Die anderen Teile laufen dabei weiter.
4. **Nur bei der Hauptschleife eingreifen** Die Hauptschleife kann sich nicht selbst ersetzen. Steht sie, kommt eine Nachricht; dann den Dienst neu starten: `amw dienst neustart`.
5. **Tägliche Sicherung** Einmal am Tag ab 03:00 sichert der Dienst die Datenbank samt Dokumenten-Ablage in den Ordner *tagessicherungen* neben der Datenbank – nicht, solange ein schwerer Lauf oder ein Gesamtlauf läuft (dann danach). Die der letzten 7 Tage bleiben alle; von den älteren kommt je Kalenderwoche die neueste in den Archiv-Ordner (Einstellungen › Dieser PC) und bleibt dort 2 Monate, die übrigen löscht er. Dieselbe Regel gilt für die Sicherungen vor Änderungen neben der Datenbank. Fehlt der Archiv-Ordner oder ist er zu voll, verschiebt und löscht er nichts und schickt dir und dem Lead eine Nachricht. Betrieb › Sicherungen zeigt „zuletzt … · nächste … · 7 Tage behalten“.
6. **Aufräumen** Einmal am Tag räumt der Dienst Temporäres weg, das die AMW oder ein Agent angelegt hat: Arbeitskopien fertiger Pakete, alte losgelöste Versuche, alte Basis- und Stapel-Kopien, Laufausgaben älter 7 Tage, alte Landkarten und die Claude-Ordner beendeter Sitzungen. Nie angefasst wird, was in Gebrauch ist: der Zweig eines offenen Pakets, ein Ordner mit einem Lauf in den letzten 24 Stunden, der Arbeitsordner eines Agenten. Auf einem PC beginnt das erst nach der Freigabe; vorher bekommt der Lead die Liste. Ansehen: `amw rechner aufraeumen`; freigeben (Lead oder du): `amw rechner aufraeumen --freigeben`.
7. **Reste melden** Offene Einträge der AMW, deren Anlass seit über 24 Stunden erledigt ist – Prüfbitten, Wartegründe und Weckrufe zu fertigen oder verworfenen Paketen –, meldet der Dienst dem Lead gesammelt mit Art, Paket und Alter, jeden nur einmal. Sind alle genannten zu, schließt er die Meldung selbst.

## Diese Werte trägst du ein
| Teil | Erlaubte Stille |
|---|---|
| Hauptschleife | 3 Minuten |
| Dateiaustausch | 5 Minuten |
| Synchronisierung | 15 Minuten |
| KI-Arbeiter | 30 Minuten (er rechnet Aufträge in seiner Runde) |

## Typische Fehler
- **Alles rot, „Der Dienst meldet sich nicht mehr“** – Der Dienst läuft nicht oder hängt ganz. `amw dienst status` zeigt, ob er läuft; `amw dienst neustart` startet ihn neu.
- **Ein Teil bleibt gelb** – Seine letzte Runde hatte einen Fehler, etwa kein Netz für die Synchronisierung. Der Fehler steht in der Tabelle; oft löst er sich mit der nächsten Runde.
- **„aus“** – Der Teil ist in diesem Dienst nicht eingeschaltet, zum Beispiel die Synchronisierung ohne Online-Speicher.
