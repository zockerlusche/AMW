"""A2568 (TH180 Teil 3, Mockup D2813): Haltepunkte in der Oberfläche und ihre Wirkung im Dienst.

- Ablauf-Ansicht: am Chip ＋ (Tooltip „nach diesem Paket“) → Stopp oder Prüfpunkt danach; der Haltepunkt steht unter dem Chip mit ✕
  zum Entfernen; ist er erreicht (alles davor fertig), steht dort „Weiter“. Keine Wortprosa.
- Aktionen der Seite (nur am PC, wie die Reihenfolge): /api/ablauf/haltepunkt-setzen | -entfernen | -weiter – die Regeln aus
  haltepunkte.py (A2560/A2561) gelten; ein Regelverstoß kommt als Fehler zurück.
- /api/ablauf liefert die Haltepunkte, die noch etwas halten (aktiv, erreicht, rot) mit Stelle und Zustand.
- Wirkung (Lead aus A2561): haltepunkte.wirken lief bei niemandem – jetzt je Runde und Projekt in verteilen.runde (der Dienst ruft
  sie schon je Runde auf; dienst.py bleibt unberührt), Volltest im eigenen Faden mit dem Pfad der Datenbank."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest
from unittest import mock

from amw import ablauf_api, aktionen, db, haltepunkte, kern, planung, verteilen
from tests.rundgang import Rundgang
from tests.test_zeitplan import JETZT, Grund

SETZEN, WEG, WEITER = "/api/ablauf/haltepunkt-setzen", "/api/ablauf/haltepunkt-entfernen", "/api/ablauf/haltepunkt-weiter"


class Daten(Grund):
    def setUp(self):
        super().setUp()
        k = mock.patch("amw.betrieb._kerne_rechnung", return_value=({"frei_kerne": 6}, 16, 0.1))
        k.start()
        self.addCleanup(k.stop)
        self.a = self.paket("erstes", "CC1")
        self.b = self.paket("zweites", "CC2", nach=[self.a])
        self.c = self.paket("drittes", "CC1", nach=[self.b])

    def tun(self, weg, daten, kanal="seite"):
        return aktionen.ausfuehren(self.con, self.pid, weg, dict(daten), kanal)

    def hp(self):
        return ablauf_api.ansicht(self.con, self.pid, jetzt=JETZT)["haltepunkte"]

    def fertig(self, aid):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = 'fertig', fertig_utc = ?, beleg = 'x' WHERE id = ?", (db.jetzt(), aid))

    def test_am_chip_setzen_und_mit_x_entfernen(self):
        r = self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "stopp"})
        (h,) = self.hp()
        self.assertEqual((h["id"], h["art"], h["stelle"], h["zustand"]), (r["id"], "stopp", ["paket", self.a], "aktiv"))
        self.assertIn(self.b, verteilen.haltepunkt_gruende(self.con, self.pid))          # wirkt: B wartet
        self.tun(WEG, {"id": r["id"]})
        self.assertEqual(self.hp(), [])
        self.assertEqual(verteilen.haltepunkt_gruende(self.con, self.pid), {})

    def test_regeln_kommen_als_fehler(self):
        self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "pruefpunkt"})
        with self.assertRaises(aktionen.Ungueltig):
            self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "pruefpunkt"})        # jede Art einmal je Stelle
        with self.assertRaises(aktionen.Ungueltig):
            self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "quatsch"})
        with self.assertRaises(aktionen.Ungueltig):
            self.tun(WEG, {"id": 999999})

    def test_erreicht_dann_weiter(self):
        r = self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "stopp"})
        self.fertig(self.a)
        (h,) = self.hp()
        self.assertEqual(h["zustand"], "erreicht")
        self.tun(WEITER, {"id": r["id"]})
        self.assertEqual(self.hp(), [])                                                # gelaufen: hält nichts mehr
        with self.assertRaises(aktionen.Ungueltig):
            self.tun(WEG, {"id": r["id"]})                                             # weg ist er schon

    def test_nur_am_pc(self):
        with self.assertRaises(aktionen.Ungueltig):
            self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "stopp"}, kanal="netz")

    def test_wirken_je_runde_in_verteilen(self):
        """Ein erreichter Backup-Haltepunkt sichert in der nächsten Runde und hebt sich bei grün selbst auf."""
        r = self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "backup"})
        self.fertig(self.a)
        with mock.patch.object(haltepunkte, "_sichern", return_value="F:/x/sicherung.db") as s:
            aus = verteilen.runde(self.con)
        s.assert_called_once()
        self.assertTrue(any("Backup grün" in x for x in aus), aus)
        e = [x for x in haltepunkte.haltepunkte(haltepunkte.lesen(self.con, self.pid)) if x["id"] == r["id"]][0]
        self.assertTrue(e["weiter"])

    def test_volltest_mit_pfad_der_datenbank(self):
        self.tun(SETZEN, {"nach": {"paket": self.a}, "art": "volltest"})
        self.fertig(self.a)
        with mock.patch.object(haltepunkte, "_volltest_starten", return_value="gestartet") as v:
            verteilen.runde(self.con)
        v.assert_called_once()
        self.assertTrue(v.call_args.args[3] or v.call_args.kwargs.get("pfad"))          # im Faden, mit Pfad

    def test_ohne_haltepunkte_rechnet_wirken_nichts(self):
        with mock.patch.object(haltepunkte, "wirken") as w:
            verteilen.runde(self.con)
        w.assert_not_called()


class FuerAlle(unittest.TestCase):
    """Für alle zwischen Zeilen: die Stelle über das letzte Paket der Zeile ({"zeile": "A<aid>"}) – die Zeilennummern im Weg werden
    jede Runde neu gezählt; eine Zahl wanderte mit (ein Stopp „hinter Zeile 2“ stand nach Zeile 1 fertig hinter der früheren Zeile 3)."""
    PLAN = [{"zeile": 1, "pakete": [10, 11]}, {"zeile": 2, "pakete": [20, 21]}, {"zeile": 3, "pakete": [30]}]

    def setUp(self):
        from tests.test_haltepunkte import db as leer
        self.con = leer()

    def ev(self):
        return haltepunkte.lesen(self.con, 1)

    def test_haelt_alles_hinter_der_zeile_des_pakets(self):
        haltepunkte.setzen(self.con, 1, self.PLAN, {"zeile": "A20"}, "stopp", "mensch")
        self.assertEqual(sorted(haltepunkte.wartegruende(self.PLAN, self.ev())), [30])     # hinter der ganzen Zeile 2, nicht hinter A20

    def test_bleibt_an_seiner_stelle_wenn_zeilen_aufruecken(self):
        haltepunkte.setzen(self.con, 1, self.PLAN, {"zeile": "A20"}, "stopp", "mensch")
        neu = [{"zeile": 0, "pakete": [20, 21]}, {"zeile": 1, "pakete": [30]}, {"zeile": 2, "pakete": [40]}]   # Zeile 1 fertig, neu gezählt
        self.assertEqual(sorted(haltepunkte.wartegruende(neu, self.ev(), fertig={10, 11})), [30, 40])
        (h,) = haltepunkte.zustaende(neu, self.ev(), fertig={10, 11})
        self.assertEqual(h["zustand"], haltepunkte.AKTIV)

    def test_paket_fertig_haelt_vorne(self):
        haltepunkte.setzen(self.con, 1, self.PLAN, {"zeile": "A20"}, "stopp", "mensch")
        neu = [{"zeile": "gelaufen", "pakete": []}, {"zeile": 1, "pakete": [30]}]
        weg = [{"zeile": "A20", "pakete": []}] + neu                   # so stellt verteilen.haltepunkt_weg ihn vorne hin
        self.assertEqual(sorted(haltepunkte.wartegruende(weg, self.ev(), fertig={10, 11, 20, 21})), [30])

    def test_regel_2_mit_paket_stelle(self):
        chip = haltepunkte.setzen(self.con, 1, self.PLAN, {"paket": 21}, "stopp", "mensch")["id"]
        r = haltepunkte.setzen(self.con, 1, self.PLAN, {"zeile": "A20"}, "stopp", "mensch")
        self.assertEqual(r["entfernt"], [chip])                         # derselbe Stopp am letzten Chip der Zeile fliegt raus

    def test_weg_kennt_die_stelle(self):
        from amw import verteilen as v
        with mock.patch("amw.zeitplan.berechnen", return_value={"pakete": [
                {"aid": 20, "zustand": "laeuft", "start_utc": "2026-12-07T10:00:00Z"},
                {"aid": 30, "zustand": "wartet", "start_utc": "2026-12-07T11:00:00Z"}]}):
            haltepunkte.setzen(self.con, 1, self.PLAN, {"zeile": "A20"}, "stopp", "mensch")
            weg = v.haltepunkt_weg(self.con, 1)
        self.assertEqual([z["pakete"] for z in weg], [[20], [30]])      # A20 steht im Weg: nichts vorne
        self.assertEqual(sorted(haltepunkte.wartegruende(weg, self.ev())), [30])


class Seite(Rundgang):
    def daten(self):
        for k in ("TL", "CC1", "CC2"):
            if not self.con.execute("SELECT 1 FROM agent WHERE projekt_id = ? AND kennung = ?", (self.pid, k)).fetchone():
                kern.agent_neu(self.con, self.pid, k, rolle="lead" if k == "TL" else None)
        self.a = planung.schritt_setzen(self.con, self.pid, "TL", titel="erstes", groesse="S", art="mechanisch", agent="CC1")
        self.b = planung.schritt_setzen(self.con, self.pid, "TL", titel="zweites", groesse="S", art="mechanisch", agent="CC2", nach=[self.a])

    def chip(self, aid):
        return f"document.querySelector('main:not([aria-hidden]) .alf-chip[data-aid=\"{aid}\"]')"

    def test_plus_stopp_x_und_weiter(self):
        self.groesse("pc")
        self.oeffnen("ablauf", self.chip(self.a))
        plus = f"document.querySelector('main:not([aria-hidden]) .alf-stapel[data-aid=\"{self.a}\"] .alf-plus')"
        self.assertEqual(self.tab.js(f"{plus}.title"), "nach diesem Paket")
        self.tab.js(f"{plus}.click(); true")
        self.warten("document.querySelector('.alf-menue')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.alf-menue [data-art]')].map(x => x.dataset.art)"), ["stopp", "pruefpunkt"])
        self.tab.js("document.querySelector('.alf-menue [data-art=stopp]').click(); true")
        hp = f"document.querySelector('main:not([aria-hidden]) .alf-stapel[data-aid=\"{self.a}\"] .alf-hp')"
        self.warten(hp, 15)
        self.assertIn("Stopp", self.tab.js(f"{hp}.textContent"))
        self.assertTrue(self.tab.js(f"!!{hp}.querySelector('.alf-hp-x')"))
        self.assertFalse(self.tab.js(f"!!{hp}.querySelector('.alf-hp-weiter')"))       # noch nicht erreicht
        (h,) = [x for x in haltepunkte.haltepunkte(haltepunkte.lesen(self.con, self.pid))]
        self.assertEqual((h["art"], h["stelle"]), ("stopp", ("paket", self.a)))
        self.tab.js(f"{hp}.querySelector('.alf-hp-x').click(); true")
        self.warten(f"!{hp}", 15)
        self.assertTrue(haltepunkte.haltepunkte(haltepunkte.lesen(self.con, self.pid))[0]["entfernt"])
        # erreicht: Weiter
        with db.schreiben(self.con):
            haltepunkte.setzen(self.con, self.pid, verteilen.haltepunkt_weg(self.con, self.pid), {"paket": self.a}, "stopp", kern.ENTWICKLER)
            self.con.execute("UPDATE aufgabe SET status = 'fertig', fertig_utc = ?, beleg = 'x' WHERE id = ?", (db.jetzt(), self.a))
        self.oeffnen("ablauf", "document.querySelector('main:not([aria-hidden]) .alf-hp-weiter')")
        self.tab.js("document.querySelector('main:not([aria-hidden]) .alf-hp-weiter').click(); true")
        self.warten("!document.querySelector('main:not([aria-hidden]) .alf-hp')", 15)
        self.assertTrue(haltepunkte.haltepunkte(haltepunkte.lesen(self.con, self.pid))[-1]["weiter"])

    def test_fuer_alle_zwischen_zeilen(self):
        self.groesse("pc")
        self.oeffnen("ablauf", self.chip(self.b))
        luecke = f"document.querySelector('main:not([aria-hidden]) .alf-luecke[data-nach=\"{self.a}\"]')"
        self.assertEqual(self.tab.js(f"{luecke}.title"), "für alle")
        self.tab.js(f"{luecke}.click(); true")
        self.warten("document.querySelector('.alf-menue')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('.alf-menue [data-art]')].map(x => x.dataset.art)"),
                         ["pruefpunkt", "backup", "volltest", "pause", "stopp"])
        self.tab.js("document.querySelector('.alf-menue [data-art=pruefpunkt]').click(); true")
        halt = f"document.querySelector('main:not([aria-hidden]) .alf-halt[data-nach=\"{self.a}\"]')"
        self.warten(halt, 15)
        self.assertIn("Prüfpunkt", self.tab.js(f"{halt}.textContent"))
        (h,) = haltepunkte.haltepunkte(haltepunkte.lesen(self.con, self.pid))
        self.assertEqual((h["art"], h["stelle"]), ("pruefpunkt", ("zeile", f"A{self.a}")))
        # Pause braucht ein Ende: im Menü mit Uhrzeit
        self.tab.js(f"{halt}.querySelector('.alf-plus').click(); true")
        self.warten("document.querySelector('.alf-menue [data-art=pause]')")
        self.tab.js("document.querySelector('.alf-menue [data-art=pause]').click(); true")
        self.warten("document.querySelector('.alf-menue input[type=time]')")
        self.tab.js("(i => { i.value = '23:30'; i.closest('.alf-menue').querySelector('.alf-bis-ok').click(); })"
                    "(document.querySelector('.alf-menue input[type=time]')); true")
        self.warten(f"{halt} && {halt}.textContent.includes('Pause')", 15)
        p = [x for x in haltepunkte.haltepunkte(haltepunkte.lesen(self.con, self.pid)) if x["art"] == "pause"][0]
        self.assertEqual(p["bis"], "23:30")

    def test_texte_deutsch_englisch(self):
        import os
        wb = os.path.join(os.path.dirname(ablauf_api.__file__), "workbench")
        with open(os.path.join(wb, "skript", "20-ablauf.js"), encoding="utf-8") as f:
            s = f.read()
        schluessel = set(__import__("re").findall(r't\("(alf_hp_[a-z_]*[a-z])"', s))
        self.assertTrue(schluessel)
        for sprache in ("de", "en"):
            with open(os.path.join(wb, "texte", f"{sprache}.json"), encoding="utf-8") as f:
                d = json.load(f)
            for k in schluessel:
                self.assertIn(k, d, (sprache, k))


if __name__ == "__main__":
    unittest.main()
