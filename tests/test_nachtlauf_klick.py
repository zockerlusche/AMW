"""A2360 Punkte 2 und 5: voller Klick-Test einmal je Nacht, rote Module morgens als EINE Meldung an den Lead; ein p-Paket, dessen
Abnahme erst rot und bei der Wiederholung (gleicher Stand, gleicher Befehl) grün ist, wird mit der Notiz „Wackler“ angenommen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, entscheidung, kern, nachtlauf, pruefung_c
from tests.test_testlauf import ohne_klick_umgebung

AUSGABE = """Gesamtlauf parallel: 3 Module auf 2 Prozesse
======================================================================
FAIL: test_knopf (test_betrieb_seite.Seite.test_knopf)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "x.py", line 3, in test_knopf
AssertionError: 'Starten' not found in 'STARTEN'

======================================================================
ERROR: test_a (test_wissen_seite.W.test_a)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "y.py", line 9, in test_a
TimeoutError: nach 32 s nicht erfüllt

=== Wiederholung – noch rot: test_betrieb_seite
----------------------------------------------------------------------
~~ wackelt: test_wissen_seite – im ersten Durchgang rot, bei der Wiederholung grün
Ran 9 tests in 1.0s

FAILED (failures=1)
"""


def zeit(h, m=0, tag=2):
    return datetime.datetime(2026, 12, tag, h, m).astimezone()


class Basis(unittest.TestCase):
    def setUp(self):
        ohne_klick_umgebung(self)                                    # A2379: nichts vom umgebenden Bündel-Lauf erben
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"buendel_ausliefern": "an", "platz_wurzel": self.ordner.name}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")

    def ereignis(self, **e):
        d = {"datum": "2026-12-01", "sha": "a" * 40, "lauf": 7, "rc": 1, "rot": [], "wackler": [], "fehler": None, "gemeldet": False}
        d.update(e)
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="AMW", art=nachtlauf.ART, text=json.dumps(d))

    def meldungen(self):
        return [r[0] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang x ON x.nachricht_id = n.id WHERE x.agent = 'TL'")]


class Nacht(Basis):
    def test_einmal_je_nacht_zwischen_nacht_und_morgen(self):
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(1, 59)))
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(2, 0)))
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(7, 0)))
        self.ereignis(datum=nachtlauf._nacht(zeit(2, 30)))
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3, 0)))               # schon gelaufen in dieser Nacht
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(2, 0, tag=3)))          # nächste Nacht

    def test_nur_mit_auslieferung_durch_die_amw_und_abschaltbar(self):
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, klick_nacht="aus")
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3)))
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, klick_nacht="04:30")
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3)))
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(4, 30)))
        with self.assertRaises(kern.AmwFehler):
            kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, klick_nacht="08:00")

    def test_rote_module_mit_fehlerzeile_nach_der_wiederholung(self):
        rot = nachtlauf.rote_module(AUSGABE)
        self.assertEqual(rot, [{"modul": "test_betrieb_seite", "zeile": "test_knopf: AssertionError: 'Starten' not found in 'STARTEN'"}])

    def test_morgens_eine_meldung_an_den_lead(self):
        self.ereignis(rot=[{"modul": "test_betrieb_seite", "zeile": "test_knopf: AssertionError: …"}], wackler=["test_wissen_seite"])
        self.assertIsNone(nachtlauf.melden(self.con, self.pid, zeit(6, 59)))
        kurz = nachtlauf.melden(self.con, self.pid, zeit(7, 0)) or ""
        self.assertIn("1 Modul rot", kurz)
        self.assertIsNone(nachtlauf.melden(self.con, self.pid, zeit(9, 0)))                # nur einmal
        self.assertEqual(len(self.meldungen()), 1)
        text = self.con.execute("SELECT text FROM nachricht ORDER BY id DESC").fetchone()[0]
        self.assertIn("test_betrieb_seite: test_knopf", text)
        self.assertIn("Wackelten", text)

    def test_gruen_kein_wort_laufend_kein_wort(self):
        self.ereignis(rc=0)
        self.assertIsNone(nachtlauf.melden(self.con, self.pid, zeit(8)))
        self.ereignis(rc=None)
        self.assertIsNone(nachtlauf.melden(self.con, self.pid, zeit(8)))
        self.assertEqual(self.meldungen(), [])

    def test_dienst_starb_im_lauf_meldet_lief_nicht(self):
        d = {"datum": "2026-12-01", "sha": None, "lauf": None, "rc": None, "rot": [], "wackler": [], "fehler": None, "gemeldet": False}
        for z in ("2026-12-02T01:30:00Z", "2026-12-02T05:30:00Z"):                       # 4,5 h und 30 min vor jetzt (06:00 UTC)
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=z, von="AMW", art=nachtlauf.ART, text=json.dumps(d))
        jetzt = datetime.datetime(2026, 12, 2, 6, 0, tzinfo=datetime.timezone.utc)
        with mock.patch.dict(nachtlauf._FADEN, {"faden": mock.Mock(is_alive=lambda: True)}):
            self.assertEqual(nachtlauf.liegen_geblieben(self.con, self.pid, jetzt), 0)   # Faden lebt: der Lauf rechnet noch
        self.assertEqual(nachtlauf.liegen_geblieben(self.con, self.pid, jetzt), 1)       # nur das alte
        ereignisse = nachtlauf._ereignisse(self.con, self.pid)
        self.assertEqual([e["fehler"] for e in ereignisse], ["abgebrochen (Dienst neu)", None])
        self.assertNotIn("zeit_utc", json.loads(self.con.execute("SELECT text FROM plan_ereignis WHERE id = ?",
                                                                 (ereignisse[0]["id"],)).fetchone()[0]))

    def test_nach_neustart_kommt_lief_nicht_an_den_lead(self):
        d = {"datum": "2026-12-01", "sha": None, "lauf": None, "rc": None, "rot": [], "wackler": [], "fehler": None, "gemeldet": False}
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc="2026-12-02T01:10:00Z", von="AMW", art=nachtlauf.ART,
                         text=json.dumps(d))
        with mock.patch.object(nachtlauf, "faellig", return_value=False):
            zeilen = nachtlauf.runde(self.con, None, datetime.datetime(2026, 12, 2, 7, 5, tzinfo=datetime.timezone.utc))
        self.assertEqual(zeilen, ["Klick-Test der Nacht lief nicht"])
        self.assertEqual(self.meldungen(), ["Klick-Test der Nacht lief nicht"])

    def test_rechnen_im_eigenen_arbeitsbaum_mit_allen_klick_tests(self):
        aufrufe = []
        with mock.patch.object(nachtlauf.kern, "projekt_ordner", return_value=self.ordner.name), \
                mock.patch("amw.buendel.baum_auf"), mock.patch("amw.buendel._git", return_value=(0, "b" * 40)), \
                mock.patch("amw.buendel.gesamtlauf_rechnen", side_effect=lambda *a, **k: aufrufe.append((a, k)) or (0, 11, None)):
            e = nachtlauf.rechnen(self.con, self.pid, zeit(2, 5))
        (a, k), = aufrufe
        self.assertEqual((a[2], a[3], k["klick_basis"]), (os.path.join(self.ordner.name, "nachtlauf"), "b" * 40, None))
        self.assertEqual((e["rc"], e["lauf"], e["rot"]), (0, 11, []))
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3)))


class Neustart(Basis):
    """A2391 (L5374, B2969 Punkt 3): ein abgebrochener Nachtlauf startet in derselben Nacht einmal neu, solange es vor MORGEN ist."""

    def abgebrochen(self, **e):
        self.ereignis(**dict({"datum": nachtlauf._nacht(zeit(2, 30)), "sha": "a" * 40, "lauf": None, "rc": None}, **e))

    def rechnen(self, jetzt, rc: "int | None" = 0, lid=12):
        with mock.patch.object(nachtlauf.kern, "projekt_ordner", return_value=self.ordner.name), \
                mock.patch("amw.buendel.baum_auf"), mock.patch("amw.buendel._git", return_value=(0, "c" * 40)), \
                mock.patch("amw.buendel.gesamtlauf_rechnen", return_value=(rc, lid, None)):
            return nachtlauf.rechnen(self.con, self.pid, jetzt)

    def lauf(self, status, sha="a" * 40):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="TL", beschreibung=nachtlauf.titel(sha), status=status,
                                angemeldet_utc=db.jetzt())

    def test_faden_weg_ohne_rc_gibt_einen_zweiten_versuch(self):
        self.abgebrochen()
        with mock.patch.dict(nachtlauf._FADEN, {"faden": mock.Mock(is_alive=lambda: True)}):
            self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3)))                 # Faden lebt: der Lauf rechnet noch
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(3)))

    def test_abgebrochener_lauf_gibt_einen_zweiten_versuch(self):
        lid = self.lauf("abgebrochen")
        self.abgebrochen(lauf=lid, fehler=f"Gesamtlauf L{lid} ist abgebrochen, bevor er rechnete")
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(3)))

    def test_als_liegen_geblieben_markiert_gibt_einen_zweiten_versuch(self):
        self.abgebrochen(fehler="abgebrochen (Dienst neu)")
        self.assertTrue(nachtlauf.faellig(self.con, self.pid, zeit(5)))

    def test_anderer_fehler_kein_zweiter_versuch(self):
        lid = self.lauf("fertig")
        self.abgebrochen(lauf=lid, fehler=f"Gesamtlauf L{lid} ist fertig, bevor er rechnete")
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3)))
        self.abgebrochen(datum=nachtlauf._nacht(zeit(2, 30, tag=3)), fehler="CalledProcessError: git")
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3, tag=3)))

    def test_nach_morgen_keiner(self):
        self.abgebrochen()
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(7)))

    def test_zweiter_versuch_im_selben_ereignis_dann_keiner_mehr(self):
        lid = self.lauf("abgebrochen")                                                        # Lauf des ersten Versuchs über seinen Titel
        self.abgebrochen()
        e = self.rechnen(zeit(3))
        ereignisse = nachtlauf._ereignisse(self.con, self.pid)
        self.assertEqual(len(ereignisse), 1)
        self.assertEqual((e["rc"], e["lauf"], e["sha"]), (0, 12, "c" * 40))
        self.assertEqual(ereignisse[0]["vorher"], [{"sha": "a" * 40, "lauf": lid, "rc": None, "fehler": None}])
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3, 30)))

    def test_zweiter_versuch_ueber_den_echten_weg_im_faden(self):
        """P1230: runde() → im_hintergrund() → rechnen() im Faden – der eigene, lebende Faden ist kein laufender erster Versuch."""
        lid = self.lauf("abgebrochen")
        self.abgebrochen()
        with mock.patch.dict(nachtlauf._FADEN, {"faden": None}), \
                mock.patch.object(nachtlauf.kern, "projekt_ordner", return_value=self.ordner.name), \
                mock.patch("amw.buendel.baum_auf"), mock.patch("amw.buendel._git", return_value=(0, "c" * 40)), \
                mock.patch("amw.buendel.gesamtlauf_rechnen", return_value=(0, 12, None)):
            zeilen = nachtlauf.runde(self.con, os.path.join(self.ordner.name, "amw.db"), zeit(3))
            nachtlauf._FADEN["faden"].join(30)
            self.assertFalse(nachtlauf._FADEN["faden"].is_alive())
        self.assertEqual(zeilen, [f"Klick-Test der Nacht gestartet (Projekt {self.pid})"])
        ereignisse = nachtlauf._ereignisse(self.con, self.pid)
        self.assertEqual(len(ereignisse), 1)                                                  # genau ein Ereignis der Nacht
        self.assertEqual((ereignisse[0]["rc"], ereignisse[0]["lauf"]), (0, 12))
        self.assertEqual(ereignisse[0]["vorher"], [{"sha": "a" * 40, "lauf": lid, "rc": None, "fehler": None}])
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(3, 30)))

    def test_nach_zwei_versuchen_keiner_mehr_und_lief_nicht_nennt_beide(self):
        self.abgebrochen(lauf=5)
        self.rechnen(zeit(3), rc=None, lid=12)                                                # auch der zweite rechnete nicht
        with db.schreiben(self.con):                                                          # A3014: von außen beendet (ein Neustart des
            db.einfuegen(self.con, "lauf", id=12, projekt_id=self.pid, agent="TL", beschreibung=nachtlauf.titel("c" * 40),   # Dienstes
                         status="abgebrochen", angemeldet_utc=db.jetzt(), ergebnis="abgebrochen: von TL beendet")   # zählte nicht)
            e = nachtlauf._ereignisse(self.con, self.pid)[0]
            self.con.execute("UPDATE plan_ereignis SET text = ? WHERE id = ?",
                             (json.dumps(dict(nachtlauf._ohne(e), fehler="Gesamtlauf L12 abgebrochen")), e["id"]))
        self.assertFalse(nachtlauf.faellig(self.con, self.pid, zeit(4)))
        self.assertEqual(nachtlauf.melden(self.con, self.pid, zeit(7)), "Klick-Test der Nacht lief nicht")
        text = self.con.execute("SELECT text FROM nachricht ORDER BY id DESC").fetchone()[0]
        self.assertIn("L5", text)
        self.assertIn("L12", text)


class Wackler(unittest.TestCase):
    def test_rot_dann_gruen_ist_angenommen_mit_notiz(self):
        b = {}
        r = pruefung_c._nochmal(b, "Abnahme", {"befund": "C/rot", "ausgabe": "AssertionError"}, lambda: {"befund": None, "ausgabe": "OK"})
        self.assertIsNone(r["befund"])
        self.assertEqual([w["schritt"] for w in b["wackler"]], ["Abnahme"])
        lauf = {"rc": 0, "ergebnis": {"subtype": "success"}}
        meldung = {"status": "erledigt"}
        self.assertEqual(entscheidung.entscheiden(lauf, meldung, {"code": None, "abnahme": r, "wackler": b["wackler"]}),
                         ("E7", "grün (Wackler)"))

    def test_rot_rot_bleibt_e5(self):
        b = {}
        r = pruefung_c._nochmal(b, "Abnahme", {"befund": "C/rot"}, lambda: {"befund": "C/rot", "ausgabe": "noch rot"})
        self.assertEqual((r["befund"], r["erst_rot"], b.get("wackler")), ("C/rot", True, None))
        lauf = {"rc": 0, "ergebnis": {"subtype": "success"}}
        self.assertEqual(entscheidung.entscheiden(lauf, {"status": "erledigt"}, {"code": "C/rot", "abnahme": r}), ("E5", "C/rot"))


if __name__ == "__main__":
    unittest.main()
