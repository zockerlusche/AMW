"""A2380 (Marcel W2555, B2959: „Ein Co-Dev ist ein Dev.“): der Co-Entwickler hat die Steuerrechte des Menschen – vorziehen (im
Projekt und über Projekte), Reihenfolge, Zuteilung, Pakete, Halt, herausnehmen. Gesperrt bleibt, was nur der Mensch darf: G12
(Löschen), Nur-Mensch-Einstellungen. Ein Agent ohne Co-Rolle bleibt gesperrt. Eine Stelle: rechte.steuert / rechte.lenkt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner

from amw import arbeitsliste, betrieb, dokumente, herausnehmen, kern, rechte
from tests.test_rechner_schlange import Grund


class CoSteuert(Grund):
    def setUp(self):
        super().setUp()
        self.eins = self.p["Eins"]
        kern.agent_neu(self.con, self.eins, "Co")                       # kein Lead – das Recht kommt allein aus der Co-Rolle
        kern.projekt_einstellen(self.con, self.eins, kern.ENTWICKLER, co_entwickler="Co")

    def test_eine_stelle(self):
        self.assertTrue(rechte.steuert(self.con, self.eins, kern.ENTWICKLER))
        self.assertTrue(rechte.steuert(self.con, self.eins, "Co"))
        self.assertFalse(rechte.steuert(self.con, self.eins, "Chef"))   # der Lead lenkt, steuert aber nicht wie der Mensch
        self.assertTrue(rechte.lenkt(self.con, self.eins, "Chef"))
        self.assertFalse(rechte.lenkt(self.con, self.eins, "A"))
        self.assertFalse(rechte.steuert(self.con, self.p["Zwei"], "Co"))  # Co nur in seinem Projekt

    def test_vorziehen_ueber_projekte(self):
        self.start("Zwei", "A")                                         # belegt die Spur
        fremd = self.start("Zwei", "B")
        eigen = self.start("Eins", "A")
        self.assertEqual(betrieb.lauf_vorziehen(self.con, self.eins, "Co", eigen), "ganz vorn in der Warteschlange")
        self.assertEqual(self.reihenfolge(), [eigen, fremd])
        with self.assertRaisesRegex(kern.AmwFehler, "vorziehen dürfen nur"):
            betrieb.lauf_vorziehen(self.con, self.eins, "B", eigen)

    def test_reihenfolge_und_dazwischen(self):
        a1 = kern.aufgabe_neu(self.con, self.eins, kern.ENTWICKLER, "eins", agent="A")
        a2 = kern.aufgabe_neu(self.con, self.eins, kern.ENTWICKLER, "zwei", agent="A")
        arbeitsliste.ordnen(self.con, self.eins, "Co", "A", [a2, a1], grund="Co ordnet")
        with self.assertRaisesRegex(kern.AmwFehler, "Listen ordnen"):
            arbeitsliste.ordnen(self.con, self.eins, "B", "A", [a1, a2], grund="B darf nicht")
        kern.aufgabe_status(self.con, self.eins, "A", a1, "laeuft")
        art, _ = arbeitsliste.dazwischen(self.con, self.eins, "Co", a2, "eilt")
        self.assertEqual(art, "ausgefuehrt")                            # selbst, keine Frage an den Menschen

    def test_zuteilung_fremde_aufgabe(self):
        aid = kern.aufgabe_neu(self.con, self.eins, kern.ENTWICKLER, "fremd", agent="A")
        kern.aufgabe_status(self.con, self.eins, "Co", aid, "wartet", wartet_auf="Co stellt zurück", auf="Monitor: Probe")
        with self.assertRaisesRegex(kern.AmwFehler, "gehört A"):
            kern.aufgabe_status(self.con, self.eins, "B", aid, "wartet", wartet_auf="B darf nicht", auf="Monitor: Probe")

    def test_halt_und_herausnehmen(self):
        sid = kern.halt(self.con, self.eins, "Co", "A", "Stopp vom Co")
        self.assertTrue(sid)
        kern.weiter(self.con, self.eins, "Co", "A")
        with self.assertRaisesRegex(kern.AmwFehler, "Halt dürfen nur"):
            kern.halt(self.con, self.eins, "B", "A", "nein")
        herausnehmen.pruefen(self.con, self.eins, "Co", "A", "zu_ende")       # ohne Grund – wie der Mensch
        with self.assertRaisesRegex(kern.AmwFehler, "nimmt der Mensch"):
            herausnehmen.pruefen(self.con, self.eins, "B", "A", "zu_ende", grund="nein")

    def test_gesperrt_bleibt_gesperrt(self):
        with self.assertRaisesRegex(kern.AmwFehler, "löschen darf nur der Entwickler"):
            dokumente.loeschen(self.con, self.eins, "Co", 1)
        with self.assertRaisesRegex(kern.AmwFehler, "Projekt-Einstellungen dürfen nur"):  # Einstellungen: nicht Teil der Steuerrechte
            kern.projekt_einstellen(self.con, self.eins, "Co", planer_tagesgrenze_usd="0")
        kern.projekt_einstellen(self.con, self.eins, kern.ENTWICKLER, co_entwickler="Chef")    # wie heute: der Lead ist der Co
        with self.assertRaisesRegex(kern.AmwFehler, "stellt nur der Mensch"):
            kern.projekt_einstellen(self.con, self.eins, "Chef", planer_tagesgrenze_usd="0")   # A3084: lockern (merge_blick seit A3021 gleich für alle)
