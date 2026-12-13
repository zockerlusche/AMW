"""A2926 (TH200 J1): Den Meilenstein-Status bestimmt EINE Sollwert-Funktion im zentralen Schreiber planung.bogen_status – aus
Plan-Ja (Start), Arbeitsgängen und Entscheidungen. Gespeichert werden geplant · aktiv · fertig · verworfen · zurueckgestellt;
„Entwurf“ und „wartet auf Abnahme“ sind nur Anzeige. Die Dienst-Runde amw/status_abgleich.py vergleicht Soll und gespeicherten
Wert, korrigiert über den zentralen Schreiber und protokolliert jede Abweichung (plan_ereignis bogen_status_abgleich)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import json

from amw import db, kern, planansicht, planung, status_abgleich
from tests.test_leitstand_daten import Grund


class Soll(Grund):
    def bid(self):
        return planung.bogen_neu(self.con, self.pid, "TL", "Kern", ziel="Z", abnahme="Vorführung")

    def soll(self, bid):
        return planung.bogen_soll(self.con, bid)[0]

    def test_ohne_plan_ja_geplant(self):
        bid = self.bid()
        self.assertEqual(planung.bogen_soll(self.con, bid), ("geplant", "kein Plan-Ja"))
        self.paket("noch nicht begonnen", bogen=bid)
        self.assertEqual(self.soll(bid), "geplant")

    def test_plan_ja_aktiv(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")                 # bogen starten = Plan-Ja
        self.assertEqual(self.soll(bid), "aktiv")

    def test_begonnener_arbeitsgang_aktiv(self):
        bid = self.bid()
        aid = self.paket("läuft schon", bogen=bid)
        self.setzen(aid, status="wartet", begonnen_utc=db.jetzt())                     # wartet auf Prüfung: begonnen zählt
        soll, grund = planung.bogen_soll(self.con, bid)
        self.assertEqual(soll, "aktiv")
        self.assertIn("begonnen", grund)

    def test_entscheidungen_gehen_vor(self):
        bid = self.bid()
        aid = self.paket("begonnen", bogen=bid)
        self.setzen(aid, status="laeuft", begonnen_utc=db.jetzt())
        planung.bogen_status(self.con, self.pid, "TL", bid, "zurueckgestellt")
        self.assertEqual(self.soll(bid), "zurueckgestellt")
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")                 # fortsetzen
        self.assertEqual(self.soll(bid), "aktiv")
        planung.bogen_status(self.con, self.pid, "TL", bid, "verworfen")
        self.assertEqual(self.soll(bid), "verworfen")

    def test_fertig_nur_mit_entscheidung_und_abnahme_zurueck(self):
        bid = self.bid()
        aid = self.paket("fertig", bogen=bid)
        self.setzen(aid, status="fertig", begonnen_utc=db.jetzt(), fertig_utc=db.jetzt(), beleg="abc1234")
        self.assertEqual(self.soll(bid), "aktiv")                                     # alle Arbeitsgänge fertig: noch keine Abnahme
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid, "fertig", erzwingen=True)
        self.assertEqual(self.soll(bid), "fertig")
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, bid, "Knopf fehlt")
        self.assertEqual(self.soll(bid), "aktiv")

    def test_parken_ist_zurueckgestellt(self):
        """KR28: das heutige Parken eines Meilensteins (A2731) ist die Entscheidung „zurückgestellt“ – keine zweite Quelle daneben."""
        from amw import parken
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")
        parken.bogen_parken(self.con, self.pid, "TL", bid, "bis nach M17")
        self.assertEqual(planung.bogen_soll(self.con, bid), ("zurueckgestellt", "geparkt: bis nach M17"))
        parken.bogen_parken(self.con, self.pid, "TL", bid, an=False)
        self.assertEqual(self.soll(bid), "aktiv")                                     # wieder aufgenommen: wie vorher
        parken.bogen_parken(self.con, self.pid, "TL", bid, "liegt")
        planung.bogen_status(self.con, self.pid, "TL", bid, "verworfen")
        self.assertEqual(self.soll(bid), "verworfen")                                 # verworfen geht dem Parken vor

    def test_gespeichert_nur_die_fuenf_werte(self):
        bid = self.bid()
        for anzeige in ("entwurf", "wartet_auf_abnahme", "laeuft"):
            with self.subTest(anzeige=anzeige), self.assertRaises(kern.AmwFehler):
                planung.bogen_status(self.con, self.pid, "TL", bid, anzeige)
        self.assertEqual(planung.STATUS, ("geplant", "aktiv", "fertig", "verworfen", "zurueckgestellt"))

    def test_schreiber_ohne_wert_schreibt_den_sollwert(self):
        bid = self.bid()
        aid = self.paket("begonnen", bogen=bid)
        self.setzen(aid, status="laeuft", begonnen_utc=db.jetzt())
        planung.bogen_status(self.con, self.pid, "AMW", bid, None, automatik=True)
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "aktiv")


class Abgleich(Grund):
    def bid(self, **kw):
        return planung.bogen_neu(self.con, self.pid, "TL", "Kern", ziel="Z", abnahme="Vorführung", **kw)

    def roh_status(self, bid, status):
        with db.schreiben(self.con):                                                  # an der Sollwert-Funktion vorbei
            self.con.execute("UPDATE bogen SET status = ? WHERE id = ?", (status, bid))

    def protokoll(self, bid):
        return [json.loads(t) for (t,) in self.con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = ? ORDER BY id",
                                                           (bid, status_abgleich.ART))]

    def test_abweichung_korrigiert_und_protokolliert(self):
        bid = self.bid()
        self.roh_status(bid, "aktiv")                                                  # ohne Plan-Ja, nichts begonnen
        self.assertEqual([(d["bogen"], d["alt"], d["soll"]) for d in status_abgleich.abweichungen(self.con)], [(bid, "aktiv", "geplant")])
        entscheidungen = self.con.execute("SELECT count(*) FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_status'", (bid,)).fetchone()[0]
        aus = status_abgleich.runde(self.con)
        self.assertEqual([(d["bogen"], d["alt"], d["soll"]) for d in aus], [(bid, "aktiv", "geplant")])
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "geplant")
        p, = self.protokoll(bid)
        self.assertEqual((p["alt"], p["soll"], p["grund"]), ("aktiv", "geplant", "kein Plan-Ja"))
        self.assertEqual(self.con.execute("SELECT von FROM plan_ereignis WHERE bogen_id = ? AND art = ?", (bid, status_abgleich.ART)).fetchone()[0],
                         "AMW")
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_status'", (bid,)).fetchone()[0],
                         entscheidungen)                                               # die Korrektur ist keine Entscheidung
        self.assertEqual(status_abgleich.runde(self.con), [])                          # zweite Runde: nichts mehr
        self.assertEqual(len(self.protokoll(bid)), 1)

    def test_ohne_abweichung_schreibt_nichts(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")
        vorher = self.con.total_changes
        self.assertEqual(status_abgleich.runde(self.con), [])
        self.assertEqual(self.con.total_changes, vorher)

    def test_korrektur_auf_fertig_ohne_neue_pruefung(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid, "fertig", erzwingen=True)   # Abnahme durch den Menschen
        self.paket("später dazugekommen", bogen=bid)                                    # offen – die Abnahme gilt trotzdem
        self.roh_status(bid, "aktiv")
        status_abgleich.runde(self.con)
        b = planung.bogen_zeile(self.con, self.pid, bid)
        self.assertEqual(b["status"], "fertig")
        self.assertTrue(b["fertig_utc"])

    def test_je_projekt_und_fehler_halten_die_runde_nicht_an(self):
        anderes = self.projekt("Anderes")
        a, b = self.bid(), planung.bogen_neu(self.con, anderes, "TL", "Fremd", ziel="Z", abnahme="V")
        self.roh_status(a, "aktiv")
        self.roh_status(b, "aktiv")
        self.assertEqual([d["bogen"] for d in status_abgleich.abweichungen(self.con, anderes)], [b])
        echt = planung.bogen_status

        def kaputt(con, pid, von, bid, status, **kw):
            if bid == a:
                raise kern.AmwFehler("Probe")
            return echt(con, pid, von, bid, status, **kw)
        from unittest import mock
        with mock.patch.object(planung, "bogen_status", kaputt):
            aus = status_abgleich.runde(self.con)
        self.assertEqual([(d["bogen"], bool(d.get("fehler"))) for d in aus], [(a, True), (b, False)])
        self.assertEqual(planung.bogen_zeile(self.con, anderes, b)["status"], "geplant")

    def zeilen(self, d):
        import logging
        with self.assertLogs("amw", level="INFO") as l:
            d.aufsicht()
            logging.getLogger("amw.probe").info("Ende der Runde")                      # eine stille Runde ist kein Fehler
        return [z for z in l.output if "Meilenstein-Status" in z]

    def test_dienst_aufsicht_meldet_nur(self):
        """P1957 (TL): erst nur protokollierend – die Aufsicht korrigiert nichts und meldet jede Abweichung nur einmal (neu oder
        anderer Sollwert), nicht jede Minute wieder. Einschalten (runde) macht später der Lead."""
        from amw import dienst
        bid = self.bid()
        self.roh_status(bid, "aktiv")
        d = dienst.Dienst(self.con)
        z = self.zeilen(d)
        self.assertEqual(len(z), 1, z)
        self.assertIn(f"M{planung.bogen_zeile(self.con, self.pid, bid)['nr']} aktiv → geplant", z[0])
        self.assertIn("nur gemeldet", z[0])
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "aktiv")      # nichts korrigiert
        self.assertEqual(self.protokoll(bid), [])
        self.assertEqual(self.zeilen(d), [])                                                    # zweite Runde: still
        aid = self.paket("begonnen", bogen=bid)
        self.setzen(aid, status="laeuft", begonnen_utc=db.jetzt())
        self.roh_status(bid, "geplant")                                                         # anderer Stand → wieder gemeldet
        z = self.zeilen(d)
        self.assertEqual(len(z), 1, z)
        self.assertIn("geplant → aktiv", z[0])

    def test_liste_nur_lesend(self):
        import contextlib
        import io
        import os
        bid = self.bid()
        self.roh_status(bid, "aktiv")
        self.con.close()
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            self.assertEqual(status_abgleich.main(["--db", os.environ["AMW_DB"]]), 0)
        self.assertIn("aktiv → geplant", aus.getvalue())
        self.assertIn("kein Plan-Ja", aus.getvalue())
        roh = io.BytesIO()                                                             # L8565: Konsole mit cp1252
        konsole = io.TextIOWrapper(roh, encoding="cp1252")
        with contextlib.redirect_stdout(konsole):
            self.assertEqual(status_abgleich.main(["--db", os.environ["AMW_DB"]]), 0)
        konsole.flush()
        self.assertIn("aktiv → geplant", roh.getvalue().decode("utf-8"))
        self.con = db.verbinde(os.environ["AMW_DB"])
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["status"], "aktiv")

    def test_runde_ruft_den_zentralen_schreiber(self):
        quelle = inspect.getsource(status_abgleich)
        self.assertIn("planung.bogen_status(", quelle)
        self.assertNotIn("UPDATE bogen", quelle)
        self.assertNotIn("CREATE ", quelle)
