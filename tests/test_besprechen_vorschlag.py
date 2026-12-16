"""A2937: Besprechen mit dem Projektassistenten. Der Mensch schreibt zu einem Stück (Thema, Meilenstein, Arbeitsgang) oder ohne Stück
(„Neues Thema“). Sein Beitrag wird gespeichert, und der Projektassistent ordnet im Hintergrund ein: Rolle „projektassistent“ des
Begleiters, keine zweite Sitzung. Bis dahin steht „ordnet ein … ca. n min“ da; n ist der Median der gemessenen Dauer im Projekt, ohne
Messwert 2. Die Antwort ist Text oder ein Vorschlag aus einer geschlossenen Liste. „Ja, so“ führt ihn aus, als der Mensch und über die
Funktion, die es schon gibt: Thema → neue Fassung, Meilenstein → Hinweis an den Feinplaner (geplant) oder Nacharbeit (aktiv),
Arbeitsgang → ein neues Paket als Nachtrag, ohne Stück → neues Thema. Kosten wie beim Begleiter: je Stück höchstens
SITZUNG_GRENZE_USD, danach startet kein Aufruf mehr."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
import re
import unittest
from unittest import mock

from amw import besprechen, db, kern, onboarding_agent as oa, themen, verknuepfung as vk
from tests.test_kette import Grund


class Rolle(unittest.TestCase):
    """Der Wächter lässt nur die geschlossene Liste zu: lesen und vorschlagen, sonst nichts."""

    def test_nur_lesen_und_vorschlagen(self):
        self.assertIn("projektassistent", oa.ROLLEN)
        for w in oa.WERKZEUGE_PA:
            self.assertTrue(oa.erlaubt(f"mcp__{oa.SERVER}__{w}", "projektassistent"), w)
        self.assertEqual(set(oa.WERKZEUGE_PA), {"projekt_lesen", "themen_lesen", "plan_lesen", "frage_lesen", "aufgabe_lesen",
                                                "thema_lesen", "meilenstein_lesen", "vorschlagen"})
        for w in ("thema_anlegen", "thema_aendern", "planer_frage_beantworten", "meilenstein_passt", "feld_vorschlagen",
                  "datei_lesen", "skript_lesend"):
            self.assertFalse(oa.erlaubt(f"mcp__{oa.SERVER}__{w}", "projektassistent"), w)
        for w in ("Bash", "Read", "Write", "Edit", "WebFetch", "Task"):
            self.assertFalse(oa.erlaubt(w, "projektassistent"), w)
        self.assertFalse(oa.erlaubt("Skill", "projektassistent", {"skill": oa.SKILL}))
        self.assertEqual(oa.skill_optionen("projektassistent"), {"tools": []})
        self.assertFalse(oa.erlaubt(f"mcp__{oa.SERVER}__vorschlagen", "co"))          # die anderen Rollen bleiben, wie sie sind
        self.assertFalse(oa.erlaubt(f"mcp__{oa.SERVER}__vorschlagen", "assistent"))

    def test_vorlage_oeffentlich(self):
        text = oa.prompt_laden("projektassistent")
        self.assertNotEqual(text, oa.prompt_laden("co"))
        self.assertIn("vorschlagen", text)
        self.assertIn("neues Paket", text)            # Nachtrag = ein neues Paket, keine Ergänzung des Auftrags
        self.assertIsNone(re.search(r"\b(?:A|M|TH|F|L|P|D|B|W|KR)\d{2,}\b", text))      # keine internen Nummern
        for name in ("Marcel", "CCamw", "CCamwTL", "Claude Code"):
            self.assertNotIn(name, text)


class Werkzeug(unittest.TestCase):
    def w(self, art):
        w = oa.Werkzeuge(rolle="projektassistent")
        w.stueck = {"art": art, "nr": 7 if art != besprechen.NEU else None}
        return w

    def test_nur_was_zum_stueck_passt(self):
        for art, gut, schlecht in (("TH", "thema_fassung", "nachtrag"), ("M", "nacharbeit", "thema_fassung"),
                                   ("M", "feinplan_hinweis", "thema_neu"), ("A", "nachtrag", "nacharbeit"),
                                   ("A", "feinplan_hinweis", "thema_fassung"),            # TL #49414: statt des alten Hinweisfelds
                                   (besprechen.NEU, "thema_neu", "thema_fassung")):
            w = self.w(art)
            r = w.vorschlagen(schlecht, text="x", titel="x", hinweis="x")
            self.assertFalse(r["ok"], (art, schlecht))
            self.assertIsNone(w.vorschlag)
            r = w.vorschlagen(gut, text="Neuer Text", titel="Titel", hinweis="Hinweis")
            self.assertTrue(r["ok"], (art, gut, r))
            self.assertEqual((w.vorschlag or {}).get("aktion"), gut)
        self.assertFalse(self.w("X").vorschlagen("thema_fassung", text="x")["ok"])

    def test_pflichtangaben(self):
        self.assertFalse(self.w("TH").vorschlagen("thema_fassung", text=" ")["ok"])
        self.assertFalse(self.w("M").vorschlagen("nacharbeit", hinweis="")["ok"])
        self.assertFalse(self.w("M").vorschlagen("feinplan_hinweis", hinweis="")["ok"])
        self.assertFalse(self.w("A").vorschlagen("nachtrag", titel="Knopf grün", text="")["ok"])
        self.assertFalse(self.w("A").vorschlagen("nachtrag", titel="", text="Der Knopf wird grün")["ok"])
        self.assertFalse(self.w(besprechen.NEU).vorschlagen("thema_neu", titel="", text="Text")["ok"])
        self.assertFalse(self.w("TH").vorschlagen("thema_fassung", text="sk-ant-" + "x" * 30)["ok"])      # kein Schlüssel

    def test_nachtrag_heisst_neues_paket(self):
        w = self.w("A")
        r = w.vorschlagen("nachtrag", titel="Knopf grün", text="Der Knopf wird grün")
        self.assertIn("neues Paket", r["hinweis"])
        self.assertEqual(w.vorschlag, {"aktion": "nachtrag", "titel": "Knopf grün", "text": "Der Knopf wird grün"})

    def test_der_neueste_gilt_und_kommt_aus_dem_zug(self):
        def gespraech(w, text, *_):
            w.vorschlagen("thema_fassung", text="erst")
            w.vorschlagen("thema_fassung", text="dann")
            return {"antwort": "So würde ich es fassen.", "kosten_usd": 0.1, "sdk_sitzung": "s1"}
        e = oa.zug_rechnen({"zustand": {"rolle": "projektassistent", "stueck": {"art": "TH", "nr": 7}}, "text": "Hallo"}, gespraech)
        self.assertEqual(e["vorschlag"], {"aktion": "thema_fassung", "text": "dann"})
        self.assertEqual(e["antwort"], "So würde ich es fassen.")


class Basis(Grund):
    def setUp(self):
        super().setUp()
        self.th, self.m = self.thema("Kasse"), self.bogen("Kasse Grundform", 3)
        vk.meilenstein_verknuepfen(self.con, self.m, self.th, "TL")
        self.a = self.aufgabe("Knopf", self.m)
        self.zuege = []

    def laeufer(self, antwort="Verstanden.", vorschlag=None, kosten=0.2, fehler=None):
        def lauf(py, z, text):
            self.zuege.append((z, text))
            return {"antwort": antwort, "kosten_usd": kosten, "sdk_sitzung": f"sdk-{z['stueck']['kennung']}", "vorschlag": vorschlag,
                    "fehler": fehler}
        return lauf

    def verlauf(self, art, nr):
        return besprechen.kontext(self.con, self.pid, art, nr)["verlauf"]


class Anfragen(Basis):
    def test_beitrag_gespeichert_und_der_assistent_ordnet_ein(self):
        gestartet = []
        k = besprechen.anfragen(self.con, self.pid, "M", self.m, "Die Kasse braucht einen Beleg.",
                                starten=lambda *a: gestartet.append(a))
        self.assertEqual([(v["wer"], v["text"]) for v in k["verlauf"]], [("mensch", "Die Kasse braucht einen Beleg.")])
        self.assertEqual(k["laeuft"]["ca_min"], 2)                    # ohne Messwert ca. 2 min
        self.assertTrue(k["laeuft"]["seit"].endswith("Z"))
        self.assertEqual(len(gestartet), 1)
        self.assertEqual(besprechen.kontext(self.con, self.pid, "M", self.m)["laeuft"], k["laeuft"])
        with self.assertRaises(kern.AmwFehler):                       # ein Aufruf je Stück zur Zeit
            besprechen.anfragen(self.con, self.pid, "M", self.m, "Noch etwas", starten=lambda *a: gestartet.append(a))
        self.assertEqual(len(gestartet), 1)
        self.assertEqual(len(self.verlauf("M", self.m)), 1)
        self.assertIsNone(besprechen.kontext(self.con, self.pid, "A", self.a)["laeuft"])    # je Stück getrennt

    def test_zug_schreibt_die_antwort_mit_vorschlag(self):
        besprechen.anfragen(self.con, self.pid, "TH", self.th, "Fass das Thema knapper.", starten=lambda *a: None)
        besprechen.zug(self.con, self.pid, "TH", self.th, self.laeufer("So:", {"aktion": "thema_fassung", "text": "Kasse, knapp."}))
        z, text = self.zuege[0]
        self.assertEqual(z["rolle"], "projektassistent")
        self.assertEqual(z["stueck"], {"art": "TH", "nr": self.th, "kennung": f"TH{self.th}"})
        self.assertIn("Fass das Thema knapper.", text)
        self.assertIn(f"TH{self.th}", text)                           # Stück und Kette gehen mit
        self.assertIn("Kasse Grundform", text)
        k = besprechen.kontext(self.con, self.pid, "TH", self.th)
        self.assertIsNone(k["laeuft"])
        v = k["verlauf"][-1]
        self.assertEqual((v["wer"], v["text"]), ("agent", "So:"))
        self.assertEqual(v["vorschlag"], {"aktion": "thema_fassung", "text": "Kasse, knapp.", "status": "offen"})
        self.assertIn("dauer_s", v)
        self.assertEqual(v["kosten_usd"], 0.2)
        s = oa.begleiter_sitzung(self.con, self.pid)
        assert s is not None
        self.assertEqual(s["verlauf"], [])                            # der Verlauf des Begleiters bleibt, wie er ist
        self.assertEqual(s["rolle"], "co")                            # keine zweite Sitzung, keine andere Rolle

    def test_eigene_sdk_sitzung_je_stueck(self):
        for art, nr in (("TH", self.th), ("A", self.a), ("TH", self.th)):
            besprechen.anfragen(self.con, self.pid, art, nr, "Frage", starten=lambda *a: None)
            besprechen.zug(self.con, self.pid, art, nr, self.laeufer())
        self.assertIsNone(self.zuege[0][0].get("sdk_sitzung"))
        self.assertIsNone(self.zuege[1][0].get("sdk_sitzung"))
        self.assertEqual(self.zuege[2][0]["sdk_sitzung"], f"sdk-TH{self.th}")
        self.assertNotEqual(self.zuege[0][0]["id"], self.zuege[1][0]["id"])     # eigener Arbeitsordner je Stück

    def test_fehler_steht_im_verlauf(self):
        besprechen.anfragen(self.con, self.pid, "A", self.a, "Hallo", starten=lambda *a: None)
        besprechen.zug(self.con, self.pid, "A", self.a, self.laeufer(antwort="", fehler="Der Agent hat abgebrochen"))
        k = besprechen.kontext(self.con, self.pid, "A", self.a)
        self.assertEqual((k["verlauf"][-1]["wer"], k["verlauf"][-1]["text"]), ("amw", "Der Agent hat abgebrochen"))
        self.assertIsNone(k["laeuft"])

    def test_ca_min_ist_der_median(self):
        for d in (30, 200, 400):
            besprechen.anfragen(self.con, self.pid, "A", self.a, "Frage", starten=lambda *a: None)
            with mock.patch.object(besprechen, "_dauer", lambda t0: d):
                besprechen.zug(self.con, self.pid, "A", self.a, self.laeufer())
        k = besprechen.anfragen(self.con, self.pid, "M", self.m, "Und hier?", starten=lambda *a: None)
        self.assertEqual(k["laeuft"]["ca_min"], 4)                    # Median 200 s → ca. 4 min (aufgerundet), im ganzen Projekt
        self.assertEqual(k["ca_min"], 4)

    def test_grenze_je_stueck(self):
        besprechen.anfragen(self.con, self.pid, "A", self.a, "Teuer", starten=lambda *a: None)
        besprechen.zug(self.con, self.pid, "A", self.a, self.laeufer(kosten=oa.SITZUNG_GRENZE_USD))
        gestartet = []
        k = besprechen.anfragen(self.con, self.pid, "A", self.a, "Noch einmal", starten=lambda *a: gestartet.append(a))
        self.assertEqual(gestartet, [])
        self.assertIsNone(k["laeuft"])
        self.assertEqual([v["wer"] for v in k["verlauf"]], ["mensch", "agent", "mensch", "amw"])
        self.assertIn(f"{oa.SITZUNG_GRENZE_USD:g} $", k["verlauf"][-1]["text"])
        besprechen.anfragen(self.con, self.pid, "M", self.m, "Hier geht es", starten=lambda *a: gestartet.append(a))
        self.assertEqual(len(gestartet), 1)                           # die Grenze gilt je Stück

    def test_im_hintergrund_mit_eigener_verbindung(self):
        faden = []
        besprechen.anfragen(self.con, self.pid, "A", self.a, "Hallo", laeufer=self.laeufer("Gern."),
                            starten=lambda *a: faden.append(besprechen._faden(*a)))
        faden[0].join(30)
        k = besprechen.kontext(self.con, self.pid, "A", self.a)
        self.assertEqual([v["wer"] for v in k["verlauf"]], ["mensch", "agent"])
        self.assertIsNone(k["laeuft"])

    def test_neues_thema_ohne_stueck(self):
        k = besprechen.kontext(self.con, self.pid, besprechen.NEU, None)
        self.assertEqual(k["stueck"], {"art": besprechen.NEU, "nr": None, "kennung": besprechen.NEU})
        self.assertEqual(k["kette"], {"oben": None, "unten": []})
        besprechen.anfragen(self.con, self.pid, besprechen.NEU, None, "Wir brauchen Gutscheine.", starten=lambda *a: None)
        besprechen.zug(self.con, self.pid, besprechen.NEU, None, self.laeufer())
        self.assertEqual(self.zuege[0][0]["stueck"]["art"], besprechen.NEU)
        self.assertEqual(len(self.verlauf(besprechen.NEU, None)), 2)
        self.assertEqual(self.verlauf("TH", self.th), [])


class JaSo(Basis):
    def vorschlag(self, art, nr, v):
        besprechen.anfragen(self.con, self.pid, art, nr, "Bitte", starten=lambda *a: None)
        besprechen.zug(self.con, self.pid, art, nr, self.laeufer("Vorschlag:", v))
        return len(self.verlauf(art, nr)) - 1

    def test_thema_neue_fassung_als_der_mensch(self):
        i = self.vorschlag("TH", self.th, {"aktion": "thema_fassung", "text": "Kasse mit Beleg."})
        k = besprechen.ja(self.con, self.pid, "TH", self.th, i)
        t = themen.finden(self.con, self.pid, "Kasse")
        r = self.con.execute("SELECT text, von FROM thema_fassung WHERE thema_id = ? ORDER BY nr DESC LIMIT 1", (t["id"],)).fetchone()
        self.assertEqual((r["text"], r["von"]), ("Kasse mit Beleg.", kern.ENTWICKLER))
        self.assertEqual(k["verlauf"][i]["vorschlag"]["status"], "ja")
        self.assertEqual(k["verlauf"][-1]["wer"], "amw")
        with self.assertRaises(kern.AmwFehler):                       # nur einmal
            besprechen.ja(self.con, self.pid, "TH", self.th, i)

    def test_meilenstein_ruft_die_vorhandenen_funktionen(self):
        from amw import abschluss, feinplanung
        i = self.vorschlag("M", self.m, {"aktion": "feinplan_hinweis", "hinweis": "Beleg zuerst"})
        with mock.patch.object(feinplanung, "neu_planen", return_value={}) as f:
            besprechen.ja(self.con, self.pid, "M", self.m, i)
        f.assert_called_once_with(self.con, self.pid, kern.ENTWICKLER, self.m, "Beleg zuerst")
        i = self.vorschlag("M", self.m, {"aktion": "nacharbeit", "hinweis": "Beleg fehlt"})
        with mock.patch.object(abschluss, "nacharbeit", return_value={}) as f:
            besprechen.ja(self.con, self.pid, "M", self.m, i)
        f.assert_called_once_with(self.con, self.pid, kern.ENTWICKLER, self.m, "Beleg fehlt")

    def test_arbeitsgang_hinweis_an_den_feinplaner(self):
        """TL #49414 (TH200 A16): am Arbeitsgang plant „Ja, so“ den Meilenstein des Pakets mit „A<n>: …“ neu – wie das alte Feld."""
        from amw import feinplanung
        i = self.vorschlag("A", self.a, {"aktion": "feinplan_hinweis", "hinweis": "Knopf vor der Liste"})
        with mock.patch.object(feinplanung, "neu_planen", return_value={}) as f:
            k = besprechen.ja(self.con, self.pid, "A", self.a, i)
        f.assert_called_once_with(self.con, self.pid, kern.ENTWICKLER, self.m, f"A{self.a}: Knopf vor der Liste")
        self.assertEqual(k["verlauf"][i]["vorschlag"]["status"], "ja")

    def test_vorlage_nennt_den_hinweis_am_arbeitsgang(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "vorlagen", "projektassistent.md"),
                  encoding="utf-8") as f:
            zeile = next(z for z in f if z.startswith("- **Arbeitsgang**"))
        self.assertIn("`feinplan_hinweis`", zeile)

    def test_arbeitsgang_neues_paket_als_nachtrag(self):
        vorher = self.con.execute("SELECT COUNT(*) FROM aufgabe").fetchone()[0]
        i = self.vorschlag("A", self.a, {"aktion": "nachtrag", "titel": "Knopf grün", "text": "Der Knopf wird grün."})
        k = besprechen.ja(self.con, self.pid, "A", self.a, i)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM aufgabe").fetchone()[0], vorher + 1)
        neu = self.con.execute("SELECT * FROM aufgabe ORDER BY id DESC LIMIT 1").fetchone()
        self.assertIn("Knopf grün", neu["titel"])
        self.assertIn("Der Knopf wird grün.", neu["auftrag"])
        self.assertIn(f"A{neu['id']}", k["verlauf"][-1]["text"])      # das Ergebnis nennt das neue Paket
        self.assertEqual(self.con.execute("SELECT titel FROM aufgabe WHERE id = ?", (self.a,)).fetchone()[0], "Knopf")   # das alte bleibt

    def test_neues_thema(self):
        i = self.vorschlag(besprechen.NEU, None, {"aktion": "thema_neu", "titel": "Gutscheine", "text": "Kunden lösen Gutscheine ein."})
        besprechen.ja(self.con, self.pid, besprechen.NEU, None, i)
        t = themen.finden(self.con, self.pid, "Gutscheine")
        self.assertIsNotNone(t)
        r = self.con.execute("SELECT text FROM thema_fassung WHERE thema_id = ? ORDER BY nr DESC LIMIT 1", (t["id"],)).fetchone()
        self.assertEqual(r["text"], "Kunden lösen Gutscheine ein.")

    def test_fehler_laesst_den_vorschlag_offen(self):
        i = self.vorschlag("M", self.m, {"aktion": "nacharbeit", "hinweis": "Beleg fehlt"})      # Meilenstein ist nicht aktiv
        with self.assertRaises(kern.AmwFehler):
            besprechen.ja(self.con, self.pid, "M", self.m, i)
        self.assertEqual(self.verlauf("M", self.m)[i]["vorschlag"]["status"], "offen")

    def test_nur_ein_offener_vorschlag_aus_der_liste(self):
        i = self.vorschlag("A", self.a, None)
        with self.assertRaises(kern.AmwFehler):                       # eine Antwort ohne Vorschlag
            besprechen.ja(self.con, self.pid, "A", self.a, i)
        with self.assertRaises(kern.AmwFehler):
            besprechen.ja(self.con, self.pid, "A", self.a, 99)
        i = self.vorschlag("A", self.a, {"aktion": "thema_fassung", "text": "passt nicht zum Arbeitsgang"})
        self.assertNotIn("vorschlag", self.verlauf("A", self.a)[i])     # nicht aus der Liste des Stücks: nicht übernommen


