"""A2885 (TH195 Fassung 9, „Weg vom Heutigen“, R2): die AMW erzeugt die Dateien der Agenten aus der Datenbank – am gleichen Ort
und mit gleichem Namen.

Je bisherige Quelle (Lead 16.12., #51073):
(1) CLAUDE.md – in diesem Paket wird keine erzeugt und keine angefasst (Klärung beim Pfleger von TH195); hier nur belegt, dass
    agenten_dateien keine CLAUDE.md schreibt.
(2) Feste Skills amw-befehle, amw-automatismen, amw-anleitungen, amw-hilfe, amw-fehlerbehebung: Inhalt in der Skill-Sammlung, die
    Datei wird daraus erzeugt (ohne Handpflege); `amw skills bauen` geht denselben Weg, der Weg aus doc/ fällt weg (KR28).
(3) Skill „Bestand sichten“ (B2952): wie (2).
(4) Pflichtkontext per Start-Hook (A2874) und (5) vorlagen/auftrag_p.md (A2873) bleiben, wie sie sind – keine Datei von hier.
Verdrahtet: richtlinien_db.runde ruft nach skill_regeln auch agenten_dateien (schreibt nur bei Änderung, ein Fehler eines Projekts
hält die anderen nicht auf)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import os
import tempfile
from unittest import mock

from amw import agenten_dateien as ad, richtlinien_db as rl, skill_sammlung as ss, skills
from tests.test_projekte import ZweiProjekte

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FESTE = ("amw-befehle", "amw-automatismen", "amw-anleitungen", "amw-hilfe", "amw-fehlerbehebung")


def lies(pfad):
    with open(pfad, encoding="utf-8") as f:
        return f.read()


def gesammelt(con, name) -> str:
    s = ss.lesen(con, name)
    assert s is not None, name
    return s["inhalt"]


class Grund(ZweiProjekte):
    def setUp(self):
        super().setUp()
        self.ziel = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ziel.cleanup)
        self.wurzel = self.ziel.name

    def datei(self, name):
        return os.path.join(self.wurzel, *dict(ad.DATEIEN)[name].split("/"))


class Quellen(Grund):
    def test_feste_skills_und_bestand_sichten_am_gleichen_ort(self):
        d = dict(ad.DATEIEN)
        self.assertEqual(set(d), set(FESTE) | {"bestand-sichten"})
        for n in FESTE:
            self.assertEqual(d[n], f".claude/skills/{n}/SKILL.md")
        self.assertEqual(d["bestand-sichten"], "amw/vorlagen/onboarding-plugin/skills/bestand-sichten/SKILL.md")
        for rel in d.values():
            self.assertTrue(os.path.isfile(os.path.join(WURZEL, rel)), rel)

    def test_keine_claude_md(self):
        """(1): agenten_dateien schreibt keine CLAUDE.md – auch eine vorhandene bleibt unberührt."""
        self.assertFalse([r for _, r in ad.DATEIEN if os.path.basename(r).lower() == "claude.md"])
        with open(os.path.join(self.wurzel, "CLAUDE.md"), "w", encoding="utf-8") as f:
            f.write("von Hand\n")
        ad.importieren(self.con)
        ad.erzeugen(self.con, wurzel=self.wurzel)
        self.assertEqual(lies(os.path.join(self.wurzel, "CLAUDE.md")), "von Hand\n")
        gefunden = [os.path.join(w, n) for w, _, ns in os.walk(self.wurzel) for n in ns if n.lower() == "claude.md"]
        self.assertEqual(gefunden, [os.path.join(self.wurzel, "CLAUDE.md")])

    def test_kein_weg_aus_doc_mehr(self):
        """KR28: skills.py baut nicht mehr aus doc/ – keine zweite Quelle."""
        for alt in ("SKILLS", "quellen", "skills"):
            self.assertFalse(hasattr(skills, alt), alt)
        self.assertNotIn("doc/", inspect.getsource(skills.bauen))


class Sammlung(Grund):
    def test_import_uebernimmt_den_heutigen_wortlaut(self):
        self.assertEqual(ad.importieren(self.con), len(ad.DATEIEN))
        for name, rel in ad.DATEIEN:
            s = ss.lesen(self.con, name)
            self.assertIsNotNone(s, name)
            assert s is not None
            self.assertEqual(s["inhalt"], lies(os.path.join(WURZEL, rel)), name)
            self.assertEqual((s["art"], s["ebene"], s["quelle"], s["fassung"]), ("fach", "allgemein", ss.EIGEN_QUELLE, 1))
        self.assertEqual(ad.importieren(self.con), 0)                         # nur was fehlt

    def test_import_ueberschreibt_keine_geaenderte_fassung(self):
        ad.importieren(self.con)
        ss.aendern(self.con, "amw-hilfe", inhalt="neu\n")
        self.assertEqual(ad.importieren(self.con), 0)
        self.assertEqual(gesammelt(self.con, "amw-hilfe"), "neu\n")


class Erzeugen(Grund):
    def setUp(self):
        super().setUp()
        ad.importieren(self.con)

    def test_dateien_aus_der_sammlung(self):
        geschrieben = ad.erzeugen(self.con, wurzel=self.wurzel)
        self.assertEqual(sorted(geschrieben), sorted(r for _, r in ad.DATEIEN))
        for name, _ in ad.DATEIEN:
            self.assertEqual(lies(self.datei(name)), gesammelt(self.con, name))

    def test_schreibt_nur_bei_aenderung(self):
        ad.erzeugen(self.con, wurzel=self.wurzel)
        self.assertEqual(ad.erzeugen(self.con, wurzel=self.wurzel), [])
        ss.aendern(self.con, "bestand-sichten", inhalt="---\nname: bestand-sichten\ndescription: neu\n---\n\nNeu.\n")
        self.assertEqual(ad.erzeugen(self.con, wurzel=self.wurzel), [dict(ad.DATEIEN)["bestand-sichten"]])
        self.assertIn("Neu.", lies(self.datei("bestand-sichten")))

    def test_handpflege_wird_ueberschrieben(self):
        """Ohne Handpflege: eine von Hand geänderte Datei zieht die AMW wieder auf den Stand der Sammlung."""
        ad.erzeugen(self.con, wurzel=self.wurzel)
        with open(self.datei("amw-befehle"), "w", encoding="utf-8") as f:
            f.write("von Hand\n")
        self.assertEqual(ad.erzeugen(self.con, wurzel=self.wurzel), [dict(ad.DATEIEN)["amw-befehle"]])
        self.assertEqual(lies(self.datei("amw-befehle")), gesammelt(self.con, "amw-befehle"))

    def test_dateien_im_repo_stimmen_mit_der_sammlung(self):
        """Der Stand im Repo ist der erzeugte – erzeugen ins Repo schriebe nichts."""
        for name, rel in ad.DATEIEN:
            self.assertEqual(ad.inhalt(self.con, name), lies(os.path.join(WURZEL, rel)), name)


class SkillsBauen(Grund):
    def test_bauen_aus_der_sammlung(self):
        ad.importieren(self.con)
        ss.aendern(self.con, "amw-automatismen", inhalt="---\nname: amw-automatismen\ndescription: \"x\"\n---\n\nAus der Sammlung.\n")
        ziel = os.path.join(self.wurzel, ".claude", "skills")
        os.makedirs(os.path.join(ziel, "amw-alt"))
        namen, verwaist = skills.bauen(self.con, ziel)
        self.assertEqual(namen, sorted(f"{n}/SKILL.md" for n in FESTE))
        self.assertEqual(verwaist, ["amw-alt"])
        self.assertTrue(os.path.isdir(os.path.join(ziel, "amw-alt")))                # nichts gelöscht
        self.assertIn("Aus der Sammlung.", lies(os.path.join(ziel, "amw-automatismen", "SKILL.md")))
        self.assertFalse(os.path.exists(os.path.join(self.wurzel, "amw", "vorlagen")))  # nur die festen Skills

    def test_anderer_ordner_absolute_verweise(self):
        ziel = os.path.join(self.wurzel, ".claude", "skills")
        skills.bauen(self.con, ziel)                                                  # importiert, was fehlt
        t = lies(os.path.join(ziel, "amw-befehle", "SKILL.md"))
        pfad = os.path.join(WURZEL, "doc", "befehle.md").replace(os.sep, "/")
        self.assertIn(f"`{pfad}`", t)
        self.assertNotIn("`doc/befehle.md`", t)


class Runde(Grund):
    def setUp(self):
        super().setUp()
        ad.importieren(self.con)                                   # aus dem Repo; geschrieben wird nur in den Testordner
        w = mock.patch.object(ad, "WURZEL", self.wurzel)
        w.start()
        self.addCleanup(w.stop)

    def test_runde_erzeugt_nach_skill_regeln(self):
        reihe = []
        from amw import skill_regeln
        sr_echt, ad_echt = skill_regeln.runde, ad.erzeugen
        with mock.patch.object(skill_regeln, "runde", lambda con, pid: reihe.append(("sr", pid)) or sr_echt(con, pid)), \
                mock.patch.object(ad, "erzeugen", lambda con, pid=None, **k: reihe.append(("ad", pid)) or ad_echt(con, pid, **k)):
            rl.runde(self.con)
        self.assertEqual(reihe, [("sr", self.a), ("ad", self.a), ("sr", self.b), ("ad", self.b)])
        for name, _ in ad.DATEIEN:
            self.assertEqual(lies(self.datei(name)), gesammelt(self.con, name))
        ss.aendern(self.con, "amw-hilfe", inhalt="---\nname: amw-hilfe\ndescription: \"x\"\n---\n\nGeändert.\n")
        vorher = os.path.getmtime(self.datei("amw-befehle"))
        rl.runde(self.con)
        self.assertIn("Geändert.", lies(self.datei("amw-hilfe")))
        self.assertEqual(os.path.getmtime(self.datei("amw-befehle")), vorher)       # Unverändertes bleibt liegen

    def test_fehler_eines_projekts_haelt_die_anderen_nicht_auf(self):
        echt = ad.erzeugen

        def kaputt(con, pid=None, **k):
            if pid == self.a:
                raise OSError("kaputt")
            return echt(con, pid, **k)

        with mock.patch.object(ad, "erzeugen", kaputt):
            rl.runde(self.con)
        self.assertTrue(os.path.isfile(self.datei("amw-befehle")))
        m = self.con.execute("SELECT text FROM plan_ereignis WHERE projekt_id = ? AND art = ?", (self.a, ad.EREIGNIS_FEHLER)).fetchall()
        self.assertEqual(len(m), 1)
        self.assertIn("kaputt", m[0][0])
        self.assertFalse(self.con.execute("SELECT 1 FROM plan_ereignis WHERE projekt_id = ? AND art = ?",
                                          (self.b, ad.EREIGNIS_FEHLER)).fetchone())


if __name__ == "__main__":
    import unittest
    unittest.main()
