"""A2950 (TH200 D „Folgen je Stand“, Grob → Fein für alle Projekte): eine freigegebene Fassung zieht ihre Folgen über die Meilensteine,
nicht mehr über einen Planer je Thema. themen.nach_freigabe – aufgerufen von freigeben, dem Ja von Co und Lead und der eigenen
Bearbeitung des Menschen – nutzt je verknüpftem offenem Meilenstein dieselbe Funktion wie das Ablösen (thema_abloesen.meilenstein_folgen):
nicht fein geplant → nichts, fein geplant → Feinplaner plant neu, aktiv → Feinplaner mit Nacharbeit, fertig/verworfen → nichts.
Ein Thema ohne Meilenstein bekommt bei angenommenem Grobplan EINEN Auftrag an den Lead (je Fassung): Meilenstein vorschlagen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, feinplanung, grobplan, kern, thema_abloesen, themen, verknuepfung as vk


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"AMW_WORK": os.path.join(self.tmp.name, "work")})
        p.start()
        self.addCleanup(p.stop)
        self.pfad = os.path.join(self.tmp.name, "daten", "amw.db")
        self.con = db.anlegen(self.pfad)
        self.addCleanup(lambda: self.con.close())
        p = mock.patch.object(db, "db_pfad", lambda: self.pfad)
        p.start()
        self.addCleanup(p.stop)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Shop", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.angestossen = []                                                           # Feinplaner: nur mitschreiben
        p = mock.patch.object(feinplanung, "anstossen", lambda con, pid, boegen, **k: self.angestossen.append((boegen, k)) or {})
        p.start()
        self.addCleanup(p.stop)

    def thema(self, name):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "thema", projekt_id=self.pid, name=name, angelegt_von="TL", angelegt_utc=db.jetzt())

    def bogen(self, titel, *themen_, status="geplant", nr=1, pakete=0):
        with db.schreiben(self.con):
            b = db.einfuegen(self.con, "bogen", projekt_id=self.pid, nr=nr, titel=titel, status=status, angelegt_von="TL",
                             angelegt_utc=db.jetzt())
            for i in range(pakete):                                                     # fein geplant: der Meilenstein hat Pakete
                db.einfuegen(self.con, "aufgabe", projekt_id=self.pid, titel=f"{titel} P{i + 1}", angelegt_von="TL",
                             angelegt_utc=db.jetzt(), bogen_id=b, status="wartet")
        for t in themen_:
            vk.meilenstein_verknuepfen(self.con, b, t, "TL")
        return b

    def grobplan_ja(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=kern.ENTWICKLER, art=grobplan.JA,
                         text=json.dumps({"fassung": 1, "angelegt": {}}))

    def auftraege(self):
        return [r["kurz"] for r in self.con.execute("SELECT n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                                                    " WHERE e.agent = 'TL' AND n.art = 'auftrag' ORDER BY n.id")]


class FolgenJeStand(Grund):
    def test_je_stand_des_meilensteins(self):
        t = self.thema("Kasse")
        roh = self.bogen("Roh", t, nr=1)                                    # noch nicht fein geplant
        fein = self.bogen("Fein", t, nr=2, pakete=2)                        # fein geplant, nicht gestartet
        aktiv = self.bogen("Aktiv", t, nr=3, status="aktiv", pakete=1)      # läuft
        fertig = self.bogen("Fertig", t, nr=4, status="fertig", pakete=1)
        weg = self.bogen("Weg", t, nr=5, status="verworfen")
        r = themen.nach_freigabe(self.con, self.pid, t, 3)
        self.assertEqual((r["nichts"], r["neu_geplant"], r["nacharbeit"], r["auftrag"]), ([roh], [fein], [aktiv], None))
        self.assertEqual(self.angestossen, [([fein], {"hinweis": f"neu geplant wegen TH{t} Fassung 3"}),
                                            ([aktiv], {"hinweis": f"Nachtrag: TH{t} Fassung 3", "nacharbeit": True})])
        self.assertNotIn(fertig, r["nichts"] + r["neu_geplant"] + r["nacharbeit"])
        self.assertNotIn(weg, r["nichts"] + r["neu_geplant"] + r["nacharbeit"])
        self.assertEqual(self.auftraege(), [])                              # mit Meilenstein kein Auftrag an den Lead

    def test_ein_weg_wie_beim_abloesen(self):
        """KR28: keine zweite Fassung der Folgen – nach_freigabe und thema_abloesen.folgen rufen dieselbe Funktion."""
        self.assertIn("meilenstein_folgen", inspect.getsource(themen.nach_freigabe))
        self.assertIn("meilenstein_folgen", inspect.getsource(thema_abloesen.folgen))
        self.assertNotIn("feinplanung.anstossen", inspect.getsource(thema_abloesen.folgen))

    def test_nichts_bei_nichts_zu_bauen_oder_ungueltigem_thema(self):
        t = self.thema("Kasse")
        self.bogen("Fein", t, pakete=1)
        themen.nichts_zu_bauen(self.con, self.pid, "TL", t, "braucht nichts")
        self.assertEqual(themen.nach_freigabe(self.con, self.pid, t, 2)["neu_geplant"], [])
        z = self.thema("Gutschein")
        self.bogen("Gutschein", z, nr=2, pakete=1)
        with db.schreiben(self.con):
            self.con.execute("UPDATE thema SET status = 'zurueckgezogen' WHERE id = ?", (z,))
        self.assertEqual(themen.nach_freigabe(self.con, self.pid, z, 2)["neu_geplant"], [])
        self.assertEqual(self.angestossen, [])


class OhneMeilenstein(Grund):
    def test_ein_auftrag_an_den_lead_je_fassung(self):
        self.grobplan_ja()
        t = self.thema("Gutschein")
        r = themen.nach_freigabe(self.con, self.pid, t, 1)
        self.assertIsNotNone(r["auftrag"])
        self.assertEqual(self.auftraege(), [f"TH{t} freigegeben, ohne Meilenstein – Meilenstein vorschlagen: amw bogen neu --thema TH{t}"])
        themen.nach_freigabe(self.con, self.pid, t, 1)                      # dieselbe Fassung: kein zweiter Auftrag
        self.assertEqual(len(self.auftraege()), 1)
        themen.nach_freigabe(self.con, self.pid, t, 2)                      # neue Fassung: wieder einer
        self.assertEqual(len(self.auftraege()), 2)
        self.assertEqual(self.angestossen, [])

    def test_ohne_grobplan_nichts(self):
        """Ein Projekt ohne angenommenen Grobplan geht über „Konzept abschließen“ – die Freigabe stößt nichts an."""
        t = self.thema("Gutschein")
        r = themen.nach_freigabe(self.con, self.pid, t, 1)
        self.assertEqual((r["auftrag"], self.auftraege(), self.angestossen), (None, [], []))


class Aufrufer(Grund):
    def test_freigeben_ja_und_bearbeiten_rufen_nach_freigabe(self):
        """Alle drei Wege zur Freigabe ziehen die Folgen über nach_freigabe – keiner stößt mehr einen Planer je Thema an."""
        for f in (themen.freigeben, themen.ja_geben, themen.bearbeiten):
            q = inspect.getsource(f)
            self.assertIn("nach_freigabe(", q, f.__name__)
            self.assertNotIn("planer", q.replace("Planer", ""), f.__name__)

    def test_kein_zweiter_anlege_weg(self):
        """Abnahme-Grep aus dem Kriterium: Pakete aus Themen legt nur der Feinplaner an – sonst niemand außerhalb der bekannten Wege."""
        import glob
        import re
        bekannt = {"feinplanung.py", "planung.py", "cli.py", "folgen.py", "zwischenpruefung.py"}   # planung: die Funktion selbst
        hier = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw")
        fremd = []
        for pfad in glob.glob(os.path.join(hier, "*.py")):
            with open(pfad, encoding="utf-8") as f:
                if re.search(r"\bschritt_setzen\(", f.read()) and os.path.basename(pfad) not in bekannt:
                    fremd.append(os.path.basename(pfad))
        self.assertEqual(fremd, [])


if __name__ == "__main__":
    unittest.main()
