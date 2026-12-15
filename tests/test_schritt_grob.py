"""A2936 (TH200 E, Fassung 9 „schlicht wie Schritt 1“, Marcel 13.12. 15:34–15:38): Schritt 2 Grobplanung – die Daten der Seite
(schritt_grob.daten), ohne Anzeige. Kopf „n Themen → m Meilensteine“, Thema vorne und Meilensteine darunter (Reihenfolge-Zahl, „nach
M…“, Aufwand, Kosten), ab dem 2. Mal „(siehe oben)“; ein geändertes Thema in seiner Zeile markiert, betroffene Meilensteine darunter;
unten Zurückgestellt und Verworfen; „Meilensteine anlegen“ gesperrt nur, solange Fragen offen sind; nach dem Anlegen nur das Delta.
Nicht: Funde, rotes Thema, Fragen-Zeile, Block „Änderungen“. Dazu die Anzeige (25-schritt-grob.js) im Browser und – aus dem
abgelösten A2408-Test (kein „passt“ mehr, TL #48355) – was weiter gilt: der Planer nennt den Meilenstein seiner Frage,
gesperrt steht der Hauptknopf ohne Fläche da (P1305). Planer-Fragen sind echte Fragen unter „Fragen“ (TL #48979)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import json
import os
import time
from unittest import mock

from amw import aktionen, db, feinplanung, grobplan, kern, planer, planhinweis, projektweg_seite, schritt_grob, themen, verknuepfung, workbench
from tests import test_grobplan as grob_test
from tests import test_projektweg_seite as seite_test
from tests.rundgang import OnlineRundgang, Rundgang

plan = grob_test.plan


class Daten(grob_test.Grund):
    def eintragen(self, fassung, d):
        e = grobplan.entwurf_eintragen(self.con, self.pid, fassung, d, modell="opus", usd=0.5)
        self.assertIn("entwurf", e, e)
        return e

    def test_ohne_grobplan_leer(self):
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual((d["stand"], d["vorschlag"], d["themen"]), ("leer", None, []))

    def test_vorschlag_kopf_liste_seitenfenster(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual(d["stand"], "vorschlag")
        v = d["vorschlag"]
        self.assertEqual(v["kopf"], {"fassung": 1, "themen": 2, "meilensteine": 2})
        self.assertEqual([(t["id"], t["name"], t["aenderung"]) for t in d["themen"]], [(self.t1, "Anmeldung", None), (self.t2, "Sicherung", None)])
        (z,) = d["themen"][1]["meilensteine"]
        self.assertEqual({k: z[k] for k in ("schluessel", "titel", "platz", "nach", "aufwand", "usd", "siehe_oben")},
                         {"schluessel": "M2", "titel": "Sichern", "platz": 2, "nach": ["M1"], "aufwand": "S", "usd": 8, "siehe_oben": False})
        m2 = v["meilensteine"]["M2"]                                                         # Seitenfenster: alle Felder aus E3
        self.assertEqual((m2["ziel"], m2["fertig_wenn"], m2["themen"], m2["tage"], m2["endet_mit"]),
                         (f"TH{self.t2} Sicherung läuft jede Nacht", "Sicherung und Rücksicherung vorgeführt", [self.t2], 2, "vorfuehrung"))
        self.assertEqual(v["begruendung"], "erst anmelden, dann sichern")
        self.assertEqual(v["fassung"]["nr"], 1)
        self.assertEqual(v["knoepfe"]["anlegen"]["weg"], "/api/projektweg/grob-freigeben")
        self.assertEqual(v["knoepfe"]["ueberarbeiten"]["weg"], "/api/projektweg/ueberarbeiten")
        for weg in ("funde", "befunde", "ohne", "abdeckung", "fragen"):                      # TH200 E9: nicht auf der Seite
            self.assertNotIn(weg, v)
            self.assertNotIn(weg, v["kopf"])

    def test_siehe_oben_und_thema_ohne_meilenstein_ohne_rot(self):
        t3 = themen.neu(self.con, self.pid, "TL", "Hilfe", pfleger="CC1")
        themen.pflegen(self.con, self.pid, "CC1", t3, "Hilfe im Programm.")
        self.frei()
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, t3)
        d = plan(self.t1, self.t2)
        d["meilensteine"][1]["themen"] = [f"TH{self.t1}", f"TH{self.t2}"]                    # M1 hat zwei Themen
        d["befunde"].append({"art": "abdeckung", "themen": [f"TH{t3}"], "text": "Hilfe ist schon gebaut.", "vorschlag": None})
        self.eintragen(1, d)
        zeilen = {t["id"]: t for t in schritt_grob.daten(self.con, self.pid)["themen"]}
        self.assertEqual([(m["schluessel"], m["siehe_oben"]) for m in zeilen[self.t1]["meilensteine"]], [("M1", False)])
        self.assertEqual([(m["schluessel"], m["siehe_oben"]) for m in zeilen[self.t2]["meilensteine"]], [("M1", True), ("M2", False)])
        self.assertEqual(zeilen[t3]["meilensteine"], [])                                     # leer, ohne rote Markierung
        self.assertNotIn("ohne", zeilen[t3])

    def test_aenderungen_gegenueber_voriger_fassung(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        d = plan(self.t1, self.t2)
        d["meilensteine"][0]["tage"] = 3                                                     # „Sichern“ dauert länger
        d["meilensteine"][1]["titel"] = "Anmelden mit Firmen-Konto"                          # neu (über den Titel verglichen)
        self.eintragen(2, d)
        v = schritt_grob.daten(self.con, self.pid)["vorschlag"]
        self.assertEqual(v["kopf"]["fassung"], 2)
        self.assertEqual(v["meilensteine"]["M2"]["geaendert"], ["nach", "tage"])            # „nach“ über den Titel des Vorgängers
        self.assertFalse(v["meilensteine"]["M2"]["neu"])
        self.assertTrue(v["meilensteine"]["M1"]["neu"])

    def test_anlegen_gesperrt_nur_durch_offene_fragen(self):
        """TL #48355 (A): „Meilensteine anlegen“ ersetzt das „passt“ je Meilenstein – gesperrt nur, solange Fragen offen sind."""
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        a = schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["anlegen"]
        self.assertEqual((a["geht"], a["grund"]), (False, "erst 1 Frage unter „Fragen“ beantworten"))
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "A")
        a = schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["anlegen"]
        self.assertEqual((a["geht"], a["grund"]), (True, None))

    def test_ohne_fragen_gleich_anlegen(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2, fragen=[]))
        self.assertTrue(schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["anlegen"]["geht"])

    def test_nach_dem_anlegen_nur_das_delta(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual((d["stand"], d["vorschlag"], d["themen"]), ("angenommen", None, []))   # Schritt leer (E4)
        bid = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND titel = 'Sichern'", (self.pid,)).fetchone()[0]
        verknuepfung.meilenstein_verknuepfen(self.con, bid, self.t2, "TL")                  # fest verknüpft (bogen_thema, A2922)
        themen.pflegen(self.con, self.pid, "CC1", self.t2, "Jede Nacht eine Sicherung, dazu jede Woche eine Rücksicherung.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.t2)                       # neue Fassung von TH2
        (z,) = schritt_grob.daten(self.con, self.pid)["themen"]                              # nur das geänderte Thema (E5)
        self.assertEqual((z["id"], z["aenderung"]["fassung"]), (self.t2, 2))
        self.assertEqual([b["titel"] for b in z["betroffen"]], ["Sichern"])
        self.assertTrue(z["betroffen"][0]["stand_text"])
        r = aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/thema-uebernehmen", {"thema": self.t2, "fassung": 2})   # „Übernehmen“
        self.assertEqual((r["thema"], r["wahl"]), (self.t2, "uebernehmen"))
        self.assertEqual(schritt_grob.daten(self.con, self.pid)["themen"], [])               # übernommen: die Zeile ist weg
        with self.assertRaisesRegex(aktionen.Ungueltig, "keine offene Änderung"):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/thema-uebernehmen", {"thema": self.t2, "fassung": 2})

    def test_nein_aendert_nichts(self):
        """A3005 (TH200 D): „Nein“ an der Karte eines geänderten Themas – schreibt thema_aenderung_wahl mit wahl=nein, stößt keinen
        Feinplaner an, und die Zeile fällt aus Schritt 2."""
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)
        bid = self.con.execute("SELECT id FROM bogen WHERE projekt_id = ? AND titel = 'Sichern'", (self.pid,)).fetchone()[0]
        verknuepfung.meilenstein_verknuepfen(self.con, bid, self.t2, "TL")
        themen.pflegen(self.con, self.pid, "CC1", self.t2, "Jede Nacht eine Sicherung, dazu jede Woche eine Rücksicherung.")
        themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.t2)
        self.assertEqual([z["id"] for z in schritt_grob.daten(self.con, self.pid)["themen"]], [self.t2])
        with mock.patch.object(feinplanung, "anstossen") as an:
            r = aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/thema-nein", {"thema": self.t2, "fassung": 2})   # „Nein“
        self.assertEqual((r["thema"], r["fassung"], r["wahl"], r["neu_geplant"], r["nacharbeit"]), (self.t2, 2, "nein", [], []))
        an.assert_not_called()                                                               # kein Feinplaner
        (e,) = self.con.execute("SELECT von, text FROM plan_ereignis WHERE projekt_id = ? AND art = 'thema_aenderung_wahl'",
                                (self.pid,)).fetchall()
        self.assertEqual((e["von"], json.loads(e["text"])["wahl"]), (kern.ENTWICKLER, "nein"))
        self.assertEqual(schritt_grob.daten(self.con, self.pid)["themen"], [])               # die Zeile ist weg
        with self.assertRaisesRegex(aktionen.Ungueltig, "keine offene Änderung"):
            aktionen.ausfuehren(self.con, self.pid, "/api/projektweg/thema-nein", {"thema": self.t2, "fassung": 2})

    def test_unten_zurueckgestellt_und_verworfen(self):
        self.frei()
        self.eintragen(1, plan(self.t1, self.t2))
        grobplan.annehmen(self.con, self.pid, kern.ENTWICKLER, 1)
        boegen = {r["titel"]: r["id"] for r in self.con.execute("SELECT id, titel FROM bogen WHERE projekt_id = ?", (self.pid,))}
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'zurueckgestellt' WHERE id = ?", (boegen["Sichern"],))
            self.con.execute("UPDATE bogen SET status = 'verworfen' WHERE id = ?", (boegen["Anmelden"],))
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual([b["titel"] for b in d["verworfen"]], ["Anmelden"])
        self.assertNotIn("zurueckgestellt", d)                                               # A2936: die Gruppe aller Schritte, nicht doppelt
        self.assertEqual([z["titel"] for z in projektweg_seite.zurueckgestellt(self.con, self.pid)["grob"]], ["Sichern"])

    def test_planer_laeuft_und_fehler(self):
        self.frei()
        grobplan.abschliessen(self.con, self.pid, kern.ENTWICKLER)                           # stößt den Planer an (Attrappe)
        self.assertEqual(schritt_grob.daten(self.con, self.pid)["stand"], "laeuft")
        grobplan.entwurf_eintragen(self.con, self.pid, self.gestartet[-1][1], None, fehler="kein JSON")
        d = schritt_grob.daten(self.con, self.pid)
        self.assertEqual(d["stand"], "fehler")
        self.assertEqual(d["fehler"]["funde"], ["kein JSON"])

    def test_nur_lesend(self):
        quelle = inspect.getsource(schritt_grob)
        for wort in ("INSERT", "UPDATE", "DELETE", "db.schreiben", "einfuegen"):
            self.assertNotIn(wort, quelle)

    def test_kein_passt_mehr(self):
        """KR28 (TL #48362): „passt“ je Meilenstein ist ganz weg – kein Weg, keine Funktion, nichts schreibt es."""
        self.assertFalse(hasattr(grobplan, "ms_passt"))
        for weg in ("/api/projektweg/ms-passt", "/api/projektweg/frage-antwort"):
            with self.assertRaises(LookupError):
                aktionen.ausfuehren(self.con, self.pid, weg, {})


