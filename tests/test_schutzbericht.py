"""Schutzregel-Bericht (Paket 2831, M29 Kriterium „Bericht“, TH169 Fassung 3): python -m amw.schutzbericht listet jede Regel aus TH169 (G13, G14 – seit A3041 mit G22 –, Sicherungen,
G17, G21, Rechte, Startprofile, Ordner) mit der Stelle, an der sie geprüft wird (Modul, Test oder Anschluss – sonst „nicht geprüft“).
Die Laufzeit-Prüfungen laufen mit: Geheimnis-Fundstellen in Repo und Datenbank-Texten (maskiert), Ordnerregeln samt Startprofilen.
Je Regel ok oder Verstoß als Wert, ohne Erklärprosa (B2953). Nur lesend: nichts in amw.db."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import hashlib
import io
import json
import os
import subprocess
import unittest
from unittest import mock

from amw import db, schutzbericht
from tests.test_geheimnis import ANTHROPIC
from tests.test_leitstand_daten import Grund

REGELN = ["G13", "G14", "Sicherungen", "G17", "G21", "Rechte", "Startprofile", "Ordner", "Auto-Merge", "Sitzungs-ID"]
WERTE = {"ok", "Verstoß", None}


class Bericht(Grund):
    def setUp(self):
        super().setUp()
        self.repo = os.path.join(self.ordner.name, "repo")
        os.makedirs(self.repo)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.datei("liesmich.md", "harmlos\n")
        self.ordner_ok = mock.patch("amw.ordnerregeln.pruefen", return_value=[{"regel": "wurzel", "ok": True, "pfad": None, "grund": "x"}])
        self.ordner_ok.start()
        self.addCleanup(self.ordner_ok.stop)

    def datei(self, name, text):
        with open(os.path.join(self.repo, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        subprocess.run(["git", "-C", self.repo, "add", name], check=True)

    def lesen(self):
        return db.verbinde(os.environ["AMW_DB"], nur_lesen=True)

    def bericht(self):
        con = self.lesen()
        self.addCleanup(con.close)
        return {r["regel"]: r for r in schutzbericht.bericht(con, self.repo)}

    def test_jede_regel_mit_stelle_und_wert(self):
        b = self.bericht()
        self.assertEqual(list(b), REGELN)
        for r in b.values():
            self.assertIn(r["ergebnis"], WERTE, r)
            self.assertEqual(bool(r["stellen"]), not r["stufe2"], r)            # heute hat jede Regel eine Stelle, außer Stufe 2
            for s in r["stellen"]:
                self.assertTrue(os.path.exists(os.path.join(schutzbericht.WURZEL, s)), s)
        aus = schutzbericht.text(list(b.values()))
        for k in ("Auto-Merge", "Sitzungs-ID"):
            self.assertIn(f"{k}  – Stufe 2, nicht geprüft", aus)
        for k in ("G13", "Startprofile", "Ordner"):                             # Laufzeit-Prüfungen mit Wert
            self.assertEqual(b[k]["ergebnis"], "ok", b[k])

    def test_ohne_stelle_nicht_geprueft(self):
        with mock.patch.object(schutzbericht, "WURZEL", self.ordner.name):        # dort gibt es keine der Dateien
            b = self.bericht()
        self.assertEqual(b["G14"]["stellen"], [])
        self.assertIn("G14  nicht geprüft", schutzbericht.text(list(b.values())))

    def test_geheimnis_in_repo_und_datenbank_maskiert(self):
        self.datei("einstellung.txt", "zugang: " + ANTHROPIC + "\n")
        with db.schreiben(self.con):
            nid = db.einfuegen(self.con, "nachricht", projekt_id=self.pid, zeit_utc=db.jetzt(), von="CC1", art="info", kurz="Zugang",
                               text="Schlüssel " + ANTHROPIC)
        b = self.bericht()
        self.assertEqual(b["G13"]["ergebnis"], "Verstoß")
        orte = " ".join(b["G13"]["funde"])
        self.assertIn("einstellung.txt:1", orte)
        self.assertIn(f"#{nid}", orte)
        aus = schutzbericht.text(list(b.values()))
        self.assertNotIn(ANTHROPIC, aus + json.dumps(list(b.values())))          # nur maskiert

    def test_ordner_und_startprofil_verstoss(self):
        with mock.patch("amw.ordnerregeln.pruefen", return_value=[{"regel": "wurzel", "ok": False, "pfad": "F:\\neu", "grund": "neu in F:\\"}]):
            self.assertEqual(self.bericht()["Ordner"]["ergebnis"], "Verstoß")
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET ordner = ? WHERE projekt_id = ? AND kennung = 'CC1'", (os.path.join(self.ordner.name, "fehlt"), self.pid))
        b = self.bericht()
        self.assertEqual(b["Startprofile"]["ergebnis"], "Verstoß")
        self.assertTrue(any("CC1" in f and "ordner" in f for f in b["Startprofile"]["funde"]), b["Startprofile"]["funde"])

    def summe(self):
        with open(os.environ["AMW_DB"], "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_schreibt_nichts(self):
        self.con.close()
        vorher = self.summe()
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            rc = schutzbericht.main(["--db", os.environ["AMW_DB"], "--repo", self.repo])
        self.assertEqual(rc, 0)
        self.assertEqual(self.summe(), vorher)
        for k in REGELN:
            self.assertIn(k, aus.getvalue())
        self.con = db.verbinde(os.environ["AMW_DB"])                             # für die Aufräumung der Grundklasse


if __name__ == "__main__":
    unittest.main()
