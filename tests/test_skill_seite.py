"""Paket 2878 (TH195 P13, Mockup D3872 abgenommen in F5621): Einstellungen › Skills – die Sammlung (lesen, neuer Skill, ändern mit
Fassung und Verlauf), die Zuordnung je Projekt (Paketart und Rolle → ein Skill), der Katalog aus den Quellen (Quellen-Liste, Katalog
holen nur auf Knopfdruck, Vorschlag mit Prüfung und Freigabe, Übernahme) und die Messwerte vorher/nachher (A2876).

Entscheidungen des Leads: F5624 = A – ein eigener Skill (auf der Seite angelegt) hat als Quelle die Konstante
skill_sammlung.EIGEN_QUELLE und als Stand „Fassung n“; zu jeder Änderung ein Beschluss wie bei den Richtlinien (A2877), der Verlauf
zeigt Fassung und Grund. Ändern, Holen, Quellen und Übernehmen nur am PC: die Wege liegen nur im POST der Workbench, nicht im
Abgleich – online nur lesen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from amw import aktionen, empfehlung, kern, skill_quellen as sq, skill_sammlung as ss, skill_zuordnung as sz, workbench
from tests.rundgang import OnlineRundgang, Rundgang
from tests.test_aktualisieren import Grund as LeereDb

QUELLE = "https://github.com/anthropics/skills"
STAND = "a" * 40
SITZUNG = ("AMW_AGENT", "CLAUDECODE", "CLAUDE_CODE_MESSAGING_SOCKET")
APACHE_ECHT = ("\n                                 Apache License\n                           Version 2.0, January 2004\n"
               "                        http://www.apache.org/licenses/\n\n"
               "   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION\n\n"
               "      (b) You must cause any modified files to carry prominent notices\n\n"
               "      (c) You must retain, in the Source form of any Derivative Works\n"
               "          that You distribute, all copyright, patent, trademark, and\n\n"
               "   APPENDIX: How to apply the Apache License to your work.\n\n"
               "   Copyright [yyyy] [name of copyright owner]\n")


def _schreiben(wurzel, rel, text):
    pfad = os.path.join(wurzel, *rel.split("/"))
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def bezug_anlegen(ordner):
    """Ein geholter Ordner wie von github.com/anthropics/skills: pdf (Apache, mit Skript), notizen (MIT, ohne Skript), einer ohne Lizenz."""
    _schreiben(ordner, "skills/pdf/SKILL.md", "---\nname: pdf\ndescription: Liest und schreibt PDF-Dateien. Auch Formulare.\n"
                                              "license: Proprietary. LICENSE.txt has complete terms\n---\n# PDF\n\nSo geht es.\n")
    _schreiben(ordner, "skills/pdf/LICENSE.txt", APACHE_ECHT)
    _schreiben(ordner, "skills/pdf/scripts/fill.py", "print('ausfüllen')\n")
    _schreiben(ordner, "skills/notizen/SKILL.md", "---\nname: notizen\ndescription: Schreibt Notizen.\nlicense: MIT\n---\n# Notizen\n\nKurz.\n")
    _schreiben(ordner, "skills/ohne/SKILL.md", "---\nname: ohne\ndescription: Ohne Lizenz.\n---\n# Ohne\n")


def katalog_ablegen(ordner, quelle=QUELLE, stand=STAND):
    """Wie nach „Katalog holen“: den gelesenen Katalog dort ablegen, wo die Seite ihn liest."""
    k = sq.katalog_lesen(ordner, {"quelle": quelle, "stand": stand})
    workbench.skill_katalog_speichern(k)
    return k


def mensch():
    """Der Mensch am PC: ohne Kennung einer Agenten-Sitzung in der Umgebung (die Tests selbst können aus einer laufen)."""
    return mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k not in SITZUNG}, clear=True)


class _Ort:
    """Eigener LOCALAPPDATA je Test (Quellen-Liste und abgelegter Katalog), dazu ein geholter Ordner."""

    def ort_anlegen(self):
        self.tmp = tempfile.mkdtemp(prefix="amw-skill-seite-")
        self.addCleanup(shutil.rmtree, self.tmp, True)          # type: ignore[attr-defined]
        p = mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.tmp, "lokal")})
        p.start()
        self.addCleanup(p.stop)                                  # type: ignore[attr-defined]
        m = mensch()
        m.start()
        self.addCleanup(m.stop)                                  # type: ignore[attr-defined]
        self.bezug = os.path.join(self.tmp, "bezug")
        bezug_anlegen(self.bezug)


def eigener_skill(con, name="godot-szenen", **kw):
    werte: dict = dict(wofuer="Baut Godot-Szenen.", art="fach", inhalt="# Godot\n\nSo baut man Szenen.\n",
                 kategorien={"taetigkeit": ["oberflaeche"], "rolle": ["Programmierer"], "projektart": []}, ebene="allgemein",
                 quelle=ss.EIGEN_QUELLE, stand="Fassung 1", urheber="Entwickler")
    werte.update(kw)
    return ss.anlegen(con, name, **werte)


class Daten(_Ort, LeereDb):
    def setUp(self):
        super().setUp()
        self.ort_anlegen()

    def beschluesse(self):
        return [dict(r) for r in self.con.execute("SELECT stichwort, regel, quelle, angelegt_von FROM beschluss ORDER BY id")]

    def api(self, weg, d):
        return workbench.skill_api(self.con, self.pid, "/api/skill/" + weg, d)

    def test_eigene_quelle_ist_eine_konstante(self):
        self.assertTrue(ss.EIGEN_QUELLE.strip())
        self.assertNotIn("://", ss.EIGEN_QUELLE)

    def test_leer(self):
        d = workbench.daten_skills(self.con, self.pid)
        self.assertEqual(d["sammlung"], [])
        self.assertEqual(d["paketarten"], list(empfehlung.ARTEN))     # A2967: die Arten der Aufgaben, nicht die Pakettypen
        self.assertEqual(d["quellen"], [QUELLE])
        self.assertEqual([(k["quelle"], k["geholt_utc"], k["eintraege"]) for k in d["kataloge"]], [(QUELLE, None, [])])
        self.assertEqual(d["messung"], [])
        self.assertEqual(d["eigen_quelle"], ss.EIGEN_QUELLE)
        self.assertEqual([p["id"] for p in d["projekte"]], [self.pid])

    def test_steht_in_den_einstellungen(self):
        eigener_skill(self.con)
        self.assertEqual(workbench.daten_einstellungen(self.con, self.pid)["skills"]["sammlung"],
                         workbench.daten_skills(self.con, self.pid)["sammlung"])

    def test_sammlung_mit_fassungen_und_eigen(self):
        eigener_skill(self.con)
        s = workbench.daten_skills(self.con, self.pid)["sammlung"][0]
        self.assertEqual((s["name"], s["fassung"], s["eigen"], s["stand"]), ("godot-szenen", 1, True, "Fassung 1"))
        self.assertEqual([f["fassung"] for f in s["fassungen"]], [1])

    def test_neuer_skill_eigene_quelle_und_beschluss(self):
        aus = self.api("anlegen", {"name": "godot-szenen", "wofuer": "Baut Godot-Szenen.", "inhalt": "So geht es.",
                                   "kategorien": {"taetigkeit": ["oberflaeche"], "rolle": ["Programmierer"], "projektart": []},
                                   "ebene": "allgemein", "projekte": [], "grund": "für GlassWorld"})
        self.assertEqual(aus["fassung"], 1)
        s = ss.lesen(self.con, "godot-szenen")
        assert s is not None
        self.assertEqual((s["art"], s["quelle"], s["stand"]), ("fach", ss.EIGEN_QUELLE, "Fassung 1"))
        b = self.beschluesse()
        self.assertEqual(len(b), 1)
        self.assertEqual(b[0]["stichwort"], "Skill godot-szenen")
        for teil in ("Fassung 1", "für GlassWorld"):
            self.assertIn(teil, b[0]["regel"])
        self.assertEqual(b[0]["angelegt_von"], kern.ENTWICKLER)

    def test_neuer_skill_ungueltig_oder_doppelt(self):
        eigener_skill(self.con)
        for d in ({"name": "godot-szenen", "wofuer": "Doppelt.", "inhalt": "x"},
                  {"name": "zwei-saetze", "wofuer": "Eins. Zwei.", "inhalt": "x"},
                  {"name": "leer", "wofuer": "Leer.", "inhalt": "  "},
                  {"name": "projekt-ohne", "wofuer": "Ohne Projekt.", "inhalt": "x", "ebene": "projekt", "projekte": []}):
            with self.subTest(d=d), self.assertRaises(kern.AmwFehler):
                self.api("anlegen", d)
        self.assertEqual(len(ss.liste(self.con)), 1)
        self.assertEqual(self.beschluesse(), [])

    def test_aendern_neue_fassung_stand_mitgezaehlt_grund_im_verlauf(self):
        eigener_skill(self.con)
        aus = self.api("aendern", {"name": "godot-szenen", "wofuer": "Baut Godot-Szenen und Szenenbäume.",
                                   "inhalt": "# Godot\n\nNeu.\n", "kategorien": {"taetigkeit": [], "rolle": [], "projektart": []},
                                   "ebene": "allgemein", "projekte": [], "grund": "Szenenbäume fehlten"})
        self.assertEqual(aus["fassung"], 2)
        s = ss.lesen(self.con, "godot-szenen")
        assert s is not None
        self.assertEqual((s["fassung"], s["stand"], s["inhalt"]), (2, "Fassung 2", "# Godot\n\nNeu.\n"))
        self.assertEqual(ss.lesen(self.con, "godot-szenen", 1)["inhalt"], "# Godot\n\nSo baut man Szenen.\n")   # type: ignore[index]
        v = workbench.daten_skills(self.con, self.pid)["sammlung"][0]["fassungen"]
        self.assertEqual([(f["fassung"], f["grund"]) for f in v], [(1, None), (2, "Szenenbäume fehlten")])

    def test_aendern_unveraendert_keine_fassung(self):
        eigener_skill(self.con)
        s = ss.lesen(self.con, "godot-szenen")
        assert s is not None
        with self.assertRaises(kern.AmwFehler):
            self.api("aendern", {k: s[k] for k in ("name", "wofuer", "inhalt", "kategorien", "ebene", "projekte")})
        self.assertEqual(ss.lesen(self.con, "godot-szenen")["fassung"], 1)   # type: ignore[index]
        self.assertEqual(self.beschluesse(), [])

    def test_aendern_uebernommener_behaelt_quelle_und_stand(self):
        ss.anlegen(self.con, "notizen", "Schreibt Notizen.", "fach", "alt", quelle=QUELLE, stand=STAND, lizenz="MIT", urheber="anthropics")
        self.api("aendern", {"name": "notizen", "wofuer": "Schreibt Notizen.", "inhalt": "neu",
                             "kategorien": {"taetigkeit": ["oberflaeche"], "rolle": [], "projektart": []}, "ebene": "allgemein", "projekte": []})
        s = ss.lesen(self.con, "notizen")
        assert s is not None
        self.assertEqual((s["fassung"], s["quelle"], s["stand"], s["inhalt"]), (2, QUELLE, STAND, "neu"))

    def test_zuordnung_festlegen_und_aufheben(self):
        eigener_skill(self.con)
        self.api("zuordnung", {"projekt": self.pid, "kategorie": "taetigkeit", "wert": "oberflaeche", "skill": "godot-szenen"})
        self.assertEqual(sz.skill_fuer(self.con, self.pid, "oberflaeche")["name"], "godot-szenen")   # type: ignore[index]
        p = workbench.daten_skills(self.con, self.pid)["projekte"][0]
        self.assertEqual(p["zuordnung"]["taetigkeit"], {"oberflaeche": ss.lesen(self.con, "godot-szenen")["id"]})   # type: ignore[index]
        self.api("zuordnung", {"projekt": self.pid, "kategorie": "taetigkeit", "wert": "oberflaeche", "skill": None})
        self.assertIsNone(sz.skill_fuer(self.con, self.pid, "oberflaeche"))
        with self.assertRaises(kern.AmwFehler):                  # führt die Paketart nicht
            self.api("zuordnung", {"projekt": self.pid, "kategorie": "taetigkeit", "wert": "konzept", "skill": "godot-szenen"})

    def test_pakettyp_nicht_zuzuordnen(self):
        """A2967: die Zuordnung nimmt nur die Arten der Aufgaben – ein Pakettyp-Wert wird abgewiesen."""
        eigener_skill(self.con, kategorien={"taetigkeit": ["oberflaeche", "normal"], "rolle": [], "projektart": []})
        with self.assertRaises(kern.AmwFehler):
            self.api("zuordnung", {"projekt": self.pid, "kategorie": "taetigkeit", "wert": "normal", "skill": "godot-szenen"})
        self.assertEqual(workbench.daten_skills(self.con, self.pid)["projekte"][0]["zuordnung"]["taetigkeit"], {})

    def test_texte_der_pakettypen_entfernt(self):
        """A2967 (KR28): die Seite beschriftet mit den vorhandenen Texten der Arten (ga_*); sk_pa_* gibt es nicht mehr."""
        hier = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench")
        for sprache in ("de", "en"):
            with open(os.path.join(hier, "texte", f"{sprache}.json"), encoding="utf-8") as f:
                texte = json.load(f)
            self.assertEqual([k for k in texte if k.startswith("sk_pa_")], [])
            self.assertEqual([a for a in empfehlung.ARTEN if not texte.get("ga_" + a)], [])
        with open(os.path.join(hier, "skript", "skills.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn("sk_pa_", js)

    def test_quellen_dazu_und_weg(self):
        self.assertEqual(self.api("quelle", {"quelle": self.bezug})["quellen"], [QUELLE, os.path.normpath(self.bezug)])
        self.assertEqual(sq.laden(), [QUELLE, os.path.normpath(self.bezug)])
        self.assertEqual(self.api("quelle", {"quelle": QUELLE, "weg": True})["quellen"], [os.path.normpath(self.bezug)])
        with self.assertRaises(kern.AmwFehler):
            self.api("quelle", {"quelle": "ftp://nein"})

    def test_katalog_holen_legt_ab_und_zeigt(self):
        k = sq.katalog_lesen(self.bezug, {"quelle": QUELLE, "stand": STAND})
        with mock.patch.object(sq, "katalog_holen", return_value=k) as holen:
            aus = self.api("holen", {"quelle": QUELLE})
        holen.assert_called_once_with(QUELLE, am_pc=True)
        self.assertEqual((aus["eintraege"], aus["abgelehnt"]), (2, 1))
        kat = workbench.daten_skills(self.con, self.pid)["kataloge"][0]
        self.assertEqual(kat["stand"], STAND)
        self.assertTrue(kat["geholt_utc"])
        e = {x["name"]: x for x in kat["eintraege"]}
        self.assertEqual(sorted(e), ["notizen", "pdf"])
        self.assertEqual((e["pdf"]["wofuer"], e["pdf"]["skripte"], e["pdf"]["in_sammlung"]),
                         ("Liest und schreibt PDF-Dateien.", ["scripts/fill.py"], False))
        self.assertEqual([a["pfad"] for a in kat["abgelehnt"]], ["skills/ohne"])
        self.assertNotIn("ordner", kat)                          # kein Pfad dieses PCs in den Daten der Seite

    def test_holen_nur_auf_knopf(self):
        """Die Seite holt nie von selbst: Daten lesen ruft holen nicht auf."""
        with mock.patch.object(sq, "holen", side_effect=AssertionError("geholt")) as holen:
            workbench.daten_skills(self.con, self.pid)
            workbench.daten_einstellungen(self.con, self.pid)
        holen.assert_not_called()

    def test_vorschlag_und_uebernahme_mit_skripten(self):
        katalog_ablegen(self.bezug)
        v = self.api("vorschlag", {"quelle": QUELLE, "name": "pdf", "art": "neu"})
        self.assertTrue(v["uebernehmbar"], v["gruende"])
        self.assertEqual((v["urheber"], v["stand"], v["skripte"]), ("anthropics", STAND, ["scripts/fill.py"]))
        self.assertIn("Apache License", v["lizenztext"])
        frei = {"quelle": QUELLE, "name": "pdf", "art": "neu", "fingerabdruck": v["fingerabdruck"], "wofuer": "Liest PDF-Dateien.",
                "kategorien": {"taetigkeit": ["oberflaeche"], "rolle": [], "projektart": []}, "ebene": "allgemein", "projekte": []}
        with self.assertRaises(kern.AmwFehler):                  # Skripte nicht gelesen
            self.api("uebernehmen", dict(frei, skripte_gelesen=False))
        self.assertIsNone(ss.lesen(self.con, "pdf"))
        aus = self.api("uebernehmen", dict(frei, skripte_gelesen=True))
        self.assertEqual((aus["name"], aus["fassung"]), ("pdf", 1))
        s = ss.lesen(self.con, "pdf")
        assert s is not None
        self.assertEqual((s["quelle"], s["stand"], s["urheber"], s["wofuer"]), (QUELLE, STAND, "anthropics", "Liest PDF-Dateien."))
        self.assertIn("Skill pdf", [b["stichwort"] for b in self.beschluesse()])
        e = {x["name"]: x for x in workbench.daten_skills(self.con, self.pid)["kataloge"][0]["eintraege"]}
        self.assertTrue(e["pdf"]["in_sammlung"])

    def test_uebernahme_mit_anderem_fingerabdruck_nicht(self):
        katalog_ablegen(self.bezug)
        v = self.api("vorschlag", {"quelle": QUELLE, "name": "notizen", "art": "neu"})
        _schreiben(self.bezug, "skills/notizen/SKILL.md", "---\nname: notizen\ndescription: Schreibt Notizen.\nlicense: MIT\n---\nAnders.\n")
        with self.assertRaises(kern.AmwFehler):
            self.api("uebernehmen", {"quelle": QUELLE, "name": "notizen", "art": "neu", "fingerabdruck": v["fingerabdruck"]})
        self.assertIsNone(ss.lesen(self.con, "notizen"))

    def test_update_vorschlag_zeigt_unterschied(self):
        katalog_ablegen(self.bezug)
        ss.anlegen(self.con, "notizen", "Schreibt Notizen.", "fach", "alt", quelle=QUELLE, stand="b" * 40, lizenz="MIT", urheber="anthropics")
        v = self.api("vorschlag", {"quelle": QUELLE, "name": "notizen", "art": "update"})
        self.assertIn("Stand: " + "b" * 40, v["unterschied"])

    def test_ohne_katalog_kein_vorschlag(self):
        with self.assertRaises(kern.AmwFehler):
            self.api("vorschlag", {"quelle": QUELLE, "name": "pdf", "art": "neu"})

    def test_aus_einer_agenten_sitzung_nur_ueber_die_workbench(self):
        """F5626: der Weg der Workbench gilt als der Mensch am PC (am_pc, nur dort gesetzt) – auch wenn der Dienst eine Umgebung
        einer Agenten-Sitzung geerbt hat. Dieselben Aufrufe ohne am_pc (Befehlszeile, andere Module) bleiben abgewiesen."""
        from amw import skill_uebernahme as su
        k = katalog_ablegen(self.bezug)
        with mock.patch.dict(os.environ, {"AMW_AGENT": "CC1", "CLAUDECODE": "1"}):
            v = su.vorschlagen(self.con, k, "notizen")
            for tun in (lambda: su.uebernehmen(self.con, k, su.freigabe(v)), lambda: sq.dazu(self.bezug), lambda: sq.weg(QUELLE),
                        lambda: sq.holen(QUELLE), lambda: sq.katalog_holen(QUELLE)):
                with self.assertRaises(PermissionError):
                    tun()
            self.assertEqual(sq.main(["dazu", self.bezug]), 1)
            self.assertIsNone(ss.lesen(self.con, "notizen"))
            self.assertEqual(sq.laden(), [QUELLE])
            aus = self.api("uebernehmen", {"quelle": QUELLE, "name": "notizen", "art": "neu", "fingerabdruck": v.fingerabdruck})
            self.assertEqual(aus["fassung"], 1)
            self.assertEqual(self.api("quelle", {"quelle": self.bezug})["quellen"], [QUELLE, os.path.normpath(self.bezug)])

    def test_messwerte_je_skill(self):
        eigener_skill(self.con)
        m = workbench.daten_skills(self.con, self.pid)["messung"]
        self.assertEqual([(x["skill"], x["paketart"]) for x in m], [("godot-szenen", "oberflaeche")])
        self.assertEqual((m[0]["vorher"]["n"], m[0]["nachher"]["n"]), (0, 0))

    def test_online_nur_das_eigene_projekt(self):
        """F5627: der Online-Abgleich der Einstellungen enthält keinen fremden Projektnamen und keine fremde Projekt-id – auch nicht
        in den Projekten eines Skills oder im Grund eines fremden Projekts; am PC bleiben alle."""
        from amw import abgleich, db
        with db.schreiben(self.con):
            fremd = db.einfuegen(self.con, "projekt", name="FremdesProjektX", angelegt_utc=db.jetzt())
        eigener_skill(self.con, "beide", ebene="projekt", projekte=[self.pid, fremd])
        workbench.skill_api(self.con, fremd, "/api/skill/aendern", {"name": "beide", "wofuer": "Neu.", "inhalt": "x", "ebene": "projekt",
                                                                    "projekte": [self.pid, fremd], "grund": "wegen FremdesProjektX"})
        pc = workbench.daten_skills(self.con, self.pid)
        self.assertEqual({p["id"] for p in pc["projekte"]}, {self.pid, fremd})
        self.assertEqual(pc["sammlung"][0]["projekte"], [self.pid, fremd])
        self.assertEqual(pc["sammlung"][0]["fassungen"][1]["grund"], "wegen FremdesProjektX")
        on = abgleich.ansichten(self.con, self.pid)["/api/einstellungen"]["skills"]
        self.assertEqual([p["id"] for p in on["projekte"]], [self.pid])
        self.assertEqual(on["sammlung"][0]["projekte"], [self.pid])
        self.assertIsNone(on["sammlung"][0]["fassungen"][1]["grund"])
        self.assertNotIn("FremdesProjektX", json.dumps(on, ensure_ascii=False))
        self.assertNotIn(fremd, [p["id"] for p in on["projekte"]] + on["sammlung"][0]["projekte"])

    def test_online_kein_weg(self):
        """Die Wege liegen nur in der Workbench am PC – über den Abgleich (Online-Seite) kommen sie nicht an."""
        for weg in ("anlegen", "aendern", "zuordnung", "quelle", "holen", "vorschlag", "uebernehmen"):
            with self.subTest(weg=weg), self.assertRaises((aktionen.Ungueltig, LookupError, kern.AmwFehler)):
                aktionen.ausfuehren(self.con, self.pid, "/api/skill/" + weg, {"name": "x", "quelle": QUELLE}, kanal="netz")
        self.assertEqual(ss.liste(self.con), [])


class Zugang(_Ort, LeereDb):
    """F5626: über HTTP – mit Schlüssel der Workbench geht der Weg auch mit Agenten-Umgebung im Prozess durch, ohne Schlüssel nicht."""

    def setUp(self):
        super().setUp()
        self.ort_anlegen()
        from tests.test_aktualisieren import freier_port
        self.port = freier_port()
        self.srv = workbench.starten(self.port)
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.token = self.anfrage("GET", "/")[1].split('const TOKEN = "', 1)[1].split('"', 1)[0]

    def anfrage(self, methode, weg, daten=None, kopf=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(methode, weg, body=json.dumps(daten).encode() if daten is not None else None,
                  headers={"Content-Type": "application/json", **(kopf or {})})
        r = c.getresponse()
        text = r.read().decode("utf-8")
        c.close()
        return r.status, text

    def test_mit_schluessel_auch_mit_agenten_umgebung(self):
        katalog_ablegen(self.bezug)
        with mock.patch.dict(os.environ, {"AMW_AGENT": "CC1", "CLAUDECODE": "1"}):
            st, text = self.anfrage("POST", "/api/skill/quelle", {"quelle": self.bezug}, {"X-AMW-Token": self.token})
            self.assertEqual(st, 200, text)
            st, text = self.anfrage("POST", "/api/skill/vorschlag", {"quelle": QUELLE, "name": "notizen", "art": "neu"}, {"X-AMW-Token": self.token})
            self.assertEqual(st, 200, text)
            st, text = self.anfrage("POST", "/api/skill/uebernehmen", {"quelle": QUELLE, "name": "notizen", "art": "neu",
                                    "fingerabdruck": json.loads(text)["fingerabdruck"]}, {"X-AMW-Token": self.token})
            self.assertEqual(st, 200, text)
        self.assertEqual(sq.laden(), [QUELLE, os.path.normpath(self.bezug)])
        self.assertIsNotNone(ss.lesen(self.con, "notizen"))

    def test_ohne_schluessel_abgewiesen(self):
        katalog_ablegen(self.bezug)
        v = json.loads(self.anfrage("POST", "/api/skill/vorschlag", {"quelle": QUELLE, "name": "notizen", "art": "neu"},
                                    {"X-AMW-Token": self.token})[1])
        for kopf in ({}, {"X-AMW-Token": "falsch"}, {"X-AMW-Token": self.token, "Origin": "http://boese.example"}):
            with self.subTest(kopf=kopf):
                self.assertEqual(self.anfrage("POST", "/api/skill/quelle", {"quelle": self.bezug}, kopf)[0], 403)
                self.assertEqual(self.anfrage("POST", "/api/skill/uebernehmen", {"quelle": QUELLE, "name": "notizen", "art": "neu",
                                                                                  "fingerabdruck": v["fingerabdruck"]}, kopf)[0], 403)
        self.assertEqual(sq.laden(), [QUELLE])
        self.assertIsNone(ss.lesen(self.con, "notizen"))


KARTE = ".eg-inhalt[data-g=skills]"
TOAST = "[...document.querySelectorAll('.toast')].map(x => x.textContent).join(' ')"   # nicht body: dort stehen alle Texte im Skript
BEREIT = f"document.querySelector('{KARTE} .sk-karte') && !document.getElementById('ladeanzeige')"


class _Seite(_Ort, Rundgang):
    def daten(self):
        super().daten()
        self.ort_anlegen()
        eigener_skill(self.con)
        katalog_ablegen(self.bezug)

    def reiter(self, n):
        self.tab.js(f"document.querySelectorAll('{KARTE} .reiter button')[{n}].click()")

    def zeile(self, name):
        return f"document.querySelector('{KARTE} .sk-zeile[data-k=\"{name}\"]')"

    def knopf(self, text, wo=KARTE):
        self.tab.js(f"[...document.querySelectorAll('{wo} button')].find(b => b.textContent.startsWith({text!r})).click()")


class Sammlung(_Seite):
    def test_gruppe_nach_richtlinien_und_vier_reiter(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        gruppen = self.tab.js("[...document.querySelectorAll('.eg-liste .eg-zeile')].map(b => b.dataset.g)")
        self.assertEqual(gruppen[gruppen.index("richtlinien") + 1], "skills")
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{KARTE} .reiter button')].map(b => b.textContent)"),
                         ["Sammlung 1", "Zuordnung", "Katalog 2", "Messwerte"])
        self.assertNotIn("null", self.tab.js(f"document.querySelector('{KARTE} .sk-karte').textContent"))

    def test_aufgeklappt_eigener_skill(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        self.tab.js(f"{self.zeile('godot-szenen')}.querySelector('summary').click()")
        self.warten(f"{self.zeile('godot-szenen')}.open")
        innen = self.tab.js(f"{self.zeile('godot-szenen')}.textContent")
        for teil in ("Baut Godot-Szenen.", "Eigener Skill der AMW", "Programmierer", "Oberfläche", "Fassung 1"):
            self.assertIn(teil, innen)
        self.assertNotIn(ss.EIGEN_QUELLE, innen)                 # erkannt an der Konstante, nicht als Quelle gezeigt

    def test_aendern_neue_fassung_verlauf_mit_grund(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        z = self.zeile("godot-szenen")
        self.tab.js(f"{z}.querySelector('summary').click()")
        self.knopf("Ändern", f"{KARTE} .sk-zeile")
        self.warten(f"{z}.querySelector('.sk-formular textarea')")
        self.assertEqual(self.tab.js(f"{z}.querySelector('.sk-formular .knopf.haupt').textContent"), "Als Fassung 2 speichern")
        self.tab.js(f"(() => {{ const f = {z}.querySelector('.sk-formular'); f.querySelector('textarea').value = 'Neu.';"
                    " f.querySelector('input[name=grund]').value = 'kürzer'; f.querySelector('.knopf.haupt').click(); })()")
        self.warten(f"{z} && {z}.querySelector('.rl-fassung').textContent === 'Fassung 2'")
        self.assertEqual(ss.lesen(self.con, "godot-szenen")["inhalt"], "Neu.")   # type: ignore[index]
        self.warten(f"{TOAST}.includes('godot-szenen – Fassung 2 gespeichert.')")
        self.warten(f"{z}.querySelector('.rl-verlauf')")
        verlauf = self.tab.js(f"{z}.querySelector('.rl-verlauf').textContent")
        for teil in ("Fassung 2", "kürzer", "Fassung 1"):
            self.assertIn(teil, verlauf)

    def test_neuer_skill(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        self.knopf("Neuer Skill")
        f = f"document.querySelector('{KARTE} .sk-vorschlag .sk-formular')"
        self.warten(f)
        self.tab.js(f"(() => {{ const f = {f}; f.querySelector('input[name=name]').value = 'tests-schreiben';"
                    " f.querySelector('input[name=wofuer]').value = 'Schreibt Tests zuerst.'; f.querySelector('textarea').value = 'Erst rot.';"
                    " f.querySelector('.knopf.haupt').click(); })()")
        self.warten(self.zeile("tests-schreiben"))
        s = ss.lesen(self.con, "tests-schreiben")
        assert s is not None
        self.assertEqual((s["quelle"], s["stand"]), (ss.EIGEN_QUELLE, "Fassung 1"))

    def test_neuer_skill_name_ungueltig(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        self.knopf("Neuer Skill")
        f = f"document.querySelector('{KARTE} .sk-vorschlag .sk-formular')"
        self.warten(f)
        self.tab.js(f"(() => {{ const f = {f}; f.querySelector('input[name=name]').value = 'Mit Leerzeichen';"
                    " f.querySelector('input[name=wofuer]').value = 'Eins.'; f.querySelector('textarea').value = 'x';"
                    " f.querySelector('.knopf.haupt').click(); })()")
        self.warten(f"{f}.querySelector('.feld-meldung').textContent.includes('Kleinbuchstaben')")
        self.assertEqual(len(ss.liste(self.con)), 1)

    def test_rundgang(self):
        auf = f"(() => {{ {self.zeile('godot-szenen')}.querySelector('summary').click(); }})()"
        self.ueberall("einstellungen-skills", "a2878-skills", bereit=BEREIT, tun=auf, danach=f"{self.zeile('godot-szenen')}.open")


class Zuordnung(_Seite):
    def test_paketart_zuordnen(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        self.reiter(1)
        sel = f"document.querySelector('{KARTE} .sk-zuo select[data-wert=oberflaeche]')"
        self.warten(sel)
        self.tab.js(f"(() => {{ const s = {sel}; s.value = 'godot-szenen'; s.dispatchEvent(new Event('change')); }})()")
        self.warten(f"{TOAST}.includes('Zuordnung gespeichert.')")
        self.assertEqual(sz.skill_fuer(self.con, self.pid, "oberflaeche")["name"], "godot-szenen")   # type: ignore[index]
        self.assertTrue(self.tab.js(f"document.querySelector('{KARTE} .sk-zuo select[data-wert=\"konzept\"]').disabled"))
        beschriftung = self.tab.js(f"[...document.querySelectorAll('{KARTE} .sk-zuo select[data-wert]')].map(s => s.dataset.wert)")
        self.assertEqual(beschriftung[:len(empfehlung.ARTEN)], list(empfehlung.ARTEN))        # A2967: die Arten, keine Pakettypen
        text = self.tab.js(f"document.querySelector('{KARTE} .sk-zuo').textContent")
        for teil in ("Oberfläche", "Fehlersuche", "Architektur/Konzept"):
            self.assertIn(teil, text)
        for alt in ("Normal", "Tests schreiben", "Tests ergänzen"):
            self.assertNotIn(alt, text)

    def test_rundgang(self):
        self.ueberall("einstellungen-skills", "a2878-zuordnung", bereit=BEREIT, tun=f"document.querySelectorAll('{KARTE} .reiter button')[1].click()",
                      danach=f"document.querySelector('{KARTE} .sk-zuo')")


class Katalog(_Seite):
    def test_katalog_mit_quellen_und_abgelehnten(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        self.reiter(2)
        self.warten(f"document.querySelector('{KARTE} .sk-quellen')")
        text = self.tab.js(f"document.querySelector('{KARTE} .sk-karte').textContent")
        for teil in (QUELLE, "Katalog holen", "pdf", "notizen", "Nicht übernehmbar (1)", "1 Skript"):
            self.assertIn(teil, text)

    def test_holen_nur_auf_knopf(self):
        k = sq.katalog_lesen(self.bezug, {"quelle": QUELLE, "stand": STAND})
        with mock.patch.object(sq, "katalog_holen", return_value=k) as holen:
            self.oeffnen("einstellungen-skills", BEREIT)
            self.reiter(2)
            self.warten(f"document.querySelector('{KARTE} .sk-quellen')")
            holen.assert_not_called()
            self.knopf("Katalog holen")
            self.warten(f"{TOAST}.includes('Katalog geholt: 2 übernehmbar, 1 nicht.')")
            holen.assert_called_once_with(QUELLE, am_pc=True)

    def test_vorschlag_skripte_gelesen_dann_uebernehmen(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        self.reiter(2)
        z = f"document.querySelector('{KARTE} .sk-katalog[data-k=pdf]')"
        self.warten(z)
        self.tab.js(f"[...{z}.querySelectorAll('button')].find(b => b.textContent.startsWith('Prüfen und übernehmen')).click()")
        v = f"{z}.querySelector('.sk-vorschlag')"
        self.warten(f"{v} && {v}.querySelector('.sk-skripte')")
        text = self.tab.js(f"{v}.textContent")
        for teil in ("anthropics", STAND[:12], "scripts/fill.py", "Ich habe die Skripte gelesen", "Apache", "Enthält 1 Skript."):
            self.assertIn(teil, text)
        self.assertNotIn("1 Skripte", text)                      # P1950 (3): Einzahl
        frei = f"{v}.querySelector('.knopf.haupt')"
        self.assertTrue(self.tab.js(f"{frei}.disabled"))
        self.tab.js(f"(() => {{ const h = {v}.querySelector('input[name=gelesen]'); h.checked = true; h.dispatchEvent(new Event('change')); }})()")
        self.assertFalse(self.tab.js(f"{frei}.disabled"))
        self.tab.js(f"{frei}.click()")
        self.warten(f"{TOAST}.includes('pdf – übernommen als Fassung 1.')")
        s = ss.lesen(self.con, "pdf")
        assert s is not None
        self.assertEqual((s["urheber"], s["stand"]), ("anthropics", STAND))

    def test_rundgang(self):
        self.ueberall("einstellungen-skills", "a2878-katalog", bereit=BEREIT, tun=f"document.querySelectorAll('{KARTE} .reiter button')[2].click()",
                      danach=f"document.querySelector('{KARTE} .sk-quellen')")


class Messwerte(_Seite):
    def test_tabelle_vorher_nachher(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        self.reiter(3)
        self.warten(f"document.querySelector('{KARTE} .sk-mess')")
        text = self.tab.js(f"document.querySelector('{KARTE} .sk-mess').textContent")
        for teil in ("Oberfläche", "vorher", "nachher", "Kosten (Median)"):
            self.assertIn(teil, text)
        self.assertEqual(self.tab.js(f"[...document.querySelectorAll('{KARTE} .sk-mess tbody td:first-child b')].map(b => b.textContent)"),
                         ["Oberfläche – vorher", "Oberfläche – nachher"])   # P1950 (2): vorher/nachher in der Überschrift des Blocks

    def test_handy_knopf_verdeckt_nichts(self):
        """P1950 (2), Bild D3882: am Handy lag die letzte Zeile unter dem runden Knopf rechts unten – ganz nach unten gescrollt steht
        sie darüber."""
        self.groesse("handy")
        self.oeffnen("einstellungen-skills", BEREIT)
        self.reiter(3)
        self.warten(f"document.querySelector('{KARTE} .sk-mess')")
        self.tab.js("for (const e of document.querySelectorAll('*')) if (e.scrollHeight > e.clientHeight + 1) e.scrollTop = e.scrollHeight;"
                    " window.scrollTo(0, document.documentElement.scrollHeight);")
        import time
        time.sleep(0.3)
        unten, knopf = self.tab.js(f"[[...document.querySelectorAll('{KARTE} .sk-mess tr')].at(-1).getBoundingClientRect().bottom,"
                                   " document.querySelector('.bg-icon').getBoundingClientRect().top]")
        self.assertLessEqual(unten, knopf)

    def test_rundgang(self):
        """Bild L8527: am Handy scrollte die Tabelle seitwärts (TH156 Regel 8) – dort steht jede Zeile als Block mit Beschriftung."""
        self.ueberall("einstellungen-skills", "a2878-messwerte", bereit=BEREIT, tun=f"document.querySelectorAll('{KARTE} .reiter button')[3].click()",
                      danach=f"document.querySelector('{KARTE} .sk-mess')")


class Online(_Ort, OnlineRundgang):
    def daten(self):
        super().daten()
        self.ort_anlegen()
        eigener_skill(self.con)

    def test_online_lesen_ohne_aendern(self):
        self.oeffnen("einstellungen-skills", BEREIT)
        z = f"document.querySelector('{KARTE} .sk-zeile[data-k=\"godot-szenen\"]')"
        self.tab.js(f"{z}.querySelector('summary').click()")
        self.warten(f"{z}.open")
        self.assertEqual(self.tab.js(f"[...{z}.querySelectorAll('.rl-knoepfe button')].map(b => b.textContent.split(' ')[0])"), ["Verlauf"])
        karte = self.tab.js(f"document.querySelector('{KARTE} .sk-karte').textContent")
        self.assertIn("Nur am PC änderbar", karte)
        self.assertNotIn("Neuer Skill", karte)
        self.assertEqual(json.loads(json.dumps(ss.lesen(self.con, "godot-szenen")))["fassung"], 1)

    def test_online_keine_fremden_projekte(self):
        """Projekte getrennt (F5627): online steht nur das eigene Projekt – kein fremder Projektname, auch nicht in der Zuordnung."""
        from amw import db
        with db.schreiben(self.con):
            fremd = db.einfuegen(self.con, "projekt", name="FremdesProjektX", angelegt_utc=db.jetzt())
        ss.anlegen(self.con, "nur-fremd", "Nur für das fremde Projekt.", "fach", "x", ebene="projekt", projekte=[fremd],
                   quelle=ss.EIGEN_QUELLE, stand="Fassung 1")
        self.ab.hochladen(alle=True)                            # wie der Abgleich des PCs
        self.oeffnen("einstellungen-skills", BEREIT)
        self.tab.js(f"document.querySelectorAll('{KARTE} .reiter button')[1].click()")
        self.warten(f"document.querySelector('{KARTE} .sk-zuo')")
        self.assertNotIn("FremdesProjektX", self.tab.js("document.body.textContent"))
        import sqlite3                                           # die Test-Datei der Online-Seite (nicht amw.db)
        c = sqlite3.connect(os.path.join(self.ordner.name, "online.db"))
        try:
            roh = [r[0] for r in c.execute("SELECT inhalt FROM ansicht WHERE weg LIKE '%einstellungen%'")]
        finally:
            c.close()
        self.assertTrue(roh)
        self.assertNotIn("FremdesProjektX", " ".join(roh))


if __name__ == "__main__":
    unittest.main()
