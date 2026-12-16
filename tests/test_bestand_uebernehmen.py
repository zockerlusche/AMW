"""A2406 (B2980 Paket 1, Mockup D2816, Marcel B2987): Bestand übernehmen in einem Schritt. Über den echten Weg: ein temporärer
Bestand ohne Git → „Ja, übernehmen“ (/api/onboarding/uebernahme) → Projektordner mit Kopie, Git-Repository, Name/E-Mail nur für
dieses Repository, .gitattributes und erstem Commit, leerer Arbeitsordner; der Bestand bleibt, wie er war. Beim Anlegen
(/api/projekt/neu) wird der Arbeitsordner die platz_wurzel des Projekts und die Themen aus der Sichtung gehen als Entwurf mit.
Dazu: Projektordner-Vorschlag aus dem Bestand (B3), nicht leerer Projektordner wird nie befüllt (B13/B17, Marcel: er gilt als
das Projekt), Python der SDK-venv aus der AMW (B6, sonst einmal eine Meldung mit Lösung), große Bilder verkleinert (B8)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from amw import aktionen, db, kern
from amw import onboarding_agent as oa
from tests.test_projekte import ZweiProjekte

THEMEN = {"themen": [{"nr": "TH1", "name": "Spielregeln", "text": "Regeln im 3D-Raum.", "fundstellen": ["MD/regeln.md"]},
                     {"nr": "TH2", "name": "Grafik", "text": "Hologramm-Stil.", "fundstellen": ["MD/grafik.md", "Pictures/bild.png"]}],
          "nur_aufgelistet": [{"pfad": "Viewer", "grund": "Werkzeug"}]}


def git(ordner, *args):
    return subprocess.run(["git", "-C", ordner, *args], capture_output=True, text=True, encoding="utf-8",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()


def schnappschuss(ordner):
    aus = {}
    for wurzel, _, dateien in os.walk(ordner):
        for d in dateien:
            p = os.path.join(wurzel, d)
            with open(p, "rb") as f:
                aus[os.path.relpath(p, ordner)] = f.read()
    return aus


class Fall(ZweiProjekte):
    def setUp(self):
        super().setUp()
        self.wurzel = self.ordner.name
        self.bestand = os.path.join(self.wurzel, "SweepIt3D-Work")
        for rel, inhalt in (("MD/regeln.md", "# Regeln\r\n26er-Nachbarschaft\r\n"), ("MD/grafik.md", "# Grafik\n"),
                            ("Viewer/index.html", "<p>x</p>\n")):
            p = os.path.join(self.bestand, *rel.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="") as f:
                f.write(inhalt)
        self.vorher = schnappschuss(self.bestand)
        self.gitconfig = os.path.join(self.wurzel, "gitconfig-global")
        self.identitaet("Marcel", "marcel@example.org")
        u = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": self.gitconfig, "GIT_CONFIG_NOSYSTEM": "1"})
        u.start()
        self.addCleanup(u.stop)
        self.z = oa.neu("bestand")

    def identitaet(self, name, email):
        with open(self.gitconfig, "w", encoding="utf-8", newline="\n") as f:
            f.write("[user]\n" + (f"\tname = {name}\n" if name else "") + (f"\temail = {email}\n" if email else ""))

    def api(self, aktion, **daten):
        return oa.api(self.con, self.a, f"/api/onboarding/{aktion}", {"id": self.z["id"], **daten})

    def bestand_waehlen(self):
        return self.api("ordner", ordner=self.bestand)


class Vorschlag(Fall):
    def test_projektordner_und_arbeitsordner_aus_dem_bestand(self):
        s = self.bestand_waehlen()
        projekt = os.path.join(self.wurzel, "SweepIt3D")
        self.assertEqual(s["felder"]["projektordner"], projekt)                        # B3: „-Work“ fällt weg, daneben
        self.assertTrue(s["projektordner_vorschlag"])
        self.assertEqual(s["ordner_lage"]["art"], "leer")                              # gibt es noch nicht = leer
        self.assertEqual(s["ordner_lage"]["dateien"], 3)
        self.assertEqual(s["felder"]["arbeitsordner"], projekt + "-Arbeit")                     # Marcel B2987: „<Projektordner>-Arbeit“
        self.assertEqual(s["git"], {"name": "Marcel", "email": "marcel@example.org"})  # aus dem Profil (globale Git-Einstellung)

    def test_eigener_projektordner_wird_nicht_ueberschrieben(self):
        eigen = os.path.join(self.wurzel, "Anders")
        self.api("feld", feld="projektordner", wert=eigen)
        s = self.bestand_waehlen()
        self.assertEqual(s["felder"]["projektordner"], eigen)
        self.assertFalse(s["projektordner_vorschlag"])


class Uebernehmen(Fall):
    def test_echter_weg_bis_zum_angelegten_projekt(self):
        self.bestand_waehlen()
        projekt, arbeit = os.path.join(self.wurzel, "SweepIt3D"), os.path.join(self.wurzel, "SweepIt3D-Arbeit")
        s = self.api("uebernahme", projektordner=projekt, arbeitsordner=arbeit)
        u = s["uebernahme"]
        self.assertEqual(schnappschuss(self.bestand), self.vorher)                    # kopiert, nichts verschoben oder geändert
        kopie = schnappschuss(projekt)
        self.assertEqual({k: v for k, v in kopie.items() if not k.startswith(".git")}, self.vorher)
        self.assertEqual(git(projekt, "log", "-1", "--format=%s"), "Bestand übernommen")
        self.assertEqual(git(projekt, "rev-parse", "--short=7", "HEAD"), u["commit"])
        self.assertEqual(git(projekt, "config", "--local", "user.name"), "Marcel")   # nur für dieses Repository
        self.assertEqual(git(projekt, "config", "--local", "user.email"), "marcel@example.org")
        with open(os.path.join(projekt, ".gitattributes"), encoding="utf-8") as f:
            self.assertIn("* text=auto eol=lf", f.read())
        self.assertIn(".gitattributes", git(projekt, "ls-files"))
        self.assertTrue(os.path.isdir(arbeit))
        self.assertEqual(os.listdir(arbeit), [])
        self.assertEqual(u["dateien"], 3)
        self.assertEqual(len(u["schritte"]), 6)
        self.assertEqual(s["felder"]["projektordner"], projekt)
        self.assertEqual(s["felder"]["arbeitsordner"], arbeit)
        z = oa.laden(self.z["id"])
        z["themen_vorschlag"] = THEMEN                                                 # wie nach der Sichtung (A2343)
        oa.speichern(z)
        r = aktionen.projekt_neu(self.con, {"name": "SweepIt3D", "ordner": projekt, "lead": "Chef", "arbeitsordner": arbeit,
                                            "onboarding": self.z["id"]})
        npid = self.con.execute("SELECT id FROM projekt WHERE uid = ?", (r["uid"],)).fetchone()[0]
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (npid,)).fetchone()[0])
        self.assertEqual(os.path.normcase(e["platz_wurzel"]), os.path.normcase(arbeit))
        themen = self.con.execute("SELECT id, name FROM thema WHERE projekt_id = ? ORDER BY id", (npid,)).fetchall()
        self.assertEqual([t["name"] for t in themen], ["Spielregeln", "Grafik"])      # B19: als Entwurf im Projekt
        from amw import themen as th
        text = th._fassung(self.con, themen[1]["id"])["text"]
        self.assertIn("Hologramm-Stil.", text)
        self.assertIn("Pictures/bild.png", text)                                       # mit Fundstellen
        self.assertEqual(r["themen"], ["Spielregeln", "Grafik"])
        self.assertTrue(any("Themen-Entwurf" in x for x in r["schritte"]), r["schritte"])

    def test_email_fehlt_dann_aus_dem_kasten(self):
        self.identitaet("Marcel", "")
        s = self.bestand_waehlen()
        self.assertEqual(s["git"], {"name": "Marcel", "email": ""})
        projekt, arbeit = os.path.join(self.wurzel, "SweepIt3D"), os.path.join(self.wurzel, "SweepIt3D-Arbeit")
        with self.assertRaisesRegex(kern.AmwFehler, "E-Mail"):
            self.api("uebernahme", projektordner=projekt, arbeitsordner=arbeit)
        self.assertFalse(os.path.exists(projekt))                                      # nichts halb angelegt
        self.api("uebernahme", projektordner=projekt, arbeitsordner=arbeit, git_email="m@example.org")
        self.assertEqual(git(projekt, "config", "--local", "user.email"), "m@example.org")

    def test_nicht_leerer_projektordner_wird_nie_befuellt(self):
        projekt = os.path.join(self.wurzel, "SweepIt3D")
        os.makedirs(os.path.join(projekt, "MD"))
        with open(os.path.join(projekt, "alt.txt"), "w", encoding="utf-8") as f:
            f.write("da\n")
        s = self.bestand_waehlen()
        self.assertEqual(s["ordner_lage"]["art"], "anders")                            # B13/B17: nachfragen
        self.assertEqual(s["ordner_lage"]["inhalt"], ["MD", "alt.txt"])
        with self.assertRaisesRegex(kern.AmwFehler, "nicht leer"):
            self.api("uebernahme", projektordner=projekt, arbeitsordner=projekt + "-Arbeit")
        self.assertEqual(sorted(os.listdir(projekt)), ["MD", "alt.txt"])
        s = self.api("projektordner_gilt")                                             # 1 = er ist schon das Projekt
        self.assertTrue(s["projektordner_gilt"])
        self.assertEqual(sorted(os.listdir(projekt)), ["MD", "alt.txt"])

    def test_arbeitsordner_nie_im_bestand_oder_projektordner(self):
        self.bestand_waehlen()
        projekt = os.path.join(self.wurzel, "SweepIt3D")
        for arbeit in (os.path.join(self.bestand, "arbeit"), os.path.join(projekt, "arbeit"), projekt, self.bestand):
            with self.subTest(arbeit=arbeit), self.assertRaises(kern.AmwFehler):
                self.api("uebernahme", projektordner=projekt, arbeitsordner=arbeit)
        self.assertFalse(os.path.exists(projekt))

    def test_projektordner_nie_im_bestand(self):
        self.bestand_waehlen()
        with self.assertRaises(kern.AmwFehler):
            self.api("uebernahme", projektordner=os.path.join(self.bestand, "neu"), arbeitsordner=os.path.join(self.wurzel, "A"))


class PythonDerAmw(Fall):
    def einstellen(self, pid, **werte):
        e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e | werte), pid))

    def test_nimmt_nicht_das_python_eines_anderen_projekts(self):
        with db.schreiben(self.con):
            amw = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt())
        self.einstellen(amw, sdk_python=sys.executable)
        with self.assertRaises(kern.AmwFehler):                                       # A3076: kein Rückgriff auf ein anderes Projekt
            oa._sdk_python(self.con, self.b)

    def test_fehlt_es_einmal_eine_meldung_mit_loesung(self):
        for _ in range(2):
            z = oa.frage(self.con, self.b, self.z["id"], "Hallo", None)
        amw = [v for v in z["verlauf"] if v["wer"] == "amw"]
        self.assertEqual(len(amw), 1)                                                  # einmal, nicht bei jedem Versuch
        self.assertIn("sdk_python", amw[0]["text"])                                    # mit Lösung
        self.assertEqual(z["kosten_usd"], 0)


class GrosseBilder(Fall):
    def bild(self, rel, breite=600, hoehe=400):
        from PIL import Image
        p = os.path.join(self.bestand, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        Image.effect_noise((breite, hoehe), 80).convert("RGB").save(p)              # Rauschen: groß als PNG
        return p

    def test_verkleinert_ansehen(self):
        self.bild("Pictures/gross.png")
        arbeit = os.path.join(self.wurzel, "sitzung")
        with mock.patch.object(oa, "MAX_BILD", 20_000):
            self.assertEqual(oa.bilder_verkleinern(self.bestand, arbeit), ["Pictures/gross.png"])
            w = oa.Werkzeuge(self.bestand, {})
            w.arbeit = arbeit
            d = w.datei_lesen("Pictures/gross.png")
        self.assertEqual(d["mime"], "image/jpeg")
        self.assertIn("verkleinert", d["hinweis"])
        self.assertLessEqual(len(d["daten"]) * 3 // 4, 20_000)

    def test_ohne_pillow_nur_aufgelistet_mit_einem_satz(self):
        self.bild("Pictures/gross.png")
        arbeit = os.path.join(self.wurzel, "sitzung")
        with mock.patch.object(oa, "MAX_BILD", 20_000), mock.patch.dict(sys.modules, {"PIL": None, "PIL.Image": None}):
            self.assertEqual(oa.bilder_verkleinern(self.bestand, arbeit), [])
            w = oa.Werkzeuge(self.bestand, {})
            w.arbeit = arbeit
            d = w.datei_lesen("Pictures/gross.png")
        self.assertNotIn("daten", d)
        self.assertIn("nur aufgelistet", d["hinweis"])
        self.assertIn("Pillow", d["hinweis"])


if __name__ == "__main__":
    unittest.main()
