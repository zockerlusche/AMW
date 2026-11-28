"""A2233 (TH168 MESSEN): Kosten je Paket und Agent mit Rohwerten aus Sitzungs-Zähler und erfassten Läufen; fehlende Werte
sind Lücken (None + Kennung), nie 0; Zählweise A1992 bleibt; auswertbar nach Tag, Woche, Projekt; tokenprognose unberührt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import unittest

from amw import aufwand, db, kern, messung, tokens_kosten as tk

UTC = datetime.timezone.utc


def da(x):
    """Wert, der hier nicht None sein darf (für den Typprüfer verengt)."""
    assert x is not None
    return x


def z(tag, stunde, minute=0):
    return f"2026-11-{tag:02d}T{stunde:02d}:{minute:02d}:00Z"


def lauf(usd, eingabe=100, schreiben=200, lesen=300, ausgabe=40, denken=10, ohne=()):
    u = {"input_tokens": eingabe, "cache_creation_input_tokens": schreiben, "cache_read_input_tokens": lesen,
         "output_tokens": ausgabe, "output_tokens_details": {"thinking_tokens": denken}}
    for k in ohne:
        u.pop(k, None)
    return json.dumps({"total_cost_usd": usd, "usage": u, "num_turns": 3, "modelUsage": {"claude-opus-5-5": {}}})


class TokensKosten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.con = db.anlegen(os.path.join(self.ordner.name, "amw.db"))
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="Eins", angelegt_utc=db.jetzt())
            self.pid2 = db.einfuegen(self.con, "projekt", name="Zwei", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.pid2, "CC1")

    def aufgabe(self, titel, beginn, fertig=None, pid=None, agent: "str | None" = "CC1"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "aufgabe", projekt_id=pid or self.pid, titel=titel, agent=agent, angelegt_von="TL",
                                angelegt_utc=beginn, status="fertig" if fertig else "laeuft", begonnen_utc=beginn, fertig_utc=fertig)

    def messen(self, punkte, pid=None):
        gid = kern.agent_zeile(self.con, pid or self.pid, "CC1")["id"]
        with db.schreiben(self.con):
            sid = db.einfuegen(self.con, "sitzung", agent_id=gid, gestartet_utc=punkte[0][0], modell="Opus 5.5", denkstufe="high")
            for zeit, usd in punkte:
                db.einfuegen(self.con, "verbrauch", sitzung_id=sid, agent="CC1", zeit_utc=zeit, kosten_usd=usd)

    def erfassen(self, aid, zeit, pid=None, **kw):
        messung.erfassen(self.con, pid or self.pid, "AMW", aid, **kw)
        with db.schreiben(self.con):          # Zeitpunkt festlegen (erfassen schreibt „jetzt“)
            self.con.execute("UPDATE plan_ereignis SET zeit_utc = ? WHERE id = (SELECT max(id) FROM plan_ereignis)", (zeit,))

    def test_erfasster_lauf_mit_allen_rohwerten(self):
        a = self.aufgabe("p", z(20, 8), z(20, 9), agent="CCamw")
        self.erfassen(a, z(20, 9), json_text=lauf(1.25))
        self.erfassen(a, z(20, 9, 30), json_text=lauf(0.75, 1, 2, 3, 4, 5))
        k = da(tk.je_paket(self.con, self.pid, a))
        self.assertEqual(k["agent"], "CCamw")
        self.assertEqual((k["n"], k["usd"], k["total_cost_usd"]), (2, 2.0, 2.0))
        self.assertEqual([k[f] for f in tk.ROHWERTE], [101, 202, 303, 44, 15])
        self.assertEqual(k["fehlt"], {})
        self.assertEqual(k["luecken"], {})
        self.assertEqual(k["grundluecken"], [])
        self.assertEqual(k["quellen"], {"erfasst": 2.0})

    def test_fehlende_werte_sind_luecken_nicht_null(self):
        a = self.aufgabe("p", z(20, 8), z(20, 9))
        self.erfassen(a, z(20, 8, 10), json_text=lauf(1.0, ohne=("output_tokens_details",)))   # Denken fehlt
        self.erfassen(a, z(20, 8, 20), unbekannt=True)                                         # abgebrochen
        k = da(tk.je_paket(self.con, self.pid, a))
        self.assertEqual(k["usd"], 1.0)
        self.assertEqual(k["eingabe"], 100)
        self.assertIsNone(k["denken"])                                  # kein Posten hat es: None, nicht 0
        self.assertEqual(k["fehlt"], {"usd": 1, "eingabe": 1, "cache_schreiben": 1, "cache_lesen": 1, "ausgabe": 1, "denken": 2})
        self.assertEqual(k["luecken"]["kosten_unbekannt"], 1)
        self.assertEqual(k["luecken"]["denken_fehlt"], 2)
        nur = self.aufgabe("nur unbekannt", z(21, 8), z(21, 9))
        self.erfassen(nur, z(21, 8, 30), unbekannt=True)
        self.assertIsNone(da(tk.je_paket(self.con, self.pid, nur))["usd"])
        leer = da(tk.je_paket(self.con, self.pid, self.aufgabe("leer", z(22, 8))))
        self.assertEqual((leer["n"], leer["usd"], leer["eingabe"]), (0, None, None))
        self.assertEqual(leer["grundluecken"], ["keine_messung"])
        self.assertIsNone(tk.je_paket(self.con, self.pid, 99999))

    def test_zaehler_ohne_rohwerte_und_wie_aufwand(self):
        a = self.aufgabe("eins", z(12, 8), z(12, 9))
        b = self.aufgabe("zwei", z(12, 9, 30), z(12, 11))
        self.messen([(z(12, 8, 10), 5.0), (z(12, 8, 50), 7.0), (z(12, 9, 40), 10.0), (z(12, 10, 30), 16.0)])
        for aid in (a, b):
            k = da(tk.je_paket(self.con, self.pid, aid))
            self.assertAlmostEqual(k["usd"], da(aufwand.je_aufgabe(self.con, self.pid, aid))["usd"], places=2)
            self.assertTrue(all(k[f] is None for f in tk.ROHWERTE))
            self.assertEqual(k["luecken"], {"zaehler_ohne_rohwerte": k["n"]})
            self.assertIn("erster_messpunkt_zaehlt_nicht", k["grundluecken"])
        self.assertEqual(da(tk.je_paket(self.con, self.pid, a))["usd"], 2.0)
        self.assertEqual(da(tk.je_paket(self.con, self.pid, b))["usd"], 9.0)

    def test_zaehlweise_a1992_bleibt(self):
        a = self.aufgabe("A1989", z(23, 5), z(23, 6))
        self.messen([(z(23, 5, 14), 177.51), (z(23, 5, 20), 133.85), (z(23, 5, 25), 135.07)])   # neue Grundlinie
        self.assertAlmostEqual(da(tk.je_paket(self.con, self.pid, a))["usd"], 1.22, places=2)
        b = self.aufgabe("B", z(23, 7), z(23, 8))
        self.messen([(z(23, 7, 5), 40.0), (z(23, 7, 10), 0.3), (z(23, 7, 20), 0.9)])           # wirklich neu: 0.3 + 0.6
        self.assertAlmostEqual(da(tk.je_paket(self.con, self.pid, b))["usd"], 0.9, places=2)

    def test_beide_quellen_je_agent(self):
        a = self.aufgabe("fenster", z(12, 8), z(12, 12))
        self.messen([(z(12, 8, 5), 0.0), (z(12, 9), 3.0)])
        self.erfassen(a, z(12, 10), json_text=lauf(2.0))
        k = tk.je_agent(self.con, self.pid, "CC1")
        self.assertEqual((k["usd"], k["quellen"]), (5.0, {"zaehler": 3.0, "erfasst": 2.0}))
        self.assertEqual(k["eingabe"], 100)                             # nur der erfasste Lauf hat Rohwerte …
        self.assertEqual(k["fehlt"]["eingabe"], 1)                      # … dem Zähler-Posten fehlen sie, benannt
        self.assertEqual(set(k["pakete"]), {a})
        self.assertAlmostEqual(k["pakete"][a]["usd"], da(messung.kosten(self.con, self.pid, a))["usd"], places=2)

    def test_auswertung_nach_tag_woche_projekt(self):
        a = self.aufgabe("eins", z(20, 8), z(20, 9))                   # Fr, Woche 47
        b = self.aufgabe("zwei", z(24, 8), z(24, 9))                   # Di, Woche 48
        c = self.aufgabe("anderes Projekt", z(24, 8), z(24, 9), pid=self.pid2)
        self.erfassen(a, z(20, 8, 30), json_text=lauf(1.0))
        self.erfassen(b, z(24, 8, 30), json_text=lauf(2.0))
        self.erfassen(b, z(24, 23, 30), json_text=lauf(0.5))
        self.erfassen(c, z(24, 8, 30), pid=self.pid2, json_text=lauf(4.0))
        alle = tk.posten(self.con)
        self.assertEqual(len(alle), 4)
        je_tag = tk.auswerten(alle, "tag", zone=UTC)
        self.assertEqual({t: s["usd"] for t, s in je_tag.items()}, {"2026-11-20": 1.0, "2026-11-24": 6.5})
        je_woche = tk.auswerten(alle, "woche", zone=UTC)
        self.assertEqual({w: s["usd"] for w, s in je_woche.items()}, {"2026-W47": 1.0, "2026-W48": 6.5})
        self.assertEqual(je_woche["2026-W48"]["eingabe"], 300)
        je_projekt = tk.auswerten(alle, "projekt")
        self.assertEqual({p: s["usd"] for p, s in je_projekt.items()}, {self.pid: 3.5, self.pid2: 4.0})
        kreuz = tk.auswerten(alle, ("woche", "projekt"), zone=UTC)
        self.assertEqual(kreuz[("2026-W48", self.pid)]["usd"], 2.5)
        plus_eins = datetime.timezone(datetime.timedelta(hours=1))   # Ortszeit: 23:30 UTC ist schon der nächste Tag
        self.assertEqual(set(tk.auswerten(alle, "tag", zone=plus_eins)), {"2026-11-20", "2026-11-24", "2026-11-25"})
        self.assertEqual(tk.auswerten(alle, "agent")[(self.pid2, "CC1")]["usd"], 4.0)
        with self.assertRaises(ValueError):
            tk.auswerten(alle, "monat")

    def test_filter_und_projekte_getrennt(self):
        a = self.aufgabe("eins", z(20, 8), z(20, 9))
        b = self.aufgabe("zwei", z(20, 8), z(20, 9), pid=self.pid2)
        self.messen([(z(20, 8, 5), 0.0), (z(20, 8, 50), 2.0)])
        self.messen([(z(20, 8, 5), 0.0), (z(20, 8, 40), 7.0)], pid=self.pid2)
        self.erfassen(a, z(21, 8), json_text=lauf(1.0))
        self.assertEqual(da(tk.je_paket(self.con, self.pid, a))["usd"], 3.0)
        self.assertEqual(da(tk.je_paket(self.con, self.pid2, b))["usd"], 7.0)
        self.assertIsNone(tk.je_paket(self.con, self.pid2, a))
        self.assertEqual(tk.summe(tk.posten(self.con, self.pid, seit=z(21, 0)))["usd"], 1.0)
        self.assertEqual(tk.summe(tk.posten(self.con, self.pid, bis=z(21, 0)))["usd"], 2.0)
        self.assertEqual(tk.summe(tk.posten(self.con, agent="CC1"))["usd"], 10.0)

    def test_ohne_agent_und_leere_summe(self):
        a = self.aufgabe("ohne", z(20, 8), z(20, 9), agent=None)
        self.erfassen(a, z(20, 8, 30), usd=0.4)                         # nur Dollar: Rohwerte fehlen
        k = da(tk.je_paket(self.con, self.pid, a))
        self.assertEqual((k["usd"], k["agent"], k["eingabe"]), (0.4, None, None))
        self.assertEqual(k["luecken"]["ohne_agent"], 1)
        self.assertIn("ohne_agent", k["grundluecken"])
        s = tk.summe([])
        self.assertEqual((s["n"], s["usd"], s["total_cost_usd"], s["fehlt"]), (0, None, None, {}))


if __name__ == "__main__":
    unittest.main()
