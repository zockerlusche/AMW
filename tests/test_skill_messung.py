"""A2876 (Messung nach E5): Vorher/Nachher je Paketart und Skill – nur aus vorhandenen Daten, ohne Extra-Läufe.

Je p-Paket mit mindestens einer Entscheidung: Paketart (seit A2967 die Art der Aufgabe, aufgabe.art – nicht der Pakettyp),
Start (begonnen, sonst angelegt), Kosten und Dauer aus den
Kosten-Ereignissen, rot (Entscheidungen mit Prüfung C rot: E5/E6 bzw. Code C/rot) und Nachträge (Aufgaben „Nachtrag A…: …“).
Je Skill und Paketart, für die er gilt: die Pakete vor und ab seiner Einführung im Projekt, mit Anzahl, Median Kosten, Anteil
rot, Anteil mit Nachtrag und Median Dauer."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, skill_sammlung as ss, skill_messung as sm

EIN = "2026-06-01T00:00:00Z"                      # Einführung des Skills


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt())
            self.pid2 = db.einfuegen(self.con, "projekt", name="Q", angelegt_utc=db.jetzt())

    def paket(self, start, art: str | None = "oberflaeche", usd=None, dauer=None, zeilen=(("E7", "gruen"),), pid=None, typ="normal"):
        pid = pid or self.pid
        with db.schreiben(self.con):
            aid = db.einfuegen(self.con, "aufgabe", projekt_id=pid, titel=f"Paket {start}", angelegt_von="TL",
                               angelegt_utc=start, begonnen_utc=start, art=art)
            db.einfuegen(self.con, "paket", aufgabe_id=aid, art="p", pakettyp=typ, geaendert_utc=start)
            if usd is not None or dauer is not None:
                db.einfuegen(self.con, "plan_ereignis", projekt_id=pid, zeit_utc=start, von="AMW", art="kosten", aufgabe_id=aid,
                             text=json.dumps({"usd": usd, "dauer_s": dauer}))
            for z, c in zeilen:
                db.einfuegen(self.con, "plan_ereignis", projekt_id=pid, zeit_utc=start, von="AMW", art="paket_entscheidung",
                             aufgabe_id=aid, text=json.dumps({"zeile": z, "code": c}))
        return aid

    def nachtrag(self, aid):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=f"Nachtrag A{aid}: noch etwas", angelegt_von="TL",
                         angelegt_utc=db.jetzt())

    def skill(self, name="tests-zuerst", taetigkeit=("oberflaeche",), ebene="allgemein", projekte=None, seit=EIN):
        sid = ss.anlegen(self.con, name, "Schreibt erst rote Tests.", "regel", "Inhalt", kategorien={"taetigkeit": list(taetigkeit)},
                         ebene=ebene, projekte=projekte)
        with db.schreiben(self.con):
            self.con.execute("UPDATE skill SET angelegt_utc = ? WHERE id = ?", (seit, sid))
            self.con.execute("UPDATE skill_projekt SET angelegt_utc = ? WHERE skill_id = ?", (seit, sid))
        return sid


class PaketZeilen(Grund):
    def test_werte_je_paket(self):
        a = self.paket("2026-05-01T00:00:00Z", usd=2.0, dauer=600, zeilen=(("E5", "C/rot"), ("E7", "gruen")))
        self.nachtrag(a)
        self.nachtrag(a)
        b = self.paket("2026-07-01T00:00:00Z", art="konzept", usd=1.0, dauer=300)
        z = {x["aufgabe"]: x for x in sm.paket_zeilen(self.con, self.pid)}
        self.assertEqual(set(z), {a, b})
        self.assertEqual((z[a]["paketart"], z[a]["usd"], z[a]["dauer_s"], z[a]["rot"], z[a]["nachtraege"]),
                         ("oberflaeche", 2.0, 600, 1, 2))
        self.assertEqual((z[b]["paketart"], z[b]["rot"], z[b]["nachtraege"], z[b]["start_utc"]),
                         ("konzept", 0, 0, "2026-07-01T00:00:00Z"))

    def test_art_der_aufgabe_nicht_pakettyp(self):
        """A2967: gemessen wird je Art der Aufgabe; der Pakettyp spielt keine Rolle, ein Paket ohne Art zählt nicht."""
        a = self.paket("2026-05-01T00:00:00Z", art="fehlersuche", typ="test-schreiben")
        self.paket("2026-05-02T00:00:00Z", art=None)
        self.assertEqual([(x["aufgabe"], x["paketart"]) for x in sm.paket_zeilen(self.con, self.pid)], [(a, "fehlersuche")])

    def test_keine_zweite_liste(self):
        import inspect
        self.assertNotIn("PAKETTYPEN", inspect.getsource(sm))
        self.assertNotIn("pakettyp", inspect.getsource(sm.paket_zeilen))

    def test_ohne_entscheidung_und_fremdes_projekt_zaehlen_nicht(self):
        self.paket("2026-05-01T00:00:00Z", zeilen=())
        self.paket("2026-05-01T00:00:00Z", pid=self.pid2)
        self.assertEqual(sm.paket_zeilen(self.con, self.pid), [])

    def test_zweimal_rot(self):
        self.paket("2026-05-01T00:00:00Z", zeilen=(("E5", "C/rot"), ("E6", "C/rot")))
        self.assertEqual(sm.paket_zeilen(self.con, self.pid)[0]["rot"], 2)


class VorherNachher(Grund):
    def beispiel(self):
        # vorher: teuer, oft rot, mit Nachtrag
        a = self.paket("2026-05-01T00:00:00Z", usd=4.0, dauer=1200, zeilen=(("E5", "C/rot"), ("E7", "gruen")))
        self.nachtrag(a)
        self.paket("2026-05-02T00:00:00Z", usd=2.0, dauer=600, zeilen=(("E5", "C/rot"), ("E7", "gruen")))
        self.paket("2026-05-03T00:00:00Z", usd=3.0, dauer=900)
        # nachher: billiger, selten rot
        self.paket("2026-06-02T00:00:00Z", usd=1.0, dauer=300)
        self.paket("2026-06-03T00:00:00Z", usd=2.0, dauer=500, zeilen=(("E5", "C/rot"), ("E7", "gruen")))
        # andere Paketart – gehört nicht zum Skill
        self.paket("2026-06-04T00:00:00Z", art="konzept", usd=9.0, dauer=9000)

    def test_vorher_nachher_je_paketart_und_skill(self):
        self.beispiel()
        self.skill()
        aus = sm.auswertung(self.con, self.pid)
        self.assertEqual([(x["skill"], x["paketart"]) for x in aus], [("tests-zuerst", "oberflaeche")])
        x = aus[0]
        self.assertEqual(x["einfuehrung_utc"], EIN)
        self.assertEqual(x["vorher"], {"n": 3, "kosten_median": 3.0, "rot_anteil": 0.67, "nachtrag_anteil": 0.33,
                                       "dauer_median_s": 900})
        self.assertEqual(x["nachher"], {"n": 2, "kosten_median": 1.5, "rot_anteil": 0.5, "nachtrag_anteil": 0.0,
                                        "dauer_median_s": 400})

    def test_ohne_paketart_gilt_fuer_alle_vorhandenen(self):
        self.beispiel()
        self.skill(taetigkeit=("umsetzung",))
        aus = sm.auswertung(self.con, self.pid)
        self.assertEqual([x["paketart"] for x in aus], ["oberflaeche", "konzept"])
        t = aus[1]
        self.assertEqual((t["vorher"]["n"], t["nachher"]["n"], t["nachher"]["kosten_median"]), (0, 1, 9.0))
        self.assertIsNone(t["vorher"]["kosten_median"])
        self.assertIsNone(t["vorher"]["rot_anteil"])

    def test_mehrere_skills_und_paketarten(self):
        self.beispiel()
        self.skill()
        self.skill("test-hilfe", taetigkeit=("konzept", "oberflaeche"), seit="2026-05-02T12:00:00Z")
        aus = sm.auswertung(self.con, self.pid)
        self.assertEqual([(x["skill"], x["paketart"]) for x in aus],
                         [("test-hilfe", "oberflaeche"), ("test-hilfe", "konzept"), ("tests-zuerst", "oberflaeche")])
        self.assertEqual((aus[0]["vorher"]["n"], aus[0]["nachher"]["n"]), (2, 3))

    def test_projekt_skill_zaehlt_nur_im_zugeordneten_projekt_ab_zuordnung(self):
        self.beispiel()
        self.skill("nur-q", ebene="projekt", projekte=[self.pid2])
        self.assertEqual(sm.auswertung(self.con, self.pid), [])
        sid = self.skill("nur-p", ebene="projekt", projekte=[self.pid], seit="2026-01-01T00:00:00Z")
        with db.schreiben(self.con):
            self.con.execute("UPDATE skill_projekt SET angelegt_utc = ? WHERE skill_id = ?", (EIN, sid))
        x = sm.auswertung(self.con, self.pid)[0]
        self.assertEqual((x["einfuehrung_utc"], x["vorher"]["n"], x["nachher"]["n"]), (EIN, 3, 2))

    def test_einfuehrung_ab_zuordnung_zur_paketart(self):
        """A3094: Skill früh angelegt, später der Paketart zugeordnet → Pakete dazwischen zählen als vorher."""
        from amw import skill_zuordnung as sz
        self.beispiel()
        self.skill(seit="2026-01-01T00:00:00Z")
        sid = self.con.execute("SELECT id FROM skill").fetchone()[0]
        sz.festlegen(self.con, self.pid, "taetigkeit", "oberflaeche", sid)
        with db.schreiben(self.con):                      # Zeit der Zuordnung festnageln
            e = json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0])
            e["skill_zuordnung_seit"]["taetigkeit"]["oberflaeche"] = EIN
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps(e), self.pid))
        x = sm.auswertung(self.con, self.pid)[0]
        self.assertEqual(x["einfuehrung_utc"], EIN)
        self.assertEqual((x["vorher"]["n"], x["nachher"]["n"]), (3, 2))

    def test_fenster_paket_wird_gezaehlt(self):
        a = self.paket("2026-05-01T00:00:00Z")
        with db.schreiben(self.con):
            self.con.execute("UPDATE paket SET art = 'agent' WHERE aufgabe_id = ?", (a,))
        self.assertEqual([z["aufgabe"] for z in sm.paket_zeilen(self.con, self.pid)], [a])

    def test_liest_nur_schreibt_nichts(self):
        self.beispiel()
        self.skill()
        vorher = self.con.total_changes
        n = self.con.execute("SELECT COUNT(*) FROM plan_ereignis").fetchone()[0]
        sm.auswertung(self.con, self.pid)
        self.assertEqual(self.con.total_changes, vorher)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM plan_ereignis").fetchone()[0], n)

    def test_ohne_skills_leer(self):
        self.beispiel()
        self.assertEqual(sm.auswertung(self.con, self.pid), [])


if __name__ == "__main__":
    unittest.main()
