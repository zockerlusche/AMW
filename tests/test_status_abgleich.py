"""A3009 (TH200 J1, Lead #49742): Die Dienst-Runde korrigiert den Meilenstein-Status – Dienst.aufsicht ruft status_abgleich.runde.

Ein Meilenstein mit abweichendem Status wird in einer Dienst-Runde auf den Sollwert gesetzt; jede Korrektur steht als
bogen_status_abgleich im Verlauf und als Log-Zeile mit Projekt, M, alt → soll und Grund. Ein Fehler an einem Meilenstein hält die
Runde nicht an (Warnung je Meilenstein). Der reine Meldeweg (status_abgleich.neue, Dienst._status_abweichung) ist weg (KR28)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import logging
from unittest import mock

from amw import dienst, kern, planung, status_abgleich
from tests.test_status_soll import Abgleich


class DienstRunde(Abgleich):
    def zeilen(self, d):
        with self.assertLogs("amw", level="INFO") as l:
            d.aufsicht()
            logging.getLogger("amw.probe").info("Ende der Runde")                      # eine stille Runde ist kein Fehler
        return [z for z in l.output if "Meilenstein-Status" in z]

    def test_runde_korrigiert_und_protokolliert(self):
        bid = self.bid()
        self.roh_status(bid, "aktiv")                                                  # ohne Plan-Ja, nichts begonnen → Soll geplant
        d = dienst.Dienst(self.con)
        z = self.zeilen(d)
        nr = planung.bogen_zeile(self.con, self.pid, bid)["nr"]
        self.assertEqual(len(z), 1, z)
        self.assertIn(f"Projekt {self.pid} M{nr} aktiv → geplant (kein Plan-Ja) – korrigiert", z[0])
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "geplant")
        p, = self.protokoll(bid)
        self.assertEqual((p["alt"], p["soll"], p["grund"]), ("aktiv", "geplant", "kein Plan-Ja"))
        self.assertEqual(self.zeilen(d), [])                                            # zweite Runde: nichts mehr
        self.assertEqual(len(self.protokoll(bid)), 1)

    def test_fehler_an_einem_meilenstein_haelt_die_runde_nicht_an(self):
        a, b = self.bid(), self.bid()
        self.roh_status(a, "aktiv")
        self.roh_status(b, "aktiv")
        echt = planung.bogen_status

        def kaputt(con, pid, von, bid, status, **kw):
            if bid == a:
                raise kern.AmwFehler("Probe")
            return echt(con, pid, von, bid, status, **kw)
        with mock.patch.object(planung, "bogen_status", kaputt), self.assertLogs("amw", level="INFO") as l:
            dienst.Dienst(self.con).aufsicht()
        zeilen = [(r.levelname, r.getMessage()) for r in l.records if "Meilenstein-Status" in r.getMessage()]
        na, nb = (planung.bogen_zeile(self.con, self.pid, x)["nr"] for x in (a, b))
        self.assertIn(("WARNING", f"Meilenstein-Status: Projekt {self.pid} M{na} aktiv → geplant – nicht korrigiert: Probe"), zeilen)
        self.assertTrue(any(lv == "INFO" and f"M{nb} aktiv → geplant" in m and "korrigiert" in m for lv, m in zeilen), zeilen)
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, a)["status"], "aktiv")
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, b)["status"], "geplant")

    def test_meldeweg_ist_weg(self):
        self.assertFalse(hasattr(status_abgleich, "neue"))
        quelle = inspect.getsource(dienst)
        self.assertNotIn("_status_abweichung", quelle)
        self.assertIn("status_abgleich.runde(self.con)", quelle)


class Historie(Abgleich):
    """A3047 (TH200 J2): jeder Wechsel des gespeicherten Status steht mit alt, neu, Auslöser und Uhrzeit im Verlauf
    (plan_ereignis bogen_status_wechsel); planung.status_historie liefert ihn zeitlich sortiert."""

    def wechsel(self, bid):
        return [(h["alt"], h["neu"], h["von"]) for h in planung.status_historie(self.con, bid)]

    def test_plan_ja_mit_name_und_uhrzeit(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")                 # Plan-Ja
        h, = planung.status_historie(self.con, bid)
        self.assertEqual((h["alt"], h["neu"], h["von"]), ("geplant", "aktiv", "TL"))
        self.assertTrue(h["zeit_utc"])

    def test_dienst_korrektur(self):
        bid = self.bid()
        self.roh_status(bid, "aktiv")                                                  # ohne Plan-Ja, nichts begonnen
        status_abgleich.runde(self.con)
        h, = planung.status_historie(self.con, bid)
        self.assertEqual((h["alt"], h["neu"], h["von"]), ("aktiv", "geplant", "AMW Dienst-Abgleich"))
        self.assertTrue(h["zeit_utc"])

    def test_entscheidungen_des_menschen_und_parken(self):
        from amw import parken, planansicht
        name = kern.entwickler_name(self.con, self.pid)
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")
        parken.bogen_parken(self.con, self.pid, "TL", bid, "bis nach M17")
        parken.bogen_parken(self.con, self.pid, "TL", bid, an=False)
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid, "fertig", erzwingen=True)   # Abnahme
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, bid, "Knopf fehlt")
        self.assertEqual(self.wechsel(bid), [("geplant", "aktiv", "TL"), ("aktiv", "zurueckgestellt", "TL"),
                                             ("zurueckgestellt", "aktiv", "TL"), ("aktiv", "fertig", name), ("fertig", "aktiv", name)])
        zeiten = [h["zeit_utc"] for h in planung.status_historie(self.con, bid)]
        self.assertTrue(all(zeiten))
        self.assertEqual(zeiten, sorted(zeiten))

    def test_unveraenderter_sollwert_ohne_eintrag(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")                 # nochmals aktiv: Sollwert gleich
        aid = self.paket("begonnen", bogen=bid)
        self.setzen(aid, status="laeuft")
        status_abgleich.runde(self.con)                                                 # nichts abzugleichen
        planung.bogen_soll_setzen(self.con, self.pid, bid)
        self.assertEqual(self.wechsel(bid), [("geplant", "aktiv", "TL")])

    def test_ohne_entscheidung_kein_eintrag(self):
        bid = self.bid()
        status_abgleich.runde(self.con)
        self.assertEqual(planung.status_historie(self.con, bid), [])


if __name__ == "__main__":
    import unittest
    unittest.main()
