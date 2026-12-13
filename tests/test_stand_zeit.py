"""A2158 (Umbau 7, D1834 §6–8): Zeitabhängiges je Ansicht. start/leitstand/leitstand_system bleiben im Minutentakt; ihre teuren
Teile merkt stand.teil() über die Minute hinweg – „fest“ (nur Datenbank), „viertel“ (Uhr-Schwellen in Stunden), „tag“ (heute/Woche).
Schalter „stand_zeit“ aus = Minutentakt für alle Teile, „stand“ aus = alter Weg.

- hart an festem Bestand: neue Minute → die Ansicht rechnet, die teuren Teile nicht; neue Viertelstunde → nur „viertel“; neuer Tag →
  auch „tag“; „fest“ erst mit einer Änderung der Datenbank
- gleich wie frisch: je Ansicht nach jeder Art von Änderung und mit verstellter Uhr derselbe Inhalt wie die frische Rechnung (§8)
- teil() außerhalb einer Rechnung des Stands rechnet immer; die Antwort ist eine eigene Kopie"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import unittest
from unittest import mock

from amw import abgleich, arbeitsliste, einstellungen, kern, leitstand_kosten, leitstand_protokoll, planung, stand, workbench
from tests import test_stand_abgleich
from tests.test_stand import Grund
from tests.uhr import Uhr

ANSICHTEN = ("start", "leitstand", "leitstand_system")
FRISCH = {"start": workbench.daten_start, "leitstand": workbench.daten_leitstand, "leitstand_system": workbench.daten_leitstand_system}
TEURE = {"arbeitsliste": (arbeitsliste, "liste", "fest"), "themen_fuer_dich": (workbench, "_themen_fuer_dich", "fest"),
         "stand_je_sicht": (workbench, "stand_je_sicht", "fest"), "protokoll": (leitstand_protokoll, "strom", "fest"),
         "fuer_dich": (workbench, "_fuer_dich", "viertel"), "startvorschlaege": (workbench, "_startvorschlaege", "viertel"),
         "prognose": (planung, "prognose", "viertel"), "kosten": (leitstand_kosten, "kosten", "tag")}


def schalter(**werte):
    echt = einstellungen.wert
    return mock.patch.object(einstellungen, "wert", side_effect=lambda k: werte[k] if k in werte else echt(k))


class Fall(Grund):
    def setUp(self):
        super().setUp()
        self.n = {}
        for name, (modul, attr, _) in list(TEURE.items()) + [("ansicht_start", (workbench, "_start_rechnen", "")),
                                                            ("ansicht_leitstand", (workbench, "daten_leitstand", "")),
                                                            ("ansicht_system", (workbench, "daten_leitstand_system", ""))]:
            echt = getattr(modul, attr)

            def zaehlen(*a, _echt=echt, _name=name, **k):
                self.n[_name] = self.n.get(_name, 0) + 1
                return _echt(*a, **k)
            p = mock.patch.object(modul, attr, zaehlen)
            p.start()
            self.addCleanup(p.stop)
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Kasse bauen", agent="CC1")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "laeuft")

    def alle_lesen(self):
        """Wie die Seite: jede Ansicht lesen; rechnet der Stand bei neuer Minute im Hintergrund, auf ihn warten und noch einmal lesen."""
        for ansicht in ANSICHTEN:
            stand.lesen(self.con, self.pid, ansicht)
        stand.hintergrund_warten()
        return {a: stand.lesen(self.con, self.pid, a) for a in ANSICHTEN}

    def teure(self):
        return {k: self.n.get(k, 0) for k in TEURE}

    def gerechnet(self, vorher, takte):
        """Die teuren Teile, die seit `vorher` neu gerechnet wurden, sollen genau die der Takte sein."""
        jetzt = self.teure()
        self.assertEqual(sorted(k for k in TEURE if jetzt[k] > vorher[k]), sorted(k for k, (_, _, t) in TEURE.items() if t in takte))


class Takte(Fall):
    def test_neue_minute_rechnet_die_ansicht_nicht_die_teuren_teile(self):
        self.alle_lesen()
        self.assertTrue(all(v >= 1 for v in self.teure().values()), self.teure())
        vorher, ansicht = self.teure(), self.n["ansicht_start"]
        with Uhr(61):
            d = self.alle_lesen()
        self.assertGreater(self.n["ansicht_start"], ansicht)                  # die Ansicht rechnet jede Minute …
        self.gerechnet(vorher, ())                                            # … ihre teuren Teile nicht
        self.assertEqual(d["start"]["agenten"][1]["liste_n"], 1)

    def test_neue_viertelstunde_und_neuer_tag(self):
        self.alle_lesen()
        vorher = self.teure()
        with Uhr(16 * 60):
            self.alle_lesen()
        self.gerechnet(vorher, ("viertel",))
        vorher = self.teure()
        with Uhr(86400 + 16 * 60):
            self.alle_lesen()
        self.gerechnet(vorher, ("viertel", "tag"))

    def test_aenderung_der_datenbank_rechnet_alles(self):
        self.alle_lesen()
        vorher = self.teure()
        kern.posten(self.con, self.pid, "CC1", "TL", "info", "Kasse halb fertig")
        self.alle_lesen()
        self.gerechnet(vorher, ("fest", "viertel", "tag"))

    def test_eigene_handlung_rechnet_alles(self):
        self.alle_lesen()
        vorher = self.teure()
        stand.handlung()
        self.alle_lesen()
        self.gerechnet(vorher, ("fest", "viertel", "tag"))

    def test_schalter_aus_minutentakt_fuer_alle_teile(self):
        with schalter(stand_zeit=False):
            self.alle_lesen()
            vorher = self.teure()
            with Uhr(61):
                self.alle_lesen()
        self.gerechnet(vorher, ("fest", "viertel", "tag"))
        self.assertEqual(stand._teile, {})


class GleichWieFrisch(Fall):
    def vergleichen(self, was, versatz=0):
        with Uhr(versatz):
            aus_stand = self.alle_lesen()
            for a in ANSICHTEN:
                frisch = FRISCH[a](self.con, self.pid)
                neu = {k: v for k, v in aus_stand[a].items() if k != "_stand"}
                neu, frisch = test_stand_abgleich.statistik_nur_im_stand(self, neu, frisch)   # A2857: Statistik nur im Stand
                with self.subTest(was=was, versatz=versatz, ansicht=a):
                    self.assertEqual(json.loads(json.dumps(abgleich._ruhig(neu), default=str)),
                                     json.loads(json.dumps(abgleich._ruhig(frisch), default=str)))

    def test_nach_jeder_art_von_aenderung_und_mit_der_uhr(self):
        self.vergleichen("Anfang")
        for versatz in (61, 16 * 60, 3 * 3600, 86400 + 60):
            self.vergleichen("Uhr", versatz)
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Lager bauen", agent="CC1")
        self.vergleichen("Aufgabe neu", 61)
        kern.agent_neu(self.con, self.pid, "CC2")
        self.vergleichen("Agent neu", 16 * 60)
        kern.posten(self.con, self.pid, "CC1", "TL", "info", "Lager halb fertig")
        self.vergleichen("Nachricht", 3 * 3600)
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "fertig", beleg="abc1234")
        self.vergleichen("Aufgabe fertig", 86400 + 60)


class Teil(Grund):
    def test_ausserhalb_einer_rechnung_rechnet_immer(self):
        f = mock.Mock(return_value={"a": [1]})
        stand.teil(self.con, self.pid, "x", f)
        stand.teil(self.con, self.pid, "x", f)
        self.assertEqual(f.call_count, 2)
        self.assertEqual(stand._teile, {})

    def test_eigene_kopie(self):
        f = mock.Mock(return_value={"a": [1]})
        with mock.patch.object(stand._rechnung, "wert", (7, 0), create=True):
            stand.teil(self.con, self.pid, "x", f)["a"].append(2)
            b = stand.teil(self.con, self.pid, "x", f)
            b["a"].append(3)
            self.assertEqual(stand.teil(self.con, self.pid, "x", f), {"a": [1]})
            self.assertEqual(f.call_count, 1)
        with mock.patch.object(stand._rechnung, "wert", (8, 0), create=True):   # neue Fassung
            stand.teil(self.con, self.pid, "x", f)
        self.assertEqual(f.call_count, 2)

    def test_unbekannter_takt(self):
        with self.assertRaises(ValueError):
            stand.teil(self.con, self.pid, "x", lambda *_: 1, "stunde")


if __name__ == "__main__":
    unittest.main()
