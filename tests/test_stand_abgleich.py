"""A2157 (Umbau 6, D1834 §6–8): die Online-Synchronisierung liest start/leitstand/leitstand_system aus dem fertigen Stand
(amw/stand.py), statt sie je Runde selbst zu rechnen. Online ist eine gefilterte Kopie unter eigenem Schlüssel – nie der PC-Stand,
nie Ungefiltertes. Schalter „stand_abgleich“ aus = rechnet wie bisher.

- gleich wie frisch: je Ansicht nach jeder Art von Änderung derselbe Inhalt (ohne das, was sich von selbst ändert – abgleich._ruhig)
  wie die Synchronisierung ohne Stand (§8)
- hart an festem Bestand: eine zweite Runde ohne Änderung rechnet keine Stand-Ansicht neu; liest die Seite zuerst, rechnet die Runde
  nichts nach; je Projekt rechnet die Runde Teures nur einmal, auch über die Ansichten hinweg (A2081)
- eine Änderung kommt in der nächsten Runde hoch, auch innerhalb der Ruhezeit des Stands
- fremde Namen: online ohne, der PC-Stand behält sie
- fehlt ein Baustein, bleibt online der alte Stand (A2001) – nie eine halbe Ansicht"""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import sqlite3
import threading
import unittest
from unittest import mock

from amw import abgleich, db, einstellungen, kern, stand, workbench
from tests.test_stand import Grund

WEGE = ("/api/start", "/api/leitstand", "/api/leitstand_system")


def schalter(**werte):
    echt = einstellungen.wert
    return mock.patch.object(einstellungen, "wert", side_effect=lambda k: werte[k] if k in werte else echt(k))


def statistik_nur_im_stand(test, aus_stand, frisch):
    """A2857 (21905f52): die AMW-Karte nimmt die Statistik nur in der Rechnung des Stands (Takt viertel), ein direkter Abruf rechnet sie
    nie – frisch ist sie None, im Stand eine Liste (oder None, wenn die Zeitsteuerung aus ist). Sonst gilt „gleich wie frisch“: beide
    ohne sie vergleichen."""
    if not (isinstance(frisch, dict) and isinstance(frisch.get("amw"), dict) and "statistik" in frisch["amw"]):
        return aus_stand, frisch
    test.assertIsNone(frisch["amw"]["statistik"])
    test.assertIsInstance(aus_stand["amw"]["statistik"], (list, type(None)))
    ohne = lambda d: {**d, "amw": {k: v for k, v in d["amw"].items() if k != "statistik"}}   # noqa: E731
    return ohne(aus_stand), ohne(frisch)


def takt_anhalten(test):
    """A2978 (L8844): workbench.starten (viele Tests im Gesamtlauf) startet den Faden „stand-vorrechnen“ – er endet nie und rechnet je
    Sekunde die zuletzt abgerufenen Ansichten über AMW_DB, also auf der Datenbank des gerade laufenden Tests. Hält er dabei das Schloss
    einer Ansicht, liest die Runde des Tests einen veralteten Eintrag (nachholen) und zählt seine Rechnungen mit – rot nur im Gesamtlauf.
    Für die Dauer des Tests rechnet der Takt nichts; läuft er gerade, wartet der Test auf seinen nächsten Aufruf (Ende der Runde) statt
    einer festen Zeit, dazu auf Rechnungen im Hintergrund aus früheren Tests."""
    faden = getattr(stand, "_vorrechnen_faden", None)
    runde_zu_ende = threading.Event()
    p = mock.patch.object(stand, "vorrechnen_runde", lambda: runde_zu_ende.set() or 0)
    p.start()
    test.addCleanup(p.stop)
    if faden is not None and faden.is_alive():
        runde_zu_ende.wait(10)
    stand.hintergrund_warten()