class PlanerFragen(grob_test.Grund):
    """TL #48979 (B): die Fragen des Grobplaners sind echte Fragen an den Menschen unter „Fragen“ (TH200 E2/C5) – eine Antwort dort
    gilt im Schritt (Sperre weg), eine neue Fassung schließt die offenen der alten, der Planer liest die Antworten beim nächsten Lauf."""
    def offen(self):
        return [(r["an"], r["kurz"]) for r in self.con.execute("SELECT an, kurz FROM frage WHERE projekt_id = ? AND status = 'offen' ORDER BY id",
                                                              (self.pid,))]

    def fid(self, text):
        return self.con.execute("SELECT id FROM frage WHERE projekt_id = ? AND kurz LIKE ? ORDER BY id DESC", (self.pid, f"%{text}%")).fetchone()[0]

    def anlegen(self):
        return schritt_grob.daten(self.con, self.pid)["vorschlag"]["knoepfe"]["anlegen"]

    def test_zwei_fragen_antwort_und_neue_fassung(self):
        self.frei()
        zwei = plan(self.t1, self.t2)["fragen"] + [{"frage": "Sicherung auch in die Cloud?", "optionen": {"A": "nur lokal", "B": "auch Cloud"},
                                                    "empfehlung": "A", "grund": "einfacher", "themen": [f"TH{self.t2}"]}]
        grobplan.entwurf_eintragen(self.con, self.pid, 1, plan(self.t1, self.t2, fragen=zwei), modell="opus", usd=0.5)
        self.assertEqual(self.offen(), [("entwickler", "Grobplan Fassung 1: Anmelden auch mit Passwort?"),
                                        ("entwickler", "Grobplan Fassung 1: Sicherung auch in die Cloud?")])
        self.assertEqual(len([f for f in workbench.daten_fragen(self.con, self.pid) if f["kurz"].startswith("Grobplan Fassung 1")]), 2)
        self.assertEqual(self.anlegen()["grund"], "erst 2 Fragen unter „Fragen“ beantworten")
        kern.frage_antworten(self.con, self.pid, self.fid("Passwort"), "option", "A", "seite")              # unter „Fragen“ beantwortet
        self.assertEqual(grobplan.durchsprache(self.con, self.pid)[1]["antworten"], {"0": "A"})
        self.assertEqual(self.anlegen()["grund"], "erst 1 Frage unter „Fragen“ beantworten")
        grobplan.entwurf_eintragen(self.con, self.pid, 2, plan(self.t1, self.t2), modell="opus", usd=0.5)   # neue Fassung
        self.assertEqual(self.offen(), [("entwickler", "Grobplan Fassung 2: Anmelden auch mit Passwort?")])   # die alte offene ist zu
        alt = self.con.execute("SELECT status FROM frage WHERE id = ?", (self.fid("Cloud"),)).fetchone()[0]
        self.assertEqual(alt, "verworfen")
        kern.frage_antworten(self.con, self.pid, self.fid("Fassung 2: Anmelden"), "option", "B", "seite")
        self.assertEqual((self.anlegen()["geht"], self.anlegen()["grund"]), (True, None))
        ordner = os.path.join(self.ordner.name, "planer")
        grobplan._dateien(self.con, self.pid, grobplan.themen_frei(self.con, self.pid), ordner)           # der nächste Lauf liest sie
        with open(os.path.join(ordner, "antworten.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("auch Passwort", text)
        self.assertIn("nur Firmen-Konto", text)

    def test_begleiter_beantwortet_dieselbe_frage(self):
        self.frei()
        grobplan.entwurf_eintragen(self.con, self.pid, 1, plan(self.t1, self.t2), modell="opus", usd=0.5)
        r = grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "B")
        self.assertEqual(self.con.execute("SELECT status, antwort FROM frage WHERE id = ?", (r["frage_id"],)).fetchone()[:], ("beantwortet", "B"))
        self.assertEqual(self.offen(), [])                                                   # nichts bleibt unter „Fragen“ stehen
        self.assertEqual(grobplan.durchsprache(self.con, self.pid)[1]["antworten"], {"0": "B"})
        with self.assertRaises(kern.AmwFehler):
            grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "Z")

    def test_fragen_zaehlen_nicht_am_projektweg(self):
        self.assertNotIn("grob_fragen", inspect.signature(workbench._projektweg_dinge).parameters)   # C5: nur am Menü „Fragen“
        self.assertFalse(hasattr(grobplan, "fragen_offen_nach_ja"))


