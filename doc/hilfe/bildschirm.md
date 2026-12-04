# Bildschirm für Agenten freigeben

Manche Läufe brauchen den Bildschirm: Sie öffnen ein Fenster, klicken und tippen selbst – etwa Proben im Programm oder Bildschirmfotos. Das geht nur, wenn du den Bildschirm freigibst. Bist du wieder da, schließt die AMW die Freigabe von selbst – woran sie das erkennt, stellst du ein.

## Du brauchst
- Die Workbench am PC – oder online als System-Admin. Schließen geht überall.
- Für das Erkennen einer Fernsitzung: das Programm, das nur während einer Verbindung läuft (Einstellungen › Dieser PC › „Programm für den Fernzugriff“, bei TeamViewer z. B. TeamViewer_Desktop.exe).

## Schritte
1. **Freigeben** Leitstand › Bildschirm für Agenten › „Für Agenten freigeben …“ – auf Wunsch mit Uhrzeit, bis wann.
2. **Verlängern oder kürzen (optional)** Ist der Bildschirm frei, ändert „Bis ändern“ in der Kachel nur die Uhrzeit: neue Uhrzeit eintragen und „Übernehmen“, oder „+1 Stunde“, „bis 22:00“, „ohne Ende“. Die Freigabe läuft weiter, im Verlauf steht die Änderung. Über die Befehlszeile: `amw schirm frei --bis 15:00` (ohne `--bis`: ohne Ende).
3. **Agenten arbeiten** Läufe mit Fenster starten nacheinander; in der Zeit am besten nichts am PC tun.
4. **Zurück am PC** Die Freigabe schließt von selbst – oder du beendest sie selbst: Leitstand › Bildschirm für Agenten › „Freigabe beenden“.
5. **Nur kurz da (optional)** Rechtsklick auf das AMW-Symbol im Infobereich der Taskleiste › „Ich bin kurz da“ › 15, 30 oder 60 Minuten: Der Bildschirm bleibt frei, deine Eingaben schließen ihn nicht. Laufende Läufe laufen weiter; neue Läufe mit Fenster starten erst, wenn der PC 2 Minuten ruht – so tippst du nie in ein Testfenster. „Bin wieder weg“ beendet es vorher.

## Diese Werte trägst du ein
| Auslöser | Wann die Freigabe von selbst schließt |
|---|---|
| Eingabe am PC (Tastatur, Maus) | bei Eingaben am PC, auch über eine Fernsitzung – eine einzelne Bewegung reicht nicht, erst eine zweite kurz danach |
| Neue Fernsitzung | sobald das eingetragene Programm startet |
| Eingabe in der Workbench am PC | bei jeder Eingabe in der Workbench am PC |
| Uhrzeit (immer) | zu der Uhrzeit, bis zu der du freigegeben hast |

## Typische Fehler
- **Die Freigabe geht zu, obwohl du nur kurz reinschauen wolltest** – Eingabe am PC oder Fernsitzung stehen auf an. Wenn du zwischendurch per Fernsitzung schauen oder die Maus bewegen willst, ohne die Agenten zu unterbrechen: diese Auslöser ausschalten.
- **Ein Agent bewegt die Maus, während du hinschaust** – Das passiert, wenn „Eingabe am PC“ aus ist: Die AMW merkt nicht, dass du da bist, und Läufe mit Fenster starten auch, während du arbeitest. Schließ die Freigabe dann bewusst selbst (Leitstand › Bildschirm für Agenten › „Freigabe beenden“).
- **Fernsitzung wird nicht erkannt** – Das Programm ist nicht eingetragen oder heißt anders.

## Danach
- Das Symbol im Infobereich: Punkt bernstein = frei für Agenten, blau = frei, aber du bist kurz da, grau = belegt; beim Drüberfahren steht der Zustand als Text. Linksklick öffnet die Workbench. Starten: `pythonw F:/amw/amw-tray.pyw`. Damit es nach jeder Anmeldung da ist, legst du selbst eine Verknüpfung darauf in den Autostart-Ordner (Windows-Taste + R, `shell:startup`) – die AMW ändert nichts an Windows-Einstellungen.
- Rechtsklick › „Mitschrift“: ein Fenster mit je einer Zeile pro Arbeitsschritt der AMW (Bündel, Läufe, Wecken, Verteilen, Prüfungen, Aufsicht) und den Ausgaben der Läufe, die gerade rechnen. Abschalten: Einstellungen › PC › „Mitschrift“.
- Die Auslöser schaltest du einzeln in Einstellungen › Dieser PC › „Bildschirm-Freigabe von selbst schließen“; neue Installationen haben alle drei an. Ist ein Auslöser aus, **beobachtet die AMW ihn gar nicht** – sie misst nichts und schreibt nichts darüber auf.
- Läuft ein Lauf mit Fenster nach dem Schließen weiter, erfährt es der Lead nach 5 Minuten.
- Online freigeben darf nur ein System-Admin, mit Rückfrage; die Uhrzeit, bis wann, ist freiwillig. Ohne Uhrzeit bleibt der Bildschirm frei, bis jemand ihn belegt oder ein eingeschalteter Auslöser greift. Im Verlauf steht, wer es war. Schließen darf online jeder.
