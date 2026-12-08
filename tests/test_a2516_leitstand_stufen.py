"""A2516 (TH188 Abschnitt 8, Kleinprobe F5533 A): Der Leitstand zeigt je Paket den Stufen-Chip aus paketstufe (A2514) –
programmiert → testet → Durchsicht → live ✓ / zurückgerollt (rot, Grund im Tooltip) – und eine Zeile Nacht-Volltest aus
nachtzeile (A2515) an der Stelle der Bündel-Kette: grün / rot: A… zurückgenommen / rot: Suche läuft / rot: an den Lead gemeldet
(F5533 Befund 1: ohne Fehlerweg sucht niemand). Weg: Bündel-Kette, „Bündel wartet“ im Herzschlag, „wartet auf Bündel“, „Test als n.“."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest

from amw import db, kern, leitstand_amw, nachtlauf
from tests.rundgang import Rundgang
from tests.test_leitstand_amw_karte import FERTIG, ereignis
from tests.test_leitstand_daten import Grund


def nacht(con, pid, rc, zeit="2026-12-08T01:03:03Z", rot=()):
    return ereignis(con, pid, nachtlauf.ART, zeit=zeit, datum=zeit[:10], sha="a" * 40, lauf=6768, rc=rc,
                    rot=[{"modul": m, "zeile": "x"} for m in rot])


def fehlerweg(con, pid, zurueck, zeit="2026-12-08T02:00:00Z", quelle="nacht", grund="Nacht-Volltest rot (test_umfrage)"):
    return ereignis(con, pid, "fehlerweg", zeit=zeit, quelle=quelle, version="1.242.9", grund=grund,
                    commits={str(n): [] for n in zurueck or [99]}, zurueck=list(zurueck))


def pruefung(con, pid, aid, ergebnis, zeit=None):
    with db.schreiben(con):
        db.einfuegen(con, "pruefung", projekt_id=pid, aufgabe_id=aid, zweig=f"a{aid}", sha="b" * 40, bauer="CC1", pruefer="TL",
                     ergebnis=ergebnis, angefragt_utc=zeit or db.jetzt())


class Nacht(Grund):
    def zeile(self):
        n = leitstand_amw.nacht(self.con, self.pid)
        assert n is not None
        return n

    def test_ohne_nachtlauf_keine_zeile(self):
        self.assertIsNone(leitstand_amw.karte(self.con, self.pid)["nacht"])

    def test_gruen(self):
        nacht(self.con, self.pid, 0)
        n = self.zeile()
        self.assertEqual((n["zustand"], n["text"], n["pakete"]), ("gruen", "grün", []))

    def test_rot_ohne_fehlerweg_ist_an_den_lead_gemeldet(self):
        nacht(self.con, self.pid, 1, rot=("test_umfrage", "test_gerade_seite"))
        n = self.zeile()
        self.assertEqual(n["zustand"], "gemeldet")
        self.assertEqual(n["module"], ["test_umfrage", "test_gerade_seite"])

    def test_rot_mit_ruecknahme(self):
        nacht(self.con, self.pid, 1)
        fehlerweg(self.con, self.pid, [2673])
        n = self.zeile()
        self.assertEqual((n["zustand"], n["text"], n["pakete"]), ("zurueck", "rot: A2673 zurückgenommen", [2673]))

    def test_rot_suche_offen(self):
        nacht(self.con, self.pid, 1)
        fehlerweg(self.con, self.pid, [])
        self.assertEqual(self.zeile()["zustand"], "suche")

    def test_alter_fehlerweg_und_andere_quelle_zaehlen_nicht(self):
        fehlerweg(self.con, self.pid, [11], zeit="2026-12-07T02:00:00Z")      # vor dem Nachtlauf
        nacht(self.con, self.pid, 1)
        fehlerweg(self.con, self.pid, [12], quelle="live")                     # Gesundheits-Check, nicht die Nacht
        self.assertEqual(self.zeile()["zustand"], "gemeldet")

    def test_herzschlag_ohne_buendel_wartet(self):
        ereignis(self.con, self.pid, "buendel_wartet", bereit=1, n=2, neu=11)
        arten = [z["art"] for z in leitstand_amw.karte(self.con, self.pid)["herzschlag"]]
        self.assertFalse([a for a in arten if a.startswith("wartet")], arten)


class Stufen(Grund):
    def neu(self, titel, status="wartet"):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, "CC1", "Bauen.")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = ? WHERE id = ?", (status, aid))
        return aid

    def stufe(self, aid):
        return (leitstand_amw.karte(self.con, self.pid)["team"]["pakete"][f"A{aid}"]["stufe"] or {}).get("stufe")

    def test_je_stufe(self):
        prog = self.neu("programmiert", "laeuft")
        nie = self.neu("noch nicht dran")
        test = self.neu("testet")
        with db.schreiben(self.con):
            db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", aufgabe_id=test, beschreibung="Kurztest", status="angemeldet",
                         angemeldet_utc=db.jetzt())
        durch = self.neu("Durchsicht")
        pruefung(self.con, self.pid, durch, "offen")
        live = self.neu("live")
        pruefung(self.con, self.pid, live, "gruen")
        weg = self.neu("zurückgerollt")
        pruefung(self.con, self.pid, weg, "gruen", zeit="2026-12-07T20:00:00Z")
        fehlerweg(self.con, self.pid, [weg])
        self.assertEqual([self.stufe(a) for a in (prog, nie, test, durch, live, weg)],
                         ["programmiert", None, "testet", "durchsicht", "live", "zurueckgerollt"])
        st = leitstand_amw.karte(self.con, self.pid)["team"]["pakete"][f"A{weg}"]["stufe"]
        self.assertEqual((st["farbe"], st["grund"]), ("rot", "Nacht-Volltest rot (test_umfrage)"))

    def test_neu_gebaut_nach_ruecknahme(self):
        aid = self.neu("wieder dran")
        fehlerweg(self.con, self.pid, [aid], zeit="2026-12-08T02:00:00Z")
        self.assertEqual(self.stufe(aid), "zurueckgerollt")
        pruefung(self.con, self.pid, aid, "offen", zeit="2026-12-08T09:00:00Z")      # neue Prüfung nach der Rücknahme
        self.assertEqual(self.stufe(aid), "durchsicht")


class Seite(Rundgang):
    def daten(self):
        nacht(self.con, self.pid, 1)
        fehlerweg(self.con, self.pid, [2673])

    def test_nachtzeile_statt_kette(self):
        for g, sp in (("pc", "de"), ("handy", "en")):
            self.groesse(g)
            self.oeffnen("start", FERTIG)
            if sp == "en":
                self.tab.js("sprache = 'en'; true")
            z = self.tab.js("(n => [n.className, n.querySelector('.w').textContent])(lsNacht(zustand.lsAmw.a.nacht))")
            self.assertEqual(z, ["ls-nacht rot", "rot: A2673 zurückgenommen" if sp == "de" else "red: A2673 rolled back"], g)
            self.assertTrue(self.tab.js("!!document.querySelector('.ls-amw .ls-nacht.rot')"), g)
            self.assertFalse(self.tab.js("!!document.querySelector('.ls-amw .ls-kette')"), g)
            self.tab.js("sprache = 'de'; true")
        werte = {z: self.tab.js(f"lsNacht({json.dumps({'zustand': z, 'pakete': [5]})}).querySelector('.w').textContent")
                 for z in ("gruen", "suche", "gemeldet")}
        self.assertEqual(werte, {"gruen": "grün", "suche": "rot: Suche läuft", "gemeldet": "rot: an den Lead gemeldet"})
        self.assertIsNone(self.tab.js("lsNacht(null)"))

    def test_stufen_chip_statt_test_als(self):
        self.groesse("pc")
        self.oeffnen("start", FERTIG)
        l = {"amw": {"team": {"laeufe": [{"id": 1, "agent": "CC1", "aufgabe": 7, "status": "laeuft", "gesamt": False}],
                              "pakete": {"A7": {"stufe": {"stufe": "testet", "farbe": "blau", "grund": None}, "titel": "Sieben"},
                                         "A8": {"stufe": {"stufe": "zurueckgerollt", "farbe": "rot", "grund": "Nacht rot"}, "titel": "Acht"}}},
                     "saetze": {}},
             "als_naechstes": [{"pakete": [{"nummer": "A8", "titel": "Acht", "wer": "CC1"}, {"nummer": "A9", "titel": "Neun", "wer": "CC2"}]}],
             "heute": {"fertig": []}}
        r = self.tab.js(f"[...lsPakete({json.dumps(l)}, []).querySelectorAll('.ls-pk')].map(z => [z.dataset.nr, z.querySelector('.r').textContent,"
                        " z.querySelector('.ls-stufe')?.title ?? null])")
        self.assertEqual(r, [["A7", "testet", ""], ["A8", "zurückgerollt", "Nacht rot"], ["A9", "wartet auf CC2", None]])
        self.assertNotIn("Test als", self.tab.js("document.querySelector('#inhalt').innerText"))


if __name__ == "__main__":
    unittest.main()