class AusA2408(seite_test.Grund):
    """Was aus A2408 weiter gilt (die Zeilen-Knöpfe sind weg, beantwortet wird unter „Fragen“ oder im Begleiter)."""
    def test_planer_nennt_den_meilenstein_der_frage(self):
        self.assertIn('"meilenstein"', grobplan.SCHEMA_TEXT)
        t = seite_test.demo(self.con, self.pid, "konzept")
        d = seite_test.grobplan_entwurf(t)
        d["fragen"][0]["meilenstein"] = "M2"
        frei = grobplan.themen_frei(self.con, self.pid)
        self.assertEqual(grobplan.pruefen(json.dumps(d), frei)["fragen"][0]["meilenstein"], "M2")
        d["fragen"][0]["meilenstein"] = "M9"
        with self.assertRaises(planer.PlanFehler):                                               # unbekannter Meilenstein ist ein Fund
            grobplan.pruefen(json.dumps(d), frei)


FENSTER = "document.querySelector('#pjw-fenster .pjw-fenster')"
GROB = "document.querySelector('.pjw-kachel[data-schritt=grob]')"


def geaendert(con, pid):
    """A3005: Grobplan (Fassung 1 aus demo grob1) angenommen, das erste Thema mit einem Meilenstein verknüpft und in neuer Fassung
    freigegeben – (id, name)."""
    grobplan.annehmen(con, pid, kern.ENTWICKLER, 1)
    tid, name = con.execute("SELECT id, name FROM thema WHERE projekt_id = ? ORDER BY id LIMIT 1", (pid,)).fetchone()
    bid = con.execute("SELECT id FROM bogen WHERE projekt_id = ? ORDER BY id LIMIT 1", (pid,)).fetchone()[0]
    verknuepfung.meilenstein_verknuepfen(con, bid, tid, "TL")
    themen.pflegen(con, pid, "CC1", tid, "Neue Fassung: dazu ein Knopf zum Zurücksetzen.")
    themen.freigeben(con, pid, kern.ENTWICKLER, tid)
    return tid, name
