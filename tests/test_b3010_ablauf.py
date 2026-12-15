"""A2462/A2467/A2527 (B3010): Takt der Runde, Teil-Prüfbitten, „wartet auf Bündel“ ohne Kandidat, ein hängender Ablauf, die Runde
ohne Auslieferung (Konflikt, Abnahme-Kette, p-Pakete) und Versions-Tags ohne Release-Eintrag. Geteilt aus
test_b3010_sofort_live (A3019, TL #50231: ein Modul blieb im Kurztest an der 5-min-Grenze); Vorlage dort (Grund)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import betrieb, buendel_auslieferung as ba, db, dienst, kern, pipe
from tests.test_b3010_sofort_live import Grund, SofortLiveGrund
from tests.test_buendel_zusammensetzen import T1


class Takt(unittest.TestCase):
    """A2465 Punkt 5: die Bündel-Runde jede Minute – eigener Takt, nicht im 10-min-Block (LUECKEN_S)."""

    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        for p in (mock.patch.dict(os.environ, {"LOCALAPPDATA": self.ordner.name}), mock.patch.object(pipe, "senden"),
                  mock.patch.object(pipe, "lebt", return_value=False)):
            p.start()
            self.addCleanup(p.stop)
        self.runden = mock.patch.object(ba, "runde", return_value=[])
        self.gerufen = self.runden.start()
        self.addCleanup(self.runden.stop)

    def test_jede_minute_unabhaengig_vom_luecken_block(self):
        d = dienst.Dienst(self.con)
        d.aufsicht()
        if d.buendel_faden:                                                                    # eigener Faden
            d.buendel_faden.join(30)
        self.assertEqual(self.gerufen.call_count, 1)
        d._luecken_zuletzt = time.time()                                                       # 10-min-Block nicht fällig
        d.aufsicht()
        if d.buendel_faden:                                                                    # eigener Faden
            d.buendel_faden.join(30)
        self.assertEqual(self.gerufen.call_count, 1)                                           # nach 30 s noch nicht
        d._buendel_zuletzt -= dienst.BUENDEL_S + 1
        d.aufsicht()
        if d.buendel_faden:                                                                    # eigener Faden
            d.buendel_faden.join(30)
        self.assertEqual(self.gerufen.call_count, 2)                                           # nach einer Minute wieder
        self.assertEqual(dienst.BUENDEL_S, 60)


class TeilPruefbitte(Grund):
    """A2465 (CCamwTL #41158): eine Prüfbitte mit --teil liefert nur einen Teil der Aufgabe. Kommt ihr Stand auf main, schließt Punkt 7 die
    Aufgabe NICHT ab (wie A2462 am 06.12., von seinem eigenen Punkt 7 ganz abgeschlossen) – das Paket ist aber auch kein Kandidat mehr
    (sonst stieße das Bündel wieder auf sich selbst), und der Lead erfährt einmal „Teil live“."""

    def bitte(self, a, zweig, kopf, teil):
        with mock.patch("amw.vorpruefung.anstossen"), mock.patch("amw.versionsnummer.pruefen"), \
                mock.patch("amw.betrieb.fremde_a_nummern", lambda *x: []):
            prid = betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", zweig, kopf, "Punkte", a, ohne_bild="nur Code", teil=teil)
        betrieb.pruefung_ergebnis(self.con, self.pid, "TL", prid, "gruen")
        return prid

    def geliefert(self, teil):
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Umbau", "CC1")
        kopf = self.commit(f"umbau-A{a}", {"lib/a.py": "A = 1\n"})
        self.bitte(a, f"umbau-A{a}", kopf, teil)
        self.hand(kopf, "1.2.4")
        self.runde()
        return a

    def test_teil_live_schliesst_nicht_ab_und_ist_kein_kandidat(self):
        a = self.geliefert(teil=True)
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")
        self.assertFalse(self.kandidat(a))
        self.assertTrue([k for k in self.an_lead() if f"A{a}" in k and "Teil" in k and "1.2.4" in k], self.an_lead())
        self.runde()
        self.assertEqual(len([k for k in self.an_lead() if f"A{a}" in k and "Teil" in k]), 1)   # einmal

    def test_ohne_teil_wie_bisher_fertig(self):
        a = self.geliefert(teil=False)
        self.assertEqual(self.aufgabe(a)["status"], "fertig")

    def test_teil_nur_mit_aufgabe_und_als_befehl(self):
        with self.assertRaises(kern.AmwFehler):
            betrieb.pruefbitte(self.con, self.pid, "CC1", "TL", "z", "a" * 40, teil=True)
        from amw import cli
        self.assertTrue(cli.parser().parse_args(["pruefung", "bitte", "--teil"]).teil)


class WartetAufBuendel(Grund):
    """CCamwTL #41245: A2460 (1.225.0) und A2458 (1.227.0) blieben nach dem Hand-Live offen – grün, Wartegrund stapel:buendel offen, aber
    nicht unter bz.kandidaten (z. B. ein p-Paket außerhalb der Merge-Reihe). Punkt 7 schließt auch sie ab."""

    def test_gruen_wartet_auf_buendel_ohne_kandidat_wird_fertig(self):
        from amw import arbeitspaket, wartegrund
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Kerne", "CC1")
        arbeitspaket.setzen(self.con, self.pid, "TL", a, art="p")                              # p-Paket, nie in merge_reihe
        kopf = self.commit(f"kerne-A{a}", {"lib/k.py": "K = 1\n"})
        self.pruefung(a, f"kerne-A{a}", kopf, T1)
        with db.schreiben(self.con):
            wartegrund.anlegen(self.con, self.pid, "AMW", a, ba.BUENDEL_GRUND)
        self.assertFalse(self.kandidat(a))
        self.hand(kopf, "1.2.4")
        self.runde()
        z = self.aufgabe(a)
        self.assertEqual(z["status"], "fertig")
        self.assertIn("1.2.4", z["zusammenfassung"])

    def test_ohne_wartegrund_und_ohne_kandidat_bleibt(self):
        from amw import arbeitspaket
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Kerne", "CC1")
        arbeitspaket.setzen(self.con, self.pid, "TL", a, art="p")
        kopf = self.commit(f"kerne-A{a}", {"lib/k.py": "K = 1\n"})
        self.pruefung(a, f"kerne-A{a}", kopf, T1)
        self.hand(kopf, "1.2.4")
        self.runde()
        self.assertNotEqual(self.aufgabe(a)["status"], "fertig")                               # nur, wer auf das Bündel wartet


class AblaufHaengt(Grund):
    """A2527 Punkt 16 (06.12. 11:07–12:41: ein Bündel-Ablauf hing nach seinem abgebrochenen Gesamtlauf, pulste weiter und sperrte jede
    Auslieferung im Projekt AMW 94 min): endet der Lauf als „abgebrochen“, beendet sich der Ablauf selbst (frei, Meldung an den Lead);
    ein Ablauf ohne Fortschritt > 15 min gibt das Projekt frei – der Prozess wird gemeldet, nicht beendet."""

    def setUp(self):
        super().setUp()
        self.an()

    def test_abgebrochener_lauf_beendet_den_ablauf(self):
        self.fenster("Brett", T1, {"lib/a.py": "A = 1\n"})                                    # ohne Kurztest: das Bündel rechnet
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung="Gesamtlauf Bündel 1.2.4 @x", status="abgebrochen",
                               angemeldet_utc=db.jetzt())
        self.runde()
        self.assertEqual(self.los(rechnen=lambda stand: (None, lid, None)), "abgebrochen")     # rc None ohne Grund: kein „rot“, kein Teilen
        self.assertIsNone(ba.ablauf_sperre(self.con, self.pid))
        self.assertNotIn("geteilt", [e.get("schritt") for e in self.ereignisse()])
        self.assertTrue([k for k in self.an_lead() if "abgebrochen" in k], self.an_lead())

    def sperre_alt(self, minuten):
        alt = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=alt, von="AMW", art=ba.ART,
                         text=json.dumps({"schritt": "zusammengesetzt"}))
            return db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=alt, von="AMW", art=ba.SPERRE,
                                text=json.dumps({"prozess": os.getpid(), "puls": db.jetzt()}))   # Prozess lebt, Herzschlag frisch

    def test_ohne_fortschritt_15_min_frei_und_gemeldet(self):
        self.sperre_alt(20)
        self.assertIsNone(ba.hindernis(self.con, self.pid))
        self.assertTrue([k for k in self.an_lead() if "ohne Fortschritt" in k and str(os.getpid()) in k], self.an_lead())
        self.assertIsNone(ba.hindernis(self.con, self.pid))
        self.assertEqual(len([k for k in self.an_lead() if "ohne Fortschritt" in k]), 1)      # einmal

    def test_mit_laufendem_gesamtlauf_kein_stillstand(self):
        self.sperre_alt(20)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung="Gesamtlauf Bündel 1.2.4 @x", status="laeuft",
                         angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        self.assertIn("Ablauf läuft", ba.hindernis(self.con, self.pid) or "")

    def test_kurz_still_bleibt_gesperrt(self):
        self.sperre_alt(5)
        self.assertIn("Ablauf läuft", ba.hindernis(self.con, self.pid) or "")


class SofortLiveRunde(SofortLiveGrund):
    """A2467 (B3010): die Runde stößt an oder hält – Konflikt mit main, Abnahme-Kette, laufende p-Pakete (aus SofortLive, A3019)."""

    def test_konflikt_mit_main_zurueck_an_den_agenten(self):
        a, _ = self.gruen("Brett", T1, {"lib/x.py": "def f():\n    return 2\n"})
        self.git("checkout", "-q", "main")
        self.schreiben({"lib/x.py": "def f():\n    return 9\n"})
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "main bewegt")
        self.runde()
        self.assertEqual(self.los(), "nichts")
        self.assertTrue([e for e in self.ereignisse(ba.BEFUND) if e.get("aufgabe") == a and e.get("art") == "konflikt"])
        self.assertEqual(self.runde(), [])                                                     # dieselben Pakete nicht immer wieder

    def test_wann_sagt_live(self):
        self.assertEqual(ba.wann(self.con, self.pid)["wann"], ba.LIVE)

    def test_abnahme_kette_an_erst_mit_merge_ok(self):
        """A2467 Punkt 11 (#41127): die Projekt-Wahl abnahme_kette (A1858 „Freigabe über alle“) bleibt – mit „an“ geht ein grünes Paket erst
        mit dem Merge-OK des Merge-Dienstes live (im Projekt AMW ist sie aus)."""
        with db.schreiben(self.con):
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0] or "{}")
            e.update({"abnahme_kette": "an", "merge_dienst": "TL"})
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.pid))
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        self.assertEqual(self.runde(), [])
        self.assertEqual(self.anstoesse(), [])
        self.merge_ereignis(a, f"fenster-A{a}")
        self.assertEqual(len(self.runde()), 1)
        self.assertEqual(self.anstoesse()[-1]["pakete"], [a])

    def test_p_pakete_laufen_kein_warten_keine_neuen_starts(self):
        """A2467 Punkt 13 (CCamwTL #41322): laufen p-Pakete, wartet die AMW nicht 30 min im Wartungsmodus – die Runde liefert nicht aus
        und versucht es in der nächsten Minute wieder; solange ein grünes Paket wartet, startet die AMW keine NEUEN p-Pakete, die
        laufenden enden normal. Nur im Projekt AMW (dort startet die Auslieferung den Dienst neu)."""
        from amw import waechter
        a, _ = self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        with mock.patch.object(ba, "ist_amw", return_value=True), mock.patch.object(waechter, "p_laufend", return_value=True):
            self.assertEqual(self.runde(), [])
        self.assertEqual(self.anstoesse(), [])
        lw = waechter.live_wartet()
        assert lw is not None
        self.assertEqual(lw["pakete"], [a])
        self.assertEqual(waechter.zustand()["wartung"], None)                                  # kein Wartungsmodus – kein Warten
        p = kern.aufgabe_neu(self.con, self.pid, "TL", "Neu", "CC1")
        from amw import arbeitspaket
        arbeitspaket.setzen(self.con, self.pid, "TL", p, art="p")
        r = waechter.pruefen(self.con, self.pid, p)
        self.assertFalse(r["ok"])
        self.assertIn("Grüne Pakete warten", r["grund"])                                       # kein neuer p-Start
        with mock.patch.object(ba, "ist_amw", return_value=True), mock.patch.object(waechter, "p_laufend", return_value=False):
            self.assertEqual(len(self.runde()), 1)                                             # nächste Minute: live
        self.assertIsNone(waechter.live_wartet())
        self.assertEqual((waechter.vor_auslieferung.__defaults__ or (None,))[0], 1800)         # von Hand: wie bisher

    def test_p_pakete_anderes_projekt_haelt_nicht_auf(self):
        from amw import waechter
        self.gruen("Brett", T1, {"lib/a.py": "A = 1\n"})
        with mock.patch.object(ba, "ist_amw", return_value=False), mock.patch.object(waechter, "p_laufend", return_value=True):
            self.assertEqual(len(self.runde()), 1)                                             # ohne Dienst-Neustart: nicht warten
        self.assertIsNone(waechter.live_wartet())


class ReleaseNachtragen(Grund):
    """A2527 Punkt 17: von Hand gelieferte Versionen (1.221.0–1.231.0) hatten keinen Release-Eintrag – „Versionen heute“ im Leitstand
    stimmte nicht. Die Runde trägt für einen Versions-Tag ohne Eintrag einen nach (Titel und Text aus dem CHANGELOG an dem Stand)."""

    def test_tag_ohne_eintrag_wird_nachgetragen(self):
        a, kopf = self.paket()
        self.hand(kopf, "1.2.4", dazu={"CHANGELOG.md": "# Änderungen\n\n## 1.2.4 – 06.12.2026 · Von Hand geliefert\n- Brett\n\n## 1.2.3 – 01.11.2026 · Alt\n- alt\n"})
        with db.schreiben(self.con):                                                           # die Kette trug die nächste ein
            db.einfuegen(self.con, "release", projekt_id=self.pid, art="version", version="1.2.5", zeit_utc=db.jetzt(), titel="1.2.5",
                         eingetragen_von="AMW")
        self.runde()
        r = self.con.execute("SELECT titel, text_oeffentlich, eingetragen_von FROM release WHERE projekt_id = ? AND art = 'version' AND version = '1.2.4'",
                             (self.pid,)).fetchone()
        self.assertIsNotNone(r)
        self.assertEqual((r["titel"], r["text_oeffentlich"], r["eingetragen_von"]), ("Von Hand geliefert", "- Brett", "AMW"))
        self.runde()
        self.assertEqual(self.con.execute("SELECT count(*) FROM release WHERE version = '1.2.4'").fetchone()[0], 1)   # einmal


if __name__ == "__main__":
    unittest.main()
