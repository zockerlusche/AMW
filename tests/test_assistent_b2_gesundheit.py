"""A2466 (aus A2463 Punkt 6, B3011): Assistent „Neues Projekt“ B2 Technik – Gesundheits-Check und sofort_zurueck.
- Der Onboarding-Agent schlägt aus dem Projektordner vor: gesundheit_befehl (Godot startet ohne Fenster und beendet sich, npm build,
  ein Skript gesundheit.py/health_check.py – sonst nichts erfunden), sofort_zurueck = aus (erst entscheidet der Agent mit Frist).
- Probelauf einmal im Projektordner – nie im Bestand (dort liest der Agent nur): nach „Bestand übernehmen“ bzw. wenn der Projektordner
  schon das Projekt ist. Das Ergebnis steht beim Vorschlag; der Mensch bestätigt mit „Übernehmen“.
- Beim Anlegen gehen die Werte ins Projekt (Einstellungen aus A2463)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import sys
from unittest import mock

from amw import aktionen, onboarding_agent as oa, zurueckrollen
from tests.test_bestand_uebernehmen import Fall, schnappschuss


def schreiben(ordner, rel, inhalt=""):
    p = os.path.join(ordner, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(inhalt)
    return p


class Vorschlag(Fall):
    def test_godot_startet_ohne_fenster(self):
        schreiben(self.bestand, "project.godot", "config_version=5\n")
        schreiben(self.bestand, "godot.cmd", "@echo off\n")
        v = zurueckrollen.gesundheit_vorschlag(self.bestand)
        self.assertIn("--headless", v["gesundheit_befehl"]["wert"])
        self.assertIn("--quit", v["gesundheit_befehl"]["wert"])
        self.assertEqual(v["sofort_zurueck"]["wert"], "aus")

    def test_eigenes_skript_und_npm(self):
        schreiben(self.bestand, "health_check.py", "import sys\nsys.exit(0)\n")
        self.assertEqual(zurueckrollen.gesundheit_vorschlag(self.bestand)["gesundheit_befehl"]["wert"], "python health_check.py")
        os.remove(os.path.join(self.bestand, "health_check.py"))
        schreiben(self.bestand, "package.json", '{"scripts": {"build": "vite build"}}\n')
        self.assertEqual(zurueckrollen.gesundheit_vorschlag(self.bestand)["gesundheit_befehl"]["wert"], "npm run build")

    def test_nichts_erkannt_kein_befehl_erfunden(self):
        v = zurueckrollen.gesundheit_vorschlag(self.bestand)                      # nur Markdown und ein Viewer
        self.assertNotIn("gesundheit_befehl", v)
        self.assertIn("sofort_zurueck", v)

    def test_probelauf(self):
        rc, text = zurueckrollen.gesundheit_proben(f'"{sys.executable}" -c "import sys; sys.exit(0)"', self.bestand)
        self.assertEqual(rc, 0)
        self.assertIn("rc 0", text)
        rc, text = zurueckrollen.gesundheit_proben(f'"{sys.executable}" -c "import sys; print(\'kaputt\'); sys.exit(2)"', self.bestand)
        self.assertEqual(rc, 2)
        self.assertIn("kaputt", text)


class LiveWeg(Fall):
    """TL #41210: Live-Weg = optional live_befehl, nur wenn ein Deploy erkennbar ist. A3021: die beiden Schalter (wer liefert aus, wann
    wird gepusht) sind für alle Projekte gleich – kein Vorschlag mehr."""

    def test_vorschlag_schalter_wie_heute_live_befehl_nur_wenn_erkennbar(self):
        v = zurueckrollen.gesundheit_vorschlag(self.bestand)
        self.assertNotIn("buendel_ausliefern", v)
        self.assertNotIn("veroeffentlichen", v)
        self.assertNotIn("live_befehl", v)
        schreiben(self.bestand, "deploy.py", "print('hoch')\n")
        self.assertEqual(zurueckrollen.gesundheit_vorschlag(self.bestand)["live_befehl"]["wert"], "python deploy.py")

    def test_live_befehl_rot_zaehlt_wie_roter_gesundheits_check(self):
        self.assertEqual(zurueckrollen.live_ausfuehren(self.con, self.a, self.wurzel), (True, None))   # leer: nichts
        from amw import kern
        kern.projekt_einstellen(self.con, self.a, "TL", live_befehl=f'"{sys.executable}" -c "import sys; sys.exit(4)"')
        ok, text = zurueckrollen.live_ausfuehren(self.con, self.a, self.wurzel)
        self.assertFalse(ok)
        self.assertIn("rc 4", text or "")
        repo = os.path.join(self.wurzel, "proj")
        os.makedirs(repo)
        for a in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", "start"]):
            subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        gesund = []
        with mock_gesund(gesund):
            r = zurueckrollen.nach_live(self.con, self.a, repo, "1.0.0", "HEAD", live=(False, text))
        self.assertEqual(gesund, [])                                               # der Gesundheits-Check läuft dann nicht mehr
        self.assertEqual(r["status"], "ohne_paket")                                # Fehlerweg (hier ohne Paket im Stand)

    def test_ohne_cmd_wenn_keine_shell_noetig(self):                                 # L5891/L5893: cmd-Fenster bei zugem Bildschirm
        from unittest import mock
        aufrufe = []
        with mock.patch.object(zurueckrollen.subprocess, "run", side_effect=lambda b, **k: aufrufe.append((b, k.get("shell")))):
            zurueckrollen._ausfuehren('"C:\\Program Files\\Python\\python.exe" -c "print(1)"', self.wurzel, 5)
            zurueckrollen._ausfuehren("godot.cmd --headless --quit", self.wurzel, 5)
        if os.name == "nt":
            self.assertEqual(aufrufe[0], (["C:\\Program Files\\Python\\python.exe", "-c", "print(1)"], None))   # direkt, kein cmd
        self.assertTrue(aufrufe[1][1])                                             # .cmd braucht cmd (verborgen)
        schreiben(self.wurzel, "godot.cmd", "@exit /b 0\n")                       # L5910: liegt er im Ordner, mit vollem Pfad
        with mock.patch.object(zurueckrollen.subprocess, "run", side_effect=lambda b, **k: aufrufe.append((b, k.get("shell")))):
            zurueckrollen._ausfuehren("godot.cmd --headless --quit", self.wurzel, 5)
        self.assertEqual(aufrufe[2][0], f'"{os.path.join(self.wurzel, "godot.cmd")}" --headless --quit')

    def test_die_kette_fuehrt_ihn_vor_dem_gesundheits_check_aus(self):
        import inspect
        from amw import auslieferung
        q = inspect.getsource(auslieferung.Kette._ausliefern_projekt)
        self.assertLess(q.index("live_ausfuehren"), q.index("nach_live(") + 200)
        self.assertNotIn("live_ausfuehren", inspect.getsource(auslieferung.Kette._ausliefern))   # die AMW selbst nicht


class mock_gesund:
    def __init__(self, liste):
        self.liste = liste

    def __enter__(self):
        from unittest import mock
        self.p = mock.patch.object(zurueckrollen, "gesundheit", side_effect=lambda *a: self.liste.append(a) or (True, ""))
        self.p.start()

    def __exit__(self, *a):
        self.p.stop()


class Onboarding(Fall):
    def test_maske_mit_beiden_feldern(self):
        felder = {f["feld"]: f for s in oa.MASKE for f in s["felder"]}
        self.assertEqual(felder["gesundheit_befehl"]["art"], "text")
        self.assertEqual([w["wert"] for w in felder["sofort_zurueck"]["werte"]], ["aus", "an"])
        for k in ("gesundheit_befehl", "sofort_zurueck"):
            self.assertTrue(felder[k]["name"]["en"] and felder[k]["hilfe"]["de"] and felder[k]["hilfe"]["en"])

    def test_vorschlag_probelauf_erst_im_projektordner_bestand_bleibt(self):
        schreiben(self.bestand, "gesundheit.py", "import sys\nprint('ok')\nsys.exit(0)\n")
        self.vorher = schnappschuss(self.bestand)
        s = self.bestand_waehlen()
        v = s["vorschlaege"]["gesundheit_befehl"]
        self.assertEqual(v["wert"], "python gesundheit.py")
        self.assertNotIn("Probelauf:", v["grund"])                                 # im Bestand läuft nichts
        self.assertEqual(s["vorschlaege"]["sofort_zurueck"]["wert"], "aus")
        projekt, arbeit = os.path.join(self.wurzel, "SweepIt3D"), os.path.join(self.wurzel, "SweepIt3D-Arbeit")
        with self.assertRaises(Exception):
            self.api("probelauf")                                                   # vor dem Übernehmen: kein Projektordner
        s = self.api("uebernahme", projektordner=projekt, arbeitsordner=arbeit)
        self.assertNotIn("Probelauf", s["vorschlaege"]["gesundheit_befehl"]["grund"])   # TL #41254: nie von selbst
        self.assertIsNone(s["probelauf"])
        gestartet = []
        with mock.patch.object(oa, "_probelauf_faden", side_effect=lambda *a: gestartet.append(a)):
            s = self.api("probelauf")                                               # der Klick des Menschen
        self.assertTrue(s["probelauf"]["offen"])
        self.assertEqual(gestartet[0][3:], ("python gesundheit.py", projekt))        # im Projektordner, über die Schlange
        self.assertEqual(schnappschuss(self.bestand), self.vorher)                  # der Bestand bleibt, wie er war
        for k in ("gesundheit_befehl", "sofort_zurueck"):
            s = self.api("uebernehmen", feld=k)                                     # der Mensch bestätigt
        self.assertEqual((s["felder"]["gesundheit_befehl"], s["felder"]["sofort_zurueck"]), ("python gesundheit.py", "aus"))
        r = aktionen.projekt_neu(self.con, {"name": "SweepIt3D", "ordner": projekt, "lead": "Chef", "arbeitsordner": arbeit,
                                            "onboarding": self.z["id"], **{k: s["felder"][k] for k in zurueckrollen.ONBOARDING}})
        npid = self.con.execute("SELECT id FROM projekt WHERE uid = ?", (r["uid"],)).fetchone()[0]
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (npid,)).fetchone()[0])
        self.assertEqual((e["gesundheit_befehl"], e["sofort_zurueck"]), ("python gesundheit.py", "aus"))


class ProbelaufAlsLauf(Fall):
    def test_mit_schirm_frist_2_min_ergebnis_mit_lauf(self):
        starts, enden = [], []
        with mock.patch("amw.betrieb.lauf_start", side_effect=lambda *a, **k: starts.append((a, k)) or 9),                 mock.patch("amw.betrieb.lauf_zeile", return_value={"status": "laeuft"}), mock.patch("amw.betrieb.lauf_uebernehmen", return_value=True),                 mock.patch("amw.betrieb.lauf_ende", side_effect=lambda *a, **k: enden.append(a)), mock_python():
            text, lid = oa.probelauf_rechnen(self.con, self.a, "python -c pass", self.wurzel, warte=lambda s: None)
        a, k = starts[0]
        self.assertEqual((a[5], a[6]), (False, True))                             # schwer nein, Schirm ja (Fenster möglich)
        self.assertEqual((k["frist_min"], k["warten"], k["ordner"]), (2, True, self.wurzel))
        self.assertEqual(lid, 9)
        self.assertIn("rc 0", text)
        self.assertIn("(L9)", text)
        self.assertEqual(enden[0][4], 0)


class mock_python:
    """„python“ im Vorschlag ist dieser Interpreter (der Testrechner hat evtl. kein python im PATH)."""

    def __enter__(self):
        from unittest import mock
        self.p = mock.patch.object(zurueckrollen, "PYTHON", f'"{sys.executable}"')
        self.p.start()

    def __exit__(self, *a):
        self.p.stop()


if __name__ == "__main__":
    import unittest
    unittest.main()