ANLEGEN = "document.querySelector('.pjw-ast-leiste .sg-anlegen')"
FLAECHE = f"(k => [k.disabled, getComputedStyle(k).backgroundColor])({ANLEGEN})"
DURCHSICHTIG = ("rgba(0, 0, 0, 0)", "transparent")


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):                  # A2950: den Planer je Thema gibt es nicht mehr
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        seite_test.demo(self.con, self.pid, "grob1")

    def rueckfrage(self, text):
        self.warten("document.querySelector('.rueckfrage-hg input')")
        self.tab.js(f"{{ const i = document.querySelector('.rueckfrage-hg input'); i.value = {json.dumps(text)};"
                    " i.dispatchEvent(new Event('input')); }"                      # wie Tippen: erst dann ist „Als Hinweis“ frei
                    " document.querySelector('.rueckfrage-hg .knopf.haupt').click(); true")

    def hinweis_da(self, bezug, wort):
        ende = time.time() + 20
        while time.time() < ende:
            h = [x for x in planhinweis.alle(self.con, self.pid, "grob") if x.get("bezug") == bezug and wort in (x.get("text") or "")]
            if h:
                return h
            time.sleep(0.2)
        self.fail(f"kein Hinweis zu {bezug}")

    def test_liste_und_anlegen_erst_nach_der_frage(self):
        """Kopf mit Zahlen, Thema vorne, Meilensteine darunter; „Meilensteine anlegen“ gesperrt mit Grund – ohne Fläche, auch am Handy
        (P1305) –, bis die Frage unter „Fragen“ beantwortet ist; dann legt der Klick die Meilensteine an."""
        for groesse in ("handy", "pc"):
            self.groesse(groesse)
            self.oeffnen("projektweg", ANLEGEN)
            gesperrt, flaeche = self.tab.js(FLAECHE)
            self.assertTrue(gesperrt, groesse)
            self.assertIn(flaeche, DURCHSICHTIG, groesse)
        self.assertIn("1 Frage unter „Fragen“", self.tab.js("document.querySelector('.pjw-ast-leiste .sg-grund').textContent"))
        self.assertRegex(self.tab.js("document.querySelector('.pjw-ast-leiste .sg-kopf').innerText"), r"\d+ Themen\s*→ \d+ Meilensteine")
        zeilen = self.tab.js("[...document.querySelectorAll('.sg-liste .pjw-zeile')].map(z => z.classList.contains('sg-thema') ? 'TH' : z.dataset.ms)")
        self.assertEqual(zeilen[0], "TH")
        self.assertEqual(sorted({z for z in zeilen if z != "TH"}), ["M1", "M2", "M3"])
        grobplan.frage_antwort(self.con, self.pid, kern.ENTWICKLER, 1, 0, "A")              # unter „Fragen“ beantwortet
        self.tab.js("zeige('projektweg', true); true")
        self.warten(f"{ANLEGEN} && !{ANLEGEN}.disabled", 10)
        self.assertNotIn(self.tab.js(FLAECHE)[1], DURCHSICHTIG)                             # frei: die Fläche kommt zurück
        self.tab.js(f"{ANLEGEN}.click(); true")
        ende = time.time() + 20
        while time.time() < ende and not grobplan.angenommen(self.con, self.pid):
            time.sleep(0.2)
        self.assertTrue(grobplan.angenommen(self.con, self.pid))

    def test_seitenfenster_felder_und_hinweise(self):
        """Seitenfenster des Meilensteins: Felder aus E3 und die Begründung; „⋯ Früher einplanen“ und „Überarbeiten lassen“ gehen als
        Hinweis an den Planer."""
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.sg-ms[data-ms=M3]')")
        self.tab.js("document.querySelector('.sg-ms[data-ms=M3]').click(); true")
        self.warten(f"{FENSTER} && {FENSTER}.querySelector('.pjw-sf-feld')")
        felder = self.tab.js("[...document.querySelectorAll('#pjw-fenster .pjw-sf-feld > h4, #pjw-fenster .pjw-sf-feld > summary')].map(x => x.textContent.trim())")
        for f in ("Ziel", "Fertig, wenn", "Themen", "Reihenfolge und Abhängigkeiten", "Begründung des Planers", "Verlauf"):
            self.assertIn(f, felder)
        text = self.tab.js(f"{FENSTER}.innerText")
        self.assertIn("endet mit Vorführung", text)                                            # Klartext, nicht der Schlüssel
        self.assertNotIn("vorfuehrung", text)
        self.tab.js("document.querySelector('#pjw-fenster .pjw-sf-mehr > summary').click();"
                    " [...document.querySelectorAll('#pjw-fenster .pjw-sf-menue button')].find(b => b.textContent.startsWith('Früher')).click(); true")
        self.rueckfrage("M3 vor M2, sonst fehlt der Speicher")
        self.assertTrue(self.hinweis_da("M3", "vor M2"))
        self.warten(f"!{FENSTER} && {ANLEGEN} && zustand.pwDaten.grob_schritt.vorschlag.hinweise.length === 1")   # neu geladen
        self.tab.js("document.querySelector('.pjw-ast-leiste .sg-ueberarbeiten').click(); true")
        self.warten("document.querySelector('.rueckfrage-hg') && document.querySelector('.rueckfrage-hg').innerText.includes('1 gemerkter Hinweis')")
        self.rueckfrage("und M1 kleiner")
        self.assertTrue(self.hinweis_da(None, "M1 kleiner"))

    def test_thema_fenster_mit_besprechen(self):
        """A3023 (TH200 A17): das Seitenfenster eines Themas in Schritt 2 hat unten das Feld „Besprechen“ – wie in Schritt 1."""
        self.groesse("pc")
        self.oeffnen("projektweg", GROB)
        self.tab.js(f"{GROB}.click(); true")
        self.warten("zustand.pwDaten && zustand.pwDaten.grob_schritt && zustand.pwDaten.grob_schritt.themen.length > 0")
        tid = self.tab.js("zustand.pwDaten.grob_schritt.themen[0].id")
        self.tab.js(f"pwOeffne({{art: 'sgthema', id: {tid}}}); true")
        feld = f"{FENSTER} && {FENSTER}.querySelector('.pjw-bespr[data-stueck=\"TH{tid}\"]')"
        self.warten(feld)
        self.assertEqual(self.tab.js(f"{FENSTER}.getAttribute('data-th')"), str(tid))
        self.assertEqual(self.tab.js(f"[...{FENSTER}.querySelectorAll('.pjw-sf-feld')].pop().classList.contains('pjw-bespr')"), True)   # unten

    def geaendert(self):
        return geaendert(self.con, self.pid)

    def test_nein_an_zeile_und_seitenfenster(self):
        """A3005 (TH200 D): ein geändertes Thema hat an der Zeile und im Seitenfenster „Übernehmen“ und „Nein“; „Nein“ schreibt
        wahl=nein, kein Feinplaner, und die Zeile fällt aus Schritt 2."""
        tid, name = self.geaendert()
        an = mock.patch.object(feinplanung, "anstossen")
        angestossen = an.start()
        self.addCleanup(an.stop)
        zeile = f"document.querySelector('.sg-thema.geaendert[data-th=\"{tid}\"]')"
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-kachel[data-schritt=grob]')")
        self.tab.js("document.querySelector('.pjw-kachel[data-schritt=grob]').click(); true")
        self.warten(zeile)
        self.assertEqual(self.tab.js(f"[...{zeile}.querySelectorAll('button')].map(b => b.textContent)"), ["Übernehmen", "Nein"])
        self.tab.js(f"{zeile}.click(); true")                                                # Seitenfenster des Themas
        self.warten(f"{FENSTER} && {FENSTER}.innerText.includes({json.dumps(name)})")
        knoepfe = self.tab.js(f"[...{FENSTER}.querySelectorAll('button')].map(b => b.textContent.trim())")
        self.assertIn("Übernehmen", knoepfe)
        self.assertIn("Nein", knoepfe)
        self.tab.js(f"{zeile}.querySelector('.sg-nein').click(); true")                      # „Nein“ an der Zeile
        self.warten(f"!{zeile}")
        (e,) = self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'thema_aenderung_wahl'", (self.pid,)).fetchall()
        self.assertEqual(json.loads(e["text"])["wahl"], "nein")
        angestossen.assert_not_called()

    def test_nein_bilder(self):
        """A3005: Bilder PC/Handy hell/dunkel – die Zeile des geänderten Themas mit „Übernehmen“ und „Nein“, dazu das Seitenfenster."""
        tid, _ = self.geaendert()
        zeile = f"document.querySelector('.sg-thema.geaendert[data-th=\"{tid}\"] .sg-nein')"
        grob = "document.querySelector('.pjw-kachel[data-schritt=grob]')"
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                self.assertEqual(self.besuchen("projektweg", "a3005-nein", bereit=grob, tun=f"{grob}.click(); true", danach=zeile, g=g, t=th),
                                 [], f"{g} {th}")
                self.assertEqual(self.besuchen("projektweg", "a3005-nein-fenster", bereit=grob,
                                               tun=f"{grob}.click(); pwOeffne({{art: 'sgthema', id: {tid}}}); true",
                                               danach=f"{FENSTER} && [...{FENSTER}.querySelectorAll('button')].some(b => b.textContent.trim() === 'Nein')",
                                               g=g, t=th), [], f"Fenster {g} {th}")
                self.groesse(g)                                                             # A3005 (TL P2132): nach „Nein“ Karte weg, Meldung da
                self.oeffnen("projektweg", grob)
                self.thema(th)
                self.tab.js(f"{grob}.click(); true")
                self.warten(zeile)
                self.tab.js(f"{zeile}.click(); true")
                self.warten(f"!{zeile} && [...document.querySelectorAll('.toast')].some(x => x.textContent.includes('abgelehnt'))")
                self.assertEqual(self.pruefen("a3005-nein-danach", g, th), [], f"danach {g} {th}")
                self.con.execute("DELETE FROM plan_ereignis WHERE projekt_id = ? AND art = 'thema_aenderung_wahl'", (self.pid,))
                self.con.commit()                                                           # Änderung wieder offen für das nächste Bild

    def test_knoepfe_mit_abstand(self):
        """A3005 (TL P2132): „Übernehmen“ und „Nein“ kleben nicht aneinander – Abstand wie bei den Knöpfen im Kopf (8 px), PC und Handy."""
        tid, _ = self.geaendert()
        zeile = f"document.querySelector('.sg-thema.geaendert[data-th=\"{tid}\"]')"
        grob = "document.querySelector('.pjw-kachel[data-schritt=grob]')"
        for g in ("pc", "handy"):
            self.groesse(g)
            self.oeffnen("projektweg", grob)
            self.tab.js(f"{grob}.click(); true")
            self.warten(f"{zeile} && {zeile}.querySelector('.sg-nein')")
            ue, nein = self.tab.js(f"['.sg-uebernehmen', '.sg-nein'].map(s => (r => [r.left, r.right, r.top])({zeile}.querySelector(s).getBoundingClientRect()))")
            if abs(ue[2] - nein[2]) < 1:                                                    # nebeneinander
                self.assertGreaterEqual(nein[0] - ue[1], 8, g)
            else:                                                                           # umgebrochen: nicht übereinander geschoben
                self.assertGreater(nein[2], ue[2], g)

    def test_rundgang(self):
        for g in ("pc", "handy"):
            for th in ("hell", "dunkel"):
                fehler = self.besuchen("projektweg", "projektweg-grob-e9", bereit="document.querySelector('.sg-liste')", g=g, t=th)
                self.assertEqual(fehler, [], f"{g} {th}")
                fehler = self.besuchen("projektweg", "projektweg-grob-e9-fenster", bereit="document.querySelector('.sg-liste')",
                                       tun="pwOeffne({art: 'ms', id: 'M2'})", danach=FENSTER, g=g, t=th)
                self.assertEqual(fehler, [], f"Fenster {g} {th}")


