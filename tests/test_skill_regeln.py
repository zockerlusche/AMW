"""A2884 (TH195 Fassung 9, Punkt 5 und R1): Regel-Skills aus den durchgesehenen Richtlinien zusammenstellen.

Zuordnung (Lead + TL 16.12., D4348/B3092, #50805) – einmal, in amw/skill_regeln.py: „Grundregeln“ = alle KR außer KR20 und KR25,
„Lead“ = KR20, „Chat-TL“ = KR25, „Oberfläche“ = Regel 1–10 aus „Regeln für jede Seite“ im Stil-Thema (thema.stil = 1, geltende
Fassung, #50817), „Headless“ = AP1 und AP2. Projekt-Skills heißen „<Name> (<Projektname>)“, Headless gibt es einmal (#51041). Der
Wortlaut kommt unverändert aus der Quelle; ändert sie sich, bekommt der Skill eine neue Fassung – sonst wird nichts geschrieben.
richtlinien_db.runde stellt am Ende für jedes Projekt zusammen; ein Fehler eines Projekts hält die anderen nicht auf."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from typing import Any
from unittest import mock

from amw import db, richtlinien_db as rl, skill_regeln as sr, skill_sammlung as ss, themen
from tests.test_projekte import ZweiProjekte

STIL = ("Stil der Oberfläche\n\nREGELN FÜR JEDE SEITE\n"
        + "\n".join(f"{n}. Regel {n} der Seite." for n in range(1, 13))
        + "\n\nREGELN FÜR DEN BAU\n1. Nicht für jede Seite.")


class Grund(ZweiProjekte):
    def regel(self, pid, nr, text):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "regel", ebene="arbeit", projekt_id=pid, nr=nr, text=text, vorlage=None, stand_utc=db.jetzt())

    def stil(self, pid, text=STIL):
        tid = themen.neu(self.con, pid, "TL", "Stil der Oberfläche", stil=True)
        tid = tid if isinstance(tid, int) else tid["id"]
        themen.pflegen(self.con, pid, "TL", tid, text)
        return tid

    def setUp(self):
        super().setUp()
        for pid, wer in ((self.a, "Shop"), (self.b, "Spiel")):
            self.regel(pid, 1, f"Versionen. {wer}: jede Auslieferung bekommt eine Version.")
            self.regel(pid, 20, "Lead-Runde: nur Information.")
            self.regel(pid, 25, "Rhythmus für einen Lead, der als Chat arbeitet: alle 3 Stunden.")
            self.regel(pid, 27, "Rekursiv löschen nur abgesichert.")
        rl.importieren(self.con, self.a)
        rl.importieren(self.con, self.b)

    def lies(self, name, fassung=None) -> dict[str, Any]:
        s = ss.lesen(self.con, name, fassung)
        self.assertIsNotNone(s, name)
        assert s is not None
        return s


class Zuordnung(Grund):
    def test_eine_quelle_fuer_die_zuordnung(self):
        self.assertEqual([z["name"] for z in sr.ZUORDNUNG], ["Grundregeln", "Lead", "Chat-TL", "Oberfläche", "Headless"])

    def test_skills_aus_den_richtlinien_im_wortlaut(self):
        self.stil(self.a)
        sr.zusammenstellen(self.con, self.a)
        g = self.lies("Grundregeln (Webshop)")
        self.assertEqual((g["art"], g["ebene"], g["projekte"]), ("regel", "projekt", [self.a]))
        self.assertIn("Versionen. Shop: jede Auslieferung bekommt eine Version.", g["inhalt"])
        self.assertIn("Rekursiv löschen nur abgesichert.", g["inhalt"])
        self.assertNotIn("Lead-Runde", g["inhalt"])
        self.assertNotIn("alle 3 Stunden", g["inhalt"])
        self.assertNotIn("Spiel", g["inhalt"])
        lead = self.lies("Lead (Webshop)")
        self.assertIn("Lead-Runde: nur Information.", lead["inhalt"])
        self.assertNotIn("Versionen", lead["inhalt"])
        chat = self.lies("Chat-TL (Webshop)")
        self.assertIn("Rhythmus für einen Lead, der als Chat arbeitet: alle 3 Stunden.", chat["inhalt"])
        self.assertEqual(chat["inhalt"].count("alle 3 Stunden"), 1, "nichts dazuschreiben (#50817)")
        o = self.lies("Oberfläche (Webshop)")
        for n in range(1, 11):
            self.assertIn(f"Regel {n} der Seite.", o["inhalt"])
        self.assertNotIn("Regel 11 der Seite.", o["inhalt"])
        self.assertNotIn("Nicht für jede Seite.", o["inhalt"])
        h = self.lies("Headless")
        self.assertEqual((h["art"], h["ebene"], h["projekte"]), ("regel", "allgemein", []))
        for satz in rl.AUFTRAG_SAETZE:
            self.assertIn(satz, h["inhalt"])
        for s in (g, lead, chat, o, h):
            self.assertEqual(s["art"], "regel")

    def test_ohne_stil_thema_kein_oberflaechen_skill(self):
        sr.zusammenstellen(self.con, self.a)
        self.assertIsNone(ss.lesen(self.con, "Oberfläche (Webshop)"))
        self.assertIsNotNone(ss.lesen(self.con, "Grundregeln (Webshop)"))


class Projekte(Grund):
    def test_zwei_projekte_je_eigene_skills(self):
        """#51041 (4): ein Kern für alle Projekte – kein ValueError beim zweiten; Headless gibt es einmal."""
        self.stil(self.a)
        self.stil(self.b)
        sr.zusammenstellen(self.con, self.a)
        sr.zusammenstellen(self.con, self.b)
        for name in ("Grundregeln", "Lead", "Chat-TL", "Oberfläche"):
            a, b = self.lies(f"{name} (Webshop)"), self.lies(f"{name} (Spiel)")
            self.assertEqual((a["projekte"], b["projekte"]), ([self.a], [self.b]))
        self.assertIn("Shop:", self.lies("Grundregeln (Webshop)")["inhalt"])
        self.assertIn("Spiel:", self.lies("Grundregeln (Spiel)")["inhalt"])
        self.assertEqual([s["name"] for s in ss.liste(self.con, art="regel") if s["name"].startswith("Headless")], ["Headless"])
        self.assertEqual(self.lies("Headless")["fassung"], 1)


