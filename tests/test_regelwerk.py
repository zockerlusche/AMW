"""Grund-Regelwerk: die mitgelieferte Vorlage (Deutsch/Englisch), ihre Übernahme beim Anlegen eines Projekts (Arbeitsregeln
mit Herkunft, Beschluss, Definition of Done, erste Version), Anzeige der Herkunft und die Umstellung auf Schema 23."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import tempfile
import unittest
from unittest import mock

from amw import assistent, db, kern, planung, regelwerk, wissen, workbench

N = regelwerk.vorlage()["nummer"]                    # die laufende Fassung der Vorlage – Übernahmen tragen „Gx/N“


class Vorlage(unittest.TestCase):
    def test_beide_sprachen_sind_vollstaendig_und_deckungsgleich(self):
        self.assertEqual(regelwerk.pruefen(), [])
        de = regelwerk.vorlage("de")
        nrs = [r["nr"] for r in de["regeln"]]                  # A3041 (B3092): G15, G22, W3 entfernt, Nummern der übrigen bleiben, G24 neu
        self.assertEqual(nrs, [f"G{i}" for i in range(1, 25) if i not in (15, 22)] + ["W1", "W2", "W4"])
        self.assertEqual(de["versionen"], {"schema": "MAJOR.MINOR.PATCH", "erste": "0.1.0"})
        self.assertEqual(regelwerk.vorlage("xx")["name"], de["name"])                       # unbekannte Sprache: Deutsch

    def test_erfahrung_nur_wo_sie_belegt_ist(self):
        """Eine „Erfahrung“ steht nur an den Regeln, deren Anlass belegt ist – alle anderen haben ein „Warum“ aus der Regel selbst."""
        de = regelwerk.vorlage("de")
        self.assertEqual([r["nr"] for r in de["regeln"] if "erfahrung" in r], ["G1", "G2", "G4", "G7", "G17", "G19", "W1", "W4"])
        self.assertEqual(sum("warum" in r for r in de["regeln"]), len(de["regeln"]) - 8)       # alle anderen: Warum (A2564)

    def test_vorgabe_alle_grundregeln_takt_nur_fuer_chat_leads(self):
        g = [r["nr"] for r in regelwerk.vorlage()["regeln"] if r["nr"].startswith("G")]
        self.assertEqual(regelwerk.vorgabe(), g)                                               # alle Grundregeln (A2564: aus der Vorlage)
        self.assertEqual(regelwerk.vorgabe(lead_chat=True)[-1], "W4")

    def test_vorlage_nennt_keine_werkzeuge_und_keine_namen(self):
        for sprache in regelwerk.SPRACHEN:
            text = open(os.path.join(regelwerk.ORDNER, f"grundregelwerk.{sprache}.json"), encoding="utf-8").read().lower()
            for wort in ("claude", "cowork", r"schedule"):       # „scheduled task“ ist das allgemeine Wort, kein Werkzeug
                self.assertNotRegex(text, wort, sprache)


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "t.db"))
        self.addCleanup(lambda: self.con.close())
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "Chef", rolle="lead", arbeitsweise="chat")
        kern.agent_neu(self.con, self.pid, "Maler")

    def regeln(self):
        return self.con.execute("SELECT nr, text, beleg, vorlage FROM regel WHERE projekt_id = ? AND ebene = 'arbeit' ORDER BY nr", (self.pid,)).fetchall()


class Uebernahme(Grund):
    def test_regeln_beschluss_und_definition_of_done(self):
        erg = regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER, lead_chat=True)
        regeln = self.regeln()
        g = regelwerk.vorgabe()                                                                # A2564: Zahlen aus der Vorlage
        self.assertEqual((erg["regeln"], len(regeln), erg["dod"]), (len(g) + 1, len(g) + 1, True))
        self.assertEqual([r["vorlage"] for r in regeln], [f"{x}/{N}" for x in g] + [f"W4/{N}"])
        self.assertEqual({r["beleg"] for r in regeln}, {f"B{erg['beschluss']}"})                # Regeln brauchen einen Beschluss als Quelle
        self.assertTrue(regeln[0]["text"].startswith("Versionen. Versionen vergibt die AMW"))
        b = self.con.execute("SELECT stichwort, regel, quelle FROM beschluss WHERE id = ?", (erg["beschluss"],)).fetchone()
        self.assertIn(f"Grund-Regelwerk {N} übernommen: G1, G2", b["regel"])
        self.assertEqual(planung.leitbild(self.con, self.pid)["dod"], regelwerk.vorlage("de")["dod"])
        with self.assertRaises(kern.AmwFehler):                                                 # nur beim Anlegen
            regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER)

    def test_auswahl_eigener_wortlaut_und_sprache(self):
        regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER, auswahl=["W1", "G13", "G1"], texte={"G13": "  Keine   Geheimnisse – nirgends. "}, sprache="en")
        regeln = self.regeln()
        self.assertEqual([(r["nr"], r["vorlage"]) for r in regeln], [(1, f"G1/{N}"), (2, f"G13/{N}"), (3, f"W1/{N}")])   # Reihenfolge der Vorlage
        self.assertEqual(regeln[1]["text"], "Keine Geheimnisse – nirgends.")
        self.assertTrue(regeln[0]["text"].startswith("Versions. The AMW assigns"))
        for falsch in (["G99"], []):
            with self.assertRaises(kern.AmwFehler):
                regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER, auswahl=falsch)

    def test_vorhandene_definition_of_done_bleibt(self):
        planung.leitbild_setzen(self.con, self.pid, kern.ENTWICKLER, dod=["Eigene Regel"])
        self.assertFalse(regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER)["dod"])
        self.assertEqual(planung.leitbild(self.con, self.pid)["dod"], ["Eigene Regel"])

    def test_herkunft_warum_und_angepasst(self):
        regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER, auswahl=["G1", "G3"], texte={"G3": "Eigener Weg."})
        d = {r["nr"]: r for r in workbench.daten_wissen(self.con, self.pid, {})["regeln"]}
        self.assertEqual((d[1]["grund"]["de"]["nr"], d[1]["grund"]["de"]["angepasst"]), ("G1", False))
        self.assertIn("erfahrung", d[1]["grund"]["de"])
        self.assertEqual(d[1]["grund"]["en"]["titel"], "Versions")
        self.assertEqual((d[2]["grund"]["de"]["angepasst"], "warum" in d[2]["grund"]["de"], "erfahrung" in d[2]["grund"]["de"]), (True, True, False))
        self.assertEqual(d[2]["grund"]["de"]["gruppe"], "Arbeit und Nachweis")
        bid = wissen.beschluss_neu(self.con, self.pid, "Chef", "Eigene", "Eigene Regel", "Chef")
        wissen.regel_setzen(self.con, self.pid, "Chef", "arbeit", 3, "Projekteigene Regel", bid)
        eigene = next(r for r in workbench.daten_wissen(self.con, self.pid, {})["regeln"] if r["nr"] == 3)
        self.assertIsNone(eigene.get("grund"))                                                  # projekteigen: keine Herkunft
        self.assertIsNone(regelwerk.herkunft("X9/1"))
        self.assertIsNone(regelwerk.herkunft(None))

    def test_kopie_in_ein_anderes_projekt_nimmt_die_herkunft_mit(self):
        regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER, auswahl=["G1", "G2"])
        with db.schreiben(self.con):
            neu = db.einfuegen(self.con, "projekt", name="Zwei", angelegt_utc=db.jetzt())
        self.assertEqual(wissen.regeln_uebernehmen(self.con, neu, self.pid), 2)
        self.assertEqual([r[0] for r in self.con.execute("SELECT vorlage FROM regel WHERE projekt_id = ? ORDER BY nr", (neu,))], [f"G1/{N}", f"G2/{N}"])

    def test_pflicht_kontext_takt_fuer_den_chat_lead_und_version(self):
        regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER, lead_chat=True)
        wissen.release_version(self.con, self.pid, kern.ENTWICKLER, "0.1.0", "Projekt angelegt")
        chef, maler = kern.kontext(self.con, self.pid, "Chef"), kern.kontext(self.con, self.pid, "Maler")
        self.assertIn(f"Dein Rhythmus (KR{len(regelwerk.vorgabe()) + 1}): Rhythmus für einen Lead, der als Chat arbeitet.", chef)   # nach allen G (A2564)
        self.assertNotIn("Dein Rhythmus", maler)                                                    # nur der Chat-Lead
        for text in (chef, maler):
            self.assertIn("Version: aktuell 0.1.0 · Stapeln, Nummerieren und Ausliefern macht die AMW", text)   # A3021: Bündeln ohne Agent für alle


class Anlegen(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        umgebung = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": self.ordner.name})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        for k in ("AMW_PROJEKT", "AMW_AGENT"):
            os.environ.pop(k, None)

    def test_neues_projekt_mit_grund_regelwerk(self):
        schritte = assistent.schnell("Neu", lead="Chef", agenten=("A1",), hooks=False, ausgabe=lambda *a: None, lead_chat=True,
                                     regelwerk={"auswahl": None, "texte": {}, "sprache": "de"})
        n = len(regelwerk.vorgabe()) + 1                                                       # alle G + W4 (A2564: aus der Vorlage)
        self.assertTrue(any(f"Grund-Regelwerk {N}: {n} Regeln übernommen" in s and "Definition of Done" in s for s in schritte), schritte)
        self.assertTrue(any("Version 0.1.0 eingetragen" in s for s in schritte), schritte)
        con = db.verbinde()
        self.addCleanup(con.close)
        pid = db.projekt_id(con, "Neu")
        self.assertEqual(con.execute("SELECT count(*) FROM regel WHERE projekt_id = ? AND vorlage IS NOT NULL", (pid,)).fetchone()[0], n)
        self.assertEqual(tuple(con.execute("SELECT art, version, titel FROM release WHERE projekt_id = ?", (pid,)).fetchone()), ("version", "0.1.0", "Projekt angelegt"))
        nochmal = assistent.schnell("Neu", lead="Chef", agenten=("A1",), hooks=False, ausgabe=lambda *a: None, regelwerk={"auswahl": None})
        self.assertFalse(any("Regelwerk" in s for s in nochmal), nochmal)                       # das Projekt gibt es schon: nichts doppelt
        with self.assertRaises(kern.AmwFehler):
            assistent.schnell("Drei", lead="Chef", agenten=(), hooks=False, ausgabe=lambda *a: None, regeln_von="Neu", regelwerk={})

    def test_ohne_angabe_bleibt_alles_wie_bisher(self):
        assistent.schnell("Leer", lead="Chef", agenten=(), hooks=False, ausgabe=lambda *a: None)
        con = db.verbinde()
        self.addCleanup(con.close)
        pid = db.projekt_id(con, "Leer")
        self.assertEqual((con.execute("SELECT count(*) FROM regel WHERE projekt_id = ?", (pid,)).fetchone()[0],
                          con.execute("SELECT count(*) FROM release WHERE projekt_id = ?", (pid,)).fetchone()[0]), (0, 0))


class Umstellung(Grund):
    def test_22_nach_23(self):
        bid = wissen.beschluss_neu(self.con, self.pid, "Chef", "Alt", "Alte Regel", "Chef")
        wissen.regel_setzen(self.con, self.pid, "Chef", "arbeit", 1, "Alte Regel", bid)
        for sp in ("braucht_gb", "braucht_vram_gb", "braucht_platte_gb", "rechner"):   # Bedarf und Rechner je Lauf kamen mit Schema 24
            self.con.execute(f"ALTER TABLE lauf DROP COLUMN {sp}")
        for sp in ("hinweis", "hinweis_gruppe"):   # Satz für die Versionshinweise kam mit Schema 26
            self.con.execute(f"ALTER TABLE aufgabe DROP COLUMN {sp}")
        for tab in ("nachricht", "frage_verlauf"):   # wer von den Menschen es war, kam mit Schema 27
            if self.con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (tab,)).fetchone():
                self.con.execute(f"ALTER TABLE {tab} DROP COLUMN benutzer")
        self.con.execute("DROP INDEX IF EXISTS nachricht_bezug")      # Bezug an Nachrichten kam mit Schema 29
        self.con.execute("DROP INDEX IF EXISTS nachricht_antwort")
        self.con.execute("ALTER TABLE nachricht DROP COLUMN bezug")
        for sp in ("groesse", "art"):                     # Größe und Art kamen mit Schema 30
            self.con.execute(f"ALTER TABLE aufgabe DROP COLUMN {sp}")
        for sp in ("befehl", "ordner", "ergebnis_datei", "frist_min", "waechter", "ausfuehrer", "spitze_gb"):   # Läufe überleben, Bedarf lernen (Schema 31)
            self.con.execute(f"ALTER TABLE lauf DROP COLUMN {sp}")
        self.con.execute("DROP TABLE paket")               # Arbeitspakete kamen mit Schema 33
        for tab in ("runde_gelesen", "runde"):   # Lead-Runde kam mit Schema 32
            self.con.execute(f"DROP TABLE {tab}")
        self.con.execute("ALTER TABLE agent DROP COLUMN entfernt_utc")      # Agenten entfernen kam mit Schema 28
        self.con.execute("ALTER TABLE regel DROP COLUMN vorlage")
        self.con.execute("PRAGMA user_version = 22")
        pfad = self.con.execute("PRAGMA database_list").fetchone()[2]
        self.con.close()
        self.con = db.verbinde(pfad)
        self.assertEqual(self.con.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        r = self.con.execute("SELECT text, vorlage FROM regel").fetchone()
        self.assertEqual(tuple(r), ("Alte Regel", None))                                        # Bestand bleibt, projekteigen


class SchnittstelleUndThemen(Grund):
    """A1782 (Marcel 15.11. 18:06): G21 „Nur über die Schnittstelle“; regelwerk uebernehmen scheiterte mit „--thema fehlt“, sobald
    das Projekt Themen hat (der Befehl kennt kein --thema) – jetzt Thema „Grund-Regelwerk“; „alle“ übernimmt alle fehlenden."""

    def cli(self, *args):
        import contextlib
        import io
        from amw import cli
        aus = io.StringIO()
        with mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "t.db")}), contextlib.redirect_stdout(aus), contextlib.redirect_stderr(aus):
            rc = cli.main(list(args) + ["--projekt", "P", "--von", "Chef"])
        return rc, aus.getvalue()

    def test_mit_themen_alle_uebernehmen(self):
        from amw import themen
        themen.neu(self.con, self.pid, "Chef", "Planung")                          # Projekt mit Themen: Beschluss braucht eins
        rc, aus = self.cli("regelwerk", "uebernehmen", "alle")
        g = regelwerk.vorgabe()                                                        # A2564: aus der Vorlage
        self.assertIn(f"{g[-1]} übernommen als KR{len(g)}", aus)
        self.assertEqual(len(self.regeln()), len(g))                                  # alle G, keine wahlweisen
        b = self.con.execute("SELECT thema FROM beschluss WHERE projekt_id = ? ORDER BY id DESC LIMIT 1", (self.pid,)).fetchone()
        self.assertEqual(b["thema"], "Grund-Regelwerk")
        self.assertIn("Alle Grundregeln sind schon übernommen", self.cli("regelwerk", "uebernehmen", "alle")[1])

    def test_ohne_themen_bleibt_es_ohne(self):
        self.cli("regelwerk", "uebernehmen", "G1,G21")
        self.assertEqual([r["vorlage"] for r in self.regeln()], [f"G1/{N}", f"G21/{N}"])
        self.assertFalse(self.con.execute("SELECT 1 FROM thema WHERE projekt_id = ?", (self.pid,)).fetchone())

    def test_widerspruch_zu_g21_wird_gemeldet(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "regel", ebene="projekt", projekt_id=self.pid, nr=1, text="Stand lesen per sqlite aus tl_lesen.db",
                         stand_utc=db.jetzt())
        self.assertEqual([w["ref"] for w in regelwerk.widersprueche(self.con, self.pid)], ["PR1"])
        self.assertEqual(regelwerk.widersprueche_melden(self.con), 1)
        self.assertEqual(regelwerk.widersprueche_melden(self.con), 0)               # einmal, nicht bei jeder Runde
        self.assertIn("Widerspricht G21", regelwerk.bericht(self.con, self.pid))


    def test_neue_fassung_g14_melden_und_uebernehmen(self):
        """A1825: G14 bekam in Fassung 6 die Worktree-Ausnahme – Projekte mit älterer G14 sehen „neue Fassung“, der Lead
        bekommt einmal eine Meldung, „uebernehmen G14“ ersetzt den Text derselben Regel mit eigenem Beschluss."""
        self.cli("regelwerk", "uebernehmen", "G14")
        with db.schreiben(self.con):
            self.con.execute("UPDATE regel SET vorlage = 'G14/5', text = 'alter Text' WHERE vorlage LIKE 'G14/%'")
        g14 = next(x for x in regelwerk.abgleich(self.con, self.pid)["regeln"] if x["nr"] == "G14")
        self.assertEqual((g14["status"], g14["fassung"]), ("neue_fassung", "5"))
        self.assertIn("neue Fassung (übernommen aus 5)", regelwerk.bericht(self.con, self.pid))
        self.assertEqual(regelwerk.fassungen_melden(self.con), 1)
        self.assertEqual(regelwerk.fassungen_melden(self.con), 0)                    # einmal, nicht bei jeder Runde
        rc, aus = self.cli("regelwerk", "uebernehmen", "G14")
        self.assertIn("G14 neue Fassung in KR1", aus)
        r = self.regeln()
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["vorlage"], f"G14/{N}")
        self.assertIn("git worktree remove", r[0]["text"])
        self.assertEqual(next(x for x in regelwerk.abgleich(self.con, self.pid)["regeln"] if x["nr"] == "G14")["status"], "drin")
        self.assertIn("schon übernommen", self.cli("regelwerk", "uebernehmen", "G14")[1])


if __name__ == "__main__":
    unittest.main()


class ErsetzenHeisstAltesEntfernen(Grund):
    """A2948 (TH152 Fassung 5, B3056): Grundregel G23 „Ersetzen heißt Altes entfernen“ (im Projekt AMW KR28) in beiden Vorlagen; seit
    A3041 (B3092) grenzt G23 sich von G14 (Löschen) ab – der Abgleich bietet G23 und die neue Fassung von G14 jedem Projekt an."""

    def test_g23_in_de_und_en(self):
        nummern = []
        for spr in ("de", "en"):
            v = regelwerk.vorlage(spr)
            nummern.append([x["nr"] for x in v["regeln"]])
            g = {x["nr"]: x for x in v["regeln"]}
            r = g["G23"]
            self.assertEqual(r["gruppe"], "C", spr)
            self.assertTrue(r.get("warum"), spr)
            self.assertIn("G14", r["text"], spr)                                              # Abgrenzung: Löschen → G14
            self.assertEqual(g["G14"]["geaendert"], v["nummer"], spr)
        self.assertEqual(nummern[0], nummern[1])                                              # gleiche Nummernfolge DE/EN
        self.assertIn("im selben Paket", regelwerk.vorlage("de")["regeln"][nummern[0].index("G23")]["text"])

    def test_abgleich_bietet_g23_und_neue_g14_an(self):
        regelwerk.uebernehmen(self.con, self.pid, kern.ENTWICKLER, auswahl=[x for x in regelwerk.vorgabe() if x != "G23"])
        with db.schreiben(self.con):
            self.con.execute("UPDATE regel SET vorlage = 'G14/7' WHERE vorlage LIKE 'G14/%'")
        st = {x["nr"]: x["status"] for x in regelwerk.abgleich(self.con, self.pid)["regeln"] if x["nr"] in ("G14", "G23")}
        self.assertEqual(st, {"G14": "neue_fassung", "G23": "fehlt"})


# A3041 (B3092, Marcel 15.12. 17:28, D4348; TL #50299): die Grundregeln im Wortlaut der KR des Projekts AMW (amw regeln, Stand 15.12.)
KR_WORTLAUT = {
    "G1": "Versionen. Versionen vergibt die AMW beim Ausliefern, nach dem Schema des Projekts (MAJOR.MINOR.PATCH). Kein Agent setzt eine"
          " Versionsnummer.",
    "G3": "Weg einer Änderung. Aufgabe → eigener Zweig → Prüfbitte auf genau diesen Stand. Die AMW startet den Kurztest, der Prüfer urteilt,"
          " die AMW führt zusammen und liefert aus. Neuer Stand = neue Prüfung.",
    "G5": "Warten melden, weiterarbeiten. Wer wartet, setzt den Wartegrund und nimmt das nächste Stück – den Rest regelt die AMW.",
    "G12": "Der Lead führt, der Mensch entscheidet. Der Lead plant, verteilt, prüft und gibt in seinem Rahmen frei; Freigaben mit Außenwirkung"
           " (Veröffentlichen, Kosten, Löschen, Schema) gibt nur der Mensch. Veröffentlicht wird nur, was auf genau diesem Stand grün geprüft"
           " ist – nur benannte Dateien committen, keine Zweige löschen, nichts erzwingen.",
    "G14": "Löschen. Fremdes – Prozesse, Dateien, Daten, die nicht die AMW oder ein Agent selbst angelegt hat – löscht nur der Mensch; ein"
           " fremder Hänger wird gemeldet, Agenten beenden nur eigene Prozesse. Rekursiv nur abgesichert (fester Pfad oder ${VAR:?}) und nur im"
           " Temp-Pfad der AMW; eigene Worktrees nur mit git worktree remove --force.",
    "G16": "Gemeinsame Mittel. Bildschirm, Grafikkarte und schwere Läufe nur über die Lauf-Schlange – sie startet, wenn frei ist; Fenster-Läufe"
           " nur bei freigegebenem Bildschirm.",
    "G19": "Eins nach dem anderen. Ein Stück zu Ende, bevor das nächste beginnt; dazwischenschieben entscheidet nur der Mensch.",
    "G24": "AMW gleich für alle. Die AMW ist für alle Projekte gleich: dieselben Funktionen, dasselbe Aussehen, keine Sonderwege je Projekt."
           " Verschieden sind nur echte Projektwerte (Ordner, Befehle, Farbe, Fristen).",
}


class B3092(unittest.TestCase):
    def test_wortlaute_wie_die_kr_des_projekts_amw(self):
        g = {r["nr"]: r for r in regelwerk.vorlage("de")["regeln"]}
        for nr, text in KR_WORTLAUT.items():
            self.assertIn(nr, g)
            self.assertEqual(regelwerk.regeltext(g[nr]), text, nr)

    def test_entfernt_neu_und_fassung(self):
        for spr in regelwerk.SPRACHEN:
            v = regelwerk.vorlage(spr)
            g = {r["nr"]: r for r in v["regeln"]}
            self.assertEqual(v["nummer"], 9, spr)
            for weg in ("G15", "G22", "W3"):
                self.assertNotIn(weg, g, (spr, weg))
            for nr in ("G1", "G3", "G5", "G12", "G14", "G16", "G19", "G23"):
                self.assertEqual(g[nr].get("geaendert"), 9, (spr, nr))     # die Projekte sehen „neue Fassung“ (abgleich)
            self.assertIn("G24", g, spr)
            self.assertEqual((g["G24"]["gruppe"], bool(g["G24"].get("warum"))), ("C", True), spr)
            self.assertIn("B3091", g["G24"]["warum"], spr)
            self.assertIn("G14", g["G23"]["text"], spr)                    # Abgrenzung nur noch die Löschen-Regel
            self.assertNotIn("G22", " ".join(r["text"] for r in v["regeln"]), spr)

    def test_dod_kurztest_und_version_von_der_amw(self):
        de, en = regelwerk.vorlage("de")["dod"], regelwerk.vorlage("en")["dod"]
        self.assertIn("Kurztest grün je Paket, ganze Suite nachts im Bündel grün", de)
        self.assertIn("Beleg und Zusammenfassung eingetragen (die Version vergibt die AMW)", de)       # Lead #50352: nicht gegen G1
        self.assertNotIn("Tests und Proben grün", de)
        self.assertEqual(len(de), len(en))
        self.assertFalse(any("version entered" in x for x in en))
