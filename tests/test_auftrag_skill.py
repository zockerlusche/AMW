"""A2873 (TH195 Kern 3, E2): Der Headless-Auftrag (amw/vorlagen/auftrag_p.md) bekommt die Kurzform der Richtlinien aus der Datenbank
und den einen Skill des Pakets – im Auftrag selbst, nicht als Verweis. Die beiden fest eingetragenen Regelsätze (A2708) stehen nicht
mehr in der Vorlage, sie kommen aus der Datenbank (AP1, AP2). Gibt es keinen Skill, bleibt der Auftrag gültig."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest

from amw import arbeitspaket, db, kern, richtlinien_db as rl, rueckmeldung, skill_sammlung as ss, skill_zuordnung as sz
from tests.test_projekte import ZweiProjekte

SATZ_1 = rl.AUFTRAG_SAETZE[0]                     # A3041 (B3092): der geltende AP1 – nicht der Wortlaut ein zweites Mal
SATZ_2 = "Klarstellungen und Nachträge im Ziel gehen vor dem Titel."
INHALT = "# Tests zuerst\n\n1. Schreibe den Test, der heute rot ist.\n2. Erst dann den Code.\n"


class Grund(ZweiProjekte):
    def paket(self, pid=None, art: str | None = "oberflaeche", pakettyp="normal"):
        """A2967: der Skill folgt der Art der Aufgabe (aufgabe.art), nicht dem Pakettyp."""
        pid = pid or self.a
        aid = kern.aufgabe_neu(self.con, pid, "TL", "Knopf", None, "Knopf rechts oben")
        arbeitspaket.setzen(self.con, pid, "TL", aid, art="p", pakettyp=pakettyp)
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET art = ? WHERE id = ?", (art, aid))
        return aid

    def skill(self, name="tests-zuerst", taetigkeit=("konzept",)):
        return ss.anlegen(self.con, name, wofuer="Tests vor dem Code schreiben.", art="regel", inhalt=INHALT,
                          kategorien={"taetigkeit": list(taetigkeit), "rolle": [], "projektart": []}, ebene="allgemein")

    def regel(self, pid, nr, text, vorlage):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "regel", ebene="arbeit", projekt_id=pid, nr=nr, text=text, vorlage=vorlage, stand_utc=db.jetzt())


class Vorlage(unittest.TestCase):
    def test_feste_regelsaetze_nicht_mehr_in_der_vorlage(self):
        with open(rueckmeldung.VORLAGE, encoding="utf-8") as f:
            v = f.read()
        self.assertNotIn(SATZ_1, v)
        self.assertNotIn(SATZ_2, v)
        self.assertIn("{{RICHTLINIEN}}", v)
        self.assertIn("{{SKILL}}", v)


class Richtlinien(Grund):
    def test_kurzform_aus_der_datenbank_im_auftrag(self):
        self.regel(self.a, 1, "Versionen. Shop: lange Erklärung, die nur als Titel kommt.", "G1/5")
        self.regel(self.a, 10, "Nichts nebenbei erfinden. Shop: Umfang entscheidet der Mensch.", "G10/5")
        text = rueckmeldung.auftrag(self.con, self.a, self.paket())
        self.assertIn(f"- {SATZ_1}", text)                                                   # AP1/AP2 aus der Datenbank
        self.assertIn(f"- {SATZ_2}", text)
        self.assertIn("KR1 Versionen", text)                                                 # KR als Titel
        self.assertNotIn("lange Erklärung", text)
        self.assertIn("KR10 im Wortlaut: Nichts nebenbei erfinden. Shop: Umfang entscheidet der Mensch.", text)
        self.assertNotIn("{{", text)

    def test_geaenderte_fassung_gilt(self):
        rl.importieren(self.con, self.a)
        rl.aendern(self.con, "AP2", "Klarstellungen im Ziel gehen vor.", "TL")
        text = rueckmeldung.auftrag(self.con, self.a, self.paket())
        self.assertIn("- Klarstellungen im Ziel gehen vor.", text)
        self.assertNotIn(SATZ_2, text)


class Skill(Grund):
    def test_der_eine_skill_des_pakets_im_wortlaut(self):
        self.skill()
        self.skill("anderer", taetigkeit=("oberflaeche",))
        sz.festlegen(self.con, self.a, "taetigkeit", "konzept", "tests-zuerst")
        sz.festlegen(self.con, self.a, "taetigkeit", "oberflaeche", "anderer")
        text = rueckmeldung.auftrag(self.con, self.a, self.paket(art="konzept", pakettyp="test-schreiben"))
        self.assertIn("tests-zuerst", text)
        self.assertIn("Tests vor dem Code schreiben.", text)
        self.assertIn(INHALT.strip(), text)                                                  # Inhalt selbst, kein Verweis
        self.assertNotIn("# anderer", text)                                                  # nur der eine Skill
        self.assertNotIn("{{", text)

    def test_ohne_skill_gueltig(self):
        self.skill()
        sz.festlegen(self.con, self.a, "taetigkeit", "konzept", "tests-zuerst")
        for pid, art in ((self.a, "oberflaeche"), (self.b, "konzept"), (self.a, None)):     # andere Art, anderes Projekt, ohne Art
            text = rueckmeldung.auftrag(self.con, pid, self.paket(pid, art))
            self.assertNotIn(INHALT.strip(), text)
            self.assertNotIn("## Skill", text)
            self.assertNotIn("{{", text)
            self.assertIn("## Abnahme", text)
            self.assertIn(f"- {SATZ_1}", text)

    def test_art_der_aufgabe_nicht_pakettyp(self):
        """A2967: gleicher Pakettyp, andere Art → anderer Skill; der Pakettyp allein bringt keinen."""
        self.skill()
        self.skill("anderer", taetigkeit=("oberflaeche",))
        sz.festlegen(self.con, self.a, "taetigkeit", "konzept", "tests-zuerst")
        sz.festlegen(self.con, self.a, "taetigkeit", "oberflaeche", "anderer")
        text = rueckmeldung.auftrag(self.con, self.a, self.paket(art="oberflaeche", pakettyp="test-schreiben"))
        self.assertIn("## Skill: anderer", text)
        self.assertNotIn("## Skill: tests-zuerst", text)


if __name__ == "__main__":
    unittest.main()