class Online(OnlineRundgang):
    """A3005 (TL #49724): „Nein“ geht online wie „Übernehmen“ – für den System-Admin beide Knöpfe, „Nein“ über den Briefkasten."""
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, feinplanung):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        seite_test.demo(self.con, self.pid, "grob1")
        self.tid, _ = geaendert(self.con, self.pid)

    def zeile(self, knopf=""):
        return f"document.querySelector('.sg-thema.geaendert[data-th=\"{self.tid}\"] {knopf}')"

    def test_nein_online_ueber_den_briefkasten(self):
        self.groesse("handy")
        self.oeffnen("projektweg", GROB)
        self.tab.js(f"{GROB}.click(); true")
        self.warten(self.zeile(".sg-nein"))
        self.assertEqual(self.tab.js(f"[...{self.zeile()}.querySelectorAll('button')].map(b => b.textContent)"), ["Übernehmen", "Nein"])
        an = mock.patch.object(feinplanung, "anstossen")
        angestossen = an.start()
        self.addCleanup(an.stop)
        self.tab.js(f"{self.zeile('.sg-nein')}.click(); true")
        ende = time.time() + 15
        while time.time() < ende and not self.con.execute("SELECT 1 FROM plan_ereignis WHERE art = 'thema_aenderung_wahl'").fetchone():
            self.ab.eingang()                                                                   # der PC holt ab und führt aus
            time.sleep(0.3)
        (e,) = self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = 'thema_aenderung_wahl'", (self.pid,)).fetchall()
        self.assertEqual(json.loads(e["text"])["wahl"], "nein")
        angestossen.assert_not_called()

    def test_bilder_online(self):
        self.ueberall("projektweg", "a3005-nein-online", bereit=GROB, tun=f"{GROB}.click(); true",
                      danach=self.zeile(".sg-nein") + " && !document.getElementById('ladeanzeige')")


if __name__ == "__main__":
    import unittest
    unittest.main()
