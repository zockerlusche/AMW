"""A3021 (B3091 3/3, Marcel 15.12. W2720, Lead F5744 A): Die AMW sieht in allen Projekten gleich aus und hat dieselben Funktionen.

- Je Funktions-Schalter EINE Vorgabe im Code (so wie AMW heute läuft); migration_47 entfernt die abweichenden Projektwerte, danach liefert
  jedes Projekt für jeden dieser Schalter denselben Wert. Setzen je Projekt geht nicht mehr (kern.projekt_einstellen lehnt ab).
- thema_freigabe: eine Regel für alle – co+lead, wenn das Projekt einen Co-Entwickler hat, sonst gibt der Mensch frei.
- p_motor: Vorgabe sdk; ohne sdk_python fällt der Motor auf cli zurück (kein AMW-Sonderwert).
- Echte Projektwerte bleiben: ordner, platz_wurzel, schalter (Betriebszustand), plaetze (Kapazität), takt_min (Zeitwert), Fristen,
  Grenzen, co_entwickler, sdk_python, merge_dienst, farbe, sprache.
- Altwert thema_pflicht (seit A2930 ungelesen) ist aus allen Projekten und aus dem Code weg (KR28); kern.NEUE_PROJEKTE ebenso – neue
  Projekte bekommen nur noch ihre Anlegewerte (nummern je_projekt, takt_min 0), keine eigenen Schalter-Vorgaben."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from amw import arbeiter, db, einstellungen, kern, nachtlauf, themen, workbench

# je Schalter die eine Vorgabe – so, wie AMW am 15.12. lief
GLEICH = {"abnahme_kette": "aus", "buendel_ausliefern": "an", "verteilen": "an", "meilenstein_fertig": "automatisch",
          "versionen": "pflicht", "veroeffentlichen": "meilenstein", "merge_blick": "server", "merge_aussen_pruefung": "an",
          "pruefstufen": "aus", "release_takt": "aus", "spec_frei": "entwickler", "p_motor": "sdk"}
WEG = set(GLEICH) | {"thema_freigabe", "thema_pflicht"}

# Bestand wie in der echten DB am 15.12. (gekürzt auf die Schalter und ein paar echte Projektwerte)
BESTAND = {
    "LayerIT": {"ordner": "F:\\layerit3d", "platz_wurzel": "F:\\layerit-arbeit", "takt_min": 120, "abnahme_kette": "an", "merge_dienst": "CC3",
                "verteilen": "vorschlag", "plan_automatik": "an", "speicher_grenze_gb": 6},
    "GlassWorld": {"ordner": "f:\\GlassWorld", "platz_wurzel": "F:\\GlassWorld-work", "takt_min": 120, "spec_frei": "lead", "schalter": "aus",
                   "co_entwickler": "TL", "verteilen": "vorschlag", "farbe": "blau"},
    "AMW": {"ordner": "F:\\amw", "platz_wurzel": "F:\\amw-work", "takt_min": 0, "versionen": "pflicht", "plaetze": 2, "co_entwickler": "TL",
            "veroeffentlichen": "meilenstein", "meilenstein_fertig": "automatisch", "verteilen": "an", "thema_freigabe": "co+lead",
            "thema_pflicht": "an", "spec_vorlegen": "lead", "spec_frei": "entwickler", "abnahme_kette": "aus", "pruefstufen": "aus",
            "release_takt": "aus", "merge_blick": "server", "merge_aussen_pruefung": "an", "buendel_ausliefern": "an", "p_motor": "sdk",
            "sdk_python": "F:\\amw-work\\sdk\\.venv\\Scripts\\python.exe"},
    "SweepIt3D": {"ordner": "F:\\SweepIt3D", "platz_wurzel": "F:\\SweepIt3D-work", "takt_min": 0, "thema_pflicht": "an", "versionen": "pflicht",
                  "verteilen": "an", "meilenstein_fertig": "automatisch", "schalter": "aus", "sprache": "de", "buendel_ausliefern": "an"}}

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Grund(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen()
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = {n: db.einfuegen(self.con, "projekt", name=n, angelegt_utc=db.jetzt(), einstellungen=json.dumps(e))
                        for n, e in BESTAND.items()}

    def einst(self, name):
        return json.loads(self.con.execute("SELECT einstellungen FROM projekt WHERE id = ?", (self.pid[name],)).fetchone()[0] or "{}")

    def migrieren(self):
        """Wie beim ersten Start der neuen Version: Schema 46 → aktuell über db.migrieren (mit Sicherung, KR17)."""
        self.con.execute("PRAGMA user_version = 46")
        self.con.commit()
        self.addCleanup(einstellungen.speichern, {"sdk_python": ""})   # A3076: migration_48 übernimmt sdk_python in die PC-Datei des Testprozesses
        db.migrieren(self.con)


class Migration(Grund):
    def test_jedes_projekt_liefert_fuer_jeden_schalter_denselben_wert(self):
        self.migrieren()
        for k, soll in GLEICH.items():
            self.assertEqual({n: kern.projekt_wahl(self.con, p, k) for n, p in self.pid.items()}, {n: soll for n in self.pid}, k)

    def test_migration_entfernt_nur_die_schalter_und_thema_pflicht(self):
        self.migrieren()
        for n, vorher in BESTAND.items():
            self.assertEqual(self.einst(n), {k: v for k, v in vorher.items() if k not in WEG}, n)   # echte Projektwerte bleiben
        self.assertEqual(self.einst("GlassWorld")["schalter"], "aus")
        self.assertEqual(self.einst("AMW")["plaetze"], 2)
        self.assertEqual(self.einst("LayerIT")["takt_min"], 120)
        self.assertGreaterEqual(db.SCHEMA_VERSION, 47)
        self.assertTrue(os.path.isfile(os.path.join(WURZEL, "amw", "migration_47.sql")))

    def test_die_schalter_sind_kern_gleich_fuer_alle(self):
        self.assertEqual(set(kern.GLEICH_FUER_ALLE), set(GLEICH) | {"thema_freigabe"})
        for k, soll in GLEICH.items():
            self.assertEqual(kern.PROJEKT_WAHL[k][0], soll, k)                    # die eine Vorgabe ist der erste Wert


class Regeln(Grund):
    def test_thema_freigabe_co_und_lead_nur_mit_co_entwickler(self):
        self.migrieren()
        for n in self.pid:
            soll = "co+lead" if BESTAND[n].get("co_entwickler") else "mensch"
            self.assertEqual(kern.projekt_wahl(self.con, self.pid[n], "thema_freigabe"), soll, n)
            self.assertEqual(themen.freigabe_regel(self.con, self.pid[n]), soll, n)

    def test_p_motor_sdk_ohne_sdk_python_cli(self):
        self.migrieren()
        einstellungen.speichern({"sdk_python": ""})       # A3076: ohne Wert dieses PCs (die Migration übernimmt AMWs, wo es die Datei gibt)
        self.assertEqual(arbeiter.motor(self.con, self.pid["AMW"], {}), "sdk")
        self.assertEqual(arbeiter.motor(self.con, self.pid["GlassWorld"], {}), "cli")      # kein sdk_python (Projekt, PC): kein toter SDK-Start
        self.assertEqual(arbeiter.motor(self.con, self.pid["GlassWorld"], {"motor": "sdk"}), "sdk")   # eigenes Feld des Pakets gilt

    def test_setzen_je_projekt_wird_abgelehnt(self):
        self.migrieren()
        for k in sorted(kern.GLEICH_FUER_ALLE):
            with self.assertRaises(kern.AmwFehler, msg=k) as f:
                kern.projekt_einstellen(self.con, self.pid["LayerIT"], kern.ENTWICKLER, **{k: "anders"})   # A3074: je Schalter nur noch die Vorgabe
            self.assertIn("gleich für alle Projekte", str(f.exception))
        kern.projekt_einstellen(self.con, self.pid["LayerIT"], kern.ENTWICKLER, verteilen="an")   # derselbe Wert (Speichern): nichts
        self.assertNotIn("verteilen", self.einst("LayerIT"))
        kern.projekt_einstellen(self.con, self.pid["LayerIT"], kern.ENTWICKLER, takt_min=60)     # echte Projektwerte weiter
        self.assertEqual(self.einst("LayerIT")["takt_min"], 60)

    def test_nachtlauf_folgt_der_vorgabe(self):
        self.migrieren()
        self.assertTrue(nachtlauf.an(self.con, self.pid["GlassWorld"]))                      # kein Eintrag mehr: Vorgabe an

    def test_neue_projekte_ohne_eigene_schalter_vorgaben(self):
        self.assertFalse(hasattr(kern, "NEUE_PROJEKTE"))
        self.assertEqual(json.loads(kern.neue_projekt_einstellungen()), {"nummern": "je_projekt", "takt_min": 0})

    def test_einstellungen_liefern_keine_felder_der_gleichen_schalter(self):
        self.migrieren()
        d = workbench._einst_konzept(self.con, self.pid["AMW"], self.einst("AMW"))
        self.assertEqual([k for k in d if k in WEG], [])


class ThemaPflicht(unittest.TestCase):
    def test_thema_pflicht_kommt_im_code_nicht_mehr_vor(self):
        treffer = []
        for ordner, _, dateien in os.walk(os.path.join(WURZEL, "amw")):
            for d in dateien:
                if d.endswith((".py", ".js", ".json", ".html")):
                    with open(os.path.join(ordner, d), encoding="utf-8", errors="replace") as f:
                        if re.search(r"[\"']thema_pflicht[\"']", f.read()):      # als Schlüssel; Verlaufssätze in Doku-Texten zählen nicht
                            treffer.append(os.path.relpath(os.path.join(ordner, d), WURZEL))
        self.assertEqual(treffer, [])


if __name__ == "__main__":
    unittest.main()
