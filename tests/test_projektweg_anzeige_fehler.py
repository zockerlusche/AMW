"""A2893 (Marcel 12.12. 11:59 über TL #47097, Befunde Lead #47064): drei Anzeigefehler im Projektweg.
(1) Der Vermerk „nichts zu bauen“ verdeckt vorhandene Meilensteine nicht – gibt es Pakete zum Thema, zeigt die Konzeptzeile „in M…“.
(2) Verworfene Pakete und verworfene Meilensteine zählen in der Konzeptzeile nicht mit.
(3) Das Fenster eines Meilensteins nennt seine Themen aus den Themen seiner Pakete und TH… im Ziel (wie tore.py), nicht nur aus der
angenommenen Grobplan-Fassung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os

from amw import db, kern, planer, planung, projektweg_seite, themen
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

    def zustand(self):
        return planer.plan_zustand(self.con, self.pid, self.tid)

    def nichts(self):
        themen.nichts_zu_bauen(self.con, self.pid, kern.ENTWICKLER, f"TH{self.tid}", "Test: schon erledigt")


class NichtsVerdecktNicht(Grund):
    def test_vermerk_mit_meilenstein_zeigt_in_m(self):
        bid = self.meilenstein("Mit Paket")
        self.paket(bid)
        self.nichts()
        self.assertEqual(self.zustand(), {"art": "in", "ms": [self.nr(bid)]})

    def test_vermerk_ohne_pakete_bleibt_nichts(self):
        self.nichts()
        self.assertEqual(self.zustand()["art"], "nichts")


class VerworfeneZaehlenNicht(Grund):
    def test_verworfenes_paket_zaehlt_nicht(self):
        bid = self.meilenstein("Nur verworfen")
        self.paket(bid, status="verworfen")
        self.assertEqual(self.zustand()["art"], "offen")
        self.nichts()
        self.assertEqual(self.zustand()["art"], "nichts")

    def test_verworfener_meilenstein_zaehlt_nicht(self):
        weg = self.meilenstein("Verworfen", status="verworfen")
        self.paket(weg, status="fertig")
        da = self.meilenstein("Bleibt", status="fertig")
        self.paket(da, status="fertig")
        self.assertEqual(self.zustand(), {"art": "in", "ms": [self.nr(da)]})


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


class OhneMeilenstein(Grund):
    """P1886: hat ein Thema Pakete, aber keins in einem Meilenstein, steht statt des leeren „in“ der vorhandene Text pjw_ohne_ms."""

    def test_pakete_ohne_meilenstein(self):
        weg = self.meilenstein("Verworfen", status="verworfen")
        self.paket(weg, status="fertig")
        self.paket(None, status="fertig")
        self.assertEqual(self.zustand(), {"art": "in", "ms": []})

    def test_konzeptzeile_nennt_ohne_meilenstein(self):
        import json
        with open(os.path.join(WURZEL, "amw", "workbench", "skript", "08-wissen.js"), encoding="utf-8") as f:
            js = f.read()
        lage = js.split("function pwThemaLage(x) {", 1)[1].split("\n}", 1)[0]
        self.assertIn('x.plan.art === "in" && !(x.plan.ms || []).length ? t("pjw_ohne_ms")', lage)
        for spr, wort in (("de", "Ohne Meilenstein"), ("en", "Without milestone")):
            with open(os.path.join(WURZEL, "amw", "workbench", "texte", f"{spr}.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["pjw_ohne_ms"], wort)
