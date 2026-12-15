"""Leerlauf ohne Fehlalarm (Paket 2702, AMW #43531): Pakete, die nur noch auf den Menschen warten (offener Wartegrund F… an den
Entwickler oder „Entwickler“) oder einem Chat-Agenten gehören, zählen nicht als offen – wartet alles nur noch auf den Menschen, ist das
kein Leerlauf und keine Frage „neu starten“. stillstand.warum nennt offene Wartegründe mit Bezug und Besitzer."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import db, kern, stillstand, ueberwachung
from tests import test_leitstand_daten as daten_test
from tests.test_wartegrund import altfall_entwickler


class LeerlaufMensch(daten_test.Grund):
    def setUp(self):
        super().setUp()
        self.m = self.meilenstein("Bauen")

    def frage(self):
        return kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Welche Farbe?", [("A", "rot"), ("B", "blau")],
                              empfehlung="A", grund="rot passt", pruefen=False)

    def wartet(self, titel, agent, auf):
        aid = self.paket(titel, agent=agent, bogen=self.m)
        kern.aufgabe_status(self.con, self.pid, agent, aid, "wartet", auf=auf)
        return aid

    def offen(self):
        return [a["id"] for a in ueberwachung.leerlauf_lage(self.con, self.pid)["offen"]]

    def leerlauf_erkannt(self):
        return self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = 'leerlauf'").fetchone() is not None

    def test_nur_pakete_mit_frage_an_den_menschen_kein_leerlauf(self):
        f = self.frage()
        a = self.wartet("Farbe", "CC1", f"F{f}")
        b = self.paket("Abnahme", agent="CC2", bogen=self.m)                   # A2725: ein alter Grund „Entwickler“ (neu geht es nicht mehr)
        with db.schreiben(self.con):
            altfall_entwickler(self.con, self.pid, b, "CC2")
            self.con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (b,))
        self.assertEqual(self.offen(), [])
        self.assertEqual(ueberwachung.leerlauf(self.con, self.pid), [])
        self.assertFalse(self.leerlauf_erkannt())                             # die Uhr läuft gar nicht erst an
        self.assertIn(f"wartet auf F{f} (Entwickler)", stillstand.warum(self.con, self.pid, a))
        self.assertIn("wartet auf Entwickler (Entwickler)", stillstand.warum(self.con, self.pid, b))

    def test_paket_eines_chat_agenten_zaehlt_nicht(self):
        kern.agent_neu(self.con, self.pid, "CCTL2", arbeitsweise="chat")
        self.wartet("Bei TL", "CCTL2", "CC1")
        self.assertEqual(self.offen(), [])

    def test_anderes_offenes_paket_zaehlt_weiter(self):
        f = self.frage()
        self.wartet("Farbe", "CC1", f"F{f}")
        c = self.wartet("Lauf fehlt", "CC2", "CC1")
        self.assertEqual(self.offen(), [c])
        self.assertIn("wartet auf CC1 (CC1)", stillstand.warum(self.con, self.pid, c))

    def test_kette_hinter_chat_agent_zaehlt_nicht(self):
        """A3018: A wartet auf einen Chat-Agenten, B auf A, C auf B – keiner davon ist offen, alle stehen unter beim_menschen."""
        kern.agent_neu(self.con, self.pid, "CCTL2", arbeitsweise="chat")
        a = self.wartet("Bei TL", "CC1", "CCTL2")
        b = self.wartet("Nach A", "CC2", f"A{a}")
        c = self.wartet("Nach B", "CC1", f"A{b}")
        lage = ueberwachung.leerlauf_lage(self.con, self.pid)
        self.assertEqual(lage["offen"], [])
        self.assertEqual(set(lage["beim_menschen"]), {a, b, c})

    def test_kette_mit_weiterem_grund_bleibt_offen(self):
        """A3018: B wartet auf A (beim Chat-Agenten) und zusätzlich auf einen Nicht-Chat-Agenten – B bleibt offen, C dahinter auch."""
        kern.agent_neu(self.con, self.pid, "CCTL2", arbeitsweise="chat")
        a = self.wartet("Bei TL", "CC1", "CCTL2")
        b = self.wartet("Nach A und CC1", "CC2", f"A{a},CC1")
        c = self.wartet("Nach B", "CC1", f"A{b}")
        lage = ueberwachung.leerlauf_lage(self.con, self.pid)
        self.assertEqual(lage["beim_menschen"], [a])
        self.assertEqual([x["id"] for x in lage["offen"]], [b, c])

    def test_zyklus_ohne_menschen_endet_und_bleibt_offen(self):
        """A3018: zwei Pakete, die aufeinander warten, hängen die Kette nicht auf und bleiben offen."""
        d = self.paket("D", agent="CC1", bogen=self.m)
        e = self.wartet("E", "CC2", f"A{d}")
        kern.aufgabe_status(self.con, self.pid, "CC1", d, "wartet", auf=f"A{e}")
        lage = ueberwachung.leerlauf_lage(self.con, self.pid)
        self.assertEqual(lage["beim_menschen"], [])
        self.assertEqual([x["id"] for x in lage["offen"]], [d, e])

    def test_beantwortete_frage_zaehlt_wieder(self):
        f = self.frage()
        a = self.wartet("Farbe", "CC1", f"F{f}")
        kern.frage_antworten(self.con, self.pid, f, "option", "A", "workbench")
        with db.schreiben(self.con):                                           # der Bearbeiter hat noch nicht weitergemacht
            self.con.execute("UPDATE aufgabe SET status = 'wartet' WHERE id = ?", (a,))
        self.assertEqual(self.offen(), [a])
