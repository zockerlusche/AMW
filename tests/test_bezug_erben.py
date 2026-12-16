"""A2930 (TH200 A5/B5/M2): Auffang-Thema „gilt für alle“ und Bezug für AMW-interne Wege.

- „gilt für alle“ (Name wörtlich): ein Thema je Projekt, angelegt beim ersten Bedarf – über --thema "gilt für alle" bei
  aufgabe neu/aendern oder still auf einem AMW-internen Weg ohne erkennbaren Ursprung.
- Nachtrag erbt die Themen der Ursprungs-Aufgabe, sonst das Auffang-Thema; der Ohne-Thema-Grund wird nicht mehr geerbt.
- Pakete aus dem Feinplan (auch Nacharbeit): Thema aus dem Plan, sonst die Themen des Meilensteins (bogen_thema), sonst Auffang.
- Maßnahme aus dem Rückblick: die Themen des Meilensteins des Rückblicks, sonst Auffang.
- Ein Projekt ohne Themen bekommt kein Auffang-Thema (sonst griffe dort die Sperre).
- Die Lückenmeldung nennt --thema "gilt für alle" statt --ohne-thema-grund."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import bezug_erben, db, kern, planung, themen, verknuepfung, verlauf
from tests.test_themen_luecken import Grund


class Basis(Grund):
    def auffang_id(self, pid=None):
        r = self.con.execute("SELECT id FROM thema WHERE projekt_id = ? AND name = ?", (pid or self.pid, bezug_erben.AUFFANG)).fetchone()
        return r[0] if r else None

    def themen_von(self, aid):
        return themen.verweise(self.con, self.pid, aid)

    def bogen(self, thema=None):
        return planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Anmeldung bauen", thema=thema)


class Auffang(Basis):
    def test_beim_ersten_bedarf_angelegt_und_danach_dasselbe(self):
        self.assertIsNone(self.auffang_id())
        rc, aus = self.cli("aufgabe", "neu", "--titel", "Absturz beim Start", "--agent", "CC1", "--thema", "gilt für alle", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        tid = self.auffang_id()
        self.assertIsNotNone(tid)
        self.assertIn(f"Thema: TH{tid}", aus)
        rc, aus = self.cli("aufgabe", "neu", "--titel", "Tippfehler", "--agent", "CC1", "--thema", "Gilt  für alle", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.con.execute("SELECT count(*) FROM thema WHERE projekt_id = ? AND name = ? COLLATE NOCASE",
                                          (self.pid, bezug_erben.AUFFANG)).fetchone()[0], 1)

    def test_aendern_haengt_an_das_auffang_thema(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Altes Paket", "CC1")
        rc, aus = self.cli("aufgabe", "aendern", str(aid), "--thema", "gilt für alle", "--von", "TL")
        self.assertEqual(rc, 0, aus)
        self.assertEqual(self.themen_von(aid), [self.auffang_id()])

    def test_ein_auffang_thema_je_projekt(self):
        with db.schreiben(self.con):
            pid2 = db.einfuegen(self.con, "projekt", name="Zweites", angelegt_utc=db.jetzt())
        a, b = bezug_erben.auffang(self.con, self.pid), bezug_erben.auffang(self.con, pid2)
        self.assertNotEqual(a, b)
        self.assertEqual(bezug_erben.auffang(self.con, self.pid), a)


class Nachtrag(Basis):
    def test_erbt_themen_der_ursprungsaufgabe(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "SSO bauen", "CC1")
        themen.verweise_setzen(self.con, self.pid, "TL", aid, [f"TH{self.tid}"])
        nid = kern.aufgabe_nachtrag(self.con, self.pid, "TL", aid, "Fehlerseite", auftrag="die Fehlerseite fehlt")
        self.assertEqual(self.themen_von(nid), [self.tid])
        self.assertIsNone(self.auffang_id())

    def test_ohne_thema_im_ursprung_das_auffang_thema(self):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Altes Paket ohne Thema", "CC1")
        nid = kern.aufgabe_nachtrag(self.con, self.pid, "TL", aid, "Nacharbeit", auftrag="noch ein Rest")
        self.assertEqual(self.themen_von(nid), [self.auffang_id()])


class Feinplan(Basis):
    def test_ohne_thema_im_plan_die_themen_des_meilensteins(self):
        bid = self.bogen(thema=f"TH{self.tid}")
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Aus dem Plan", "CC1")
        self.assertEqual(bezug_erben.zuordnen(self.con, self.pid, "TL", aid, bezug_erben.meilenstein_themen(self.con, bid)), [self.tid])
        self.assertEqual(self.themen_von(aid), [self.tid])

    def test_meilenstein_ohne_thema_das_auffang_thema(self):
        bid = self.bogen()
        self.assertEqual(verknuepfung.themen_meilenstein(self.con, bid), [])
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "Aus dem Plan", "CC1")
        bezug_erben.zuordnen(self.con, self.pid, "TL", aid, bezug_erben.meilenstein_themen(self.con, bid))
        self.assertEqual(self.themen_von(aid), [self.auffang_id()])

    def test_anlegen_aus_dem_feinplan_nutzt_den_weg(self):
        import inspect
        from amw import feinplanung
        code = inspect.getsource(feinplanung._anlegen)
        self.assertIn("bezug_erben.zuordnen", code)
        self.assertIn("bezug_erben.meilenstein_themen", code)


class Rueckblick(Basis):
    def massnahme(self, bid):
        verlauf.rueckblick_neu(self.con, self.pid, "TL", bid, "massnahme", "Tests früher laufen lassen")
        rid = self.con.execute("SELECT max(id) FROM rueckblick WHERE projekt_id = ?", (self.pid,)).fetchone()[0]
        return verlauf.massnahme_uebernehmen(self.con, self.pid, "TL", rid, "aufgabe", agent="CC1")

    def test_themen_des_meilensteins(self):
        aid = self.massnahme(self.bogen(thema=f"TH{self.tid}"))
        self.assertEqual(self.themen_von(aid), [self.tid])

    def test_ohne_meilenstein_das_auffang_thema(self):
        aid = self.massnahme(None)
        self.assertEqual(self.themen_von(aid), [self.auffang_id()])


class OhneThemen(Basis):
    def test_projekt_ohne_themen_bekommt_kein_auffang_thema(self):
        with db.schreiben(self.con):
            pid = db.einfuegen(self.con, "projekt", name="Alt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, pid, "TL2", rolle="lead")
        aid = kern.aufgabe_neu(self.con, pid, "TL2", "Ohne Thema", "TL2")
        self.assertEqual(bezug_erben.zuordnen(self.con, pid, "TL2", aid, []), [])
        self.assertIsNone(self.auffang_id(pid))
        self.assertIsNone(self.con.execute("SELECT 1 FROM thema WHERE projekt_id = ?", (pid,)).fetchone())


class Querschnitt(Basis):
    """P2100 (TL #49558): das Auffang-Thema ist ein Querschnitt-Thema (TH200 B5/D5) – eigener Status „quer“ an einer Stelle
    (themen._status): zählt nicht im Tor Konzept, wartet nie auf dich, geht nicht in den Grobplan, ist keine Lücke."""

    def setUp(self):
        super().setUp()
        self.quer = bezug_erben.auffang(self.con, self.pid)
        self.t = self.con.execute("SELECT * FROM thema WHERE id = ?", (self.quer,)).fetchone()

    def test_status_quer_ohne_handlungen(self):
        s = themen.status(self.con, self.t)
        self.assertEqual((s["status"], s["text"], s["markiert"], s["freigegeben"]), ("quer", "gilt für alle", False, None))
        self.assertEqual(themen.handlungen(s), ())
        with self.assertRaises(kern.AmwFehler):                    # kein Freigabe-Weg
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, self.quer)

    def test_auch_mit_text_nie_wartet_auf_dich(self):
        themen.pflegen(self.con, self.pid, "TL", self.quer, "Was keinem fachlichen Thema gehört.")
        self.assertEqual(themen.status(self.con, self.con.execute("SELECT * FROM thema WHERE id = ?", (self.quer,)).fetchone())["status"], "quer")
        self.assertNotIn(self.quer, [x["id"] for x in themen.fuer_dich(self.con, self.pid)])

    def test_tor_konzept_schliesst_mit_auffang_thema(self):
        aus = themen.tor(self.con, self.pid)                       # Anmeldung (Grund) ist freigegeben – das Auffang-Thema zählt nicht
        self.assertTrue(aus["konzept_zu"], aus)
        self.assertEqual((aus["n"], aus["g"]), (1, 1))

    def test_schritt_konzept_ruhige_zeile_zaehlt_nicht(self):
        from amw import schritt_konzept
        liste = schritt_konzept.themen_liste(self.con, self.pid)
        x = next(x for x in liste if x["id"] == self.quer)
        self.assertEqual((x["k"], x["gruppe"], x["freigeben"], x["handlungen"]), ("quer", None, False, []))
        self.assertEqual(schritt_konzept.zaehler(liste), {"themen": 1, "frei": 1, "anpassen": 0})   # nur Anmeldung

    def test_nicht_im_grobplan_und_keine_luecke(self):
        from amw import grobplan
        self.assertEqual(list(grobplan.themen_frei(self.con, self.pid)), [self.tid])
        self.assertNotIn(self.quer, [t["id"] for t in themen.luecken(self.con, self.pid)["thema_ohne_paket"]])


class Weg(Basis):
    def test_ohne_thema_grund_und_schreibweg_sind_weg(self):
        self.assertFalse(hasattr(themen, "ohne_thema_vermerken"))
        self.assertFalse(hasattr(themen, "ohne_thema_grund"))
        self.assertNotIn("thema_pflicht", kern.PROJEKT_WAHL)
        self.assertNotIn("thema_pflicht", kern.neue_projekt_einstellungen())

    def test_lueckenmeldung_nennt_das_auffang_thema(self):
        kern.aufgabe_neu(self.con, self.pid, "TL", "Paket ohne Thema", "CC1")
        themen.luecken_melden(self.con, self.pid)
        text = " ".join(t for _, _, t in self.post("TL"))
        self.assertIn('--thema "gilt für alle"', text)
        self.assertNotIn("--ohne-thema-grund", text)


if __name__ == "__main__":
    unittest.main()
