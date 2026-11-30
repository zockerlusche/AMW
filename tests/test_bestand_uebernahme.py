"""A2110 (TH160, Marcel 29.11.): Neues Projekt aus vorhandenem Bestand – ein Lese-Agent sichtet Projekt- und Arbeitsordner.

Vorschau mit geschätzten Kosten (nichts geschrieben) → Start nur danach → Lese-Lauf nur lesend nach der Vorlage, Antwort als TEXT
(JSON, wie A2029) → Prüfung gegen Schema und Verzeichnis → Sichtungsbericht und Vorschlag → erst nach dem Bestätigen des
Menschen bzw. des Co die Themen, je Thema einzeln mit Quelle (Vorlage des Leads: Gegenleser und Freigabe wie immer), der Bestand
als Dokument im Pflicht-Kontext. Die Ordner bleiben unverändert (Prüfsummen vorher/nachher)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import hashlib
import json
import os
import shutil
import sys
import unittest
from unittest import mock

from amw import abnahme, aktionen, bestand_lesen, kern, themen
from tests.rundgang import Rundgang
from tests.test_themen_bereich import Grund


def _stand(con, pid):
    """Die jüngste Sichtung – im Test gibt es sie immer."""
    st = bestand_lesen.stand(con, pid)
    assert st is not None
    return st


ATTRAPPE = [sys.executable, "-X", "utf8", os.path.join(os.path.dirname(os.path.abspath(__file__)), "arbeiter_attrappe.py")]

ANTWORT = {
    "gefunden": [{"art": "konzepttext", "datei": "projekt/konzept.md", "kurz": "Spielidee und Ablauf."},
                 {"art": "notiz", "datei": "arbeit/entwurf.md", "kurz": "Entwurf der Steuerung."},
                 {"art": "asset", "datei": "projekt/modelle/schiff.fbx", "kurz": "3D-Modell des Schiffs."}],
    "themen": [{"name": "Spielidee", "quellen": [{"datei": "projekt/konzept.md", "abschnitt": "Idee"}], "text": "Ein Schiff im Glas."},
               {"name": "Steuerung", "quellen": [{"datei": "arbeit/entwurf.md", "abschnitt": None},
                                                 {"datei": "projekt/notizen/idee.txt", "abschnitt": None}],
                "text": "Wischen lenkt, Tippen bremst."},
               {"name": "Erfunden", "quellen": [{"datei": "projekt/gibt-es-nicht.md", "abschnitt": None}], "text": "x"}],
    "bestand": [{"datei": "projekt/modelle", "art": "3d", "zweck": "Modelle der Schiffe."},
                {"datei": "projekt/bilder/logo.png", "art": "bild", "zweck": "Logo."},
                {"datei": "projekt/nirgends.png", "art": "bild", "zweck": "erfunden"}],
    "fragen": ["Welche Fassung der Steuerung gilt – entwurf.md oder idee.txt?"],
}


class Bestand(Grund):
    def setUp(self):
        super().setUp()
        u = mock.patch.dict(os.environ)
        u.start()
        self.addCleanup(u.stop)
        os.environ.pop("AMW_BESTAND_AUS", None)                    # hier ausdrücklich an – gestartet wird nur die Attrappe
        self.gestartet = []
        s = mock.patch.object(bestand_lesen, "STARTER", side_effect=lambda *a: self.gestartet.append(a) or 4712)
        s.start()
        self.addCleanup(s.stop)
        self.p = os.path.join(self.ordner.name, "spiel")
        self.dateien = {"konzept.md": "# Spiel\n\n## Idee\n\nEin Schiff im Glas.\n\n## Ablauf\n\nDrei Runden.\n",
                        "notizen/idee.txt": "Wischen lenkt.\n", "modelle/schiff.fbx": b"\x00FBX\x01" * 10,
                        "bilder/logo.png": b"\x89PNG\r\n" + b"\x00" * 20, "arbeit/entwurf.md": "# Steuerung\n\nTippen bremst.\n",
                        ".git/HEAD": "ref: refs/heads/main\n", "node_modules/x/readme.md": "fremd\n", ".geheim/notiz.md": "nie\n"}
        for name, inhalt in self.dateien.items():
            pfad = os.path.join(self.p, *name.split("/"))
            os.makedirs(os.path.dirname(pfad), exist_ok=True)
            with open(pfad, "wb") as f:
                f.write(inhalt if isinstance(inhalt, bytes) else inhalt.encode("utf-8"))
        self.vorher = self.summen()

    def summen(self):
        aus = {}
        for ort, _, namen in os.walk(self.p):
            for n in namen:
                with open(os.path.join(ort, n), "rb") as f:
                    aus[os.path.relpath(os.path.join(ort, n), self.p)] = hashlib.sha256(f.read()).hexdigest()
        return aus

    def ereignisse(self):
        return self.con.execute("SELECT count(*) FROM plan_ereignis").fetchone()[0]

    def gesichtet(self, antwort=None, von=kern.ENTWICKLER):
        r = bestand_lesen.starten(self.con, self.pid, von, self.p, "arbeit", usd_gesehen="unbekannt")
        v = bestand_lesen.verzeichnis(self.p, "arbeit")
        aus = bestand_lesen.auswerten("```json\n" + json.dumps(antwort or ANTWORT, ensure_ascii=False) + "\n```", v, 0.42)
        bestand_lesen.abschliessen(self.con, self.pid, r["sichtung"], aus, lauf=31, zeichen=v["zeichen"])
        return r["sichtung"]


class Vorschau(Bestand):
    def test_verzeichnis_nur_lesen_arbeitsordner_einmal_auslassen(self):
        v = bestand_lesen.verzeichnis(self.p, "arbeit")
        pfade = [d["pfad"] for d in v["dateien"]]
        self.assertEqual(pfade, ["arbeit/entwurf.md", "projekt/bilder/logo.png", "projekt/konzept.md", "projekt/modelle/schiff.fbx",
                                 "projekt/notizen/idee.txt"])                                  # .git, node_modules, .geheim nicht
        self.assertEqual([d["pfad"] for d in v["dateien"] if d["text"]],
                         ["arbeit/entwurf.md", "projekt/konzept.md", "projekt/notizen/idee.txt"])
        self.assertEqual(v["zeichen"], sum(len(self.dateien[k]) for k in ("konzept.md", "notizen/idee.txt", "arbeit/entwurf.md")))
        self.assertEqual(self.summen(), self.vorher)
        ohne = bestand_lesen.verzeichnis(self.p)                                                # Arbeitsordner fehlt: alles unter projekt/
        self.assertIn("projekt/arbeit/entwurf.md", [d["pfad"] for d in ohne["dateien"]])
        with self.assertRaisesRegex(kern.AmwFehler, "Projektordner fehlt"):
            bestand_lesen.verzeichnis("")
        with self.assertRaisesRegex(kern.AmwFehler, "Arbeitsordner .* gibt es nicht"):
            bestand_lesen.verzeichnis(self.p, "fehlt")

    def test_vorschau_kosten_und_nichts_geschrieben(self):
        n = self.ereignisse()
        v = bestand_lesen.vorschau(self.con, self.pid, kern.ENTWICKLER, self.p, "arbeit")
        self.assertEqual((v["dateien"], v["texte"], v["andere"], v["modell"], v["usd"]), (5, 3, 2, "opus", None))  # ohne Vorbild
        self.assertEqual(self.ereignisse(), n)
        nr = themen.pflegen(self.con, self.pid, "CC1", self.tid, "x" * 1000)                   # ein Gegenlesen als Vorbild
        from amw import gegenlesen
        gegenlesen.abschliessen(self.con, self.pid, self.tid, nr, {"einwaende": "Keine Einwände.", "usd": 0.5, "modell": "opus"})
        v = bestand_lesen.vorschau(self.con, self.pid, kern.ENTWICKLER, self.p, "arbeit")
        self.assertEqual(v["usd"], round(0.5 / 1000 * v["zeichen"], 2))
        self.assertEqual(v["grundlage"], "1 Gegenlesen dieses Projekts")
        self.gesichtet()                                                                         # danach zählt die Sichtung selbst
        v = bestand_lesen.vorschau(self.con, self.pid, kern.ENTWICKLER, self.p, "arbeit")
        self.assertEqual((v["usd"], v["grundlage"]), (0.42, "1 frühere Sichtung(en)"))

    def test_rechte(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Lead, der Mensch und der Co-Entwickler"):
            bestand_lesen.vorschau(self.con, self.pid, "CC1", self.p)
        bestand_lesen.vorschau(self.con, self.pid, "TL", self.p)


class Starten(Bestand):
    def test_nur_nach_der_vorschau_einmal_zur_zeit(self):
        with self.assertRaisesRegex(kern.AmwFehler, "Erst die Vorschau"):
            bestand_lesen.starten(self.con, self.pid, kern.ENTWICKLER, self.p, "arbeit")
        r = bestand_lesen.starten(self.con, self.pid, kern.ENTWICKLER, self.p, "arbeit", usd_gesehen=0.3)
        self.assertEqual(self.gestartet, [(self.pid, r["sichtung"])])
        a = bestand_lesen.laeuft(self.con, self.pid)
        assert a is not None
        self.assertEqual((a["prozess"], a["usd_gesehen"], a["arbeitsordner"]), (4712, 0.3, os.path.join(os.path.realpath(self.p), "arbeit")))
        self.assertEqual(_stand(self.con, self.pid)["zustand"], "laeuft")
        with self.assertRaisesRegex(kern.AmwFehler, "läuft schon"):
            bestand_lesen.starten(self.con, self.pid, kern.ENTWICKLER, self.p, usd_gesehen=0.3)
        self.assertEqual(len(self.gestartet), 1)

    def test_aus_schalter_und_starter_geht_nicht(self):
        os.environ["AMW_BESTAND_AUS"] = "1"
        with self.assertRaisesRegex(kern.AmwFehler, "abgeschaltet"):
            bestand_lesen.starten(self.con, self.pid, kern.ENTWICKLER, self.p, usd_gesehen=0.3)
        os.environ.pop("AMW_BESTAND_AUS")
        with mock.patch.object(bestand_lesen, "STARTER", side_effect=OSError("kein python")):
            with self.assertRaisesRegex(kern.AmwFehler, "kein python"):
                bestand_lesen.starten(self.con, self.pid, kern.ENTWICKLER, self.p, usd_gesehen=0.3)
        self.assertEqual(_stand(self.con, self.pid)["zustand"], "fehler")
        self.assertIsNone(bestand_lesen.laeuft(self.con, self.pid))

    def test_in_tests_ohne_attrappe_nie(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "abschotten.py"), encoding="utf-8") as f:
            self.assertIn('os.environ["AMW_BESTAND_AUS"] = "1"', f.read())


class Antwort(Bestand):
    def test_antwort_als_text_gepruft(self):
        sid = self.gesichtet()
        st = _stand(self.con, self.pid)
        self.assertEqual((st["sichtung"], st["zustand"], st["usd"]), (sid, "fertig", 0.42))
        b = st["bericht"]
        self.assertEqual([t["name"] for t in b["themen"]], ["Spielidee", "Steuerung"])               # „Erfunden“ fällt heraus
        self.assertEqual([x["datei"] for x in b["bestand"]], ["projekt/modelle", "projekt/bilder/logo.png"])   # Ordner geht, erfunden nicht
        self.assertEqual(len(b["gefunden"]), 3)
        self.assertEqual(b["fragen"], ["Welche Fassung der Steuerung gilt – entwurf.md oder idee.txt?"])
        self.assertTrue(any("Erfunden" in x and "keine Quelle" in x for x in st["verworfen"]))
        self.assertTrue(any("nirgends.png" in x for x in st["verworfen"]))
        self.assertEqual(self.con.execute("SELECT count(*) FROM thema").fetchone()[0], 1)              # noch nichts angelegt

    def test_kein_json_oder_falsches_schema(self):
        v = bestand_lesen.verzeichnis(self.p)
        self.assertIn("kein JSON", bestand_lesen.auswerten("Ich habe gelesen.", v)["fehler"])
        self.assertIn("passt nicht zum Schema", bestand_lesen.auswerten('{"themen": {}}', v)["fehler"])

    def test_meldung_an_den_starter(self):
        self.gesichtet(von="TL")
        r = self.con.execute("SELECT n.kurz, n.text FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id WHERE e.agent = 'TL'"
                             " AND n.von = 'AMW' ORDER BY n.id DESC").fetchone()
        self.assertEqual(r["kurz"], "Bestand gesichtet")
        self.assertIn("2 Themen vorgeschlagen, 2 Bestand, 1 Fragen", r["text"])


class Bestaetigen(Bestand):
    def test_erst_bestaetigen_dann_je_thema_mit_quelle(self):
        sid = self.gesichtet()
        with self.assertRaisesRegex(kern.AmwFehler, "Mensch oder sein Co-Entwickler"):
            bestand_lesen.bestaetigen(self.con, self.pid, "TL", sid)
        geaendert = [dict(ANTWORT["themen"][0], name="Die Idee"), ANTWORT["themen"][1]]
        r = bestand_lesen.bestaetigen(self.con, self.pid, kern.ENTWICKLER, sid, themen=geaendert)
        self.assertEqual([t["name"] for t in r["themen"]], ["Die Idee", "Steuerung"])
        for t in r["themen"]:
            tt = themen.finden(self.con, self.pid, t["id"])
            self.assertEqual((tt["pfleger"], tt["angelegt_von"]), ("TL", "TL"))                     # Vorlage des Leads
            self.assertEqual(themen.status(self.con, tt)["status"], "dich")                         # wartet auf den Menschen
            self.assertIn("Quellen: ", themen._fassung(self.con, t["id"])["text"])
        self.assertIn("Quellen: arbeit/entwurf.md; projekt/notizen/idee.txt",
                      themen._fassung(self.con, r["themen"][1]["id"])["text"])
        self.assertIn("Quellen: projekt/konzept.md § Idee", themen._fassung(self.con, r["themen"][0]["id"])["text"])
        st = _stand(self.con, self.pid)
        self.assertEqual((st["zustand"], st["dokument"]), ("bestaetigt", r["dokument"]))
        with self.assertRaisesRegex(kern.AmwFehler, "schon bestätigt"):
            bestand_lesen.bestaetigen(self.con, self.pid, kern.ENTWICKLER, sid)
        z = bestand_lesen.kontext_zeilen(self.con, self.pid)
        self.assertEqual(z, [f"Projekt-Bestand: 2 Einträge aus dem Projektordner (nicht umgewandelt, nur lesen) – amw dokument zeigen"
                             f" {r['dokument']}"])
        self.assertIn(z[0], kern.kontext(self.con, self.pid, "CC1"))                         # Pflicht-Kontext der Agenten
        self.assertEqual(self.summen(), self.vorher)                                               # nichts verschoben oder geändert

    def test_gegenleser_wie_immer(self):
        from amw import gegenlesen
        sid = self.gesichtet()
        os.environ.pop("AMW_GEGENLESEN_AUS", None)
        with mock.patch.object(gegenlesen, "STARTER", return_value=4711) as g:
            bestand_lesen.bestaetigen(self.con, self.pid, kern.ENTWICKLER, sid)
        self.assertEqual(g.call_count, 2)                                                           # je Thema ein Gegenleser

    def test_ungueltige_aenderung(self):
        sid = self.gesichtet()
        for themen_, fehler in (([{"name": "X", "text": "t", "quellen": [{"datei": "projekt/fremd.md"}]}], "mindestens eine Quelle"),
                                ([ANTWORT["themen"][0], ANTWORT["themen"][0]], "zweimal"),
                                ([dict(ANTWORT["themen"][0], name="Anmeldung")], "gibt es schon")):
            with self.subTest(fehler=fehler), self.assertRaisesRegex(kern.AmwFehler, fehler):
                bestand_lesen.bestaetigen(self.con, self.pid, kern.ENTWICKLER, sid, themen=themen_)
        self.assertEqual(self.con.execute("SELECT count(*) FROM thema").fetchone()[0], 1)

    def test_co_darf(self):
        kern.agent_neu(self.con, self.pid, "CO")
        kern.projekt_einstellen(self.con, self.pid, kern.ENTWICKLER, co_entwickler="CO")
        sid = self.gesichtet()
        self.assertEqual(len(bestand_lesen.bestaetigen(self.con, self.pid, "CO", sid)["themen"]), 2)


class Seite(Bestand):
    def test_api_nur_am_pc(self):
        v = aktionen._ausfuehren(self.con, self.pid, "/api/bestand/vorschau", {"ordner": self.p, "arbeitsordner": "arbeit"})
        self.assertEqual(v["texte"], 3)
        with self.assertRaises(aktionen.Ungueltig):
            aktionen._ausfuehren(self.con, self.pid, "/api/bestand/vorschau", {"ordner": self.p}, kanal="netz")
        with self.assertRaisesRegex(aktionen.Ungueltig, "Erst die Vorschau"):
            aktionen._ausfuehren(self.con, self.pid, "/api/bestand/starten", {"ordner": self.p})
        r = aktionen._ausfuehren(self.con, self.pid, "/api/bestand/starten", {"ordner": self.p, "gesehen": True})
        self.assertEqual(self.gestartet, [(self.pid, r["sichtung"])])


class Name(unittest.TestCase):
    def test_eigener_name_neben_der_startwahl(self):
        """F5421 B: die Startwahl aus A2315 heißt „Aus vorhandenem Bestand“ – dieser Weg hat einen eigenen Namen, die Zahl der Wege stimmt."""
        wurzel = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "workbench", "texte")
        for sprache, name, wege in (("de", "Ordner sichten lassen", "Drei Wege"), ("en", "Let the AMW read your folders", "Three ways")):
            with open(os.path.join(wurzel, f"{sprache}.json"), encoding="utf-8") as f:
                t = json.load(f)
            with self.subTest(sprache=sprache):
                self.assertEqual(t["bst_weg"], name)
                self.assertNotEqual(t["bst_weg"], t["npw_wahl_bestand"])
                self.assertIn(wege, t["pjw_k_leer_wege"])


class Sperrliste(unittest.TestCase):
    def test_gesperrt(self):
        gesperrt = {x[0] for x in abnahme.GESPERRT}
        self.assertIn("amw/bestand_lesen.py", gesperrt)
        self.assertIn("amw/vorlagen/bestand-sichten.md", gesperrt)

    def test_vorlage_nennt_grenzen_und_schema(self):
        t = bestand_lesen._vorlage()
        for wort in ("Nur lesen", "Nichts freigeben, nichts löschen", "Nichts erfinden", "Grundregelwerk", '"gefunden"', '"themen"',
                     '"bestand"', '"fragen"', '"quellen"'):
            with self.subTest(wort=wort):
                self.assertIn(wort, t)


@unittest.skipUnless(os.name == "nt" and shutil.which("git"), "Arbeiter nur unter Windows (Job-Objekt)")
class NurLesen(Bestand):
    """Der echte Weg mit der Attrappe: nur Glob/Grep/Read, --restricted, eigener Ordner mit Verzeichnis und Text-Kopien."""

    def test_liest_und_antwortet_als_text(self):
        datei = os.path.join(self.ordner.name, "aufruf.json")
        v = bestand_lesen.verzeichnis(self.p, "arbeit")
        aus = bestand_lesen.lesen(self.con, self.pid, v, "haiku", prog=ATTRAPPE,
                                  zusatz={"ATTRAPPE_ART": "ok", "ATTRAPPE_UMGEBUNG": datei,
                                          "ATTRAPPE_ERGEBNIS": "Hier der Bericht:\n" + json.dumps(ANTWORT, ensure_ascii=False)})
        self.assertIsNone(aus["fehler"])
        self.assertEqual([t["name"] for t in aus["bericht"]["themen"]], ["Spielidee", "Steuerung"])
        with open(datei, encoding="utf-8") as f:
            aufruf = json.load(f)
        a = aufruf["argv"]
        self.assertEqual(a[a.index("--tools") + 1], "Glob,Grep,Read")
        self.assertIn("--restricted", a)
        self.assertNotIn("--mcp-config", a)
        self.assertEqual(aufruf["dateien"], [".git", "arbeit", "projekt", "verzeichnis.md"])
        self.assertTrue(aufruf["auftrag"].startswith("# Vorlage: Lese-Agent"))
        self.assertEqual(self.summen(), self.vorher)


WEG = "document.querySelector('.npw-weg[data-weg=bestand]') && !document.getElementById('ladeanzeige')"
VORSCHLAG = "document.querySelectorAll('.bs .bs-thema').length === 2"


class ImBrowser(Rundgang):
    """Die Seite: dritter Weg im leeren Konzept, Dialog mit Vorschlag (bestätigen legt die Themen an) und Vorschau mit Kosten."""
    MIT_SICHTUNG = True

    def daten(self):
        super().daten()                                              # der Lead TL steht schon in der Grund-Datenbank
        self.bestand = os.path.join(self.ordner.name, "spiel")
        for name, inhalt in (("konzept.md", "# Spiel\n\n## Idee\n\nEin Schiff im Glas.\n"), ("notizen/idee.txt", "Wischen lenkt.\n"),
                             ("arbeit/entwurf.md", "# Steuerung\n\nTippen bremst.\n"), ("modelle/schiff.fbx", "FBX"),
                             ("bilder/logo.png", "PNG")):
            pfad = os.path.join(self.bestand, *name.split("/"))
            os.makedirs(os.path.dirname(pfad), exist_ok=True)
            with open(pfad, "w", encoding="utf-8", newline="\n") as f:
                f.write(inhalt)
        if self.MIT_SICHTUNG:
            v = bestand_lesen.verzeichnis(self.bestand, "arbeit")
            from amw import db
            with db.schreiben(self.con):
                eid = db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER,
                                   art=bestand_lesen.ANGESTOSSEN, text=json.dumps({"ordner": v["ordner"], "arbeitsordner": v["arbeitsordner"],
                                                                                     "modell": "opus", "zeichen": v["zeichen"]}))
            aus = bestand_lesen.auswerten(json.dumps(ANTWORT, ensure_ascii=False), v, 0.42)
            bestand_lesen.abschliessen(self.con, self.pid, eid, aus, lauf=31, zeichen=v["zeichen"])

    def test_weg_im_leeren_konzept(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("projektweg", "a2110-wege", bereit=WEG, g=g, t=th), [], (g, th))
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.pjw-k-wege .npw-weg')].map(x => x.dataset.weg)"),
                         ["brainstorm", "uebernahme", "bestand"])

    def test_vorschlag_zeigen_und_bestaetigen(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("projektweg", "a2110-vorschlag", bereit=WEG, tun="bestandDialog()", danach=VORSCHLAG,
                                               g=g, t=th), [], (g, th))
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.bs .bs-name')].map(x => x.value)"), ["Spielidee", "Steuerung"])
        self.tab.js("document.querySelector('.bs .bs-name').value = 'Die Idee';"
                    " document.querySelectorAll('.bs .bs-thema input[type=checkbox]')[1].click();"
                    " [...document.querySelectorAll('.bs .knopf.haupt')].pop().click()")
        self.warten("!document.querySelector('.bs')")
        self.assertEqual([r[0] for r in self.con.execute("SELECT name FROM thema WHERE projekt_id = ? ORDER BY id", (self.pid,))], ["Die Idee"])
        self.assertEqual(_stand(self.con, self.pid)["zustand"], "bestaetigt")


class ImBrowserVorschau(ImBrowser):
    MIT_SICHTUNG = False

    def test_weg_im_leeren_konzept(self):
        pass

    def test_vorschlag_zeigen_und_bestaetigen(self):
        pass

    def test_vorschau_mit_kosten(self):
        tun = (f"bestandDialog().then(() => {{ document.getElementById('bs-ordner').value = {json.dumps(self.bestand)};"
               " document.getElementById('bs-arbeit').value = 'arbeit'; document.querySelector('.bs .knopf.haupt').click(); })")
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("projektweg", "a2110-vorschau", bereit=WEG, tun=tun, danach="document.querySelector('.bs .bs-kosten')",
                                               g=g, t=th), [], (g, th))
        self.assertIn("3", self.tab.js("document.querySelector('.bs .bs-bereich p').textContent"))
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.bs .aktionen .knopf')].map(x => x.textContent)")[0], "Sichten lassen")


if __name__ == "__main__":
    unittest.main()
