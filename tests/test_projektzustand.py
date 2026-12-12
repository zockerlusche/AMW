"""AMW-Karte ehrlich (Paket 2734, Marcel 09.12. 17:35): genau einer von vier Zuständen – arbeitet (Ziel nächste Version) · wartet auf
dich (n offene Fragen an den Menschen, nichts läuft) · fertig gebaut (alle Pakete fertig, Abnahme fehlt) · Ziel erreicht (alle Meilensteine
abgenommen, nichts aktiv, Pool leer; zurückgestellte gezählt). Beim Wechsel nach „Ziel erreicht“ EINMAL ein Push. Die Projekt-Statistik nimmt
nur vorhandene Werte – fehlt einer, fehlt die Zeile."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from unittest import mock

from amw import db, kern, leitstand_amw, projektzustand, push, veroeffentlichung
from tests import test_leitstand_daten as daten_test


class Zustand(daten_test.Grund):
    def setUp(self):
        super().setUp()
        self.b = self.projekt("Zweites")                                       # zweites Projekt: nichts davon zählt hier
        self.m = self.meilenstein("Bauen")

    def art(self, pid=None):
        return projektzustand.zustand(self.con, pid or self.pid)["art"]

    def abnehmen(self, bid):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER, art=veroeffentlichung.ABNAHME,
                         bogen_id=bid, text='{"text": "abgenommen"}')

    def frage(self, pid=None):
        return kern.frage_neu(self.con, pid or self.pid, "TL", "entwickler", "Welche Farbe?", [("A", "rot"), ("B", "blau")],
                              empfehlung="A", grund="rot passt", pruefen=False)

    def test_arbeitet(self):
        a = self.paket("Bauen", agent="CC1", bogen=self.m)
        self.setzen(a, status="laeuft")
        self.frage()                                                           # läuft etwas, zählt die Frage nicht als Zustand
        self.assertEqual(self.art(), "arbeitet")

    def test_wartet_auf_dich_nur_mit_offener_frage(self):
        a = self.paket("Bauen", agent="CC1", bogen=self.m)
        self.setzen(a, status="wartet")
        self.assertEqual(self.art(), "arbeitet")                               # ohne Frage: kein „wartet auf dich“
        self.frage()
        z = projektzustand.zustand(self.con, self.pid)
        self.assertEqual((z["art"], z["fragen"]), ("steht", 1))                 # A2856: neutral, ohne Fragen-Hinweis
        self.assertEqual(self.art(self.b), "arbeitet")                         # die Frage gehört nicht zum anderen Projekt

    def test_fertig_gebaut_wie_der_schritt_abschluss(self):
        a = self.paket("Bauen", agent="CC1", bogen=self.m)
        self.setzen(a, status="fertig", beleg="abc1234")
        from amw import abschlusslage
        with mock.patch.object(abschlusslage, "lage", return_value="abnehmbar"):
            self.assertEqual(self.art(), "fertig")                             # im Abschluss abnehmbar: wartet auf deine Abnahme
        with mock.patch.object(abschlusslage, "lage", return_value="fehler"), mock.patch.object(abschlusslage, "bei_mensch", return_value=False):
            self.assertNotEqual(self.art(), "fertig")                          # liegt beim Lead: nicht „wartet auf deine Abnahme“

    def test_ziel_erreicht_mit_zurueckgestellten(self):
        a, z = self.paket("Bauen", agent="CC1", bogen=self.m), self.paket("Später", agent="CC1")
        self.setzen(a, status="fertig", beleg="abc1234")
        self.setzen(z, status="wartet", einstufung="geparkt")
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'fertig', fertig_utc = ? WHERE id = ?", (db.jetzt(), self.m))
        r = projektzustand.zustand(self.con, self.pid)                         # Befund P1759: alter fertiger Meilenstein ohne Ereignis → erreicht
        self.assertEqual((r["art"], r["zurueckgestellt"]), ("erreicht", 1))
        p = self.paket("Neu im Pool", agent="CC1")
        self.setzen(p, status="wartet", einstufung="pool")
        self.assertNotEqual(self.art(), "erreicht")                            # Pool nicht leer: nicht erreicht

    def test_karte_traegt_den_zustand(self):
        self.assertIn(leitstand_amw.karte(self.con, self.pid)["zustand"]["art"], projektzustand.ARTEN)


class Push(Zustand):
    def erreichen(self):
        a = self.paket("Bauen", agent="CC1", bogen=self.m)
        self.setzen(a, status="fertig", beleg="abc1234")
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'fertig', fertig_utc = ? WHERE id = ?", (db.jetzt(), self.m))
        self.abnehmen(self.m)

    def test_einmal_beim_wechsel(self):
        gesendet = []
        with mock.patch.object(push, "laden", return_value={"an": True}), \
                mock.patch.object(push, "senden", side_effect=lambda cfg, titel, text, *a, **k: gesendet.append(titel) or {}), \
                mock.patch.object(push, "_link", return_value=""):
            projektzustand.push_runde(self.con)
            self.assertEqual(gesendet, [])
            self.erreichen()
            projektzustand.push_runde(self.con)
            projektzustand.push_runde(self.con)
        self.assertEqual(gesendet, ["Projekt Laden: Ziel erreicht"])


class Statistik(daten_test.Grund):
    def test_nur_vorhandene_werte(self):
        m = self.meilenstein("Bauen")
        a = self.paket("Bauen", agent="CC1", bogen=m)
        self.setzen(a, status="fertig", beleg="abc1234", begonnen_utc="2026-12-01T08:00:00Z", fertig_utc="2026-12-01T10:00:00Z")
        s = projektzustand.statistik(self.con, self.pid)
        werte = {k: v for g in s for k, v in g["zeilen"]}
        self.assertEqual(werte["pakete"], 1)
        self.assertEqual(werte["meilensteine"], 1)
        self.assertIn("laengstes_paket", werte)
        self.assertNotIn("kosten_gesamt", werte)                               # keine Kosten erfasst: keine Zeile, keine Schätzung
        self.assertNotIn("antwortzeit_min", werte)                             # keine beantwortete Frage
        self.assertTrue(all(g["zeilen"] for g in s))                           # leere Gruppen fallen weg
