"""A2344 (TH177 F6 P4b-2, D2429): Nummern je Projekt – Ausgabe über eine Übersetzungsstelle. In Projekten mit nummern=je_projekt
zeigen Befehlsausgaben, Meldungen und Weckrufe A/TH/F/B/D als Nummer im Projekt (ab 1); Texte der Eingabe werden auf interne ids
gespeichert. AMW (ohne je_projekt) bleibt byte-gleich; L, P und # bleiben PC-weit."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from amw import cli, db, dienst, kern, nummern


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.amw = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt())
            self.neu = db.einfuegen(self.con, "projekt", name="Sweep", angelegt_utc=db.jetzt(), einstellungen=json.dumps({"nummern": "je_projekt"}))
        for pid in (self.amw, self.neu):
            kern.agent_neu(self.con, pid, "TL", rolle="lead")
            kern.agent_neu(self.con, pid, "CC1")
        self.a = {self.amw: [], self.neu: []}
        for i, pid in enumerate((self.amw, self.amw, self.neu, self.amw, self.neu)):    # gemischt: ids wechseln zwischen Projekten
            self.a[pid].append(kern.aufgabe_neu(self.con, pid, "TL", f"Paket {i}"))
        self.th = {pid: [] for pid in (self.amw, self.neu)}
        for i, pid in enumerate((self.amw, self.neu, self.amw, self.neu)):
            with db.schreiben(self.con):
                self.th[pid].append(db.einfuegen(self.con, "thema", projekt_id=pid, name=f"Thema {i}", angelegt_von="TL", angelegt_utc=db.jetzt()))
        self.s1, self.s2 = self.a[self.neu]                  # interne ids der Sweep-Aufgaben (A1, A2 in Sweep)
        self.t1, self.t2 = self.th[self.neu]

    def cli(self, *argv):
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(list(argv))
        return rc, aus.getvalue()


class Text(Grund):
    def test_interne_id_wird_nummer_im_projekt(self):
        s = f"A{self.s2} wartet auf A{self.s1}, siehe TH{self.t2}; L4711, P12 und #16000 bleiben"
        self.assertEqual(nummern.text(self.con, self.neu, s), "A2 wartet auf A1, siehe TH2; L4711, P12 und #16000 bleiben")

    def test_amw_unveraendert_ohne_abfrage(self):
        s = f"A{self.a[self.amw][0]} und TH{self.th[self.amw][0]}"
        with mock.patch.object(nummern, "nr", side_effect=AssertionError("AMW fragt nicht ab")):
            self.assertIs(nummern.text(self.con, self.amw, s), s)
            self.assertIs(nummern.text_ein(self.con, self.amw, s), s)
            d = {"x": [s]}
            self.assertIs(nummern.daten(self.con, self.amw, d), d)

    def test_fremde_id_bleibt(self):
        fremd = self.a[self.amw][1]
        self.assertEqual(nummern.text(self.con, self.neu, f"A{fremd}"), f"A{fremd}")

    def test_nicht_in_woertern_pfaden_versionen(self):
        for s in (f"xA{self.s1}", f"daten/A{self.s1}", f"A{self.s1}b", f"v1.A{self.s1}", f"A{self.s1}.5", f"#A{self.s1}", f"a{self.s1}"):
            self.assertEqual(nummern.text(self.con, self.neu, s), s, s)
        self.assertEqual(nummern.text(self.con, self.neu, f"(A{self.s1}). "), "(A1). ")

    def test_eingabe_und_ausgabe_passen(self):
        ein = nummern.text_ein(self.con, self.neu, "A2 nach A1, TH1; A9 gibt es nicht")
        self.assertEqual(ein, f"A{self.s2} nach A{self.s1}, TH{self.t1}; A9 gibt es nicht")
        self.assertEqual(nummern.text(self.con, self.neu, ein), "A2 nach A1, TH1; A9 gibt es nicht")

    def test_daten_nur_texte(self):
        d = {"id": self.s1, "titel": f"zu A{self.s2}", "liste": [f"TH{self.t1}", 3, None], f"A{self.s1}": "schlüssel bleibt"}
        self.assertEqual(nummern.daten(self.con, self.neu, d),
                         {"id": self.s1, "titel": "zu A2", "liste": ["TH1", 3, None], f"A{self.s1}": "schlüssel bleibt"})


class Befehl(Grund):
    def test_befehlsausgabe_zeigt_nummer_im_projekt(self):
        rc, aus = self.cli("aufgabe", "start", "A2", "--projekt", "Sweep", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertIn("A2 → laeuft", aus)
        self.assertNotIn(f"A{self.s2}", aus)
        rc, aus = self.cli("aufgabe", "start", f"A{self.a[self.amw][2]}", "--projekt", "AMW", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertIn(f"A{self.a[self.amw][2]} → laeuft", aus)                            # AMW: interne Nummer

    def test_meldung_gespeichert_intern_gelesen_im_projekt(self):
        datei = os.path.join(self.tmp.name, "text.md")
        with open(datei, "w", encoding="utf-8", newline="\n") as f:
            f.write("siehe TH2 und A1")
        rc, aus = self.cli("posten", "--an", "CC1", "--art", "info", "--kurz", "zu A2", "--text-datei", datei,
                           "--projekt", "Sweep", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        n = self.con.execute("SELECT id, kurz, text FROM nachricht ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual((n["kurz"], n["text"]), (f"zu A{self.s2}", f"siehe TH{self.t2} und A{self.s1}"))   # intern gespeichert
        with open(datei, encoding="utf-8") as f:
            self.assertEqual(f.read(), "siehe TH2 und A1")                                   # die Datei des Absenders bleibt
        rc, aus = self.cli("lesen", str(n["id"]), "--projekt", "Sweep", "--von", "CC1")
        self.assertEqual(rc, 0, aus)
        self.assertIn("zu A2", aus)
        self.assertIn("siehe TH2 und A1", aus)
        self.assertIn(f"#{n['id']}", aus)                                                   # # bleibt PC-weit

    def test_fehlermeldung_im_projekt(self):
        um = nummern.befehl_umleiten(self.con, lambda: self.neu, argparse.Namespace())
        try:
            self.assertEqual(um.text(f"A{self.s2} ist schon fertig"), "A2 ist schon fertig")
        finally:
            um.zurueck()
        import inspect
        self.assertIn("um.text(str(e))", inspect.getsource(cli.main))                     # cli.main übersetzt Fehler des Befehls

    def test_amw_byte_gleich(self):
        a = argparse.Namespace(cmd="posten", kurz=f"zu A{self.a[self.amw][0]}", text=None, text_datei=None)
        vorher, strom = dict(vars(a)), (sys.stdout, sys.stderr)
        um = nummern.befehl_umleiten(self.con, lambda: self.amw, a)
        self.assertEqual(vars(a), vorher)
        self.assertEqual((sys.stdout, sys.stderr), strom)
        um.zurueck()
        self.assertEqual(um.text("A1"), "A1")

    def test_ohne_projekt_nichts(self):
        def kein():
            raise kern.AmwFehler("kein Projekt")
        um = nummern.befehl_umleiten(self.con, kein, argparse.Namespace(kurz="A1"))
        um.zurueck()

    def test_umleitung_steht_in_cli_main(self):
        import inspect
        self.assertIn("nummern.befehl_umleiten(con, lambda: _projekt(con, a), a)", inspect.getsource(cli.main))


class Karte(Grund):
    def test_karte_je_art(self):
        k = nummern.karte(self.con, self.neu)
        self.assertEqual(k["A"], {str(self.s1): 1, str(self.s2): 2})
        self.assertEqual(k["TH"], {str(self.t1): 1, str(self.t2): 2})
        self.assertEqual((k["F"], k["B"], k["D"]), ({}, {}, {}))

    def test_api_start_nur_bei_je_projekt(self):
        from amw import karte, workbench
        self.assertEqual(workbench._nummern_karte(self.con, self.neu), {"nummern": nummern.karte(self.con, self.neu),
                                                                          "nr_bereiche": karte.nummern(self.con, self.neu)})
        self.assertEqual(workbench._nummern_karte(self.con, self.amw),                       # AMW: keine Nummern-Karte, nur die
                         {"nr_bereiche": karte.nummern(self.con, self.amw)})                 # vorhandenen Nummern (Paket 2733: Links)
        from amw import stand                                                               # A2154: Verhalten statt Quelltext –
        for d in (workbench.daten_start(self.con, self.neu), stand.lesen(self.con, self.neu, "start")):   # frisch und aus dem Stand
            self.assertEqual(d["nummern"], nummern.karte(self.con, self.neu))
        for d in (workbench.daten_start(self.con, self.amw), stand.lesen(self.con, self.amw, "start")):
            self.assertNotIn("nummern", d)


class Weckruf(Grund):
    def test_weckruf_im_projekt(self):
        z = {"nachricht_id": 16001, "von": "TL", "art": "auftrag", "kurz": f"A{self.s2} ist dir zugeteilt",
             "text": f"Baut auf A{self.s1} (TH{self.t1})", "aufgabe_id": None}
        text, _ = dienst.weckruf(self.con, self.neu, "CC1", [z], False)
        self.assertIn("#16001 TL [auftrag] A2 ist dir zugeteilt", text)
        self.assertIn("Baut auf A1 (TH1)", text)
        text, _ = dienst.weckruf(self.con, self.amw, "CC1", [z], False)
        self.assertIn(f"A{self.s2} ist dir zugeteilt", text)                                 # AMW: wie gespeichert


if __name__ == "__main__":
    unittest.main()
