"""A2170 (Marcel W2494, TH157 F7): Lead-Aufgaben in der Verteilung – die AMW weckt den Lead mit genau einer Aufgabe (samt Befehl), die nächste
erst, wenn diese endet (Urteil, oder „gelesen, wartet auf Gesamtlauf“); ist der Gegenstand vorher weg (Prüfbitte ersetzt), kommt kein
Weckruf dafür. Nie im Halt oder in der Pause. Kritischer Pfad zuerst, dann Alter. Die Liste steht im Leitstand."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest

from amw import betrieb, db, kern, leadaufgaben, leitstand_daten, planung, verteilen
from tests.rundgang import Rundgang


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.m = planung.bogen_neu(self.con, self.pid, "TL", "Bauen", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", self.m, "aktiv")

    def bitte(self, titel, zeit, bogen=True, zweig=None):
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel=titel, bogen_id=self.m if bogen else None, agent="CC1") if bogen \
            else kern.aufgabe_neu(self.con, self.pid, "TL", titel, "CC1")
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=zweig or f"a{aid}", sha="abc1234def",
                                bauer="CC1", pruefer="TL", angefragt_utc=zeit)

    def auftraege(self):
        return [r["kurz"] for r in self.con.execute(
            "SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'TL' AND n.von = 'AMW' AND n.art = 'auftrag'"
            " AND n.kurz LIKE 'Lead-Aufgabe:%' ORDER BY n.id")]

    def runde(self):
        return verteilen.runde(self.con)                                  # der echte Weg: die Dienst-Runde


class LeadAufgaben(Grund):
    def text(self):
        return self.con.execute("SELECT text FROM nachricht WHERE kurz LIKE 'Lead-Aufgabe:%' ORDER BY id DESC").fetchone()[0]

    def test_nacheinander_je_eine(self):
        p1 = self.bitte("Eins", "2026-11-26T10:00:00Z")
        self.runde()
        p2 = self.bitte("Zwei", "2026-11-26T10:05:00Z")                   # kommt später: nicht im ersten Weckruf genannt
        self.runde()                                                       # der Lead bleibt still: keine zweite, solange P1 offen ist
        self.assertEqual(len(self.auftraege()), 1)
        self.assertIn(f"P{p1} prüfen", self.auftraege()[0])
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", p1, "gruen", "gut")
        self.runde()
        self.assertIn(f"P{p2} prüfen", self.auftraege()[-1])
        p3 = self.bitte("Drei", "2026-11-26T10:10:00Z")
        kern.posten(self.con, self.pid, "TL", "CC1", "antwort", f"P{p2} gelesen und gut – Grün mit dem Gesamtlauf")   # gelesen, wartet auf den Lauf
        self.runde()
        self.assertIn(f"P{p3} prüfen", self.auftraege()[-1])
        self.assertEqual(len(self.auftraege()), 3)
        self.assertIn(f"amw pruefung gruen|rot {p3}", self.text())

    def test_gleichzeitig_gebuendelt_in_einem_weckruf(self):
        """TH157 F7 (Lead #34920): 2 Prüfbitten und 1 Vorlage gleichzeitig → ein Weckruf mit der Liste; nichts kommt einzeln hinterher."""
        from unittest import mock
        from amw import abschlusslage
        p1 = self.bitte("Eins", "2026-11-26T10:00:00Z")
        p2 = self.bitte("Zwei", "2026-11-26T10:05:00Z")
        m2 = planung.bogen_neu(self.con, self.pid, "TL", "Fertig gebaut", ziel="Z", abnahme="Vorführung")   # bereit: alles fertig
        planung.bogen_status(self.con, self.pid, "TL", m2, "aktiv")
        a = planung.schritt_setzen(self.con, self.pid, "TL", titel="Erledigt", bogen_id=m2, agent="CC1")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234' WHERE id = ?", (a,))
            self.con.execute("UPDATE bogen SET nr = 14 WHERE id = ?", (m2,))   # Projektnummer ≠ interne Nummer
        with mock.patch.object(abschlusslage, "lage", lambda con, pid, b: "fehlt"), \
                mock.patch.object(abschlusslage, "ergebnis", lambda con, pid, b: {}):
            self.runde()
            self.assertEqual(len(self.auftraege()), 1)
            self.assertIn("Lead-Aufgabe: M14 ", self.auftraege()[0])          # Meilenstein vorn (kritischer Pfad), Projektnummer
            self.assertIn(f"außerdem offen: P{p1}, P{p2} (2)", self.text())
            self.assertIn("amw bogen pruefung-starten M14", self.text())
            self.assertIn(f"amw pruefung gruen|rot {p2}", self.text())            # je genannte ihr Befehl
            betrieb.pruefung_ergebnis(self.con, self.pid, "TL", p1, "gruen", "gut")
            self.runde()
            self.assertEqual(len(self.auftraege()), 1)                     # P2 und M14 sind genannt: kein zweiter Weckruf
            self.assertEqual([x["zugeteilt"] for x in leadaufgaben.fuer_seite(self.con, self.pid)], [True, True])
            betrieb.pruefung_ergebnis(self.con, self.pid, "TL", p2, "gruen", "gut")
            self.runde()
            self.assertEqual(len(self.auftraege()), 1)                     # M14 ist noch genannt und offen
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'fertig' WHERE id = ?", (m2,))   # M14 abgenommen: alles Genannte erledigt
        self.runde()
        self.assertEqual(len(self.auftraege()), 1)                         # Liste leer: kein Weckruf
        p4 = self.bitte("Vier", "2026-11-26T11:00:00Z")
        self.runde()
        self.assertEqual(len(self.auftraege()), 2)
        self.assertIn(f"P{p4} prüfen", self.auftraege()[-1])
        self.assertIn("Danach ist die Liste leer.", self.text())

    def test_ersetzt_kein_weckruf(self):
        p1 = self.bitte("Eins", "2026-11-26T10:00:00Z")
        p2 = self.bitte("Zwei", "2026-11-26T10:05:00Z")
        self.runde()
        aid2 = self.con.execute("SELECT aufgabe_id FROM pruefung WHERE id = ?", (p2,)).fetchone()[0]
        with db.schreiben(self.con):
            betrieb.pruefungen_veraltet(self.con, self.pid, aid2, "Paket fertig")   # A2169: P2 ist überholt
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", p1, "gruen", "gut")
        self.runde()
        self.assertEqual(len(self.auftraege()), 1)                         # für die ersetzte P2 kein Weckruf
        self.assertEqual(leadaufgaben.liste(self.con, self.pid), [])

    def test_kritischer_pfad_vor_alter_und_stapel_vor_einzel(self):
        alt = self.bitte("Alt ohne Meilenstein", "2026-11-26T08:00:00Z", bogen=False)
        einzel = self.bitte("Einzel", "2026-11-26T09:00:00Z")
        stapel = self.bitte("Im Stapel", "2026-11-26T09:30:00Z", zweig="buendel-1")
        self.assertEqual([x["schluessel"] for x in leadaufgaben.liste(self.con, self.pid)], [f"P{stapel}", f"P{einzel}", f"P{alt}"])

    def test_nie_im_halt_und_in_der_pause(self):
        self.bitte("Eins", "2026-11-26T10:00:00Z")
        from amw import pause
        pause.an(self.con, self.pid, "TL", grund="Test")
        self.runde()
        self.assertEqual(self.auftraege(), [])
        pause.aus(self.con, self.pid, "TL")
        self.runde()
        self.assertEqual(len(self.auftraege()), 1)

    def test_liste_im_leitstand(self):
        p1 = self.bitte("Eins", "2026-11-26T10:00:00Z")
        self.runde()
        la = leitstand_daten.daten(self.con, self.pid)["lead_aufgaben"]
        self.assertEqual([(x["schluessel"], x["zugeteilt"]) for x in la], [(f"P{p1}", True)])



class Meilensteine(Grund):
    """Lead #34649: Vorlage an Marcel je Lage der Abschlussprüfung, mit 1b (nicht erfüllt) und 1c (Tagesgrenze)."""

    def lage(self, wert, fehler=None):
        from unittest import mock
        from amw import abschlusslage
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel="Fertig", bogen_id=self.m, agent="CC1")   # bereit: Pakete, keins offen
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', beleg = 'abc1234' WHERE id = ?", (aid,))
        for p in (mock.patch.object(abschlusslage, "lage", lambda con, pid, b: wert),
                  mock.patch.object(abschlusslage, "ergebnis", lambda con, pid, b: {"fehler": fehler} if fehler else {})):
            p.start()
            self.addCleanup(p.stop)

    def schluessel(self):
        return [x["schluessel"] for x in leadaufgaben.liste(self.con, self.pid)]

    def test_fehlt_pruefung_starten(self):
        self.lage("fehlt")
        self.runde()
        self.assertIn("Abschlussprüfung starten", self.auftraege()[0])
        self.assertTrue(self.auftraege()[0].startswith("Lead-Aufgabe: M1 "))      # die Projektnummer (bogen.nr), nie die interne
        text = self.con.execute("SELECT text FROM nachricht WHERE kurz LIKE 'Lead-Aufgabe: M%' ORDER BY id DESC").fetchone()[0]
        self.assertIn("amw bogen pruefung-starten M1", text)

    def test_nicht_erfuellt_nacharbeit_und_bericht(self):
        self.lage("nicht_erfuellt")
        self.assertEqual(self.schluessel(), ["M1-nicht_erfuellt"])
        self.assertIn("Nacharbeit schneiden oder Ziel klären", leadaufgaben.liste(self.con, self.pid)[0]["titel"])

    def test_tagesgrenze_erst_mit_luft(self):
        from unittest import mock
        from amw import planer
        self.lage("fehler", fehler="Tagesgrenze 10 $ erreicht – Prüfer nicht gestartet")
        with mock.patch.object(planer, "tagesgrenze", return_value=10.0), mock.patch.object(planer, "heute_usd", return_value=12.0):
            self.assertEqual(self.schluessel(), [])                       # heute keine Luft: nicht fällig
        with mock.patch.object(planer, "tagesgrenze", return_value=10.0), mock.patch.object(planer, "heute_usd", return_value=0.0):
            self.assertEqual(self.schluessel(), ["M1-fehler"])
            self.assertIn("Tagesgrenze hat wieder Luft", leadaufgaben.liste(self.con, self.pid)[0]["titel"])

    def test_abnehmbar_ist_keine_lead_aufgabe(self):
        self.lage("abnehmbar")
        self.assertEqual(self.schluessel(), [])