class Fassungen(Grund):
    def test_unveraendert_schreibt_nichts(self):
        sr.zusammenstellen(self.con, self.a)
        vorher = self.con.total_changes
        self.assertEqual(sr.zusammenstellen(self.con, self.a), {})
        self.assertEqual(self.con.total_changes, vorher)
        self.assertEqual(self.lies("Grundregeln (Webshop)")["fassung"], 1)

    def test_richtlinie_aendern_neue_fassung(self):
        sr.zusammenstellen(self.con, self.a)
        rl.aendern(self.con, "KR20", "Lead-Runde: nur Information, nichts entscheiden.", "TL", pid=self.a)
        sr.zusammenstellen(self.con, self.a)
        lead = self.lies("Lead (Webshop)")
        self.assertEqual(lead["fassung"], 2)
        self.assertIn("nichts entscheiden", lead["inhalt"])
        self.assertNotIn("nichts entscheiden", self.lies("Lead (Webshop)", 1)["inhalt"])
        self.assertEqual(self.lies("Grundregeln (Webshop)")["fassung"], 1)

    def test_stil_thema_aendern_neue_fassung(self):
        tid = self.stil(self.a)
        sr.zusammenstellen(self.con, self.a)
        themen.pflegen(self.con, self.a, "TL", tid, STIL.replace("Regel 3 der Seite.", "Regel 3 neu."))
        sr.zusammenstellen(self.con, self.a)
        o = self.lies("Oberfläche (Webshop)")
        self.assertEqual(o["fassung"], 2)
        self.assertIn("Regel 3 neu.", o["inhalt"])


class Runde(Grund):
    def test_runde_zieht_nach(self):
        """#51041 (5): Richtlinie ändern → nach runde neue Fassung des Skills."""
        rl.runde(self.con)
        self.assertEqual(self.lies("Lead (Webshop)")["fassung"], 1)
        self.assertEqual(self.lies("Lead (Spiel)")["fassung"], 1)
        rl.aendern(self.con, "KR20", "Lead-Runde: nur Information, nichts entscheiden.", "TL", pid=self.a)
        rl.runde(self.con)
        self.assertEqual(self.lies("Lead (Webshop)")["fassung"], 2)
        self.assertEqual(self.lies("Lead (Spiel)")["fassung"], 1)

    def test_fehler_eines_projekts_haelt_die_anderen_nicht_auf(self):
        echt = sr.zusammenstellen

        def kaputt(con, pid):
            if pid == self.a:
                raise RuntimeError("kaputt")
            return echt(con, pid)

        with mock.patch.object(sr, "zusammenstellen", kaputt):
            rl.runde(self.con)
        self.assertIsNone(ss.lesen(self.con, "Lead (Webshop)"))
        self.assertIsNotNone(ss.lesen(self.con, "Lead (Spiel)"))
        m = self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (self.a, sr.EREIGNIS_FEHLER)).fetchall()
        self.assertEqual(len(m), 1)
        self.assertIn("kaputt", m[0][0])


if __name__ == "__main__":
    import unittest
    unittest.main()