class Fall(Grund):
    def setUp(self):
        takt_anhalten(self)                                                   # vor Grund.setUp: weiter rechnet er erst nach stand.leeren
        super().setUp()
        abgleich.online_leeren()
        self.addCleanup(abgleich.online_leeren)
        with db.schreiben(self.con):
            self.fremd = db.einfuegen(self.con, "projekt", name="Geheimprojekt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, self.fremd, "GeheimLead", rolle="lead")
        self.rechnungen = {}
        for name in ("_start_rechnen", "daten_leitstand", "daten_leitstand_system"):
            echt = getattr(workbench, name)

            def zaehlen(con, pid, _echt=echt, _name=name):
                self.rechnungen[_name] = self.rechnungen.get(_name, 0) + 1
                return _echt(con, pid)
            p = mock.patch.object(workbench, name, zaehlen)
            p.start()
            self.addCleanup(p.stop)

    def online(self, mit_stand=True):
        with schalter(stand_abgleich=mit_stand):
            return {w: x for w, x in abgleich.ansichten(self.con, self.pid).items() if w in WEGE}

    def abgleich(self):
        ab = abgleich.Abgleich(self.con, abgleich.SqliteSpeicher(os.path.join(self.ordner.name, "online.db")), self.pid)
        ab.schema()
        return ab

    def hoch(self, weg):
        o = sqlite3.connect(os.path.join(self.ordner.name, "online.db"))
        try:
            uid = self.con.execute("SELECT uid FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
            return json.loads(o.execute("SELECT inhalt FROM ansicht WHERE weg = ?", (f"{uid}:{weg}",)).fetchone()[0])
        finally:
            o.close()


class GleichWieFrisch(Fall):
    def vergleichen(self, was):
        neu, alt = self.online(), self.online(mit_stand=False)
        for w in WEGE:
            with self.subTest(was=was, weg=w):
                n, f = statistik_nur_im_stand(self, neu[w], alt[w])
                self.assertEqual(json.loads(json.dumps(abgleich._ruhig(n))), json.loads(json.dumps(abgleich._ruhig(f))))

    def test_nach_jeder_art_von_aenderung(self):
        self.vergleichen("leer")
        a = kern.aufgabe_neu(self.con, self.pid, "TL", "Kasse bauen", agent="CC1")
        self.vergleichen("Aufgabe neu")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "laeuft")
        self.vergleichen("Aufgabe läuft")
        kern.agent_neu(self.con, self.pid, "CC2")
        self.vergleichen("Agent neu")
        kern.posten(self.con, self.pid, "CC1", "TL", "info", "Kasse halb fertig")
        self.vergleichen("Nachricht")
        kern.aufgabe_status(self.con, self.pid, "CC1", a, "fertig", beleg="abc1234")
        self.vergleichen("Aufgabe fertig")
        kern.agent_neu(self.con, self.fremd, "GeheimCC")
        self.vergleichen("fremdes Projekt")


class _Uhr:
    """Wie das Modul time – nur dass gmtime() bei jedem Aufruf eine Minute weiter ist (Minutenwechsel unter Last)."""
    def __init__(self):
        import time
        self._time, self._t, self._n = time, time.time(), 0

    def gmtime(self, *_):
        self._n += 1
        return self._time.gmtime(self._t + 60 * self._n)

    def __getattr__(self, name):
        return getattr(self._time, name)


class Rechnungen(Fall):
    def test_zweite_runde_ohne_aenderung_rechnet_nichts(self):
        ab = self.abgleich()
        ab.hochladen(alle=True)
        self.assertEqual(self.rechnungen, {"_start_rechnen": 1, "daten_leitstand": 1, "daten_leitstand_system": 1})
        ab.hochladen()
        self.assertEqual(self.rechnungen, {"_start_rechnen": 1, "daten_leitstand": 1, "daten_leitstand_system": 1})

    def test_liest_die_seite_zuerst_rechnet_die_runde_nicht_nach(self):
        ab = self.abgleich()                                                  # legt seine Tabelle an – danach ändert sich nichts
        for ansicht in ("start", "leitstand", "leitstand_system"):
            stand.lesen(self.con, self.pid, ansicht)                          # wie die Seite am PC
        ab.hochladen(alle=True)
        self.assertEqual(self.rechnungen, {"_start_rechnen": 1, "daten_leitstand": 1, "daten_leitstand_system": 1})

    def test_schalter_aus_rechnet_wie_bisher(self):
        with schalter(stand_abgleich=False):
            ab = self.abgleich()
            ab.hochladen(alle=True)
            ab.hochladen(alle=True)
        self.assertEqual(self.rechnungen, {"_start_rechnen": 2, "daten_leitstand": 2, "daten_leitstand_system": 2})
        self.assertEqual(abgleich._online, {})

    def test_veralteter_stand_bleibt_offen_bis_er_oben_ist(self):
        ab = self.abgleich()
        # A2444: unter Last vergeht zwischen zwei Schritten eine Minute – hier bei jedem Blick auf die Uhr (stand._minute)
        uhr = mock.patch.object(stand, "time", _Uhr())
        uhr.start()
        self.addCleanup(uhr.stop)
        # „start“ rechnet je Minute neu: die Minute des Stands steht im Test fest – der Test prüft die Ruhezeit, nicht den Takt
        minute = mock.patch.object(stand, "_minute", return_value="209912312359")
        minute.start()
        self.addCleanup(minute.stop)
        with mock.patch.dict(os.environ, {"AMW_STAND_RUHE_S": "600"}):
            self.assertTrue(ab.schritt(True))
            kern.agent_neu(self.con, self.pid, "CC2")                         # wie ein Agent über die Kommandozeile
            self.assertEqual(stand.lesen(self.con, self.pid, "start")["_stand"]["quelle"], "stand")   # die Seite: noch der alte
            ab.letzt_hoch = 0
            self.assertFalse(ab.schritt(True))                                # in der Ruhezeit: hoch, aber die Änderung bleibt offen
            self.assertNotIn("CC2", [x["kennung"] for x in self.hoch("/api/start")["agenten"]])
        ab.letzt_hoch = 0                                                     # nach der Ruhezeit
        self.assertTrue(ab.schritt(True))
        self.assertIn("CC2", [x["kennung"] for x in self.hoch("/api/start")["agenten"]])
        self.assertIn("CC2", [x["kennung"] for x in stand.lesen(self.con, self.pid, "start")["agenten"]])   # die Seite teilt die Rechnung


class FremdeNamen(Fall):
    def test_online_ohne_der_pc_stand_mit(self):
        echt = workbench.daten_leitstand_system
        platz = {"nr": 2, "belegt": True, "projekt_id": self.fremd, "projekt": "Geheimprojekt", "aufgabe": 6, "nummer": "A6",
                 "titel": "Geheimer Titel"}
        with mock.patch.object(workbench, "daten_leitstand_system", lambda con, pid: {**echt(con, pid), "plaetze": [dict(platz)]}):
            ab = self.abgleich()
            ab.hochladen(alle=True)
            ab.hochladen(alle=True)                                           # zweite Runde aus der gefilterten Fassung
            pc = stand.lesen(self.con, self.pid, "leitstand_system")
        online = json.dumps({w: self.hoch(w) for w in WEGE}, ensure_ascii=False)
        self.assertNotIn("Geheim", online)
        self.assertEqual((pc["plaetze"][0]["projekt"], pc["plaetze"][0]["titel"]), ("Geheimprojekt", "Geheimer Titel"))
        self.assertIsNot(abgleich._online[(self.pid, "/api/leitstand_system")][1]["plaetze"], pc["plaetze"])

    def test_start_fremde_warteplaetze_ohne_namen(self):
        echt = workbench._start_rechnen

        def start(con, pid):
            d = echt(con, pid)
            for a in d["agenten"]:
                a["warteplatz"] = {"grund": "Geheimprojekt rechnet", "auf": [{"projekt": "Geheimprojekt", "agent": "GeheimLead"}]}
            return d
        with mock.patch.object(workbench, "_start_rechnen", start):
            self.abgleich().hochladen(alle=True)
            pc = stand.lesen(self.con, self.pid, "start")
        self.assertNotIn("Geheim", json.dumps(self.hoch("/api/start"), ensure_ascii=False))
        self.assertEqual(pc["agenten"][0]["warteplatz"]["auf"][0]["projekt"], "Geheimprojekt")


class Ausfall(Fall):
    def test_fehlender_baustein_laesst_den_alten_stand_online(self):
        fehler = []
        with mock.patch.object(workbench, "daten_leitstand", side_effect=RuntimeError("kaputt")):
            a = abgleich.ansichten(self.con, self.pid, fehler=fehler)
        self.assertNotIn("/api/leitstand", a)
        self.assertIn("/api/start", a)
        self.assertEqual([w for w, _ in fehler], ["/api/leitstand"])

    def test_andere_datenbank_rechnet_wie_bisher(self):
        with mock.patch.object(db, "db_pfad", return_value=os.path.join(self.ordner.name, "andere.db")):
            self.assertIn("/api/start", abgleich.ansichten(self.con, self.pid))
        self.assertEqual(abgleich._online, {})


if __name__ == "__main__":
    unittest.main()