if __name__ == "__main__":
    unittest.main()


class Seite(Rundgang):
    """Die Liste der Lead-Aufgaben im Leitstand – Lead und Marcel sehen sie; die zugeteilte vorn."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        m = planung.bogen_neu(self.con, self.pid, "TL", "Bauen", ziel="Z", abnahme="Vorführung")
        planung.bogen_status(self.con, self.pid, "TL", m, "aktiv")
        self.p = []
        self.aid = []
        for i, titel in enumerate(("Spielstand speichern", "Spielstand laden", "Menü", "Ton", "Grafik", "Steuerung", "Hilfe", "Abspann")):
            aid = planung.schritt_setzen(self.con, self.pid, "TL", titel=titel, bogen_id=m, agent="CC1")
            self.aid.append(aid)
            with db.schreiben(self.con):
                self.p.append(db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=f"a{aid}", sha="abc1234def",
                                           bauer="CC1", pruefer="TL", angefragt_utc=f"2026-11-26T10:0{i}:00Z"))
        leadaufgaben.zuteilen(self.con, self.pid)

    def test_liste_im_leitstand(self):
        self.oeffnen("start", "document.querySelector('.ls-lead .ls-zeile')")
        zeilen = "[...document.querySelectorAll('.ls-lead > .ls-liste .ls-zeile')]"
        self.assertEqual(self.tab.js(f"{zeilen}.map(z => z.dataset.ref)"), [f"P{n}" for n in self.p[:6]])   # höchstens 6 (Lead #34945)
        self.assertEqual(self.tab.js("document.querySelector('.ls-lead-mehr > summary').textContent"), "2 weitere ›")
        self.assertEqual(self.tab.js("document.querySelectorAll('.ls-lead-mehr .ls-zeile').length"), 2)
        # die Zeile ohne Zweig@Stand: „A… Titel · Bauer“, der Stand nur als Hinweis
        self.assertEqual(self.tab.js(f"{zeilen}[0].querySelector('.ls-titel').textContent"), f"A{self.aid[0]} Spielstand speichern · CC1")
        self.assertEqual(self.tab.js(f"{zeilen}[0].title"), f"a{self.aid[0]}@abc1234d")
        self.assertTrue(self.tab.js("document.querySelector('.ls-lead .ls-zeile').classList.contains('an')"))   # die zugeteilte vorn
        self.assertIn("beim Lead", self.tab.js("document.querySelector('.ls-lead .ls-zeile').innerText"))
        # vorne nur Nummern, die ein Mensch kennt – der Schlüssel des Planungs-Weckrufs ist intern (Bild mit Bestand, Lead #34857)
        self.assertEqual(self.tab.js("lsLeadRef({art: 'planung', schluessel: 'planung:bogen_fertig:50:1868=fertig'})"), "Planung")
        self.assertEqual(self.tab.js("lsLeadRef({art: 'meilenstein', schluessel: 'M50-fehlt'})"), "M50")

    def test_bilder(self):
        self.ueberall("start", "a2170-lead-aufgaben", bereit="document.querySelector('.ls-lead .ls-zeile') && !document.getElementById('ladeanzeige')",
                      tun="document.querySelector('.ls-lead').scrollIntoView({block: 'start'})", danach="true")
