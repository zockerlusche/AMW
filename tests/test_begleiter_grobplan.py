"""A2529 (Marcel 14:53, TL #41662/#41665: der Begleiter sagt „sehe Grobplan nicht“): der Begleiter (Onboarding-Agent als Co) bekommt
Werkzeuge – (1) Grob- und Feinplan des Projekts lesen (Meilensteine mit passt/offen, Fragen des Planers mit Antwort, Pakete je Meilenstein),
(2) eine Frage des Planers im Auftrag des Menschen beantworten, (3) „passt“ an einer Meilenstein-Zeile setzen – (2) und (3) nur mit dem
ausdrücklichen Wort des Menschen: das Werkzeug nennt es, die AMW prüft, dass es in seiner Nachricht dieses Zugs steht. Der echte Weg:
Beispielprojekt (demo), Sitzung als Co, Werkzeuge, Ausführen über die AMW (grobplan.frage_antwort / ms_passt als der Mensch)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import grobplan, onboarding_agent as oa
from tests.test_a2408_begleiter import sitzung
from tests.test_projektweg_seite import Grund, demo


class Begleiter(Grund):
    def co(self, bis="grob1"):
        demo(self.con, self.pid, bis)
        z = oa.laden(sitzung(self.con, self.pid))
        st = oa._plan_stand(self.con, z)
        return z, st, oa.Werkzeuge(rolle="co", projekt=z["projekt"], plan=st)

    def mensch(self, z, text):
        z["verlauf"].append({"wer": "mensch", "text": text, "zeit_utc": "2026-12-06T14:00:00Z"})
        z["verlauf"].append({"wer": "agent", "text": "…", "zeit_utc": "2026-12-06T14:00:05Z"})

    def test_werkzeuge_des_begleiters(self):
        for w in ("plan_lesen", "planer_frage_beantworten", "meilenstein_passt"):
            self.assertIn(w, oa.WERKZEUGE_CO)
            self.assertTrue(oa.erlaubt(f"mcp__{oa.SERVER}__{w}", "co"))
            self.assertFalse(oa.erlaubt(f"mcp__{oa.SERVER}__{w}", "assistent"))

    def test_plan_lesen_grobplan(self):
        z, st, w = self.co("grob1")
        g = st["grobplan"]
        self.assertEqual(g["fassung"], 1)
        self.assertTrue(g["meilensteine"])
        self.assertTrue(all(m["passt"] is False for m in g["meilensteine"]))
        self.assertTrue(g["fragen"] and g["fragen"][0]["optionen"] and g["fragen"][0]["antwort"] is None)
        self.assertEqual(w.plan_lesen(), {"plan": st})

    def test_plan_lesen_feinplan(self):
        _, st, _ = self.co("fein")
        ms = st["feinplan"]["meilensteine"]
        self.assertTrue(ms and any(m["pakete"] for m in ms), ms)

    def test_frage_beantworten_nur_mit_dem_wort_des_menschen(self):
        z, st, w = self.co("grob1")
        f = st["grobplan"]["fragen"][0]
        k = sorted(f["optionen"])[0]
        self.assertFalse(w.planer_frage_beantworten(1, 0, k, "")["ok"])                       # ohne Wort: nicht
        self.assertFalse(w.planer_frage_beantworten(1, 0, "ZZ", k)["ok"])                       # unbekannte Option
        self.assertTrue(w.planer_frage_beantworten(1, 0, k, f"nimm {k}")["ok"])
        self.mensch(z, "weiß nicht")                                                           # das Wort steht nicht in seiner Nachricht
        (r,) = oa._auftraege_ausfuehren(self.con, z, w.auftraege)
        self.assertFalse(r["ok"])
        self.assertEqual(grobplan.durchsprache(self.con, self.pid).get(1, {}).get("antworten", {}), {})
        self.mensch(z, f"Ja, nimm {k} bei der Frage.")
        (r,) = oa._auftraege_ausfuehren(self.con, z, w.auftraege)
        self.assertTrue(r["ok"], r)
        self.assertEqual(grobplan.durchsprache(self.con, self.pid)[1]["antworten"], {"0": k})

    def test_meilenstein_passt_nur_auf_ausdrueckliches_wort(self):
        z, st, w = self.co("grob1")
        ms = st["grobplan"]["meilensteine"][0]["schluessel"]
        self.assertFalse(w.meilenstein_passt(1, ms, "")["ok"])
        self.assertTrue(w.meilenstein_passt(1, ms, f"{ms} passt")["ok"])
        self.mensch(z, f"{ms} passt so.")
        (r,) = oa._auftraege_ausfuehren(self.con, z, w.auftraege)
        self.assertTrue(r["ok"], r)
        self.assertIn(ms, grobplan.durchsprache(self.con, self.pid)[1]["passt"])
        self.assertTrue(oa._plan_stand(self.con, z)["grobplan"]["meilensteine"][0]["passt"])
