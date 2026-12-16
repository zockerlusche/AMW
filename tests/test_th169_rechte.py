"""TH169 Rechte (Paket 2830): die Rechte-Regeln gegen die vorhandene Rechteprüfung (rechte.py, steuerung.py) per Test festgeschrieben –
ohne den gesperrten Code zu ändern.
R1 Rechte-Einstellungen: nie ein gewöhnlicher Agent, nie „--von Entwickler“ aus einer Agenten-Sitzung (Paket 1892).
R2 Interaktive Agenten startet nur der Mensch am PC – nicht online, nicht aus einer Sitzung, nicht der Co (B2897).
R3 Die AMW beendet nur eigene Prozesse: beenden trifft nur den Prozess der Sitzung dieses Agenten; ein Agent beendet keinen anderen (B2889).
R4 Der Co-Entwickler steuert wie der Mensch, hat aber nicht die Nur-Mensch-Rechte und nicht den Agentenstart (B2959).
R5 Themen gibt der Mensch frei – oder Co und Lead gemeinsam, wenn das Projekt es so eingestellt hat (B2913)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

from amw import cli, db, kern, rechte, steuerung, themen


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Spiel", angelegt_utc=db.jetzt())
        for k in ("TL", "CC1", "CC2", "CO"):
            kern.agent_neu(self.con, self.pid, k, rolle="lead" if k == "TL" else None)
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="CO")

    def cli(self, *args, sitzung=True):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus), \
                mock.patch.object(rechte, "aus_agenten_sitzung", return_value=sitzung):
            rc = cli.main([*args, "--projekt", "Spiel"])
        return rc, aus.getvalue()

    def wahl(self, k):
        return kern.projekt_wahl(self.con, self.pid, k)


class R1RechteEinstellungen(Grund):
    def test_kein_agent_und_kein_mensch_aus_einer_sitzung(self):
        vorher = self.wahl("sprachpruefung")
        for von, sitzung in (("CC1", False), ("CO", False), (kern.ENTWICKLER, True)):
            with self.subTest(von=von, sitzung=sitzung):
                rc, aus = self.cli("projekt", "einstellen", "sprachpruefung=aus", "--von", von, sitzung=sitzung)
                self.assertNotEqual(rc, 0, aus)
                self.assertEqual(self.wahl("sprachpruefung"), vorher)

    def test_der_mensch_im_eigenen_terminal(self):
        rc, aus = self.cli("projekt", "einstellen", "sprachpruefung=aus", "--von", kern.ENTWICKLER, sitzung=False)
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.wahl("sprachpruefung"), "aus")


class R2Agentenstart(Grund):
    def test_nur_der_mensch_im_terminal(self):
        with mock.patch.object(steuerung, "starten", side_effect=AssertionError("gestartet")):
            for von, sitzung in (("CC1", False), ("CO", False), ("TL", False), (kern.ENTWICKLER, True)):
                with self.subTest(von=von, sitzung=sitzung):
                    rc, aus = self.cli("agent", "starten", "CC2", "--von", von, sitzung=sitzung)
                    self.assertNotEqual(rc, 0, aus)
                    self.assertIn("nur der Mensch", aus)
        with mock.patch.object(steuerung, "starten", return_value="gestartet") as s:
            rc, _ = self.cli("agent", "starten", "CC2", "--von", kern.ENTWICKLER, sitzung=False)
        self.assertEqual((rc, s.call_count), (0, 1))

    def test_oberflaeche_nur_am_pc_nicht_online(self):
        self.assertIsNone(rechte.kanal_fehler("/api/agent/start", "seite"))
        self.assertTrue(rechte.kanal_fehler("/api/agent/start", "netz"))
        self.assertTrue(rechte.kanal_fehler("/api/agent/stop", "netz"))


class R3EigeneProzesse(Grund):
    def test_beenden_trifft_nur_den_prozess_der_sitzung(self):
        getroffen = []
        with mock.patch.object(steuerung, "_sitzung_mit_prozess", return_value=({"id": 999}, 4711)), \
                mock.patch.object(steuerung, "lebt", return_value=False):
            steuerung.beenden(self.con, self.pid, "CC1", beenden_mit=getroffen.append)
        self.assertEqual(getroffen, [4711])

    def test_ohne_eigene_sitzung_wird_nichts_beendet(self):
        getroffen = []
        with mock.patch.object(steuerung, "_sitzung_mit_prozess", return_value=(None, None)), self.assertRaises(kern.AmwFehler):
            steuerung.beenden(self.con, self.pid, "CC1", beenden_mit=getroffen.append)
        self.assertEqual(getroffen, [])

    def test_ein_agent_beendet_keinen_anderen(self):
        with mock.patch.object(steuerung, "beenden", side_effect=AssertionError("beendet")):
            rc, aus = self.cli("agent", "beenden", "CC2", "--von", "CC1", sitzung=True)
        self.assertNotEqual(rc, 0, aus)


class R4CoEntwickler(Grund):
    def test_steuert_wie_der_mensch(self):
        self.assertTrue(rechte.steuert(self.con, self.pid, "CO"))
        self.assertFalse(rechte.steuert(self.con, self.pid, "CC1"))

    def test_aber_keine_nur_mensch_rechte(self):
        self.assertFalse(rechte.ist_mensch("CO"))
        for k in sorted(rechte.NUR_MENSCH_WAHL):
            with self.subTest(k=k):
                self.assertTrue(rechte.nur_mensch_wahl("CO", k, "neu", "alt"))
                self.assertIsNone(rechte.nur_mensch_wahl(kern.ENTWICKLER, k, "neu", "alt"))


class R5Themen(Grund):
    def setUp(self):
        super().setUp()
        self.tid = themen.neu(self.con, self.pid, "TL", "Anmeldung", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", self.tid, "Wer die Seite öffnet, meldet sich an.")

    def status(self):
        return themen.status(self.con, themen.finden(self.con, self.pid, self.tid))["status"]

    def test_freigeben_nur_der_mensch(self):
        for von in ("TL", "CO", "CC1"):
            with self.subTest(von=von), self.assertRaises(kern.AmwFehler):
                themen.freigeben(self.con, self.pid, von, self.tid)
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.tid)
        self.assertEqual(self.status(), "frei")

    def test_co_und_lead_nur_gemeinsam_und_nur_wenn_eingestellt(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="")    # A3021: ohne Co gibt der Mensch frei
        with self.assertRaises(kern.AmwFehler):
            themen.ja_geben(self.con, self.pid, "CO", self.tid)
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="CO")  # mit Co: Co und Lead gemeinsam
        with self.assertRaises(kern.AmwFehler):                                # ein gewöhnlicher Agent gibt kein Ja
            themen.ja_geben(self.con, self.pid, "CC1", self.tid)
        themen.ja_geben(self.con, self.pid, "CO", self.tid)
        self.assertNotEqual(self.status(), "frei")                             # ein Ja allein genügt nicht
        themen.ja_geben(self.con, self.pid, "TL", self.tid)
        self.assertEqual(self.status(), "frei")


if __name__ == "__main__":
    unittest.main()
