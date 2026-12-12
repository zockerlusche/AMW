"""Zahl am Menüpunkt „Projektweg“ und in jeder Schritt-Kopfzeile (Paket 2860, Marcel 12.12. 07:36/07:39 über TL #46750): gezählt wird jede
Entscheidung des Menschen, deren Knopf im Projektweg steht – aus derselben Quelle wie die Knöpfe. Ein Thema „wartet auf dich“ mit dem
Knopf Freigeben zählt, auch wenn das Projekt Themen von Co und Lead freigeben lässt (der Knopf steht trotzdem da). Was eine Frage ist,
zählt nur bei „Fragen“, nicht hier. Summe der Schritt-Kopfzeilen = Zahl am Menü."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import kern, projektweg_seite, themen, workbench
from tests.test_wege import Grund


class ProjektwegZahl(Grund):
    def setUp(self):
        super().setUp()
        kern.agent_neu(self.con, self.pid, "CC1")

    def start(self):
        return workbench.daten_start(self.con, self.pid)

    def thema(self, name):
        t = themen.neu(self.con, self.pid, "TL", name, pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", t, "Text")
        return t

    def test_thema_mit_knopf_zaehlt_auch_wenn_co_und_lead_freigeben(self):
        """Wie TH156/TH195 in der AMW (12.12.): „wartet auf dich“ mit Knopf, obwohl laut Einstellung Co und Lead freigeben."""
        t = self.thema("Anmeldung")
        with mock.patch("amw.projektweg._freigebende", return_value=["TL"]):
            zeile = next(x for x in projektweg_seite.daten(self.con, self.pid)["konzept"]["themen"] if x["id"] == t)
            self.assertEqual(zeile["status"], "dich")
            self.assertTrue(zeile["freigeben"])                               # der Knopf steht im Projektweg …
            d = self.start()
        self.assertEqual(d["zaehler"]["projektweg"], 1)                       # … also zählt die Entscheidung
        self.assertEqual(d["pw_dich"], {"konzept": 1})

    def test_frage_zaehlt_nur_bei_fragen(self):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Schlüssel eintragen", kern.ENTWICKLER)
        self.assertEqual(self.start()["zaehler"]["projektweg"], 1)
        kern.frage_neu(self.con, self.pid, "TL", "entwickler", "Welcher Schlüssel?", [("A", "alt"), ("B", "neu")], empfehlung="A",
                       grund="weil", pruefen=False, aufgabe_id=a)
        d = self.start()
        self.assertEqual(d["zaehler"]["projektweg"], 0)                       # jetzt ist es eine Frage: zählt bei „Fragen“
        self.assertGreaterEqual(d["zaehler"]["fragen"], 1)

    def test_summe_der_schritte_ist_die_menuezahl(self):
        self.thema("Eins")
        self.thema("Zwei")
        kern.aufgabe_neu(self.con, self.pid, "TL", "Eigene", kern.ENTWICKLER)
        d = self.start()
        self.assertEqual(sum(d["pw_dich"].values()), d["zaehler"]["projektweg"])
        self.assertEqual(d["zaehler"]["projektweg"], 3)


if __name__ == "__main__":
    unittest.main()


from tests.rundgang import Rundgang  # noqa: E402 – Seitenteil getrennt, damit die Datenprüfung oben schnell bleibt

MENUE = "[...document.querySelectorAll('nav a, nav button, .menue a, .menue button')].find(x => /Projektweg/.test(x.textContent))"


class Seite(Rundgang):
    """Menüpunkt mit Kreis und Zahl wie bei „Fragen“, jede Schritt-Kopfzeile mit „wartet auf dich (n)“ – auch zugeklappt."""
    def daten(self):
        super().daten()
        for name in ("Anmeldung", "Rechte"):
            t = themen.neu(self.con, self.pid, "TL", name, pfleger="CC1")
            themen.pflegen(self.con, self.pid, "CC1", t, f"{name}: so soll es sein.")
        kern.aufgabe_neu(self.con, self.pid, "TL", "Schlüssel eintragen", kern.ENTWICKLER)

    def test_menue_und_zugeklappte_schritte(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt[data-schritt=konzept]')")
        self.warten(f"({MENUE}) && /3/.test(({MENUE}).textContent)")
        kopf = self.tab.js("document.querySelector('.pjw-schritt[data-schritt=konzept]').textContent")
        self.assertIn("wartet auf dich (2)", kopf)
        self.assertIn("wartet auf dich (1)", self.tab.js("document.querySelector('.pjw-schritt[data-schritt=umsetzung]').textContent"))

    def test_rundgang(self):
        self.ueberall("projektweg", ort="a2860-projektweg-zahl", bereit="document.querySelector('.pjw-schritt[data-schritt=konzept]')",
                      tun="zustand.pwAuf = []; pwStand = null; void zeige('projektweg', true)",
                      danach="!document.querySelector('.pjw-ast.auf')")
