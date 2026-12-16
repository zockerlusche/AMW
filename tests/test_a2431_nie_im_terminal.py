"""A2431 (Marcel 05.12. 12:15, TL #40159/#40237): Agenten fragen nie im Terminal, und dem Bündel fehlt nach dem Onboarding nichts.
1 Jede Agenten-Sitzung, die die AMW einrichtet, hat das Claude-Code-Werkzeug AskUserQuestion in permissions.deny – frisch eingerichtet,
  ohne die übrigen Sperren (--ohne-sperren) und bestehende Ordner beim nächsten Start des Agenten (nichts gelöscht).
2 Der Pflichtkontext sagt: Fragen an den Menschen nur über „Für dich“ (amw frage neu), nie im Terminal.
3/6 Beim Übernehmen eines Bestands schlägt die AMW Gesamtlauf-Befehl, Versions- und CHANGELOG-Datei vor (aus dem Bestand erkannt:
  Godot aus tools/, Python → unittest); nach Marcels Wahl gehen sie ins Projekt. Fehlen sie in einem Projekt mit Paketen, steht eine
  Frage in „Für dich“ – Antwort A setzt sie.
4 Git wird vor dem Kopieren geprüft; scheitert der Commit nach dem Kopieren, sagt die Meldung, was schon da ist.
5 Liegt der Arbeitsordner in der Platz-Wurzel eines anderen Projekts, zeigt das schon der Kasten (vor „Ja“)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import aktionen, arbeitspaket, buendel, db, einrichtung, kern, planung, steuerung
from tests import amw_werte
from amw import onboarding_agent as oa
from tests.test_bestand_uebernehmen import Fall, git

FRAGE_SPERRE = "AskUserQuestion"


def einstellungen(con, pid):
    return json.loads(con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (pid,)).fetchone()[0] or "{}")


def schreiben(ordner, rel, inhalt=""):
    p = os.path.join(ordner, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(inhalt)
    return p


class Sperre(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ordner = self.tmp.name

    def deny(self):
        with open(os.path.join(self.ordner, ".claude", "settings.local.json"), encoding="utf-8") as f:
            return json.load(f)["permissions"]["deny"]

    def test_frisch_eingerichtet_ist_askuserquestion_gesperrt(self):
        einrichtung.agenten_ordner_einrichten(self.ordner, projekt="Spiel")
        self.assertIn(FRAGE_SPERRE, self.deny())

    def test_auch_ohne_die_uebrigen_sperren(self):
        einrichtung.agenten_ordner_einrichten(self.ordner, sperren=False, projekt="Spiel")
        self.assertEqual(self.deny(), [FRAGE_SPERRE])                     # der Wächter-Ordner behält seine Befehle, fragt aber nie

    def test_bestehender_ordner_bekommt_es_dazu_eigenes_bleibt(self):
        schreiben(self.ordner, ".claude/settings.local.json",
                  json.dumps({"permissions": {"deny": ["Bash(rm *)", *[s for s in einrichtung.SPERREN if s != FRAGE_SPERRE]]}}))
        aenderungen = einrichtung.agenten_ordner_einrichten(self.ordner, projekt="Spiel")
        self.assertIn("Bash(rm *)", self.deny())
        self.assertEqual(self.deny().count(FRAGE_SPERRE), 1)
        self.assertTrue(aenderungen)
        einrichtung.agenten_ordner_einrichten(self.ordner, projekt="Spiel")
        self.assertEqual(self.deny().count(FRAGE_SPERRE), 1)                # nie doppelt

    def test_nachziehen_beim_start_nur_in_eingerichteten_ordnern(self):
        self.assertFalse(einrichtung.frage_sperre_nachziehen(self.ordner))  # nicht eingerichtet: nichts anlegen
        self.assertFalse(os.path.exists(os.path.join(self.ordner, ".claude")))
        d = einrichtung.hook_einstellungen()
        d["permissions"]["deny"] = [s for s in d["permissions"]["deny"] if s != FRAGE_SPERRE]   # Stand vor A2431
        schreiben(self.ordner, ".claude/settings.local.json", json.dumps(d))
        self.assertTrue(einrichtung.frage_sperre_nachziehen(self.ordner))
        self.assertIn(FRAGE_SPERRE, self.deny())
        self.assertFalse(einrichtung.frage_sperre_nachziehen(self.ordner))  # schon da

    def test_entfernen_nimmt_es_wieder_heraus(self):
        einrichtung.agenten_ordner_einrichten(self.ordner, projekt="Spiel")
        einrichtung.agenten_ordner_entfernen(self.ordner)
        self.assertNotIn(FRAGE_SPERRE, self.deny())

    def test_arbeiter_kennen_das_werkzeug_nicht(self):
        from amw import arbeiter
        self.assertNotIn(FRAGE_SPERRE, arbeiter.WERKZEUGE)                  # claude -p --tools: nur diese Werkzeuge
        self.assertNotIn(FRAGE_SPERRE, oa.ERLAUBT + oa.ERLAUBT_CO)          # Onboarding-Agent: keine eingebauten Werkzeuge


class Start(Fall):
    def test_start_eines_agenten_zieht_die_sperre_nach(self):
        ordner = os.path.join(self.wurzel, "Shop")
        os.makedirs(ordner)
        d = einrichtung.hook_einstellungen()
        d["permissions"]["deny"] = [s for s in d["permissions"]["deny"] if s != FRAGE_SPERRE]
        schreiben(ordner, ".claude/settings.local.json", json.dumps(d))
        steuerung.profil_setzen(self.con, self.a, kern.ENTWICKLER, "Shop1", ordner=ordner, startsatz="Los.")
        with db.schreiben(self.con):                                   # A2833: der Agent arbeitet unter dem Projektordner
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"ordner": self.wurzel, "platz_wurzel": self.wurzel.rstrip("\\/") + "-Arbeit"}), self.a))   # A2887: mit Arbeitsordner
        with mock.patch.object(steuerung, "amw_hook_da", return_value=True):
            steuerung.starten(self.con, self.a, "Shop1", neu=True, ausfuehren=lambda *a: None)
        with open(os.path.join(ordner, ".claude", "settings.local.json"), encoding="utf-8") as f:
            self.assertIn(FRAGE_SPERRE, json.load(f)["permissions"]["deny"])


class Kontext(Fall):
    def test_pflichtkontext_nie_im_terminal(self):
        k = kern.kontext(self.con, self.a, "Shop1")
        self.assertIn("nie im Terminal", k)
        self.assertIn("amw frage neu --an entwickler", k)


class Vorschlag(Fall):
    def godot(self):
        exe = schreiben(self.bestand, "tools/godot/Godot_v4.7.2-stable_mono_win64_console.exe")
        schreiben(self.bestand, "tools/godot/Godot_v4.7.2-stable_mono_win64.exe")
        schreiben(self.bestand, "project.godot", 'config_version=5\n[application]\nconfig/name="SweepIt3D"\nconfig/version="0.3.1"\n')
        schreiben(self.bestand, "tests/test_regeln.gd", "extends SceneTree\n")
        return exe

    def test_godot_bestand(self):
        self.godot()
        v = buendel.auslieferung_vorschlag(self.bestand)
        self.assertIn("tools/godot/Godot_v4.7.2-stable_mono_win64_console.exe", v["gesamtlauf_befehl"]["wert"])   # Konsole, aus tools/
        self.assertIn("--headless", v["gesamtlauf_befehl"]["wert"])
        self.assertIn("tests/", v["gesamtlauf_befehl"]["wert"])
        self.assertIn("Godot", v["gesamtlauf_befehl"]["grund"])
        self.assertEqual(v["version_datei"]["wert"], "project.godot")                        # config/version="0.3.1"
        self.assertEqual(v["changelog_datei"]["wert"], "CHANGELOG.md")
        self.assertIn("neu", v["changelog_datei"]["grund"])                                  # gibt es noch nicht: legt die Übernahme an

    def test_godot_starter_im_bestand_geht_vor(self):
        self.godot()
        schreiben(self.bestand, "godot.cmd", "@echo off\n")
        self.assertTrue(buendel.auslieferung_vorschlag(self.bestand)["gesamtlauf_befehl"]["wert"].startswith("godot.cmd "))

    def test_python_bestand(self):
        schreiben(self.bestand, "tests/test_kern.py", "import unittest\n")
        schreiben(self.bestand, "VERSION", "1.4.0\n")
        schreiben(self.bestand, "CHANGELOG.md", "# Changelog\n")
        v = buendel.auslieferung_vorschlag(self.bestand)
        self.assertEqual(v["gesamtlauf_befehl"]["wert"], buendel.GESAMTLAUF_SERIELL)
        self.assertEqual(v["version_datei"]["wert"], "VERSION")
        self.assertEqual(v["changelog_datei"]["wert"], "CHANGELOG.md")
        self.assertNotIn("neu", v["changelog_datei"]["grund"])

    def test_nichts_erkannt_kein_befehl_erfunden(self):
        v = buendel.auslieferung_vorschlag(self.bestand)                   # nur Markdown und ein Viewer
        self.assertNotIn("gesamtlauf_befehl", v)
        self.assertEqual(v["version_datei"]["wert"], "VERSION")

    def test_onboarding_schlaegt_vor_und_wahl_geht_ins_projekt(self):
        exe = self.godot()
        s = self.bestand_waehlen()
        for k in ("gesamtlauf_befehl", "version_datei", "changelog_datei"):
            self.assertIn(k, s["vorschlaege"], k)                                            # rechts mit „übernehmen“ (Knopf)
            self.assertIn(k, [f["feld"] for b in s["maske"] for f in b["felder"]])
            self.assertEqual(s["felder"][k], "")                                             # gesetzt erst nach der Wahl
        for k in ("gesamtlauf_befehl", "version_datei", "changelog_datei"):
            s = self.api("feld", feld=k, wert=s["vorschlaege"][k]["wert"])
        projekt, arbeit = os.path.join(self.wurzel, "SweepIt3D"), os.path.join(self.wurzel, "SweepIt3D-Arbeit")
        s = self.api("uebernahme", projektordner=projekt, arbeitsordner=arbeit)
        self.assertTrue(os.path.exists(os.path.join(projekt, "CHANGELOG.md")))              # fehlte: mit dem ersten Commit angelegt
        self.assertIn("CHANGELOG.md", git(projekt, "ls-files"))
        self.assertTrue(any("CHANGELOG.md" in x for x in s["uebernahme"]["schritte"]))
        r = aktionen.projekt_neu(self.con, {"name": "SweepIt3D", "ordner": projekt, "lead": "Chef", "arbeitsordner": arbeit,
                                            "onboarding": self.z["id"], **{k: s["felder"][k] for k in buendel.AUSLIEFERUNG}})
        npid = self.con.execute("SELECT id FROM projekt WHERE uid = ?", (r["uid"],)).fetchone()[0]
        e = einstellungen(self.con, npid)
        self.assertIn(os.path.relpath(exe, self.bestand).replace(os.sep, "/"), e["gesamtlauf_befehl"])
        self.assertEqual((e["version_datei"], e["changelog_datei"]), ("project.godot", "CHANGELOG.md"))
        self.assertEqual(buendel.auslieferung_fehlt(self.con, npid), [])


class Uebernahme(Fall):
    def test_git_fehlt_dann_wird_nichts_kopiert(self):
        self.bestand_waehlen()
        projekt = os.path.join(self.wurzel, "SweepIt3D")
        echt = oa._git_lauf

        def lauf(args, *a, **kw):
            if "--version" in args:
                raise FileNotFoundError("git")
            return echt(args, *a, **kw)
        with mock.patch.object(oa, "_git_lauf", lauf):
            with self.assertRaises(kern.AmwFehler) as e:
                self.api("uebernahme", projektordner=projekt)
        self.assertIn("Git", str(e.exception))
        self.assertFalse(os.path.exists(projekt))                                            # vorher geprüft: nichts angelegt

    def test_commit_scheitert_meldung_mit_dem_stand(self):
        self.bestand_waehlen()
        projekt = os.path.join(self.wurzel, "SweepIt3D")
        echt = oa._git_lauf

        def lauf(args, *a, **kw):
            if "commit" in args:
                return subprocess.CompletedProcess(args, 1, "", "fatal: kaputt")
            return echt(args, *a, **kw)
        with mock.patch.object(oa, "_git_lauf", lauf):
            with self.assertRaises(kern.AmwFehler) as e:
                self.api("uebernahme", projektordner=projekt)
        t = str(e.exception)
        self.assertIn(projekt, t)
        self.assertIn("kopiert", t)                                                          # was schon da ist
        self.assertIn("fatal: kaputt", t)
        self.assertIsNone(oa.laden(self.z["id"]).get("uebernahme"))

    def test_platz_wurzel_fehler_schon_im_kasten(self):
        arbeit = os.path.join(self.wurzel, "Plaetze-Shop")
        with db.schreiben(self.con):
            e = einstellungen(self.con, self.a) | {"platz_wurzel": arbeit}
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.a))
        s = self.bestand_waehlen()
        self.assertIsNone(s["arbeitsordner_fehler"])
        s = self.api("feld", feld="arbeitsordner", wert=os.path.join(arbeit, "SweepIt3D"))
        self.assertIn("Webshop", s["arbeitsordner_fehler"])                                  # vor „Ja“
        s = self.api("zeigen")
        self.assertIn("Webshop", s["arbeitsordner_fehler"])


class FuerDich(Fall):
    def setUp(self):
        super().setUp()
        self.projekt = os.path.join(self.wurzel, "Spielordner")
        schreiben(self.projekt, "tests/test_kern.py", "import unittest\n")
        schreiben(self.projekt, "VERSION", "0.1.0\n")
        kern.projekt_ordner_setzen(self.con, self.b, self.projekt)

    def paket(self):
        aid = planung.schritt_setzen(self.con, self.b, "TL", titel="Regeln", groesse="S", art="mechanisch")
        arbeitspaket.setzen(self.con, self.b, "TL", aid, art="p")
        return aid

    def fragen(self):
        return [f for f in kern.offene_fragen(self.con, self.b, an="entwickler") if f["von"] == "AMW"]

    def test_ohne_pakete_keine_frage(self):
        buendel.auslieferung_runde(self.con)
        self.assertEqual(self.fragen(), [])

    def test_frage_in_fuer_dich_antwort_a_setzt_alles(self):
        self.paket()
        self.assertEqual(buendel.auslieferung_fehlt(self.con, self.b), ["gesamtlauf_befehl", "version_datei", "changelog_datei"])
        buendel.auslieferung_runde(self.con)
        buendel.auslieferung_runde(self.con)                                                 # nie doppelt
        f = self.fragen()
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["empfehlung"], "A")
        self.assertIn(buendel.GESAMTLAUF_SERIELL, f[0]["optionen"])
        from amw import fuer_dich
        self.assertIn(f"F{f[0]['id']}", [e["id"] for e in fuer_dich.sammeln(self.con, self.b)["eintraege"] if e["art"] == "frage"])
        kern.frage_antworten(self.con, self.b, f[0]["id"], "option", "A", "workbench")
        e = einstellungen(self.con, self.b)
        self.assertEqual(e["gesamtlauf_befehl"], buendel.GESAMTLAUF_SERIELL)
        self.assertEqual((e["version_datei"], e["changelog_datei"]), ("VERSION", "CHANGELOG.md"))
        self.assertEqual(buendel.auslieferung_fehlt(self.con, self.b), [])
        buendel.auslieferung_runde(self.con)
        self.assertEqual(self.fragen(), [])

    def test_antwort_b_setzt_nichts_und_fragt_erst_am_naechsten_tag(self):
        self.paket()
        buendel.auslieferung_runde(self.con)
        kern.frage_antworten(self.con, self.b, self.fragen()[0]["id"], "option", "B", "workbench")
        self.assertNotIn("gesamtlauf_befehl", einstellungen(self.con, self.b))
        buendel.auslieferung_runde(self.con)
        self.assertEqual(self.fragen(), [])
        with mock.patch.object(db, "jetzt", return_value="2099-01-01T00:00:00Z"):
            buendel.auslieferung_runde(self.con)
        self.assertEqual(len(self.fragen()), 1)

    def test_antwort_eines_agenten_setzt_nichts(self):
        self.paket()
        buendel.auslieferung_runde(self.con)
        kern.frage_antworten(self.con, self.b, self.fragen()[0]["id"], "option", "A", "cli", von="TL")
        self.assertNotIn("gesamtlauf_befehl", einstellungen(self.con, self.b))              # ausführbarer Befehl: nur der Mensch

    def test_die_amw_mit_ihren_projektwerten_fragt_nie(self):
        amw_werte.setzen(self.con, self.b)                                                  # A3076: Projektwerte statt Vorgaben
        with mock.patch.object(einrichtung, "WURZEL", self.projekt):
            self.paket()
            self.assertEqual(buendel.auslieferung_fehlt(self.con, self.b), [])


if __name__ == "__main__":
    unittest.main()
