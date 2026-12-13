"""A2315 (Marcel 29.11.: „nur ein Menü als Assistent über Befehle, die es schon gibt“): Neues Projekt als Assistent A1–A5 mit
zwei Wegen ins Konzept, im Projektweg die Übernahme eines vorhandenen Konzepts (/api/konzept/uebernehmen → konzept_uebernahme)
und die Prüfliste „Einrichten“ vor dem Abschließen des Konzepts. Nachtrag (Marcel 13:06/13:13): Startbild mit zwei Wahlen
(leer starten · aus vorhandenem Bestand), Vorschlag Name/Satz aus der Markdown-Datei (/api/konzept/kopf), Kopie in den neuen
Projektordner (nie überschreiben), danach „So geht es weiter“ mit dem Connector (/api/mcp/stand)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import hashlib
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from amw import aktionen, assistent, db, kern, regelwerk, workbench

KONZEPT = """# Konzept Laden

Vorwort.

## Kasse

Bezahlen mit Karte und bar.

## Lager

Bestand zählen.
"""


class Seite(unittest.TestCase):
    def setUp(self):
        self.html = workbench.seite()

    def test_assistent_mit_fuenf_schritten_und_zwei_wegen(self):
        for k in ("npw_s_grund", "npw_s_ordner", "npw_s_team", "npw_s_regeln", "npw_s_pruefen",
                  "npw_satz_grund", "npw_satz_ordner", "npw_satz_team", "npw_satz_regeln", "npw_satz_pruefen",
                  "npw_pausiert", "npw_konzept_co", "npw_weg_brainstorm", "npw_weg_uebernahme"):
            self.assertIn(k, self.html)
        self.assertIn('"data-schritt": "A" + (i + 1)', self.html)                       # Schritte A1–A5 in der Leiste und je Seite
        self.assertIn('const SCHRITTE = ["grund", "ordner", "team", "regeln", "pruefen"]', self.html)
        self.assertIn('schicken("/api/projekt/neu"', self.html)                          # derselbe Aufruf wie bisher
        self.assertIn('projektWechseln(r.uid, "projektweg")', self.html)
        self.assertIn("Konzept mit dem Co durchgehen", self.html)                    # A2334: Abschluss Teil A
        self.assertIn("Go through the concept with the co", self.html)

    def test_projektweg_wege_uebernahme_und_einrichten(self):
        self.assertIn("konzeptUebernahmeDialog", self.html)
        self.assertIn('schicken("/api/konzept/uebernehmen"', self.html)
        self.assertIn("function pwEinrichten()", self.html)
        for k in ("git", "technik", "agenten", "regeln", "rang"):
            self.assertIn(f"pjw_e_{k}_h", self.html)
        self.assertIn("Vorhandenes Konzept übernehmen", self.html)
        self.assertIn("Import an existing concept", self.html)

    def test_startbild_mit_zwei_wahlen(self):
        self.assertIn('wahlKnopf("leer"), wahlKnopf("bestand")', self.html)
        self.assertIn("weg = null", self.html)                                          # ohne Wahl kein Schritt
        for x in ("Leer starten", "Die AMW fragt dich Schritt für Schritt, danach Brainstorming mit dem Co.",
                  "Aus vorhandenem Bestand", "Du zeigst auf deine Vorarbeit; die AMW liest nur, nichts wird verändert.",
                  "Die AMW legt eine Kopie in den Projektordner, dein Original bleibt, wie es ist.",
                  "Start empty", "From existing material"):
            self.assertIn(x, self.html)
        self.assertIn('schicken("/api/konzept/kopf"', self.html)
        self.assertIn("konzept_pfad: kpfad.value.trim()", self.html)
        self.assertIn('sessionStorage.setItem("amw-konzept"', self.html)                 # nach dem Wechsel gleich die Vorschau
        self.assertIn("konzeptUebernahmeDialog(k.pfad)", self.html)
        self.assertIn("if (r.konzept) try { sessionStorage", self.html)              # A2334: ein Knopf für beide Wege

    def test_so_geht_es_weiter(self):
        self.assertIn("function projektWeiterSeite(uid, weiter)", self.html)
        self.assertIn('schicken("/api/mcp/stand", {}, uid)', self.html)                  # für das neue Projekt, nicht das gewählte
        self.assertIn('schicken("/api/mcp/schluessel", {}, uid)', self.html)
        for x in ("So geht es weiter", "What comes next", "Einstellungen › Entwickler › „Konfiguration bearbeiten“",
                  'hilfe("mcp")'):
            self.assertIn(x, self.html)
        self.assertNotIn("gibt es später", self.html)                                  # Marcel 13:15: kein „kommt später“

    def test_jeder_neue_text_in_beiden_sprachen(self):
        de, en = workbench.texte("de"), workbench.texte("en")
        neu = [k for k in de if k.startswith(("npw_", "ku_", "pjw_e_", "sgw_")) or k in ("pjw_k_leer_wege", "pjw_k_brainstorm_h", "pjw_k_uebernahme_h")]
        self.assertGreaterEqual(len(neu), 30)
        for k in neu:
            self.assertTrue(en.get(k), k)


class Uebernahme(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Laden", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.dir = os.path.join(self.ordner.name, "laden")
        os.makedirs(os.path.join(self.dir, "kopie"))
        kern.projekt_ordner_setzen(self.con, self.pid, self.dir)
        with open(os.path.join(self.dir, "kopie", "konzept.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write(KONZEPT)

    def tun(self, kanal="seite", **d):
        return aktionen.ausfuehren(self.con, self.pid, "/api/konzept/uebernehmen", d, kanal)

    def themen(self):
        return [r[0] for r in self.con.execute("SELECT name FROM thema WHERE projekt_id = ? ORDER BY id", (self.pid,))]

    def test_vorschau_dann_anlegen(self):
        r = self.tun(pfad="kopie/konzept.md", ebene="")                               # relativ zum Projektordner, Ebene automatisch
        self.assertFalse(r["angelegt"])
        self.assertEqual(r["ebene"], 2)
        self.assertEqual([x["name"] for x in r["themen"]], ["Kasse", "Lager"])
        self.assertEqual([x["zeichen"] > 0 for x in r["themen"]], [True, True])
        self.assertEqual(self.themen(), [])                                            # Vorschau schreibt nichts
        r = self.tun(pfad=os.path.join(self.dir, "kopie", "konzept.md"), ebene="2", anlegen=True)
        self.assertTrue(r["angelegt"])
        self.assertEqual(self.themen(), ["Kasse", "Lager"])
        self.assertTrue(all(x["id"] for x in r["themen"]))
        self.assertEqual(self.con.execute("SELECT count(*) FROM thema_fassung f JOIN thema t ON t.id = f.thema_id WHERE t.projekt_id = ?",
                                          (self.pid,)).fetchone()[0], 2)
        with self.assertRaises(aktionen.Ungueltig):                                    # noch einmal: nichts Neues mehr
            self.tun(pfad="kopie/konzept.md", anlegen=True)

    def test_ausserhalb_des_projektordners_und_fehler_als_text(self):
        draussen = os.path.join(self.ordner.name, "fremd.md")
        with open(draussen, "w", encoding="utf-8") as f:
            f.write(KONZEPT)
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad=draussen)
        self.assertIn("nicht im Projektordner", str(e.exception))
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad="../fremd.md")
        self.assertIn("nicht im Projektordner", str(e.exception))
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad="")
        self.assertIn("fehlt", str(e.exception))
        with self.assertRaises(aktionen.Ungueltig) as e:
            self.tun(pfad="kopie/konzept.md", ebene="5")
        self.assertIn("Ebene 5", str(e.exception))
        self.assertEqual(self.themen(), [])

    def test_nur_am_pc(self):
        for kanal in ("netz", "mcp"):
            with self.subTest(kanal=kanal), self.assertRaises(aktionen.Ungueltig):
                self.tun(kanal, pfad="kopie/konzept.md", anlegen=True)
        self.assertEqual(self.themen(), [])



def _summe(pfad):
    with open(pfad, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Kopf(Uebernahme):
    """/api/konzept/kopf: Name aus der ersten Überschrift, ein Satz aus dem ersten Absatz – liest nur, nur .md, nur am PC."""
    def kopf(self, pfad, kanal="seite"):
        return aktionen.ausfuehren(self.con, self.pid, "/api/konzept/kopf", {"pfad": pfad}, kanal)

    def test_name_und_satz(self):
        p = os.path.join(self.ordner.name, "hof.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write("# Konzept **Hofladen**\n\nEin kleiner [Online](https://x.invalid)-Hofladen für Gemüse. Zweiter Satz.\nnoch mehr\n\n## Kasse\n\nText.\n")
        vorher, dateien = _summe(p), sorted(os.listdir(self.ordner.name))
        self.assertEqual(self.kopf(p), {"name": "Konzept Hofladen", "satz": "Ein kleiner Online-Hofladen für Gemüse."})
        self.assertEqual(_summe(p), vorher)                                            # Original unverändert
        self.assertEqual(sorted(os.listdir(self.ordner.name)), dateien)                # nichts geschrieben

    def test_ohne_ueberschrift_der_dateiname_und_nur_der_anfang(self):
        p = os.path.join(self.ordner.name, "Vorarbeit Garten.markdown")
        with open(p, "w", encoding="utf-8") as f:
            f.write("Erster Absatz ohne Titel\n\n" + "x\n\n" * (aktionen.KOPF_BYTES // 3) + "# Viel zu spät\n")
        self.assertEqual(self.kopf(p), {"name": "Vorarbeit Garten", "satz": "Erster Absatz ohne Titel"})

    def test_lehnt_ab(self):
        txt = os.path.join(self.ordner.name, "konzept.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write(KONZEPT)
        for pfad, wort in ((txt, "Nur Markdown"), ("kopie/konzept.md", "ganzen Pfad"), ("", "fehlt"),
                           (os.path.join(self.ordner.name, "fehlt.md"), "gibt es nicht")):
            with self.subTest(pfad=pfad), self.assertRaises(aktionen.Ungueltig) as e:
                self.kopf(pfad)
            self.assertIn(wort, str(e.exception))
        for kanal in ("netz", "mcp"):
            with self.subTest(kanal=kanal), self.assertRaises(aktionen.Ungueltig):
                self.kopf(os.path.join(self.dir, "kopie", "konzept.md"), kanal)


class KopieBeimAnlegen(Uebernahme):
    """/api/projekt/neu mit konzept_pfad: Kopie nach <Projektordner>/konzept/<Datei>, Original bleibt, nie überschreiben."""
    def setUp(self):
        super().setUp()
        self.quelle = os.path.join(self.ordner.name, "vorarbeit", "hof.md")
        os.makedirs(os.path.dirname(self.quelle))
        with open(self.quelle, "w", encoding="utf-8", newline="\n") as f:
            f.write(KONZEPT)

        def schnell(name, *a, **k):                                                    # nur das Projekt – Ordner/Skripte prüft test_bedienung
            with db.schreiben(self.con):
                db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt())
            return [f"Projekt „{name}“ angelegt"]
        m = mock.patch.object(assistent, "schnell", side_effect=schnell)
        m.start()
        self.addCleanup(m.stop)

    def neu(self, name, ordner, **d):
        return aktionen.ausfuehren(self.con, self.pid, "/api/projekt/neu", {"name": name, "ordner": ordner, **d}, "seite")

    def test_kopie_landet_im_projektordner(self):
        ziel = os.path.join(self.ordner.name, "hof")
        os.makedirs(ziel)
        vorher = _summe(self.quelle)
        r = self.neu("Hof", ziel, konzept_pfad=self.quelle, beschreibung="Ein kleiner Hofladen.")
        self.assertEqual(r["konzept"], "konzept/hof.md")
        self.assertEqual(_summe(os.path.join(ziel, "konzept", "hof.md")), vorher)
        self.assertEqual(_summe(self.quelle), vorher)                                  # Original unverändert
        self.assertTrue(any("Kopie" in x for x in r["schritte"]))
        self.assertEqual(self.con.execute("SELECT beschreibung FROM projekt WHERE name = 'Hof'").fetchone()[0], "Ein kleiner Hofladen.")
        r = self.neu("Hof2", ziel, konzept_pfad=self.quelle)                           # dieselbe Datei liegt schon: gilt
        self.assertEqual(r["konzept"], "konzept/hof.md")

    def test_ueberschreibt_nichts(self):
        ziel = os.path.join(self.ordner.name, "hof")
        os.makedirs(os.path.join(ziel, "konzept"))
        da = os.path.join(ziel, "konzept", "hof.md")
        with open(da, "w", encoding="utf-8") as f:
            f.write("# Eigene Fassung\n")
        vorher = _summe(da)
        r = self.neu("Hof", ziel, konzept_pfad=self.quelle)
        self.assertIsNone(r["konzept"])
        self.assertTrue(any("nichts überschrieben" in x for x in r["schritte"]), r["schritte"])
        self.assertEqual(_summe(da), vorher)

    def test_falsche_datei_vor_dem_anlegen(self):
        ziel = os.path.join(self.ordner.name, "hof")
        os.makedirs(ziel)
        with self.assertRaises(aktionen.Ungueltig):
            self.neu("Hof", ziel, konzept_pfad=os.path.join(self.ordner.name, "fehlt.md"))
        self.assertIsNone(self.con.execute("SELECT 1 FROM projekt WHERE name = 'Hof'").fetchone())   # kein halbes Projekt
        self.assertFalse(os.path.exists(os.path.join(ziel, "konzept")))


class Verbindung(Uebernahme):
    """/api/mcp/stand: Konfig-Block ohne Schlüssel, letzter Aufruf über den Connector – liest nur."""
    def stand(self, kanal="seite"):
        return aktionen.ausfuehren(self.con, self.pid, "/api/mcp/stand", {}, kanal)

    def test_konfig_und_letzter_aufruf(self):
        d = self.stand()
        self.assertEqual(d["name"], "amw-laden")
        self.assertFalse(d["da"])
        self.assertIsNone(d["letzter"])
        eintrag = json.loads(d["konfig"])["mcpServers"]["amw-laden"]
        self.assertEqual(eintrag["args"][-4:], ["--projekt", "Laden", "--von", "TL"])
        self.assertFalse([a for a in eintrag["args"] if a.startswith("amw-")])          # kein Schlüssel im Block
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(aktionen.__file__))).replace("\\", "/")
        self.assertEqual(eintrag["args"][0], wurzel + "/amw-mcp.py")                    # die laufende AMW, live F:/amw – nie ein fester Pfad
        self.assertTrue(os.path.isfile(eintrag["args"][0]))
        for text, ok in (("MCP takt: abgelehnt – falscher oder fehlender Schlüssel", False), ("MCP takt: ok", True)):
            with db.schreiben(self.con):
                db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von="TL", art="mcp_aufruf", text=text)
            self.assertEqual(self.stand()["letzter"]["ok"], ok, text)
        for kanal in ("netz", "mcp"):
            with self.subTest(kanal=kanal), self.assertRaises(aktionen.Ungueltig):
                self.stand(kanal)


class Pausiert(KopieBeimAnlegen):
    """A2334 (TH177 A6): Abschluss Teil A – das neue Projekt steht pausiert (Schalter aus), kein Agent, kein Paket bis Teil B."""
    def test_nach_dem_anlegen_aus(self):
        ziel = os.path.join(self.ordner.name, "hof")
        os.makedirs(ziel)
        r = self.neu("Hof", ziel)
        pid = db.projekt_id(self.con, "Hof")
        self.assertEqual(kern.projekt_schalter(self.con, pid), "aus")
        self.assertEqual(kern.projekt_schalter(self.con, self.pid), "an")                # das Projekt, aus dem angelegt wurde, bleibt
        e = self.con.execute("SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'projekt_schalter'", (pid,)).fetchone()
        self.assertEqual((e[0], json.loads(e[1])["nachher"]), (kern.ENTWICKLER, "aus"))   # angelegt und pausiert per Klick des Menschen
        self.assertTrue(any("pausiert" in x for x in r["schritte"]), r["schritte"])


class Begriffe(unittest.TestCase):
    """A2334 (Marcel W2514): je Schritt höchstens ein kurzer Satz, keine internen Begriffe, „Claude Desktop-App“."""
    SAETZE = ("np_h", "npw_satz_grund", "npw_satz_ordner", "npw_satz_team", "npw_satz_regeln", "npw_satz_pruefen", "npw_k_satz",
              "npw_pausiert", "sgw_wie", "ku_h")

    def test_ein_kurzer_satz(self):
        import re
        for sp in ("de", "en"):
            tx = workbench.texte(sp)
            for k in self.SAETZE:
                with self.subTest(sp=sp, k=k):
                    self.assertLessEqual(len(re.findall(r"[.!?:](\s|$)", tx[k].strip())), 1, tx[k])
                    self.assertLessEqual(len(tx[k]), 100, tx[k])

    def test_keine_internen_begriffe(self):
        for sp, verboten in (("de", ("Rhythmus", "Ebene", "Claude-App", "Cowork")), ("en", ("rhythm", "level", "Claude app", "Cowork"))):
            tx = workbench.texte(sp)
            for k, v in tx.items():
                if k.startswith(("np_", "npw_", "sgw_", "ku_")):
                    for w in verboten:
                        self.assertNotIn(w, v, f"{sp} {k}")
        self.assertIn("Claude Desktop-App", workbench.texte("de")["sgw_wie"])
        self.assertIn("Claude desktop app", workbench.texte("en")["sgw_wie"])
        self.assertIn("Projektordner mit Code und Repository", workbench.texte("de")["npw_satz_ordner"])

    @staticmethod
    def assistent_code():
        """A2986: nur die Skript-Bausteine des Assistenten (Neues Projekt .npw, Konzept-Übernahme .ku, imAblauf) – skills.js hat
        seit A2878 zu Recht ein Feld Ebene (Einstellungen › Skills)."""
        ordner = os.path.join(os.path.dirname(os.path.abspath(workbench.__file__)), "workbench", "skript")
        merkmale = ("function projektNeuDialog(", "function konzeptUebernahmeDialog(", "function imAblauf(")
        teile = {}
        for name in sorted(os.listdir(ordner)):
            if name.endswith(".js"):
                with open(os.path.join(ordner, name), encoding="utf-8") as f:
                    text = f.read()
                if any(m in text for m in merkmale):
                    teile[name] = text
        for m in merkmale:                                                             # jeder Teil des Assistenten gefunden
            assert any(m in x for x in teile.values()), m
        return "\n".join(teile.values())

    def test_keine_ebene_kein_neuzeichnen(self):
        html = workbench.seite()
        code = self.assistent_code()
        for weg in ('id: "ku-ebene"', "ebene: ebene.value"):                            # A2334: im Assistenten kein Feld Ebene
            self.assertNotIn(weg, code)
        for weg in ('hilfeKnopf("takt-chat-lead"', 't("lade_text")));\n  const status'):
            self.assertNotIn(weg, html)
        self.assertIn('function imAblauf() { return !!document.querySelector(".npw, .ku, .ob-seite"); }', html)


from tests.rundgang import Rundgang  # noqa: E402 – erst hier: die Klassen oben brauchen keinen Browser
from amw import themen  # noqa: E402


def sweep_themen(con, pid):
    """Konzept-Reihenfolge wie im Testprojekt Sweep: „1. …“ bis „10. …“ – nach Namen sortiert stand 10 hinter 1."""
    for n in (10, 2, 1, 9):
        themen.neu(con, pid, "TL", f"{n}. Abschnitt {n}", pfleger="TL")


class Ablauf(Rundgang):
    """A2334: während „Neues Projekt“ kein Neuzeichnen, keine Ladeanzeige, keine Leiste „neu laden“; Abschluss pausiert; Bilder."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        sweep_themen(self.con, self.pid)

    def dialog_auf(self):
        self.oeffnen("start", "typeof projektNeuDialog === 'function' && document.querySelector('#team')")
        self.tab.js("projektNeuDialog()")
        self.warten("document.querySelector('.npw-wahl:not([hidden])')")

    def test_im_ablauf_bleibt_die_seite_ruhig(self):
        self.dialog_auf()
        self.tab.js("document.querySelector('#inhalt').firstElementChild.dataset.a2334 = 'alt'")
        self.tab.js("frischZeichnen(true); standPruefen()")
        offen = "(() => { laden.eingabe = Date.now(); abrufen('/api/start'); return laden.offen; })()"   # im selben Schritt: der Abruf ist schnell
        self.assertEqual(self.tab.js(offen), 0)                                          # wie nach einem Klick: im Ablauf ohne Logo
        self.tab.js("frischesZeichen = 'veraltet'")                                        # wie nach einem Neustart des Dienstes
        self.tab.js("schicken('/api/konzept/kopf', { pfad: '' }).catch(e => { window.a2334f = e.message; })")
        self.warten("window.a2334f !== undefined")
        self.assertIn("fehlt", self.tab.js("window.a2334f"))                               # mit dem neuen Zeichen beantwortet
        time.sleep(1.2)
        self.assertEqual(self.tab.js("document.querySelector('#inhalt').firstElementChild.dataset.a2334"), "alt")   # nichts neu gezeichnet
        self.assertFalse(self.tab.js("!!document.querySelector('#neu-laden, #neuer-stand, #ladeanzeige')"))
        self.tab.js("document.querySelector('.dialog-hg').remove()")
        self.assertEqual(self.tab.js(offen), 1)                                          # ohne Ablauf wie bisher

    def test_regel_je_zeile(self):
        self.dialog_auf()
        self.tab.js("document.querySelector('.npw-ohne-agent').click()")    # A2407: mit Agent geht es auf die Seite „Neues Projekt“
        self.tab.js("document.querySelector('.npw-wahl-k[data-weg=leer]').click()")
        self.warten(f"document.querySelectorAll('.np-rw-regel').length === {len(regelwerk.vorlage()['regeln'])}")   # A2564: aus der Vorlage
        self.assertTrue(self.tab.js("[...document.querySelectorAll('.np-rw-regel')].every(d => d.tagName === 'DETAILS' && !d.open"
                                    " && d.querySelector('summary input[type=checkbox]'))"))
        self.tab.js("document.querySelector('.np-rw-regel[data-nr=W1] summary input').click()")   # Haken setzen klappt nicht auf
        self.assertTrue(self.tab.js("document.querySelector('.np-rw-regel[data-nr=W1] input').checked"))
        self.assertFalse(self.tab.js("document.querySelector('.np-rw-regel[data-nr=W1]').open"))

    def anlegen(self, name, g, th):
        from unittest import mock
        from amw import assistent
        repo = os.path.join(self.ordner.name, name.lower())
        os.makedirs(repo, exist_ok=True)
        self.groesse(g)
        self.dialog_auf()
        self.thema(th)
        self.tab.js("document.querySelector('.npw-ohne-agent').click()")    # A2341: am PC startet „leer“ sonst den Onboarding-Agenten
        self.tab.js("document.querySelector('.npw-wahl-k[data-weg=leer]').click()")
        self.warten("!document.querySelector('.npw-seite[data-schritt=A1]').hidden")
        felder = json.dumps([name, repo, "", "TL", "CC1"])   # A2406: nach dem Projektordner der Arbeitsordner (leer)
        self.tab.js(f"{{ const w = {felder}; const i = document.querySelectorAll('.dialog-hg .einst input:not([type=checkbox])');"
                    " w.forEach((x, n) => { i[n].value = x; }); }")
        weiter = "[...document.querySelectorAll('.dialog-hg .aktionen .knopf.haupt')].find(b => !b.hidden).click()"
        bilder = {"A3": "a2334-schritt-team", "A4": "a2334-schritt-regelwerk"}
        for s in ("A2", "A3", "A4", "A5"):
            self.tab.js(weiter)
            self.warten(f"!document.querySelector('.npw-seite[data-schritt={s}]').hidden")
            if s in bilder:
                self.assertEqual(self.pruefen(bilder[s], g, th), [], (s, g, th))
        with mock.patch.object(assistent, "STARTSKRIPT", os.path.join(self.ordner.name, "agenten-start.bat")):
            self.tab.js(weiter)
            self.warten("document.querySelector('.sgw .sgw-schritt[data-sgw=\"3\"] pre')")
        self.assertEqual(self.pruefen("a2334-zugang", g, th), [], (g, th))
        self.tab.js("document.querySelector('.sgw .knopf.haupt').click()")
        self.warten("document.querySelector('.npw-pausiert')")
        self.assertEqual(kern.projekt_schalter(self.con, db.projekt_id(self.con, name)), "aus")
        return self.tab.js("document.querySelector('.dialog-hg .npw').innerText")

    def test_abschluss_ein_satz_ein_knopf(self):
        text = self.anlegen("Laden", "pc", "dunkel")
        self.assertIn("Das Projekt ist angelegt – als Nächstes", text)                  # A2430: kein „pausiert“ – der Schalter sperrt nichts
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.dialog-hg .npw button')].filter(b => !b.closest('details')).map(b => b.textContent)"),
                         ["Konzept mit dem Co durchgehen"])
        self.tab.js("document.querySelector('.dialog-hg .knopf.haupt').click()")
        self.warten("document.querySelector('.pw-name')?.textContent === 'Laden' && zustand.sicht === 'projektweg'")

    def test_bilder(self):
        n = 0
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                n += 1
                self.anlegen(f"Laden{n}", g, th)
                self.assertEqual(self.pruefen("a2334-abschluss", g, th), [], (g, th))


class Reihenfolge(Rundgang):
    """A2334: Themen in Konzept-Reihenfolge 1, 2, … 10 auf der Themen-Seite; im Projektweg › Konzept seit A2935 (TH200 D) nach Nummer."""
    def daten(self):
        sweep_themen(self.con, self.pid)

    def test_numerisch(self):
        erwartet = ["1. Abschnitt 1", "2. Abschnitt 2", "9. Abschnitt 9", "10. Abschnitt 10"]
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
        self.tab.js("zustand.pwSicht = 0; zeige('projektweg', true)")
        self.warten("document.querySelectorAll('.pjw-zeile[data-th]').length === 4")
        nach_nr = [r[0] for r in self.con.execute("SELECT name FROM thema WHERE projekt_id = ? ORDER BY id", (self.pid,))]
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.pjw-zeile[data-th]')].map(z => z.children[1].textContent)"), nach_nr)   # A2935: nach Nummer
        self.oeffnen("themen", "document.querySelectorAll('.th-liste .th-zeile').length === 4")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.th-liste .th-zeile .th-name')].map(z => z.childNodes[1].textContent)"), erwartet)


if __name__ == "__main__":
    unittest.main()
