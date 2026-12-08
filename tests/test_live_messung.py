"""A2587: Messung Zeit „fertig programmiert“ → „live“ je Paket, Ziel unter 15 min, Tagesmittel für den Leitstand."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import os
import tempfile
import unittest

from amw import db, kern, live_messung

# Mittag Ortszeit, damit Minuten-Abstände nie über eine Tagesgrenze laufen
T0 = datetime.datetime(2026, 12, 8, 12, 0).astimezone().astimezone(datetime.timezone.utc)
JETZT = T0 + datetime.timedelta(hours=6)
TAG = T0.astimezone().date().isoformat()


def z(minuten=0, tage=0):
    return (T0 + datetime.timedelta(days=tage, minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ")


class LiveMessung(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def paket(self, abgegeben=None, live=None, begonnen=None):
        """Paket: abgegeben = erste Prüfbitte (fertig programmiert), live = fertig_utc (ausgeliefert)."""
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel="P", agent="CC1", einstufung="aktiv",
                               status="fertig" if live else "laeuft", angelegt_utc=z(-120), angelegt_von="TL",
                               begonnen_utc=begonnen or z(-60), fertig_utc=live)
            if abgegeben:
                db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="z", sha="s" * 40, bauer="CC1",
                             pruefer="TL", angefragt_utc=abgegeben)
        return aid

    def messung(self, aid):
        m = live_messung.paket(self.con, self.pid, aid, JETZT)
        assert m is not None
        return m

    def test_dauer_je_paket_aus_abgabe_und_auslieferung(self):
        aid = self.paket(z(0), z(12))
        m = self.messung(aid)
        self.assertEqual(m["fertig_utc"], z(0))
        self.assertEqual(m["live_utc"], z(12))
        self.assertEqual(m["dauer_s"], 12 * 60)
        self.assertTrue(m["im_ziel"])
        self.assertFalse(m["offen"])

    def test_ueber_dem_ziel(self):
        aid = self.paket(z(0), z(15))
        m = self.messung(aid)
        self.assertEqual(live_messung.ZIEL_S, 15 * 60)
        self.assertFalse(m["im_ziel"])                    # Ziel ist UNTER 15 min

    def test_erfasste_zeitpunkte_gehen_der_naeherung_vor(self):
        aid = self.paket(z(0), z(40))
        live_messung.erfassen(self.con, self.pid, aid, "fertig", z(30))
        live_messung.erfassen(self.con, self.pid, aid, "live", z(35))
        live_messung.erfassen(self.con, self.pid, aid, "live", z(39))   # erster Zeitpunkt zählt
        m = self.messung(aid)
        self.assertEqual((m["fertig_utc"], m["live_utc"], m["dauer_s"]), (z(30), z(35), 300))
        self.assertEqual(m["quelle"], {"fertig": "erfasst", "live": "erfasst"})

    def test_erfassen_prueft(self):
        aid = self.paket(z(0))
        with self.assertRaises(kern.AmwFehler):
            live_messung.erfassen(self.con, self.pid, aid, "irgendwas")
        with self.assertRaises(kern.AmwFehler):
            live_messung.erfassen(self.con, self.pid, aid + 99, "live")

    def test_offen_laeuft_bis_jetzt_und_ohne_abgabe_keine_messung(self):
        offen = self.paket(z(0))
        m = self.messung(offen)
        self.assertTrue(m["offen"])
        self.assertIsNone(m["live_utc"])
        self.assertIsNone(m["dauer_s"])
        self.assertEqual(m["laeuft_s"], 6 * 3600)
        self.assertIsNone(live_messung.paket(self.con, self.pid, self.paket(), JETZT))
        self.assertIsNone(live_messung.paket(self.con, self.pid, 9999, JETZT))

    def test_leitstand_tagesmittel(self):
        self.paket(z(0), z(10))                           # 10 min
        self.paket(z(20), z(40))                          # 20 min
        self.paket(z(60), z(66))                          # 6 min
        self.paket(z(0, tage=-1), z(60, tage=-1))         # gestern – zählt nicht
        self.paket(z(100))                                # noch nicht live
        d = live_messung.leitstand(self.con, self.pid, tag=TAG, jetzt=JETZT)
        self.assertEqual(d["tag"], TAG)
        self.assertEqual(d["ziel_s"], 900)
        self.assertEqual(d["anzahl"], 3)
        self.assertEqual(d["mittel_s"], 12 * 60)
        self.assertEqual(d["median_s"], 10 * 60)
        self.assertEqual(d["im_ziel"], 2)
        self.assertEqual(d["ueber_ziel"], 1)
        self.assertTrue(d["mittel_im_ziel"])
        self.assertEqual([p["dauer_s"] for p in d["pakete"]], [600, 1200, 360])
        self.assertEqual(len(d["offen"]), 1)
        self.assertEqual(d["offen"][0]["laeuft_s"], 6 * 3600 - 100 * 60)

    def test_leitstand_ohne_daten(self):
        d = live_messung.leitstand(self.con, self.pid, tag=TAG, jetzt=JETZT)
        self.assertEqual(d["anzahl"], 0)
        self.assertIsNone(d["mittel_s"])
        self.assertIsNone(d["mittel_im_ziel"])
        self.assertEqual(d["pakete"], [])

    def test_leitstand_vorgabe_ist_heute(self):
        self.paket(z(0), z(5))
        d = live_messung.leitstand(self.con, self.pid, jetzt=JETZT)
        self.assertEqual(d["tag"], JETZT.astimezone().date().isoformat())

    def test_tage(self):
        self.paket(z(0), z(10))
        self.paket(z(0, tage=-1), z(30, tage=-1))
        t = live_messung.tage(self.con, self.pid, anzahl=3, jetzt=JETZT)
        self.assertEqual(len(t), 3)
        self.assertEqual([x["mittel_s"] for x in t], [None, 1800, 600])


if __name__ == "__main__":
    unittest.main()