class Api(Basis):
    def test_kontext_anfragen_ja(self):
        with mock.patch.object(besprechen, "_faden", lambda *a: None):
            k = besprechen.api(self.con, self.pid, "/api/besprechen/anfragen", {"art": "A", "nr": self.a, "text": "Hallo"})
        self.assertEqual(k["laeuft"]["ca_min"], 2)
        k = besprechen.api(self.con, self.pid, "/api/besprechen/kontext", {"art": "A", "nr": self.a})
        self.assertEqual(len(k["verlauf"]), 1)
        with self.assertRaises(kern.AmwFehler):
            besprechen.api(self.con, self.pid, "/api/besprechen/ja", {"art": "A", "nr": self.a, "index": 0})
        with self.assertRaises(LookupError):
            besprechen.api(self.con, self.pid, "/api/besprechen/loeschen", {})

    def test_workbench_leitet_weiter(self):
        import inspect
        from amw import workbench
        quelle = inspect.getsource(workbench)
        self.assertIn('u.path.startswith("/api/besprechen/")', quelle)
        self.assertIn("besprechen.api(con", quelle)


class VorschlagMeilenstein(Basis):
    """A3092 (TH200 E, A17; Nacharbeit M32): Besprechen auch im Seitenfenster eines Meilensteins im Vorschlag der Grobplanung (Schritt 2).
    Das Stück ist noch nicht angelegt – es heißt nach seinem Schlüssel in der Grob-Fassung (Art G, z. B. „GM1“); Kette und Inhalt kommen
    über die Themen des Vorschlags; „Ja, so“ geht als Hinweis an den Planer (planhinweis, plan grob, mit Bezug auf den Schlüssel)."""

    def setUp(self):
        super().setUp()
        from amw import grobplan
        plan = {"befunde": [], "fragen": [], "meilensteine": [
            {"schluessel": "M1", "titel": "Kasse mit Beleg", "ziel": f"TH{self.th} Beleg drucken", "themen": [f"TH{self.th}"],
             "fertig_wenn": "Beleg vorgeführt", "endet_mit": "vorfuehrung", "nach": [], "gleichzeitig": [], "aufwand": "S"}]}
        grobplan.entwurf_eintragen(self.con, self.pid, 1, plan, frei={self.th: {"name": "Kasse", "fassung": 1, "text": "Kasse."}})

    def test_kontext_mit_kennung_aus_dem_schluessel(self):
        k = besprechen.kontext(self.con, self.pid, "G", "M1")
        self.assertEqual(k["stueck"], {"art": "G", "nr": "M1", "kennung": "GM1"})
        self.assertEqual(k["kette"]["oben"]["th_alle"], [self.th])
        self.assertEqual(k["kette"]["oben"]["text"], f"TH{self.th} › M1 › –")
        self.assertEqual((k["kette"]["unten"], k["verlauf"]), ([], []))
        with self.assertRaises(kern.AmwFehler):                       # nur Schlüssel des jüngsten Vorschlags
            besprechen.kontext(self.con, self.pid, "G", "M9")

    def test_zug_bringt_den_vorschlag_und_seine_themen(self):
        besprechen.anfragen(self.con, self.pid, "G", "M1", "Der Beleg kommt später.", starten=lambda *a: None)
        besprechen.zug(self.con, self.pid, "G", "M1", self.laeufer("Hinweis:", {"aktion": "grobplan_hinweis", "hinweis": "Beleg erst in M2"}))
        z, text = self.zuege[0]
        self.assertEqual(z["stueck"]["kennung"], "GM1")
        self.assertIn("Vorschlag der Grobplanung", text)
        self.assertIn("Kasse mit Beleg", text)
        self.assertIn("Beleg vorgeführt", text)
        self.assertIn(f"TH{self.th}", text)
        self.assertEqual(self.verlauf("G", "M1")[-1]["vorschlag"]["aktion"], "grobplan_hinweis")
        self.assertEqual(self.verlauf("M", self.m), [])                # eigener Verlauf, nicht der des angelegten Meilensteins

    def test_nur_der_hinweis_an_den_planer(self):
        w = oa.Werkzeuge(rolle="projektassistent")
        w.stueck = {"art": "G", "nr": "M1"}
        for schlecht in ("feinplan_hinweis", "nacharbeit", "thema_fassung", "nachtrag", "thema_neu"):
            self.assertFalse(w.vorschlagen(schlecht, text="x", titel="x", hinweis="x")["ok"], schlecht)
        self.assertTrue(w.vorschlagen("grobplan_hinweis", hinweis="Beleg später")["ok"])
        self.assertFalse(w.vorschlagen("grobplan_hinweis")["ok"])        # ohne Hinweis nicht

    def test_ja_so_geht_als_hinweis_an_den_planer(self):
        from amw import planhinweis
        besprechen.anfragen(self.con, self.pid, "G", "M1", "Bitte", starten=lambda *a: None)
        besprechen.zug(self.con, self.pid, "G", "M1", self.laeufer("Vorschlag:", {"aktion": "grobplan_hinweis", "hinweis": "Beleg erst in M2"}))
        i = len(self.verlauf("G", "M1")) - 1
        k = besprechen.ja(self.con, self.pid, "G", "M1", i)
        h = planhinweis.offene(self.con, self.pid, "grob")
        self.assertEqual([(x["bezug"], x["text"], x["von"]) for x in h], [("M1", "Beleg erst in M2", kern.ENTWICKLER)])
        self.assertEqual(k["verlauf"][i]["vorschlag"]["status"], "ja")
        self.assertIn("Überarbeiten lassen", k["verlauf"][-1]["text"])

    def test_vorlage_nennt_den_vorschlag(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw", "vorlagen", "projektassistent.md"),
                  encoding="utf-8") as f:
            self.assertIn("`grobplan_hinweis`", f.read())

    def test_seitenfenster_des_vorschlags_hat_besprechen(self):
        wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(wurzel, "amw", "workbench", "skript", "25-schritt-grob.js"), encoding="utf-8") as f:
            js = f.read()
        fenster = js[js.index("function pwGrobFenster"):js.index("function pwGrobThemaFenster")]
        self.assertIn('bspFeld("G", m.schluessel)', fenster)
        import json
        for sprache in ("de", "en"):
            with open(os.path.join(wurzel, "amw", "workbench", "texte", f"{sprache}.json"), encoding="utf-8") as f:
                self.assertTrue(json.load(f).get("bsp_v_grobplan_hinweis"), sprache)


if __name__ == "__main__":
    unittest.main()
