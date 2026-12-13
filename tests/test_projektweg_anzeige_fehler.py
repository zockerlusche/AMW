"""A2893 (Marcel 12.12. 11:59 über TL #47097, Befunde Lead #47064): drei Anzeigefehler im Projektweg.
(1) Der Vermerk „nichts zu bauen“ verdeckt vorhandene Meilensteine nicht – gibt es Pakete zum Thema, zeigt die Konzeptzeile „in M…“.
(2) Verworfene Pakete und verworfene Meilensteine zählen in der Konzeptzeile nicht mit.
(3) Das Fenster eines Meilensteins nennt seine Themen aus den Themen seiner Pakete und TH… im Ziel (wie tore.py), nicht nur aus der
angenommenen Grobplan-Fassung.
A2950: (1) und (2) galten der Konzeptzeile „Plan zum Thema“ (planer.plan_zustand) – die gibt es mit dem Planer je Thema nicht mehr; es
bleibt (3)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os

from amw import db, kern, planung, projektweg_seite, themen
from tests.test_planer import Grund as PlanerGrund

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Grund(PlanerGrund):
    def setUp(self):
        super().setUp()
        planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Bestand")      # bestehendes Projekt (nicht der Grobplan-Weg A2030)
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)

    def meilenstein(self, titel, ziel=None, status="aktiv"):
        bid = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, titel, ziel=ziel)
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = ? WHERE id = ?", (status, bid))
        return bid

    def paket(self, bid, status="wartet", thema=True):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", f"Paket {bid} {status}", "CC1", "Interaktiv, Grund: Test")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET bogen_id = ?, status = ?, beleg = ? WHERE id = ?", (bid, status, "abc1234" if status in ("fertig", "verworfen") else None, aid))
        if thema:
            themen.verweise_setzen(self.con, self.pid, kern.ENTWICKLER, aid, [f"TH{self.tid}"])
        return aid

    def nr(self, bid):
        return self.con.execute("SELECT nr FROM bogen WHERE id = ?", (bid,)).fetchone()[0]


class ThemenImMeilensteinFenster(Grund):
    def test_themen_aus_paketen_und_ziel(self):
        bid = self.meilenstein("Aus Paket")
        self.paket(bid)
        ziel = self.meilenstein("Aus Ziel", ziel=f"Baut TH{self.tid} weiter")
        ohne = self.meilenstein("Ohne Thema")
        self.paket(ohne, thema=False)
        m = projektweg_seite.ms_themen(self.con, self.pid)
        self.assertEqual(m[bid], [self.tid])
        self.assertEqual(m[ziel], [self.tid])
        self.assertEqual(m.get(ohne, []), [])

    def test_seite_hat_die_themen_und_das_fenster_nutzt_sie(self):
        bid = self.meilenstein("Aus Paket")
        self.paket(bid)
        d = projektweg_seite.daten(self.con, self.pid)
        self.assertEqual(d["ms_themen"][bid], [self.tid])
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "08-wissen.js"), encoding="utf-8") as f:
            js = f.read()
        fenster = js.split('else if (w.art === "bogen")', 1)[1].split('else if (w.art === "lauf")', 1)[0]
        self.assertIn("d.ms_themen", fenster)

