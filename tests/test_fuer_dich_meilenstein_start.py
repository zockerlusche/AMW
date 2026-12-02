"""A2353 (TH156 Regel 6, Marcel 01.12.: „hier und da freigeben, dann geht es nicht, weil der Meilenstein nicht frei ist“): ein geplanter
Meilenstein mit fertigem Plan ist in „Für dich“ EIN Eintrag „M<n> starten?“ mit Ziel, Paketzahl und Kosten. Ein Klick gibt Meilenstein
(grob) und Plan (fein) frei und startet ihn – andere Meilensteine spielen keine Rolle. Ohne Plan kein Eintrag; schrittweise im
Projektweg freigegeben, verschwindet er von selbst; eine Frage des Leads zum selben Feinplan wird nicht zusätzlich gestellt."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import os
from unittest import mock

from amw import aktionen, feinplanung, fuer_dich, kern, planansicht, planung
from tests import test_fuer_dich as tfd
from tests import test_projektweg_seite as pws
from tests.rundgang import OnlineRundgang, Rundgang

MENSCH = kern.ENTWICKLER


class Start(tfd.Grund):
    def setUp(self):
        super().setUp()
        pws.demo(self.con, self.pid, "fein")                  # M1 „Welt sichtbar“: Meilenstein frei, Plan mit 5 Paketen wartet
        self.m1 = self.bogen("Welt sichtbar")
        self.zusatz = planung.bogen_neu(self.con, self.pid, "TL", "Zusatz", ziel="Noch ein Ziel")   # Meilenstein noch nicht frei
        planung.schritt_setzen(self.con, self.pid, "TL", titel="Schritt", bogen_id=self.zusatz, agent="CC1")
        self.nr = self.con.execute("SELECT nr FROM bogen WHERE id = ?", (self.zusatz,)).fetchone()[0]

    def frei(self, bid):
        z = planansicht._zustaende(self.con, self.pid)
        return tuple(bool((z.get((bid, a)) or {}).get("an")) for a in ("grob", "plan"))

    def status(self, bid):
        return self.con.execute("SELECT status FROM bogen WHERE id = ?", (bid,)).fetchone()[0]

    def eintraege(self):
        return {e["titel"]: e for e in self.art("grob", "plan", "start")}

    def test_ein_eintrag_je_meilenstein(self):
        e = self.eintraege()
        self.assertEqual(sorted(e), ["Welt sichtbar", "Zusatz"])
        z = e["Zusatz"]
        self.assertEqual((z["art"], z["id"], z["was"], z["ziel"]), ("plan", f"M{self.nr}", "starten", {"sicht": "projektweg", "schritt": "fein", "nr": self.zusatz}))
        self.assertEqual({k: z["start"][k] for k in ("bogen", "nr", "ziel", "pakete")}, {"bogen": self.zusatz, "nr": self.nr, "ziel": "Noch ein Ziel", "pakete": 1})
        self.assertEqual(e["Welt sichtbar"]["start"]["pakete"], 5)
        self.assertIn("usd", z["start"])                                        # Kosten wie in Planung › Meilensteine (ohne Messung: None)

    def test_ein_klick_gibt_frei_und_startet(self):
        self.assertEqual(self.frei(self.zusatz), (False, False))
        r = aktionen.ausfuehren(self.con, self.pid, "/api/meilenstein/ms-starten", {"bogen": self.zusatz}, kanal="seite")
        self.assertTrue(r["frei"])
        self.assertIn("startklar", r["gestartet"])
        self.assertEqual((self.frei(self.zusatz), self.status(self.zusatz)), ((True, True), "aktiv"))
        self.assertNotIn("Zusatz", self.eintraege())

    def test_anderer_meilenstein_hindert_nicht(self):
        with self.assertRaises(kern.AmwFehler):                                 # „Jetzt starten“ im Projektweg wartet auf alle …
            planansicht.jetzt_starten(self.con, self.pid, MENSCH)
        feinplanung.meilenstein_starten(self.con, self.pid, MENSCH, self.m1["id"])   # … der eine Klick nicht
        self.assertEqual((self.status(self.m1["id"]), self.status(self.zusatz), self.frei(self.zusatz)), ("aktiv", "geplant", (False, False)))
        self.assertEqual(sorted(self.eintraege()), ["Zusatz"])

    def test_plan_schon_frei_nur_starten(self):
        planansicht.freigeben(self.con, self.pid, MENSCH, self.zusatz, "grob")
        planansicht.freigeben(self.con, self.pid, MENSCH, self.zusatz, "plan")
        self.assertNotIn("Zusatz", self.eintraege())                            # beides frei: wie bisher „Jetzt starten“ im Projektweg
        feinplanung.meilenstein_starten(self.con, self.pid, MENSCH, self.zusatz)
        self.assertEqual(self.status(self.zusatz), "aktiv")

    def test_ohne_plan_kein_eintrag(self):
        planung.bogen_neu(self.con, self.pid, "TL", "Leer")
        self.assertNotIn("Leer", self.eintraege())
        b = self.con.execute("SELECT id FROM bogen WHERE titel = 'Leer'").fetchone()[0]
        with self.assertRaises(kern.AmwFehler):
            feinplanung.meilenstein_starten(self.con, self.pid, MENSCH, b)
        self.assertEqual(self.frei(b), (False, False))                          # nichts halb freigegeben

    def test_schrittweise_im_projektweg_verschwindet_er(self):
        planansicht.freigeben(self.con, self.pid, MENSCH, self.zusatz, "grob")
        self.assertEqual(self.eintraege()["Zusatz"]["was"], "starten")          # weiter EIN Eintrag, kein zweiter Schritt
        feinplanung.plan_starten(self.con, self.pid, MENSCH, self.zusatz)
        self.assertNotIn("Zusatz", self.eintraege())

    def test_zurueck_mit_grund_ist_der_lead_dran(self):
        aktionen.ausfuehren(self.con, self.pid, "/api/meilenstein/zurueck", {"bogen": self.zusatz, "art": "plan", "notiz": "kleiner"}, kanal="seite")
        self.assertNotIn("Zusatz", self.eintraege())

    def test_plan_in_ueberarbeitung_grau(self):
        with mock.patch.object(feinplanung, "laeuft", side_effect=lambda con, pid, b: {"fassung": 2} if b == [self.zusatz] else None):
            d = fuer_dich.sammeln(self.con, self.pid)
        self.assertEqual([e["titel"] for e in d["ueberarbeitet"]], ["Zusatz"])
        self.assertNotIn("Zusatz", [e["titel"] for e in d["eintraege"]])

    def test_co_und_lead_geben_den_meilenstein_frei(self):
        self.regel(grobplan_freigabe="co+lead", co_entwickler="CC1")
        self.assertEqual(sorted(self.eintraege()), ["Welt sichtbar"])           # Zusatz: erst Co und Lead, dann steht er hier

    def test_feinplan_frage_nicht_doppelt(self):
        frage = lambda nr: kern.frage_neu(self.con, self.pid, "TL", "entwickler", f"Feinplan M{nr}: so freigeben?", [("A", "ja"), ("B", "nein")],
                                          "A", "weil", geprueft="keine Treffer")
        with self.assertRaises(kern.AmwFehler) as f:
            frage(self.nr)
        self.assertIn("steht schon in Für dich", str(f.exception))
        self.assertIn(f"amw empfehlen M{self.nr} --text", str(f.exception))           # der Befehl, wie er wirklich heißt
        self.assertTrue(fuer_dich.meilenstein_steht(self.con, self.pid, self.nr))
        feinplanung.meilenstein_starten(self.con, self.pid, MENSCH, self.zusatz)
        self.assertFalse(fuer_dich.meilenstein_steht(self.con, self.pid, self.nr))
        self.assertTrue(frage(self.nr))                                          # nicht mehr in „Für dich“: die Frage geht
        kern.frage_neu(self.con, self.pid, "AMW", "tl", f"Feinplan M{self.m1['nr']}: welche Reihenfolge?", [("A", "so")], "A", "weil", pruefen=False)


def delta(test, n):
    """A2353 Punkt 7: ein Plan-Delta zu „Speichern und Laden“ mit n neuen Paketen (neue Fassung des Planers nach pws.wartende_aenderung)."""
    from amw import planer, planer_delta
    t = pws.wartende_aenderung(test.con, test.pid)
    plan = {"meilensteine": [{"schluessel": "M9", "titel": "Drei Speicherplätze", "endet_mit": "vorfuehrung"}],
            "pakete": [{"schluessel": f"P{i}", "meilenstein": "M9", "titel": f"Speicherplatz {i}", "auftrag": "Einen Platz anbieten.",
                        "groesse": "S", "art": "mechanisch", "ausfuehrung": "p", "fertig_quelle": "commit",
                        "abnahme_befehl": "python -m unittest tests.test_platz", "bereiche": f"scripts/platz{i}.gd"} for i in range(1, n + 1)]}
    planer.entwurf_eintragen(test.con, test.pid, t[2], 3, plan, modell="sonnet", usd=0.05, delta=planer_delta.kontext(test.con, test.pid, t[2]))
    return t


class Delta(tfd.Grund):
    """Punkt 7 (Marcel 01.12.: „TH156 ist doch frei, wieso noch mal freigeben?“): das Delta sagt, was es startet."""

    def test_delta_traegt_die_neuen_pakete(self):
        t = delta(self, 4)
        e, = self.art("aenderung")
        self.assertEqual((e["id"], e["titel"], e["delta"]["thema"], e["delta"]["name"]), (f"TH{t[2]}", "Speichern und Laden", t[2], "Speichern und Laden"))
        self.assertEqual(e["delta"]["neu"], [f"Speicherplatz {i}" for i in range(1, 5)])
        self.assertEqual((e["delta"]["aendern"], e["delta"]["verwerfen"], e["delta"]["nacharbeit"]), ([], [], []))

    def test_nacharbeit_mit_paket_und_grund(self):
        x = {"thema": 5, "name": "Stil", "karten": [{"titel": "Neu"}], "aendern": [{"aufgabe": 7, "alt": "Alt", "titel": "Neu 7"}],
             "verwerfen": [{"aufgabe": 8, "alt": None}], "nacharbeit": [{"aufgabe": 9, "alt": "Knöpfe", "grund": "neue Farben"}]}
        self.assertEqual(fuer_dich._delta_werte(x), {"thema": 5, "name": "Stil", "neu": ["Neu"], "aendern": ["Alt"], "verwerfen": ["A8"],
                                                     "nacharbeit": [{"aufgabe": 9, "titel": "Knöpfe", "grund": "neue Farben"}]})


DELTA = "document.querySelector('#fuer-dich .fd-delta-zeile')"


class DeltaSeite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")              # die Demo legt Themen mit Pfleger CC1 an
        self.t = delta(self, 4)

    def test_titel_sagt_was_startet_paketnamen_auf_klick(self):
        self.oeffnen("fuerdich", DELTA)
        th = f"TH{self.t[2]}"
        self.assertIn(f"4 neue Pakete aus {th} (Speichern und Laden) – starten?", self.tab.js(DELTA + ".innerText"))
        self.assertNotIn("Änderungen freigeben", self.tab.js("document.getElementById('fuer-dich').textContent"))   # Überschriften per CSS groß
        self.assertEqual(self.tab.js(DELTA + ".querySelector('.fd-delta-mehr').hidden"), True)
        self.tab.js(DELTA + ".click()")
        mehr = self.tab.js(DELTA + ".querySelector('.fd-delta-mehr').innerText")
        for teil in ("Neue Pakete", "Speicherplatz 1", "Speicherplatz 4", "Im Projektweg ansehen"):
            self.assertIn(teil, mehr)
        self.tab.js(DELTA + ".dataset.alt = '1'; void zeige('fuerdich', true)")                       # stiller Neubau wie im Takt
        self.warten(DELTA + " && !" + DELTA + ".dataset.alt")
        self.assertEqual(self.tab.js(DELTA + ".querySelector('.fd-delta-mehr').hidden"), False)        # TH156 Regel 10: bleibt offen
        self.tab.js(DELTA + ".querySelector('.fd-delta-mehr a').click()")
        self.warten("zustand.sicht === 'projektweg'")

    def test_bilder(self):
        if not os.environ.get("AMW_RUNDGANG_BILDER"):
            self.skipTest("Bilder nur mit AMW_RUNDGANG_BILDER")
        self.ueberall("start", "a2353-delta", bereit=DELTA + " && !document.getElementById('ladeanzeige')")


def lage(test):
    kern.agent_neu(test.con, test.pid, "CC1")
    b = planung.bogen_neu(test.con, test.pid, "TL", "Anmelden", ziel="Man kann sich anmelden", abnahme="Vorführung")
    for titel in ("Anmeldung bauen", "Anmeldung testen"):
        planung.schritt_setzen(test.con, test.pid, "TL", titel=titel, bogen_id=b, agent="CC1")
    return b, "M" + str(test.con.execute("SELECT nr FROM bogen WHERE id = ?", (b,)).fetchone()[0])


ZEILE = "document.querySelector('#fuer-dich .ms-start-zeile[data-id=\"{id}\"]')"


class Seite(Rundgang):
    def daten(self):
        self.b, self.m = lage(self)

    def test_eine_zeile_mit_werten_und_knopf(self):
        self.oeffnen("fuerdich", ZEILE.format(id=self.m))
        text = self.tab.js(ZEILE.format(id=self.m) + ".textContent")       # Knöpfe stehen per CSS in Großbuchstaben (innerText)
        for teil in (f"{self.m} starten?", "Anmelden", "Ziel: Man kann sich anmelden", "2 Pakete", "Starten", "Zurück mit Grund"):
            self.assertIn(teil, text)
        self.assertEqual(self.tab.js("document.querySelectorAll('#fuer-dich .fd-gruppe[data-art=grob]').length"), 0)
        self.tab.js(f"[...{ZEILE.format(id=self.m)}.querySelectorAll('button')].find(b => b.textContent === 'Starten').click()")
        self.warten(f"!{ZEILE.format(id=self.m)}")
        self.assertEqual(self.con.execute("SELECT status FROM bogen WHERE id = ?", (self.b,)).fetchone()[0], "aktiv")

    def test_handy_text_volle_breite(self):
        self.groesse("handy")                                                      # L4952: ohne Umbruch stand der Text einen Buchstaben breit
        self.oeffnen("fuerdich", ZEILE.format(id=self.m))
        breite = self.tab.js(ZEILE.format(id=self.m) + ".querySelector('.ue-text').getBoundingClientRect().width")
        self.assertGreater(breite, 200)

    def test_zeile_oeffnet_den_plan(self):
        self.oeffnen("fuerdich", ZEILE.format(id=self.m))
        self.tab.js(ZEILE.format(id=self.m) + ".querySelector('.ue-text').click()")
        self.warten(f"zustand.sicht === 'projektweg' && zustand.pwMs === {self.b}")

    def test_bilder(self):
        if not os.environ.get("AMW_RUNDGANG_BILDER"):
            self.skipTest("Bilder nur mit AMW_RUNDGANG_BILDER")
        self.ueberall("start", "a2353-fuer-dich", bereit=ZEILE.format(id=self.m) + " && !document.getElementById('ladeanzeige')")


class Online(OnlineRundgang):
    def daten(self):
        self.b, self.m = lage(self)

    def test_online_ohne_knopf(self):
        self.oeffnen("fuerdich", ZEILE.format(id=self.m))
        self.assertEqual(self.tab.js(ZEILE.format(id=self.m) + ".querySelectorAll('button').length"), 0)
        self.assertIn("starten am PC", self.tab.js(ZEILE.format(id=self.m) + ".innerText"))
