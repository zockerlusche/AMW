"""Festplatte: freier Platz je Laufwerk mit Warnstufen, Meldung an Lead und Mensch (einmal je Stufe), Aufräumvorschläge
für alte Sicherungen nach der Aufbewahrungsregel. Gelöscht wird nie etwas."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import collections
import datetime
import os
import tempfile
import unittest
from unittest import mock

from amw import betrieb, db, einstellungen, kern, platte, workbench

Platz = collections.namedtuple("Platz", "total used free")
GB = 2 ** 30


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.daten = os.path.join(self.ordner.name, "daten")
        os.makedirs(self.daten)
        umgebung = mock.patch.dict(os.environ, {"LOCALAPPDATA": os.path.join(self.ordner.name, "lokal")})
        umgebung.start()
        self.addCleanup(umgebung.stop)
        pfad = os.path.join(self.daten, "amw.db")
        self.con = db.anlegen(pfad)
        self.addCleanup(self.con.close)
        ort = mock.patch.object(db, "db_pfad", lambda: pfad)
        ort.start()
        self.addCleanup(ort.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")

    def sicherung(self, name, mb=1, dokumente_mb=0):
        with open(os.path.join(self.daten, name), "wb") as f:
            f.write(b"x" * (mb * 2 ** 20))
        if dokumente_mb:
            ablage = os.path.join(self.daten, os.path.splitext(name)[0] + "-dokumente", "a")
            os.makedirs(ablage)
            with open(os.path.join(ablage, "d.bin"), "wb") as f:
                f.write(b"x" * (dokumente_mb * 2 ** 20))


class Laufwerke(Grund):
    def test_stufen_und_leitstand(self):
        frei = [50]
        messen = lambda pfad: Platz(100 * GB, (100 - frei[0]) * GB, frei[0] * GB)
        l = platte.laufwerke(self.con, messen)
        self.assertEqual(len(l), 1)
        self.assertEqual((l[0]["frei_gb"], l[0]["gesamt_gb"], l[0]["frei_prozent"], l[0]["stufe"], l[0]["daten"]), (50.0, 100.0, 50.0, None, True))
        frei[0] = 12
        self.assertEqual(platte.laufwerke(self.con, messen)[0]["stufe"], "gelb")
        frei[0] = 4
        self.assertEqual(platte.laufwerke(self.con, messen)[0]["stufe"], "rot")
        einstellungen.speichern({"platte_gelb_prozent": 3, "platte_rot_prozent": 1})             # einstellbar
        self.assertIsNone(platte.laufwerke(self.con, messen)[0]["stufe"])
        einstellungen.speichern({"platte_gelb_prozent": 15, "platte_rot_prozent": 5})
        with mock.patch.object(platte.shutil, "disk_usage", messen):
            r = betrieb.auslastung(self.con, self.pid)
            self.assertEqual([(x["laufwerk"], x["stufe"], x["frei_gb"]) for x in r["platte"]], [(platte.laufwerk(self.daten), "rot", 4.0)])
            self.assertNotIn("projekte", r["platte"][0])                                         # im Leitstand nur Zahlen
            frei[0] = 60
            self.assertEqual(betrieb.auslastung(self.con, self.pid)["platte"], [])               # genug frei: kein Eintrag
        self.assertEqual(platte.laufwerke(self.con, mock.Mock(side_effect=OSError("weg"))), [])  # nicht messbar: fehlt, kein Fehler

    def test_meldung_einmal_je_stufe_an_lead_und_mensch(self):
        frei = [50]
        wache = platte.Wache(self.con, lambda pfad: Platz(100 * GB, (100 - frei[0]) * GB, frei[0] * GB))
        nachrichten = lambda: [(r["kurz"], sorted(e[0] for e in self.con.execute("SELECT agent FROM empfang WHERE nachricht_id = ?", (r["id"],))))
                               for r in self.con.execute("SELECT id, kurz FROM nachricht ORDER BY id")]
        self.assertEqual(wache.runde(jetzt=1000), [])                                            # genug frei
        frei[0] = 12
        self.assertEqual(wache.runde(jetzt=1100), [])                                            # zu früh: noch keine neue Messung
        texte = wache.runde(jetzt=1000 + platte.PRUEFEN_S)
        self.assertEqual(len(texte), 1)
        self.assertRegex(texte[0], r"^Laufwerk \S+ wird knapp: noch 12,0 GB frei \(12,0 % von 100,0 GB\)\. Temporäres räumt die AMW selbst weg \(KR14\); alte Sicherungen gehen ins Archiv\.$")   # A2460
        self.assertEqual([wer for _, wer in nachrichten()], [["TL"], [kern.ENTWICKLER]])         # Lead und Mensch, je einmal
        self.assertEqual(wache.runde(jetzt=1000 + 2 * platte.PRUEFEN_S), [])                     # gleiche Stufe: nicht noch einmal
        self.assertEqual(platte.Wache(self.con, wache.messen).runde(jetzt=5000), [])             # auch nicht nach einem Neustart
        frei[0] = 4
        texte = wache.runde(jetzt=1000 + 3 * platte.PRUEFEN_S)
        self.assertIn("Schwere Läufe und Sicherungen können daran scheitern.", texte[0])         # schlechter: neue Meldung
        frei[0] = 40
        self.assertEqual(wache.runde(jetzt=1000 + 4 * platte.PRUEFEN_S), [])                     # erholt: vermerkt, keine Meldung
        frei[0] = 12
        self.assertEqual(len(wache.runde(jetzt=1000 + 5 * platte.PRUEFEN_S)), 1)                 # wieder knapp: meldet wieder
        self.assertEqual(len(nachrichten()), 6)


class Sicherungen(Grund):
    def test_aufbewahrungsregel(self):
        """A2460 (B3002, ersetzt „N neueste + je Version die letzte davor“): die letzten 7 Tage alle; ältere je Kalenderwoche die
        neueste ins Archiv, die übrigen löschen."""
        jetzt = datetime.datetime(2026, 11, 20, 12, 0)                                            # Freitag, KW 47
        liste = [{"name": f"s{tag:02d}", "zeit": datetime.datetime(2026, 11, tag, 8, 0), "bytes": 100} for tag in range(20, 0, -1)]   # neueste zuerst
        bleibt, archiv, loeschen = platte.sicherung_plan(liste, jetzt, tage=7)
        self.assertEqual([x["name"] for x in bleibt], [f"s{t:02d}" for t in range(20, 13, -1)])  # 14.–20.
        self.assertEqual([x["name"] for x in archiv], ["s13", "s08", "s01"])                     # je KW die neueste (46: 9.–15., 45, 44)
        self.assertEqual(sorted(x["name"] for x in loeschen), [f"s{t:02d}" for t in (2, 3, 4, 5, 6, 7, 9, 10, 11, 12)])
        self.assertEqual(platte.sicherung_plan([], jetzt, tage=7), ([], [], []))

    def test_a2001_groesse_je_sicherung_nur_einmal_gezaehlt(self):
        """A2001: 135 Sicherungen mit Dokumente-Ablage kosteten 16 s je Aufruf (Zahnrad, jede Synchronisierungsrunde) – eine
        Sicherung ändert sich nicht, ihre Größe wird einmal gezählt; eine neue (oder geänderte) Datei wird neu gezählt."""
        self.sicherung("sicherung-2026-11-01-0800.db", 2, dokumente_mb=1)
        with mock.patch.object(platte, "_groesse", wraps=platte._groesse) as zaehlen:
            self.assertEqual(platte.sicherungen()[0]["bytes"], 3 * 2 ** 20)
            self.assertEqual(platte.sicherungen()[0]["bytes"], 3 * 2 ** 20)
            self.assertEqual(zaehlen.call_count, 1)
            self.sicherung("sicherung-2026-11-02-0800.db", 1, dokumente_mb=1)
            self.assertEqual([x["bytes"] for x in platte.sicherungen()], [2 * 2 ** 20, 3 * 2 ** 20])
            self.assertEqual(zaehlen.call_count, 2)

    def test_sicherungen_im_ordner_und_anzeige(self):
        self.sicherung("sicherung-2026-11-01-0800.db", 2, dokumente_mb=1)
        self.sicherung("sicherung-2026-11-03-0900.db", 1)
        self.sicherung("sicherung-P-2026-11-05-1000.db", 1)
        self.sicherung("amw-sicherung-2026-11-07-1100.db", 1)
        self.sicherung("notizen.db", 1)                                                           # keine Sicherung
        liste = platte.sicherungen()
        self.assertEqual([x["name"] for x in liste], ["amw-sicherung-2026-11-07-1100.db", "sicherung-P-2026-11-05-1000.db",
                                                      "sicherung-2026-11-03-0900.db", "sicherung-2026-11-01-0800.db"])
        self.assertEqual(liste[-1]["bytes"], 3 * 2 ** 20)                                         # mit der Dokumente-Ablage daneben
        v = platte.vorschlaege(self.con, jetzt=datetime.datetime(2026, 11, 12, 12, 0))         # A2460 (B3002): 7 Tage alle
        self.assertEqual([(x["name"], x["tun"]) for x in v["sicherungen"]],
                         [("sicherung-2026-11-01-0800.db", "archiv"), ("sicherung-2026-11-03-0900.db", "loeschen"),
                          ("sicherung-P-2026-11-05-1000.db", "archiv")])                         # KW 44; KW 45 die neueste; 07.11. jünger
        self.assertEqual((v["bytes"], v["ordner"]), (5 * 2 ** 20, self.daten))
        d = workbench.daten_einstellungen(self.con, self.pid)["rechner"]
        self.assertEqual({x["name"] for x in d["aufraeumen"]["sicherungen"]},
                         {"sicherung-2026-11-01-0800.db", "sicherung-2026-11-03-0900.db", "sicherung-P-2026-11-05-1000.db",
                          "amw-sicherung-2026-11-07-1100.db"})                                   # heute: alle älter 7 Tage
        self.assertEqual(len(d["laufwerke"]), 1)
        self.assertTrue(all(os.path.exists(os.path.join(self.daten, x["name"])) for x in liste))  # nichts gelöscht, nichts verschoben


class Archiv(Grund):
    def test_a2136_zwei_sicherungen_in_einer_minute(self):
        import sqlite3
        a, b, c = db.sichern(), db.sichern(), db.sichern()
        self.assertEqual(len({a, b, c}), 3)
        for p in (a, b, c):
            k = sqlite3.connect(p)
            self.assertEqual(k.execute("PRAGMA quick_check").fetchone()[0], "ok")
            self.assertTrue(k.execute("SELECT count(*) FROM projekt").fetchone()[0])
            k.close()
        namen = [x["name"] for x in platte.sicherungen()]
        self.assertEqual([n for n in namen if os.path.basename(a)[:-3] in n], [os.path.basename(x) for x in (c, b, a)])   # die neueste zuerst
        with self.assertRaises(FileExistsError):                                                  # ein selbst genannter Name bleibt ein Fehler
            db.sichern(a)
        with mock.patch("amw.db.sqlite3.connect", side_effect=sqlite3.OperationalError("weg")):   # nichts Halbes bleibt liegen
            with self.assertRaises(sqlite3.OperationalError):
                db.sichern()
        self.assertEqual(len([n for n in os.listdir(os.path.dirname(a)) if n.startswith("sicherung") and n.endswith(".db")]), len(namen))

    def test_a2136_ordner_als_ziel_und_projekt_im_namen(self):
        ordner = os.path.join(os.path.dirname(db.db_pfad()), "sicher")
        self.assertNotEqual(db.sichern(ordner), db.sichern(ordner))
        for n, zeit in (("sicherung-2026-11-25-1850-2.db", (18, 50)), ("amw-sicherung-mein-shop-2026-11-25-1850-12.db", (18, 50)),
                        ("sicherung-2026-11-25-1850.db", (18, 50))):
            m = platte.SICHERUNG.match(n)
            self.assertEqual((int(m.group(4)), int(m.group(5))) if m else None, zeit, n)

    def test_vorschlaege_ins_archiv_verschieben_nie_loeschen(self):
        self.sicherung("sicherung-2026-11-01-0800.db", 1, dokumente_mb=1)
        self.sicherung("sicherung-2026-11-02-0800.db", 1)
        jung = f"sicherung-{datetime.datetime.now() - datetime.timedelta(days=1):%Y-%m-%d-%H%M}.db"
        self.sicherung(jung, 1)                                                                   # A2460: jünger 7 Tage – kein Vorschlag
        with self.assertRaises(kern.AmwFehler):                                                  # ohne Archiv-Ordner: nichts
            platte.archivieren(self.con, ["sicherung-2026-11-01-0800.db"])
        archiv = os.path.join(self.ordner.name, "archiv")
        os.makedirs(archiv)
        with self.assertRaises(ValueError):
            einstellungen.speichern({"archiv_ordner": "relativ/pfad"})
        einstellungen.speichern({"archiv_ordner": archiv})
        with self.assertRaises(kern.AmwFehler):                                                  # nur, was in den Vorschlägen steht
            platte.archivieren(self.con, [jung])
        with self.assertRaises(kern.AmwFehler):
            platte.archivieren(self.con, ["..\amw.db"])
        erg = platte.archivieren(self.con, ["sicherung-2026-11-01-0800.db"])
        self.assertEqual(len(erg), 2)                                                           # Datei und Dokumente-Ablage
        self.assertTrue(os.path.exists(os.path.join(archiv, "sicherung-2026-11-01-0800.db")))
        self.assertTrue(os.path.isdir(os.path.join(archiv, "sicherung-2026-11-01-0800-dokumente")))
        self.assertFalse(os.path.exists(os.path.join(self.daten, "sicherung-2026-11-01-0800.db")))
        protokoll = open(os.path.join(archiv, "archiv-protokoll.txt"), encoding="utf-8").read()
        self.assertIn("sicherung-2026-11-01-0800.db → ", protokoll)
        self.sicherung("sicherung-2026-11-01-0800.db", 1)                                       # gleicher Name noch einmal: nie überschreiben
        platte.archivieren(self.con, ["sicherung-2026-11-01-0800.db"])
        self.assertTrue(os.path.exists(os.path.join(archiv, "sicherung-2026-11-01-0800-2.db")))
        self.assertTrue(os.path.exists(os.path.join(self.daten, jung)))                          # die junge bleibt
        from amw import aktionen
        aus = aktionen.ausfuehren(self.con, self.pid, "/api/archivieren", {"namen": ["sicherung-2026-11-02-0800.db"]}, "seite")
        self.assertEqual(aus["verschoben"], 1)


class Messung(Grund):
    """Tägliche Messung der Ordnergrößen: Projektordner, Ablagerungen, Sicherungen; Zuwächse und Ablagerungen."""

    def datei(self, pfad, mb):
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "wb") as f:
            f.write(b"x" * int(mb * 2 ** 20))

    def test_messen_zuwachs_und_ablagerungen(self):
        projekt = os.path.join(self.ordner.name, "spiel")
        self.datei(os.path.join(projekt, "src", "a.txt"), 1)
        self.datei(os.path.join(projekt, ".godot", "imported", "x.bin"), 3)                   # Ablage (Cache)
        self.datei(os.path.join(projekt, "werkzeug", "build", "y.bin"), 2)                    # Ablage auf zweiter Ebene
        self.datei(os.path.join(projekt, ".git", "objects", "z"), 1)                          # .git ist keine Ablage
        kern.projekt_ordner_setzen(self.con, self.pid, projekt)
        arten = sorted((os.path.relpath(o, projekt), art) for _, o, art in platte.ziele(self.con))
        self.assertEqual(arten, [(".", "projekt"), (".godot", "ablage"), (os.path.join("werkzeug", "build"), "ablage")])
        vor = datetime.datetime(2026, 11, 1, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertEqual(platte.messen(self.con, jetzt=vor), 4)                               # 3 Ordner + Sicherungen
        self.datei(os.path.join(projekt, ".godot", "imported", "neu.bin"), 5)                 # 5 MB dazu
        jetzt = datetime.datetime(2026, 11, 9, 12, 0, tzinfo=datetime.timezone.utc)
        platte.messen(self.con, jetzt=jetzt)
        z = platte.zuwaechse(self.con)
        self.assertEqual([(os.path.relpath(x["ordner"], projekt), x["plus"]) for x in z], [(".", 5 * 2 ** 20), (".godot", 5 * 2 ** 20)])
        ab = platte.ablagerungen(self.con, jetzt=jetzt)
        self.assertEqual([os.path.relpath(x["ordner"], projekt) for x in ab], [".godot", os.path.join("werkzeug", "build")])
        self.assertEqual(ab[0]["bytes"], 8 * 2 ** 20)
        alt = (jetzt + datetime.timedelta(days=platte.AUFBEWAHREN_TAGE + 5))
        platte.messen(self.con, jetzt=alt)                                                     # alte Messwerte räumt sie weg
        self.assertEqual(self.con.execute("SELECT count(*) FROM ordner_messung WHERE zeit_utc < '2026-11-05'").fetchone()[0], 0)
        self.assertTrue(os.path.exists(os.path.join(projekt, ".godot", "imported", "x.bin")))   # gemessen, nichts gelöscht

    def test_faellig_einmal_am_tag_und_nie_waehrend_eines_schweren_laufs(self):
        jetzt = datetime.datetime(2026, 11, 9, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertTrue(platte.faellig(self.con, jetzt))                                      # noch nie gemessen
        platte.messen(self.con, jetzt=jetzt)
        self.assertFalse(platte.faellig(self.con, jetzt + datetime.timedelta(hours=5)))
        self.assertTrue(platte.faellig(self.con, jetzt + datetime.timedelta(hours=21)))
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Gesamtlauf", status="laeuft",
                         angemeldet_utc=db.jetzt(), start_utc=db.jetzt())
        self.assertFalse(platte.faellig(self.con, jetzt + datetime.timedelta(hours=21)))       # schwerer Lauf: warten
        d = workbench.daten_einstellungen(self.con, self.pid)["rechner"]
        self.assertEqual((d["zuwaechse"], [x["art"] for x in d["ablagerungen"]]), ([], []))


if __name__ == "__main__":
    unittest.main()
