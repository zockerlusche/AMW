"""A2363 (Nachtrag A2336): Projekt löschen entfernt auch, was online zum Projekt liegt – sonst bleibt es als „↗ fremdes Projekt“
in der Projektwahl. Online-Speicher ist eine lokale SQLite-Datei (wie in test_abgleich).

Test zuerst (Auftrag): anlegen, online stellen, löschen → weder lokal noch in der Projektwahl; ein Verzeichnis-Eintrag mit der
eigenen Rechner-Kennung ohne lokale DB → nicht fremd, sondern Rest mit Angebot „entfernen“ (nur der Mensch, mit dem Namen).
"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from amw import abgleich, db, einstellungen, kern, projekt_loeschen, workbench

RECHNER = "PC-TEST"
_wert = einstellungen.wert


def _mit_rechner(k):
    return RECHNER if k == "rechner" else _wert(k)


class Online(unittest.TestCase):
    def setUp(self):
        alt = dict(abgleich.VERZEICHNIS)
        abgleich.VERZEICHNIS["projekte"] = []
        self.addCleanup(abgleich.VERZEICHNIS.update, alt)
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.amw = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt())
            self.pid = db.einfuegen(self.con, "projekt", name="Sternenfall", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        self.uid = self.con.execute("SELECT uid FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
        self.online = os.path.join(self.ordner.name, "online.db")
        self.sp = abgleich.SqliteSpeicher(self.online)
        for p in (mock.patch.object(einstellungen, "wert", _mit_rechner), mock.patch.object(projekt_loeschen, "_speicher", lambda: self.sp)):
            p.start()
            self.addCleanup(p.stop)
        self.ab = abgleich.Abgleich(self.con, self.sp)
        self.ab.schema()
        self.ab.hochladen(alle=True)

    def zaehlen(self, uid):
        o = sqlite3.connect(self.online)
        try:
            return {t: o.execute(f"SELECT count(*) FROM {t} WHERE {w}", a).fetchone()[0] for t, w, a in projekt_loeschen._online_teile(uid)}
        finally:
            o.close()

    def wahl(self):
        return {p["uid"]: p for p in workbench.daten_projekte(self.con, self.amw)["projekte"]}

    def alt_machen(self, uid, sekunden=3600):
        """„zuletzt gesehen“ zurückdrehen – so sieht ein Eintrag aus, den niemand mehr auffrischt."""
        o = sqlite3.connect(self.online)
        o.execute("UPDATE projekt SET gesehen_utc = strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?) WHERE uid = ?", (f"-{sekunden} seconds", uid))
        o.commit()
        o.close()
        self.ab.verzeichnis_lesen()

    def test_online_gestellt_dann_geloescht_nirgends_mehr(self):
        self.assertEqual(self.zaehlen(self.uid)["projekt"], 1)
        self.assertGreater(self.zaehlen(self.uid)["ansicht"], 0)
        v = projekt_loeschen.vorschau(self.con, self.pid)
        self.assertTrue(v["online"]["verzeichnis"])                                         # die Vorschau nennt es mit
        self.assertGreater(sum(v["online"]["zeilen"].values()), 1)
        r = projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall")
        self.assertEqual(set(self.zaehlen(self.uid).values()), {0})                          # online nichts mehr
        self.assertIsNone(self.con.execute("SELECT 1 FROM projekt WHERE uid = ?", (self.uid,)).fetchone())
        self.assertNotIn(self.uid, self.wahl())                                             # weder lokal noch als ↗
        self.ab.verzeichnis_lesen()
        self.ab.hochladen(alle=True)                                                        # die nächste Runde bringt es nicht zurück
        self.assertNotIn(self.uid, self.wahl())
        self.assertEqual(self.zaehlen(self.uid)["projekt"], 0)
        # Sicherung: neben der DB-Sicherung, mit allen Zeilen
        s = r["online"]["sicherung"]
        self.assertEqual(os.path.dirname(s), os.path.dirname(r["sicherung"]))
        with open(s, encoding="utf-8") as f:
            gesichert = json.load(f)
        self.assertEqual(gesichert["uid"], self.uid)
        self.assertEqual(len(gesichert["tabellen"]["projekt"]["zeilen"]), 1)
        self.assertEqual(r["online"]["zeilen"], {t: n for t, n in v["online"]["zeilen"].items()})
        self.assertIn("Auch online entfernt", projekt_loeschen.meldung(r))

    def test_runde_waehrend_des_loeschens_laedt_nicht_wieder_hoch(self):
        alt = self.ab.projekte()                                                            # Runde hat die Liste schon gelesen …
        projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall")       # … dann wird gelöscht
        with mock.patch.object(self.ab, "projekte", lambda: [x for x in alt if x[0] != self.pid] + [(self.pid, self.uid)]), \
                mock.patch.object(abgleich, "ansichten", lambda con, pid, sp=None, f=None: {"/api/start": {"x": 1}}), \
                mock.patch.object(workbench, "daten_projekte", lambda con, pid, fuer_dich=True: {"projekte": [
                    {"uid": u, "name": "n", "farbe": "", "fragen": 0, "agenten": 0, "halt": False} for _, u in alt]}):
            self.ab.hochladen(alle=True)
        self.assertEqual(set(self.zaehlen(self.uid).values()), {0})

    def test_nicht_erreichbar_lokal_geloescht_rest_bleibt_angeboten(self):
        with mock.patch.object(projekt_loeschen, "online_loeschen", side_effect=OSError("Turso HTTP 503")):
            r = projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall")
        self.assertIn("503", r["online"]["fehler"])
        self.assertIn("Online nicht entfernt", projekt_loeschen.meldung(r))
        self.assertEqual(self.zaehlen(self.uid)["projekt"], 1)
        self.alt_machen(self.uid)
        p = self.wahl()[self.uid]
        self.assertTrue(p["rest"])                                                          # kein fremdes Projekt, sondern Rest
        self.assertEqual(p["online"], "")

    def test_rest_nur_mit_namen_und_gesichert(self):
        projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall")
        o = sqlite3.connect(self.online)                                                    # wie Sweep It 3D: Eintrag blieb stehen
        o.execute("INSERT INTO projekt (uid, name, farbe, rechner, gesehen_utc) VALUES ('rest1', 'Sweep It 3D', 'blau', ?,"
                  " '2026-11-30T10:00:00Z')", (RECHNER,))
        o.execute("INSERT INTO ansicht (weg, inhalt, pruef, stand_utc) VALUES ('rest1:/api/start', '{}', 'x', '2026-11-30T10:00:00Z')")
        o.execute("INSERT INTO ansicht (weg, inhalt, pruef, stand_utc) VALUES ('rest10:/api/start', '{}', 'x', '2026-11-30T10:00:00Z')")
        o.commit()
        o.close()
        self.ab.verzeichnis_lesen()
        self.assertTrue(self.wahl()["rest1"]["rest"])
        with self.assertRaises(kern.AmwFehler):
            projekt_loeschen.rest_entfernen(self.con, "rest1", "CC1", "Sweep It 3D")         # nur der Mensch
        with self.assertRaises(kern.AmwFehler):
            projekt_loeschen.rest_entfernen(self.con, "rest1", kern.ENTWICKLER, "Sweep")     # Name genau
        self.assertEqual(self.zaehlen("rest1")["projekt"], 1)
        r = projekt_loeschen.rest_entfernen(self.con, "rest1", kern.ENTWICKLER, "Sweep It 3D")
        self.assertEqual(set(self.zaehlen("rest1").values()), {0})
        self.assertEqual(self.zaehlen("rest10")["ansicht"], 1)                              # ähnliche Kennung bleibt
        self.assertTrue(os.path.exists(r["online"]["sicherung"]))
        self.assertNotIn("rest1", self.wahl())

    def test_fremder_rechner_und_frischer_eintrag_sind_kein_rest(self):
        o = sqlite3.connect(self.online)
        o.execute("INSERT INTO projekt (uid, name, rechner, gesehen_utc) VALUES ('fremd1', 'Laptop-Projekt', 'LAPTOP', '2026-11-30T10:00:00Z')")
        o.execute("INSERT INTO projekt (uid, name, rechner, gesehen_utc) VALUES ('frisch1', 'Zweite AMW', ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))",
                  (RECHNER,))
        o.commit()
        o.close()
        self.ab.verzeichnis_lesen()
        w = self.wahl()
        self.assertTrue(w["fremd1"]["fern"])
        self.assertFalse(w["fremd1"].get("rest"))
        self.assertFalse(w["frisch1"].get("rest"))                                          # eine andere AMW auf diesem PC
        for uid, name in (("fremd1", "Laptop-Projekt"), ("frisch1", "Zweite AMW")):
            with self.assertRaises(kern.AmwFehler):
                projekt_loeschen.rest_entfernen(self.con, uid, kern.ENTWICKLER, name)
            self.assertEqual(self.zaehlen(uid)["projekt"], 1)
        with self.assertRaises(kern.AmwFehler):                                             # lokal vorhanden → kein Rest
            projekt_loeschen.rest_entfernen(self.con, self.uid, kern.ENTWICKLER, "Sternenfall")

    def test_wahl_1_nur_auf_diesem_rechner_online_bleibt(self):
        r = projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall", ueberall=False)
        self.assertIsNone(self.con.execute("SELECT 1 FROM projekt WHERE uid = ?", (self.uid,)).fetchone())   # lokal weg
        self.assertEqual(self.zaehlen(self.uid)["projekt"], 1)                                # online bleibt
        self.assertGreater(self.zaehlen(self.uid)["ansicht"], 0)
        self.assertTrue(r["online"]["nur_hier"])
        self.assertIn("Nur auf diesem Rechner", projekt_loeschen.meldung(r))

    def test_wahl_2_ueberall_ausdruecklich(self):
        self.ab.verzeichnis_lesen()
        abgleich.VERZEICHNIS["projekte"].append({"uid": "x", "name": "Laptop", "rechner": "LAPTOP", "gesehen_utc": db.jetzt()})
        projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall", ueberall=True)
        self.assertEqual(set(self.zaehlen(self.uid).values()), {0})

    def test_vorgabe_2_nur_bei_einem_rechner(self):
        self.ab.verzeichnis_lesen()
        v = projekt_loeschen.vorschau(self.con, self.pid)
        self.assertEqual((v["rechner"], v["vorgabe_ueberall"]), (1, True))                   # nur dieser Rechner → 2 vorgewählt
        abgleich.VERZEICHNIS["projekte"].append({"uid": "x", "name": "Laptop", "rechner": "LAPTOP", "gesehen_utc": db.jetzt()})
        v = projekt_loeschen.vorschau(self.con, self.pid)
        self.assertEqual((v["rechner"], v["vorgabe_ueberall"]), (2, False))
        projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall")       # ohne Wahl (CLI): Vorgabe gilt
        self.assertEqual(self.zaehlen(self.uid)["projekt"], 1)                                # zwei Rechner → nur hier

    def test_nach_neustart_zaehlt_der_speicher_nicht_das_leere_verzeichnis(self):
        """TL P1138: nach einem Neustart ist das Verzeichnis leer – die Zahl der Rechner kommt aus dem Speicher selbst."""
        o = sqlite3.connect(self.online)
        o.execute("INSERT INTO projekt (uid, name, rechner, gesehen_utc) VALUES ('fremd1', 'Laptop-Projekt', 'LAPTOP', '2026-11-30T10:00:00Z')")
        o.commit()
        o.close()
        abgleich.VERZEICHNIS.update(projekte=[], stand=0.0)
        v = projekt_loeschen.vorschau(self.con, self.pid)
        self.assertEqual((v["rechner"], v["vorgabe_ueberall"]), (2, False))

    def test_rechnerzahl_unbekannt_keine_vorwahl_und_ohne_wahl_nur_hier(self):
        abgleich.VERZEICHNIS.update(projekte=[], stand=0.0)
        kaputt = mock.Mock()
        kaputt.ausfuehren.side_effect = OSError("nicht erreichbar")
        self.assertIsNone(projekt_loeschen.rechner_anzahl(kaputt))
        with mock.patch.object(projekt_loeschen, "rechner_anzahl", lambda sp=None: None):
            self.assertIsNone(projekt_loeschen.vorschau(self.con, self.pid)["vorgabe_ueberall"])
            r = projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall")   # CLI ohne Wahl
        self.assertTrue(r["online"]["nur_hier"])
        self.assertEqual(self.zaehlen(self.uid)["projekt"], 1)

    def test_ohne_online_speicher_wie_bisher(self):
        with mock.patch.object(projekt_loeschen, "_speicher", lambda: None):
            self.assertIsNone(projekt_loeschen.vorschau(self.con, self.pid)["online"])
            r = projekt_loeschen.loeschen(self.con, self.pid, kern.ENTWICKLER, "Sternenfall")
        self.assertIsNone(r["online"])
        self.assertNotIn("online", projekt_loeschen.meldung(r).lower())


if __name__ == "__main__":
    unittest.main()
