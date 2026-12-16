"""A3075 (Marcel 16.12., TL #50812, Analyse D4410): der Planer plant nur den Unterschied und nichts Gebautes – für alle Projekte.

Die drei echten Fälle aus D4410, der Planer-Lauf selbst ist eine Attrappe (STARTER, zuarbeit); geprüft wird, was die AMW ihm gibt
und was sie anlegt:
- Fall 1 (13.12., TH200 ganz doppelt): ein zweiter Feinplan-Entwurf, nachdem der Plan sein Ja hat und der Meilenstein läuft, legt
  nichts an (der Themen-Planer von damals ist seit A2950 weg – der eine Weg ist der Feinplaner).
- Fall 2 (15.12., „Abnahme zurücknehmen“ trotz schritt_abnahme): der Planer bekommt den Projektordner (nur lesen) und den ganzen
  Bestand der Meilensteine; jedes Paket belegt im Feld „bestand“, was es vorfindet – ohne Beleg oder mit einer Datei, die es nicht
  gibt, legt die AMW nichts an.
- Fall 3 (15.12., TH200 Fassung 8 → 9, M31–M33 aktiv): genau EIN Anstoß je Thema und Fassung für alle Meilensteine zusammen (auch
  „Übernehmen“ in den Änderungen stößt nicht noch einmal an), der Planer bekommt nur den Unterschied, eine leere Liste ist gültig,
  kein Paket, das einem verworfenen gleicht; Nacharbeit geht durch die Plan-Prüfung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from amw import abschluss, aenderungen_karten as ak, claude_start, db, feinplanung, kern, planpruefung, themen, verknuepfung as vk

ALT = "Stationen je Meilenstein.\nAbnahme mit Rückfrage.\nRahmen im Projektweg.\n"
NEU = "Stationen je Meilenstein.\nAbnahme mit Rückfrage.\nLeitbild bleibt in den Einstellungen.\n"
VERWORFEN = "Abnahme zurücknehmen: nur der Mensch, mit Grund, Status über die Sollwert-Funktion (TH200 H13, J1, J2)"
NOCHMAL = "Abnahme zurücknehmen: nur der Mensch, mit Grund, Status über die Sollwert-Funktion (TH200 H13)"


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        os.environ.pop("AMW_PLANER_AUS", None)
        self.repo = os.path.join(self.ordner.name, "repo")                       # der Projektordner mit dem Gebauten
        os.makedirs(os.path.join(self.repo, "amw"))
        with open(os.path.join(self.repo, "amw", "schritt_abnahme.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("def fenster():\n    pass\n\n\ndef zuruecknehmen():\n    pass\n")
        for befehl in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"]):
            subprocess.run(["git", "-C", self.repo, *befehl], check=True, capture_output=True)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt(), pfad_repo=self.repo)
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        with db.schreiben(self.con):
            self.t = db.einfuegen(self.con, "thema", projekt_id=self.pid, name="Projektweg", angelegt_von="TL", angelegt_utc=db.jetzt())
        self.fassung(8, ALT)
        self.m31, self.m32, self.m33 = (self.bogen(nr) for nr in (31, 32, 33))
        self.gestartet = []
        p = mock.patch.object(feinplanung, "STARTER", lambda _pid, boegen, fassung: self.gestartet.append((boegen, fassung)) or 4711)
        p.start()
        self.addCleanup(p.stop)

    def fassung(self, nr, text):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "thema_fassung", thema_id=self.t, nr=nr, text=text, von=kern.ENTWICKLER, zeit_utc=db.jetzt())
            themen._ereignis(self.con, self.pid, kern.ENTWICKLER, "freigegeben", self.t, fassung=nr)

    def bogen(self, nr, status="aktiv"):
        with db.schreiben(self.con):
            b = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=f"Meilenstein {nr}", ziel=f"TH{self.t} Schritt {nr}",
                             status=status, angelegt_von="TL", angelegt_utc=db.jetzt())
        vk.meilenstein_verknuepfen(self.con, b, self.t, "TL")
        return b

    def aufgabe(self, bid, titel, status="wartet", beleg=None):
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=titel, angelegt_von="TL", angelegt_utc=db.jetzt(),
                               bogen_id=bid, status=status, agent="CC1", beleg=beleg)
        themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.t}"])
        return aid

    def paket(self, titel="Leitbild in den Einstellungen zeigen", bestand: str | None = "fehlt: Leitbild-Anzeige", m="M33", schluessel="P1"):
        p = {"schluessel": schluessel, "meilenstein": m, "thema": f"TH{self.t}", "titel": titel, "auftrag": f"{titel}.", "groesse": "S",
             "art": "mechanisch", "ausfuehrung": "agent", "fertig_quelle": "commit", "interaktiv_grund": "Probe"}
        if bestand is not None:
            p["bestand"] = bestand
        return p

    def nacharbeit(self, *pakete, boegen=None):
        """Nachtrag anstoßen (Attrappe) und den Entwurf des Planers eintragen – Rückgabe: das Ereignis."""
        boegen = boegen or [self.m33]
        r = feinplanung.anstossen(self.con, self.pid, boegen, hinweis="Nachtrag: Probe", nacharbeit=True)
        self.assertTrue(r["gestartet"], r)
        fassung = feinplanung._ereignisse(self.con, self.pid, feinplanung.ANGESTOSSEN, boegen)[-1]["fassung"]
        return feinplanung.entwurf_eintragen(self.con, self.pid, boegen, fassung, {"pakete": list(pakete)})

    def pakete(self, bid):
        return [(r["titel"], r["status"]) for r in self.con.execute("SELECT titel, status FROM aufgabe WHERE bogen_id = ? ORDER BY id", (bid,))]


class Fall1ZweitesJa(Grund):
    def test_zweiter_entwurf_nach_dem_ja_legt_nichts_an(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE bogen SET status = 'geplant' WHERE id = ?", (self.m33,))
        feinplanung.anstossen(self.con, self.pid, [self.m33])
        e1 = feinplanung.entwurf_eintragen(self.con, self.pid, [self.m33], 1, {"pakete": [self.paket()]})
        self.assertEqual(len(e1["angelegt"]), 1, e1)
        with db.schreiben(self.con):                                              # das Ja: der Meilenstein läuft
            self.con.execute("UPDATE bogen SET status = 'aktiv' WHERE id = ?", (self.m33,))
        e2 = feinplanung.entwurf_eintragen(self.con, self.pid, [self.m33], 2, {"pakete": [self.paket("Leitbild noch einmal zeigen")]})
        self.assertEqual(e2.get("angelegt"), None)
        self.assertEqual(len(self.pakete(self.m33)), 1)


class Fall2Bestand(Grund):
    def test_ohne_bestand_kein_paket(self):
        e = self.nacharbeit(self.paket("Abnahme zurücknehmen", bestand=None))
        self.assertFalse(e.get("angelegt"))
        self.assertTrue(any("bestand" in f for f in e["fehler"]), e["fehler"])
        self.assertEqual(self.pakete(self.m33), [])

    def test_datei_die_es_nicht_gibt_kein_paket(self):
        e = self.nacharbeit(self.paket("Abnahme zurücknehmen", bestand="amw/gibt_es_nicht.py:3"))
        self.assertFalse(e.get("angelegt"))
        self.assertTrue(any("amw/gibt_es_nicht.py" in f for f in e["fehler"]), e["fehler"])

    def test_belegter_bestand_wird_angelegt(self):
        e = self.nacharbeit(self.paket("Abnahme zurücknehmen mit Grund", bestand="amw/schritt_abnahme.py:5"),
                            self.paket("Leitbild zeigen", schluessel="P2"))
        self.assertEqual(sorted(e["angelegt"]), ["P1", "P2"], e)

    def test_planer_sieht_den_ganzen_bestand(self):
        anderes = self.bogen(20, status="fertig")
        self.aufgabe(anderes, "Abnehmen mit Rückfrage und Weg Abnahme zurücknehmen", status="fertig", beleg="80d0cfa")
        self.aufgabe(self.m33, VERWORFEN, status="verworfen", beleg="schon gebaut")
        self.aufgabe(self.m33, "Nachbessern je Punkt", status="wartet")
        ziel = os.path.join(self.ordner.name, "plan")
        os.makedirs(ziel)
        feinplanung._dateien(self.con, self.pid, feinplanung._zeilen(self.con, self.pid, [self.m33]), None, ziel)
        with open(os.path.join(ziel, "gebaut.md"), encoding="utf-8") as f:
            gebaut = f.read()
        self.assertIn(f"[verworfen] {VERWORFEN}", gebaut)                         # alle Pakete der Meilensteine, mit Status
        self.assertIn("[wartet] Nachbessern je Punkt", gebaut)
        self.assertIn("[fertig] Abnehmen mit Rückfrage", gebaut)                  # und die fertigen des Themas
        self.assertIn("bestand", feinplanung.AUFTRAG)
        self.assertIn('"bestand"', feinplanung.SCHEMA_TEXT)

    def test_planer_liest_den_projektordner(self):
        gesehen = {}

        def laufen(p, auftrag, *a, **k):
            gesehen["dateien"] = sorted(os.listdir(os.path.join(p["klon"], "amw")))
            gesehen["nur_lesen"] = k.get("nur_lesen")
            return {"rc": 0, "ergebnis": {"result": "{}"}}
        from amw import arbeiter
        with mock.patch.object(arbeiter, "laufen", laufen):
            claude_start.zuarbeit(self.con, "feinplan", lambda klon: "Auftrag", "opus", "high", quelle=self.repo)
        self.assertEqual(gesehen, {"dateien": ["schritt_abnahme.py"], "nur_lesen": True})
        z = {}
        with mock.patch.object(claude_start, "zuarbeit", lambda *a, **k: z.update(k) or {"rc": 1}):
            feinplanung.planen(self.con, self.pid, feinplanung._zeilen(self.con, self.pid, [self.m33]), None, "opus")
        self.assertEqual(z.get("quelle"), self.repo)


class Fall3EinNachtrag(Grund):
    def test_genau_ein_anstoss_je_thema_und_fassung(self):
        self.fassung(9, NEU)
        themen.nach_freigabe(self.con, self.pid, self.t, 9)
        self.assertEqual(self.gestartet, [([self.m31, self.m32, self.m33], 1)])      # einer für alle drei Meilensteine
        themen.nach_freigabe(self.con, self.pid, self.t, 9)                           # dieselbe Fassung noch einmal
        ak.entscheiden(self.con, self.pid, "TL", self.t, "uebernehmen")               # zweiter Weg zum selben Ziel
        self.assertEqual(len(self.gestartet), 1)
        an = feinplanung._ereignisse(self.con, self.pid, feinplanung.ANGESTOSSEN)[-1]
        self.assertEqual((an.get("nacharbeit"), an.get("aenderung")), (True, {"thema": self.t, "alt": 8, "neu": 9}))

    def test_nur_der_unterschied(self):
        self.fassung(9, NEU)
        ziel = os.path.join(self.ordner.name, "plan")
        os.makedirs(ziel)
        feinplanung._dateien(self.con, self.pid, feinplanung._zeilen(self.con, self.pid, [self.m33]), "Nachtrag", ziel,
                             aenderung={"thema": self.t, "alt": 8, "neu": 9})
        with open(os.path.join(ziel, "themen", f"TH{self.t}.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("Fassung 8 → 9", text)
        self.assertIn("-Rahmen im Projektweg.", text)
        self.assertIn("+Leitbild bleibt in den Einstellungen.", text)
        self.assertNotIn("Stationen je Meilenstein", text)                            # Unverändertes nicht noch einmal
        with open(os.path.join(ziel, "hinweise.md"), encoding="utf-8") as f:
            self.assertIn("leere Liste", f.read())

    def test_leere_liste_ist_gueltig(self):
        e = self.nacharbeit()
        self.assertEqual((e.get("fehler"), e.get("angelegt")), (None, {}))

    def test_kein_paket_das_einem_verworfenen_gleicht(self):
        self.aufgabe(self.m33, VERWORFEN, status="verworfen", beleg="schon gebaut: planansicht.abnahme_zuruecknehmen")
        e = self.nacharbeit(self.paket(NOCHMAL, bestand="amw/schritt_abnahme.py:5"))
        self.assertFalse(e.get("angelegt"))
        self.assertTrue(any("A" in f and "Abnahme zurücknehmen" in f for f in e["fehler"]), e["fehler"])
        self.assertEqual([s for _, s in self.pakete(self.m33)], ["verworfen"])

    def test_ersetzt_durch_neue_feinplan_fassung_zaehlt_nicht(self):
        self.aufgabe(self.m33, VERWORFEN, status="verworfen", beleg="Feinplan Fassung 1 ersetzt")
        e = self.nacharbeit(self.paket(NOCHMAL, bestand="amw/schritt_abnahme.py:5"))
        self.assertEqual(sorted(e["angelegt"]), ["P1"], e)

    def test_nacharbeit_geht_durch_die_plan_pruefung(self):
        befund = [{"regel": "kleinprobe", "paket": "P1", "text": "P1: erst eine Kleinprobe"}]
        with mock.patch.object(planpruefung, "pruefen", lambda *a, **k: befund):
            e = self.nacharbeit(self.paket())
        self.assertFalse(e.get("angelegt"))
        self.assertEqual(e.get("fehler"), ["P1: erst eine Kleinprobe"])
        self.assertEqual(self.pakete(self.m33), [])

    def test_abschlusspruefung_legt_nichts_doppeltes_an(self):
        """Die Nacharbeit der Abschlussprüfung geht durch dieselbe Doppelprüfung (ohne Bestand-Feld: der Prüfer liest den Code selbst)."""
        self.aufgabe(self.m33, VERWORFEN, status="verworfen", beleg="schon gebaut")
        b = self.con.execute("SELECT * FROM bogen WHERE id = ?", (self.m33,)).fetchone()
        gut, unpassend = abschluss._nacharbeit_teilen([self.paket(NOCHMAL, bestand=None), self.paket(schluessel="P2", bestand=None)],
                                                      self.con, self.pid, b)
        self.assertEqual([p["schluessel"] for p in gut], ["P2"])
        self.assertEqual([u["titel"] for u in unpassend], [NOCHMAL])
        self.assertIn("gibt es schon", unpassend[0]["gruende"][0])


class Doppelte(Grund):
    def test_alle_pakete_der_meilensteine_und_die_fertigen_des_themas(self):
        anderes = self.bogen(20, status="fertig")
        self.aufgabe(anderes, "Leitbild in den Einstellungen zeigen", status="fertig", beleg="abc1234")
        self.aufgabe(self.m31, "Nachbessern je Punkt", status="wartet")
        f = feinplanung.doppelte(self.con, self.pid, [self.m33], [self.t],
                                 [self.paket(), self.paket("Nachbessern je Punkt", schluessel="P2", m="M33"),
                                  self.paket("Ganz etwas Neues bauen", schluessel="P3")])
        self.assertEqual([x.split(":")[0] for x in f], ["Paket P1"])                    # M31 gehört nicht zu diesem Nachtrag
        f = feinplanung.doppelte(self.con, self.pid, [self.m31, self.m33], [self.t],
                                 [self.paket("Nachbessern je Punkt", schluessel="P2", m="M33")])
        self.assertEqual(len(f), 1)


if __name__ == "__main__":
    unittest.main()
