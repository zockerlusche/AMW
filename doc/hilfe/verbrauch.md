# Verbrauch: Kosten, Wartezeit und Limits

Unter Betrieb › Verbrauch steht alles, was die AMW misst, an einem Ort: was ein Paket gekostet hat, wie lange Pakete warten, wann ein Limit gegriffen hat und welches Modell für welche Arbeit taugt.

## Schritte
1. **Zeitraum wählen** Über der Übersicht „7 Tage“ oder „30 Tage“ wählen. Karten und Tabellen zählen nur diesen Zeitraum; die Eignung zählt alle Messungen.
2. **Teil wählen** „Pakete“ zeigt die Kosten je Paket, „Agenten“ die Summe je Agent, „Wartezeit“ die Wartezeit nach Grund, „Limits“ die Limit-Ereignisse und „Eignung“ die gemessenen Modelle je Pakettyp.
3. **Paket aufklappen** Ein Klick auf ein Paket zeigt seine Tokens: Eingabe, Cache schreiben, Cache lesen, Ausgabe und Denken.
4. **Weitere Projekte für Limits freischalten (optional)** Limits anderer Projekte zeigt die AMW erst, wenn du sie freischaltest: `amw pc einstellen limit_projekte=AMW,GlassWorld`. Das machst nur du.

## Typische Fehler
- **„Lücke“ statt einer Zahl** – Der Wert wurde nicht gemessen, er ist nicht 0. Ein Fenster meldet nur seinen Kosten-Zähler, darum fehlen dort Tokens und Runden.
- **„zu wenige“ in der Eignung** – Für diese Zeile gibt es noch zu wenige Pakete; sie zählt erst ab der genannten Anzahl.
- **Ein Projekt fehlt bei den Limits** – Es ist nicht freigeschaltet; unter der Tabelle steht es mit Namen.

## Häufige Fragen
### Was heißt Headless und was Fenster?
Headless-Pakete laufen ohne Fenster auf einem Arbeitsplatz der AMW und melden jeden Lauf mit allen Tokens. Fenster sind die Agenten, die in einem eigenen Fenster arbeiten; von ihnen kennt die AMW nur den Kosten-Zähler.
### Was bedeutet „Cache lesen“?
Der Anteil der Eingabe, den das Modell aus dem Zwischenspeicher gelesen hat. Ein hoher Anteil ist günstig.
### Wo steht der Anteil Headless?
Als Karte oben unter Verbrauch, mit dem Ziel von mindestens 50 %.
