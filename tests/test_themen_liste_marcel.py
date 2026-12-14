"""A2200 (Marcel 27.11. 06:09, TL #34957): Themen-Seite – Zähler „Wartet auf dich: n Themen“ und Liste zeigen dieselbe Menge (die
Zahl kommt aus der Liste darunter, auch online); jede Zeile trägt die Nummer (TH…), ein Satz sagt, was sich an der wartenden Fassung
gegenüber der Freigabe geändert hat, und ein wartender Plan zum Thema steht in der Zeile mit Weg („Grobplan M… wartet auf dich ›“)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import kern, planung, themen, workbench
from tests import mit_thema
from tests.rundgang import Rundgang


class Aenderung(unittest.TestCase):
    def test_erste_neue_zeile_und_weitere(self):
        alt = "Regel 1: a\nRegel 2: b\nRegel 3: c"
        neu = "Regel 1: a\nRegel 2: b, jetzt mit Grenze 95 %\nRegel 3: c\nRegel 4: neu"
        self.assertEqual(workbench._aenderung(alt, neu), {"art": "neu", "zeile": "Regel 2: b, jetzt mit Grenze 95 %", "mehr": 1})

    def test_nur_gestrichen(self):
        self.assertEqual(workbench._aenderung("a\nb\nc", "a\nc"), {"art": "weg", "zeile": "b", "mehr": 0})

    def test_gleich_und_lang(self):
        self.assertIsNone(workbench._aenderung("a\n\nb", "a\nb"))
        a = workbench._aenderung("", "x" * 300)
        self.assertIsNotNone(a)
        assert a is not None
        self.assertTrue(a["zeile"].endswith("…") and len(a["zeile"]) <= 111)


class Seite(Rundgang):
    LISTE = "document.querySelector('.th-liste .th-zeile')"
    DICH = "document.querySelector('#inhalt .tore-dich')"

    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        self.geaendert = themen.neu(self.con, self.pid, "TL", "Grob- und Feinplanung", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", self.geaendert, "Regel 1: Grobplan je Meilenstein.\nRegel 2: Feinplan je Paket.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.geaendert)
        themen.pflegen(self.con, self.pid, "CC1", self.geaendert,
                       "Regel 1: Grobplan je Meilenstein.\nRegel 2: Feinplan je Paket, mit Prüfer gegen das Konzept.")   # neue Fassung wartet
        self.neu = themen.neu(self.con, self.pid, "TL", "Neues Projekt anlegen", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", self.neu, "Ein Assistent führt durch das Anlegen.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.neu)
        b = mit_thema.bogen_neu(self.con, self.pid, "TL", "Assistent", ziel="Assistent zum Anlegen", abnahme="Vorführung")
        aid = planung.schritt_setzen(self.con, self.pid, "TL", titel="Assistent bauen", bogen_id=b, agent="CC1")
        themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.neu}"])            # echter Verweis: ein Paket zum Thema
        self.m = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (b,)).fetchone()[0]
        mit_thema.bogen_neu(self.con, self.pid, "TL", "Umbau", ziel=f"Umbau parallel zu TH{self.geaendert}", abnahme="Vorführung")   # nennt nur

    def zeile(self, tid):
        return f"document.querySelector('.th-zeile[data-th=\"{tid}\"]')"

    def test_zaehler_gleich_liste_nummer_aenderung_plan(self):
        self.groesse("pc")
        self.oeffnen("themen", self.LISTE + f" && {self.DICH}")
        dich = self.tab.js("[...document.querySelectorAll('.th-liste .th-zeile')].filter(z => z.querySelector('.th-status.dich')).length")
        self.assertEqual(dich, 1)
        self.assertIn("1 Thema", self.tab.js(f"{self.DICH}.innerText"))                      # dieselbe Menge wie in der Liste
        self.assertEqual(self.tab.js(f"{self.zeile(self.geaendert)}.querySelector('.th-nr').textContent"), f"TH{self.geaendert}")
        self.assertEqual(self.tab.js(f"{self.zeile(self.geaendert)}.querySelector('.th-aenderung').textContent"),
                         "Geändert: Regel 2: Feinplan je Paket, mit Prüfer gegen das Konzept.")
        plan = self.tab.js(f"{self.zeile(self.neu)}.querySelector('.th-plan')?.textContent")
        self.assertEqual(plan, f"Grobplan M{self.m} wartet auf dich ›")
        self.assertFalse(self.tab.js(f"!!{self.zeile(self.geaendert)}.querySelector('.th-plan')"))   # Lead P861: ein Textfund im Ziel zählt nicht
        self.tab.js(f"{self.zeile(self.neu)}.querySelector('.th-plan').click()")
        self.warten("zustand.sicht === 'planung' || zustand.sicht === 'projektweg'")        # der Weg zur Freigabe

    def test_zaehler_ohne_tore(self):
        """Online gibt es /api/tore nicht – die Zahl der Themen steht trotzdem, aus der Liste."""
        self.groesse("handy")
        self.oeffnen("themen", self.LISTE)
        self.tab.js("window.__holen = holen; holen = (w, ...r) => w === '/api/tore' ? Promise.reject(new Error('aus')) : window.__holen(w, ...r)")
        self.tab.js("zeige('themen', true)")
        self.warten(self.LISTE + f" && {self.DICH}")
        self.assertEqual(self.tab.js(f"{self.DICH}.innerText").strip(), "Wartet auf dich: 1 Thema")

    def test_bilder(self):
        self.ueberall("themen", "a2200-themen", bereit=self.LISTE + f" && {self.DICH} && !document.getElementById('ladeanzeige')")


if __name__ == "__main__":
    unittest.main()
