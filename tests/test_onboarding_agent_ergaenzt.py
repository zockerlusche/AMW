"""A2349: ergänzende Tests für amw/onboarding_agent.py (A2339/A2340) – ohne Modell und ohne SDK.

Pfadschutz der Werkzeuge (.., absolute Pfade außerhalb, Verknüpfung nach außen), feld_vorschlagen (unbekanntes Feld,
Schlüssel-Muster, ungültige Kennung, relativer Projektordner), datei_lesen (Text, Bild, Binär, zu großes Bild) und Kosten je
Zug als Differenz der SDK-Summe (Sitzungsdatei im Temp-Ordner)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import base64
import os
import tempfile
import unittest
from unittest import mock

from amw import onboarding_agent as oa


def _schreiben(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "wb" if isinstance(inhalt, bytes) else "w", **({} if isinstance(inhalt, bytes) else {"encoding": "utf-8"})) as f:
        f.write(inhalt)


def _verknuepfen(ziel, link):
    """Verknüpfung auf einen Ordner: Symlink, unter Windows ohne Recht ersatzweise eine Junction – sonst None."""
    try:
        os.symlink(ziel, link, target_is_directory=True)
        return link
    except (OSError, NotImplementedError, AttributeError):
        pass
    try:
        import _winapi
        _winapi.CreateJunction(ziel, link)
        return link
    except (ImportError, OSError, AttributeError):
        return None


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.basis = os.path.realpath(self.tmp.name)
        self.bestand = os.path.join(self.basis, "bestand")
        self.aussen = os.path.join(self.basis, "aussen")
        _schreiben(os.path.join(self.bestand, "konzept", "idee.md"), "# Sternenfall\n")
        _schreiben(os.path.join(self.aussen, "geheim.txt"), "nicht lesen\n")
        self.w = oa.Werkzeuge(self.bestand)


class Pfadschutz(Temp):
    def test_ohne_ordner_kein_lesen(self):
        with self.assertRaisesRegex(ValueError, "Noch kein Ordner"):
            oa.Werkzeuge()._pfad("konzept")

    def test_innerhalb_erlaubt(self):
        self.assertEqual(self.w._pfad("."), self.w.wurzel)
        self.assertEqual(self.w._pfad(""), self.w.wurzel)
        self.assertEqual(self.w._pfad(None), self.w.wurzel)
        self.assertEqual(self.w._pfad("konzept/idee.md"), os.path.realpath(os.path.join(self.bestand, "konzept", "idee.md")))
        self.assertEqual(self.w._pfad("konzept/../konzept/idee.md"), self.w._pfad("konzept/idee.md"))   # .. innen bleibt innen
        innen_absolut = os.path.join(self.bestand, "konzept", "idee.md")
        self.assertEqual(self.w._pfad(innen_absolut), os.path.realpath(innen_absolut))

    def test_punkt_punkt_abgewiesen(self):
        for p in ("..", "../aussen/geheim.txt", "konzept/../../aussen/geheim.txt", "..\\aussen\\geheim.txt", "./../bestand/../aussen"):
            with self.subTest(p=p), self.assertRaisesRegex(ValueError, "außerhalb"):
                self.w._pfad(p)

    def test_absoluter_pfad_ausserhalb_abgewiesen(self):
        for p in (os.path.join(self.aussen, "geheim.txt"), self.aussen, self.basis, os.path.abspath(os.sep)):
            with self.subTest(p=p), self.assertRaisesRegex(ValueError, "außerhalb"):
                self.w._pfad(p)

    def test_nachbar_mit_gleichem_anfang_abgewiesen(self):
        nachbar = self.bestand + "2"                                    # …\bestand2 beginnt wie …\bestand
        _schreiben(os.path.join(nachbar, "x.txt"), "x")
        for p in (nachbar, os.path.join(nachbar, "x.txt"), "../bestand2/x.txt"):
            with self.subTest(p=p), self.assertRaisesRegex(ValueError, "außerhalb"):
                self.w._pfad(p)

    def test_verknuepfung_nach_aussen_abgewiesen(self):
        link = _verknuepfen(self.aussen, os.path.join(self.bestand, "abkuerzung"))
        if not link:
            self.skipTest("Weder Symlink noch Junction anlegbar")
        self.assertTrue(os.path.exists(os.path.join(link, "geheim.txt")))   # die Verknüpfung führt wirklich hinaus
        for p in ("abkuerzung", "abkuerzung/geheim.txt", os.path.join(link, "geheim.txt")):
            with self.subTest(p=p), self.assertRaisesRegex(ValueError, "außerhalb"):
                self.w._pfad(p)
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            self.w.datei_lesen("abkuerzung/geheim.txt")
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            self.w.bestand_sichten("abkuerzung")

    def test_werkzeuge_nutzen_den_pfadschutz(self):
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            self.w.datei_lesen("../aussen/geheim.txt")
        with self.assertRaisesRegex(ValueError, "außerhalb"):
            self.w.bestand_sichten("..")


class FeldVorschlag(unittest.TestCase):
    def setUp(self):
        self.w = oa.Werkzeuge()

    def test_unbekanntes_feld(self):
        for feld in ("lead", "", None, "Name", "schluessel"):
            with self.subTest(feld=feld):
                r = self.w.feld_vorschlagen(feld, "x")
                self.assertFalse(r["ok"])
                self.assertIn("unbekanntes Feld", r["fehler"])
                self.assertIn("projektordner", r["fehler"])                 # nennt die gültigen Felder
        self.assertEqual(self.w.vorschlaege, {})

    def test_schluessel_muster_abgewiesen(self):
        muster = ("sk-ant-" + "a" * 30, "sk-" + "B1_-" * 6, "ghp_" + "x" * 36, "gho_" + "Y" * 30,
                  "-----BEGIN RSA PRIVATE KEY-----\nabc", "-----BEGIN PRIVATE KEY-----",
                  "Mein Schlüssel ist sk-ant-api03-" + "z" * 24 + " bitte merken")
        for feld in ("beschreibung", "name", "kennung", "projektordner"):
            for wert in muster:
                with self.subTest(feld=feld, wert=wert[:20]):
                    r = self.w.feld_vorschlagen(feld, wert)
                    self.assertFalse(r["ok"])
                    self.assertIn("Schlüssel", r["fehler"])
        self.assertEqual(self.w.vorschlaege, {})

    def test_kein_schluessel_ohne_muster(self):
        r = self.w.feld_vorschlagen("beschreibung", "Ein Spiel über sk-Fahrer und gh-Gärten (kurz).")
        self.assertTrue(r["ok"], r)

    def test_ungueltige_kennung(self):
        for wert in ("Stern Fall", "Sternenfall", "1stern", "stern--fall", "stern-", "-stern", "s", "a" * 41, "stern_fall", "stérn"):
            with self.subTest(wert=wert):
                r = self.w.feld_vorschlagen("kennung", wert)
                self.assertFalse(r["ok"], r)
                self.assertTrue(r["fehler"])
        self.assertNotIn("kennung", self.w.vorschlaege)

    def test_gueltige_kennung_bleibt_bei_spaeterem_fehler(self):
        self.assertTrue(self.w.feld_vorschlagen("kennung", "  sternen-fall2 ", "aus idee.md")["ok"])
        self.assertFalse(self.w.feld_vorschlagen("kennung", "Stern Fall")["ok"])
        self.assertEqual(self.w.vorschlaege["kennung"], {"wert": "sternen-fall2", "grund": "aus idee.md"})

    def test_relativer_projektordner(self):
        for wert in ("projekte/sternenfall", "sternenfall", ".\\sternenfall", "..\\sternenfall", ""):
            with self.subTest(wert=wert):
                r = self.w.feld_vorschlagen("projektordner", wert)
                self.assertFalse(r["ok"])
                self.assertIn("ganzer Pfad", r["fehler"])
        self.assertNotIn("projektordner", self.w.vorschlaege)
        absolut = os.path.join(os.path.realpath(tempfile.gettempdir()), "sternenfall")
        r = self.w.feld_vorschlagen("projektordner", absolut)
        self.assertTrue(r["ok"], r)
        self.assertEqual(self.w.vorschlaege["projektordner"]["wert"], absolut)
        self.assertFalse(os.path.exists(absolut))                           # nur Vorschlag, nichts angelegt

    def test_vorschlag_aendert_kein_feld_und_kuerzt_grund(self):
        r = self.w.feld_vorschlagen("sprache", "en", "g" * 500)
        self.assertTrue(r["ok"])
        self.assertEqual(self.w.felder["sprache"], "")
        self.assertEqual(len(self.w.vorschlaege["sprache"]["grund"]), 300)
        self.assertFalse(self.w.feld_vorschlagen("sprache", "fr")["ok"])
        self.assertEqual(self.w.vorschlaege["sprache"]["wert"], "en")


class DateiLesen(Temp):
    def test_text(self):
        r = self.w.datei_lesen("konzept/idee.md")
        self.assertEqual((r["art"], r["pfad"], r["text"], r["gekuerzt"]), ("text", "konzept/idee.md", "# Sternenfall\n", False))
        _schreiben(os.path.join(self.bestand, "code", "main.py"), "print('ä')\n")
        self.assertEqual(self.w.datei_lesen("code/main.py")["text"], "print('ä')\n")

    def test_langer_text_wird_gekuerzt(self):
        _schreiben(os.path.join(self.bestand, "lang.txt"), "x" * (oa.MAX_TEXT + 50))
        r = self.w.datei_lesen("lang.txt")
        self.assertEqual((len(r["text"]), r["gekuerzt"], r["bytes"]), (oa.MAX_TEXT, True, oa.MAX_TEXT + 50))
        _schreiben(os.path.join(self.bestand, "genau.txt"), "y" * oa.MAX_TEXT)
        self.assertFalse(self.w.datei_lesen("genau.txt")["gekuerzt"])

    def test_kaputtes_utf8_bricht_nicht_ab(self):
        _schreiben(os.path.join(self.bestand, "alt.txt"), b"Gr\xfc\xdfe\n")
        r = self.w.datei_lesen("alt.txt")
        self.assertEqual(r["art"], "text")
        self.assertIn("�", r["text"])

    def test_bild(self):
        png = oa._png(4, 3, (10, 20, 30))
        _schreiben(os.path.join(self.bestand, "bilder", "a.png"), png)
        r = self.w.datei_lesen("bilder/a.png")
        self.assertEqual((r["art"], r["pfad"], r["bytes"], r["mime"]), ("bild", "bilder/a.png", len(png), "image/png"))
        self.assertEqual(base64.b64decode(r["daten"]), png)
        _schreiben(os.path.join(self.bestand, "bilder", "b.JPG"), b"\xff\xd8\xff\xe0jpeg")
        self.assertEqual(self.w.datei_lesen("bilder/b.JPG")["mime"], "image/jpeg")
        a = oa._antwort(r)                                                  # als Bild-Block für das MCP
        self.assertEqual(a["content"][0], {"type": "image", "data": r["daten"], "mimeType": "image/png"})
        self.assertNotIn(r["daten"], a["content"][1]["text"])

    def test_zu_grosses_bild(self):
        _schreiben(os.path.join(self.bestand, "gross.png"), b"\x89PNG" + bytes(96))
        with mock.patch.object(oa, "MAX_BILD", 100):
            self.assertIn("daten", self.w.datei_lesen("gross.png"))          # genau an der Grenze: noch ansehen
        with mock.patch.object(oa, "MAX_BILD", 99):
            r = self.w.datei_lesen("gross.png")
        self.assertEqual((r["art"], r["bytes"]), ("bild", 100))
        self.assertNotIn("daten", r)
        self.assertIn("zu groß", r["hinweis"])

    def test_zu_grosses_bild_echte_grenze(self):
        _schreiben(os.path.join(self.bestand, "riesig.webp"), bytes(oa.MAX_BILD + 1))
        r = self.w.datei_lesen("riesig.webp")
        self.assertNotIn("daten", r)
        self.assertEqual(r["bytes"], oa.MAX_BILD + 1)

    def test_binaer_nur_aufgelistet(self):
        for rel, art in (("modelle/schiff.fbx", "modelle"), ("toene/antrieb.wav", "toene"), ("daten.bin", "sonstige"),
                         ("konzept/plan.pdf", "texte"), ("konzept/plan.docx", "texte"), ("bilder/ebene.psd", "bilder")):
            with self.subTest(rel=rel):
                inhalt = b"\x00\x01bin\xe4r" + bytes(20)
                _schreiben(os.path.join(self.bestand, *rel.split("/")), inhalt)
                r = self.w.datei_lesen(rel)
                self.assertEqual((r["art"], r["pfad"], r["bytes"]), (art, rel, len(inhalt)))
                self.assertIn("Binärdatei", r["hinweis"])
                self.assertNotIn("text", r)
                self.assertNotIn("daten", r)

    def test_keine_datei(self):
        for p in ("konzept", "fehlt.txt"):
            with self.subTest(p=p), self.assertRaisesRegex(ValueError, "keine Datei"):
                self.w.datei_lesen(p)


class KostenJeZug(unittest.TestCase):
    """frage() rechnet je Zug die Differenz zur bisherigen SDK-Summe (das SDK meldet die Summe seit Sitzungsbeginn)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        self.z = oa.neu()
        self.addCleanup(oa._SPERREN.pop, self.z["id"], None)

    def zug(self, gesamt, **mehr):
        return oa.frage(None, None, self.z["id"], "weiter", lambda py, z, text: {"antwort": "ok", "kosten_usd": gesamt, **mehr})

    def test_sitzungsdatei_im_temp_ordner(self):
        datei = oa._datei(self.z["id"])
        self.assertTrue(os.path.isfile(datei))
        self.assertEqual(os.path.commonpath([os.path.realpath(datei), os.path.realpath(self.tmp.name)]),
                         os.path.realpath(self.tmp.name))

    def test_differenz_der_sdk_summe(self):
        erwartet = [  # (SDK-Summe, Kosten dieses Zugs, sdk_kosten danach)
            (0.01, 0.01, 0.01),
            (0.025, 0.015, 0.025),
            (0.025, 0.0, 0.025),     # nichts verbraucht
            (0.0, 0.0, 0.025),       # keine Angabe: zählt nicht, die bisherige Summe bleibt
            (0.03, 0.005, 0.03),
            (0.004, 0.004, 0.004),   # Summe kleiner (neue SDK-Sitzung): zählt ganz
            (0.01, 0.006, 0.01),
        ]
        for gesamt, kosten, sdk in erwartet:
            z = self.zug(gesamt)
            with self.subTest(gesamt=gesamt):
                self.assertAlmostEqual(z["verlauf"][-1]["kosten_usd"], kosten, places=6)
                self.assertAlmostEqual(z["sdk_kosten"], sdk, places=6)
        z = oa.laden(self.z["id"])                                           # so steht es in der Datei
        self.assertAlmostEqual(z["kosten_usd"], 0.04, places=6)
        self.assertAlmostEqual(sum(v["kosten_usd"] for v in z["verlauf"] if v["wer"] == "agent"), z["kosten_usd"], places=6)
        self.assertAlmostEqual(z["sdk_kosten"], 0.01, places=6)

    def test_fehlerzug_zaehlt_mit(self):
        self.zug(0.02)
        z = self.zug(0.05, fehler="Der Agent hat abgebrochen")
        self.assertEqual(z["verlauf"][-1]["wer"], "amw")
        self.assertAlmostEqual(z["kosten_usd"], 0.05, places=6)
        self.assertAlmostEqual(z["sdk_kosten"], 0.05, places=6)

    def test_grenze_aus_der_summe_je_zug(self):
        self.zug(oa.SITZUNG_GRENZE_USD - 0.5)
        self.zug(oa.SITZUNG_GRENZE_USD)                                      # Summe erreicht die Grenze
        self.assertAlmostEqual(oa.laden(self.z["id"])["kosten_usd"], oa.SITZUNG_GRENZE_USD, places=6)
        from amw import kern
        with self.assertRaisesRegex(kern.AmwFehler, "Grenze"):
            self.zug(oa.SITZUNG_GRENZE_USD + 0.1)


if __name__ == "__main__":
    unittest.main()
