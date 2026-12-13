"""A2094 (TH164 „Eingriffe“), seit A2669 Befehlsform der Ablauf-Ordnung (TH180 OP1/OP2/OP5): ein Paket früher oder später schieben –
mit dem Nachbarchip im Ablauf, gespeichert als Ablauf-Ordnung; gesperrte Stellen mit Grund (Prüfung der Ansicht), über Meilensteine
hinweg („vor M<n>“), Reihenfolge/Zeitplan/Prognose neu, Plan-Stand bleibt, Disponent/Verteilen/Weckruf halten sich daran, die Ordnung
endet nur durch Verwerfen (kein Verfall, alte Paare wirken nicht mehr), Verlauf, Rechte (Lead mit Grund)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import io
import json
import os
import random
import shutil
import tempfile
import unittest
from typing import Any
from unittest import mock

from amw import (ablauf_api, aktionen, arbeitsliste, arbeitspaket, cli, db, disponent, kern, paket_schieben, planung, reihenfolge, verlauf_quellen,
                 verteilen, waechter, wartegrund, workbench, zeitplan)
from tests import test_disponent
from tests.test_wartegrund import altfall_entwickler

MENSCH = kern.ENTWICKLER


class Grund(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        self.pfad = os.path.join(self.ordner.name, "amw.db")
        u = mock.patch.dict(os.environ, {"AMW_DB": self.pfad, "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        self.con = db.anlegen(self.pfad)
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.fremd = fremd = db.einfuegen(self.con, "projekt", name="Fremd", angelegt_utc=db.jetzt())
            self.pid = db.einfuegen(self.con, "projekt", name="Produkt", angelegt_utc=db.jetzt())
        kern.agent_neu(self.con, fremd, "TL", rolle="lead")
        for i in range(3):                                                  # interne und Projektnummer der Meilensteine verschieden
            planung.bogen_neu(self.con, fremd, "TL", f"Fremd {i}")
        for k, r in (("TL", "lead"), ("CC1", None), ("CC2", None)):
            kern.agent_neu(self.con, self.pid, k, rolle=r)
        kern.projekt_einstellen(self.con, self.pid, MENSCH, entwickler_name="Alex")
        self.bid = planung.bogen_neu(self.con, self.pid, "TL", "Lieferung 1")
        planung.bogen_status(self.con, self.pid, "TL", self.bid, "aktiv")

    def paket(self, titel, agent: str | None = "CC1", groesse="M", nach=None, bogen: int | None = 0, **werte):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, agent)
        planung.schritt_setzen(self.con, self.pid, "TL", aid=aid, bogen_id=self.bid if bogen == 0 else bogen, groesse=groesse, nach=nach, **werte)
        return aid

    def p_paket(self, titel, groesse="M", bogen: int | None = 0):
        aid = self.paket(titel, agent=None, groesse=groesse, bogen=bogen, art="mechanisch")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET pruefbefehl = 'python -m unittest tests.test_x', dateibereich = ? WHERE id = ?", (f"web/{aid}/", aid))
        arbeitspaket.setzen(self.con, self.pid, "TL", aid, art="p")
        arbeitspaket.zustand_setzen(self.con, self.pid, "TL", aid, "startklar")
        return aid

    def reihe(self):
        return [z["aid"] for z in reihenfolge.berechnen(self.con, self.pid)]

    def schieben(self, aid, richtung="frueher", von=MENSCH, grund="Kunde wartet"):
        return paket_schieben.verschieben(self.con, self.pid, von, aid, richtung, grund)

    def geht(self, aid, von=MENSCH):
        return paket_schieben.moeglich(self.con, self.pid, aid, von)

    def enden(self):
        return [(json.loads(r["text"])["art"], r["von"]) for r in self.con.execute("SELECT von, text FROM plan_ereignis WHERE art = ? ORDER BY id",
                                                                                     (paket_schieben.ENDE,))]

    def meldungen(self):
        return [(r["kurz"], r["text"]) for r in self.con.execute("SELECT kurz, text FROM nachricht WHERE kurz LIKE '%gilt nicht mehr%'"
                                                                   " OR kurz LIKE '%gelten nicht mehr%' ORDER BY id")]

    def status(self, aid, status):
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET status = ?, beleg = 'x' WHERE id = ?", (status, aid))


class Schieben(Grund):
    def test_tauscht_mit_dem_nachbarn_und_rechnet_neu(self):
        a, b, c = self.paket("A", groesse="L"), self.paket("B"), self.paket("C", groesse="S")
        self.assertEqual(self.reihe(), [a, b, c])
        r = self.schieben(c)
        self.assertEqual((self.reihe(), r["mit"], r["vorher"]["platz"], r["nachher"]["platz"]), ([a, c, b], b, 3, 2))
        self.assertLess(r["nachher"]["start_utc"], r["vorher"]["start_utc"])                         # der Zeitplan folgt
        self.assertEqual([x["aid"] for x in zeitplan.berechnen(self.con, self.pid)["pakete"]], [a, c, b])
        self.schieben(c)
        self.assertEqual(self.reihe(), [c, a, b])
        self.schieben(c, "spaeter")
        self.assertEqual(self.reihe(), [a, c, b])
        o = reihenfolge.ordnung(self.con, self.pid)                                                  # A2669: eine Quelle – die Ablauf-Ordnung
        assert o is not None
        self.assertEqual(([x for z in o["zeilen"] for x in z], o["aufgabe"], o["richtung"], o["von"]), ([a, c, b], c, "spaeter", MENSCH))
        self.assertEqual(self.enden(), [])                                                           # kein Paar, kein Ende
        z = {x["aid"]: x for x in reihenfolge.berechnen(self.con, self.pid)}
        self.assertIn("von Hand später (Alex: Kunde wartet)", z[c]["grund"])
        self.assertNotIn("von Hand später", z[a]["grund"])

    def test_uebersteht_neue_und_fertige_pakete(self):
        a, b, c = self.paket("A", groesse="L"), self.paket("B"), self.paket("C", groesse="S")
        self.schieben(c)
        neu = self.paket("Neu", groesse="XL")
        self.assertEqual(self.reihe(), [a, c, b, neu])                                               # neu und normal: hinter die Ordnung
        self.status(a, "fertig")
        self.assertEqual(self.reihe(), [c, b, neu])
        self.assertEqual([x["id"] for x in arbeitsliste.liste(self.con, self.pid, "CC1")], [c, b, neu])

    def test_plan_stand_bleibt_abweichung_und_prognose_neu(self):
        a, b = self.paket("A", groesse="L"), self.paket("B", groesse="S")
        with db.schreiben(self.con):
            reihenfolge.plan_stand_merken(self.con, self.pid, "TL", self.bid)
        stand = lambda: [tuple(r) for r in self.con.execute("SELECT id, text FROM plan_ereignis WHERE art = ?", (reihenfolge.PLAN_STAND,))]
        vorher, prog = stand(), planung.prognose(self.con, self.pid, laeufe=200)["schritte"]
        with mock.patch("amw.planung.durchsatz", return_value=[1]):                                  # ein Paket je Tag: das zweite endet später
            prog = planung.prognose(self.con, self.pid, laeufe=50)["schritte"]
            r = self.schieben(b)
            neu = planung.prognose(self.con, self.pid, laeufe=50)["schritte"]
        self.assertEqual(stand(), vorher)
        self.assertEqual((neu[b]["p50"], neu[a]["p50"]), (prog[a]["p50"], prog[b]["p50"]))
        self.assertEqual((r["vorher"]["paket_p50"], r["nachher"]["paket_p50"]), (prog[b]["p50"], prog[a]["p50"]))
        self.assertIsNotNone(reihenfolge.abweichung(self.con, self.pid, self.bid))

    def test_gesperrt_mit_grund(self):
        laeuft = self.paket("Läuft", groesse="S", agent="CC2")
        kern.aufgabe_status(self.con, self.pid, "CC2", laeuft, "start")
        a = self.paket("Anfang", groesse="L")
        b = self.paket("Mitte", groesse="M", nach=[a])
        c = self.paket("Ende", groesse="S", nach=[b])
        self.assertEqual(self.reihe(), [laeuft, a, b, c])
        g = {x: self.geht(x) for x in (a, b, c)}
        self.assertEqual(g[a]["frueher"]["grund"], "„Läuft“ läuft schon")                            # nie vor ein laufendes
        self.assertEqual(g[a]["spaeter"]["grund"], "„Mitte“ braucht es")
        self.assertEqual(g[b]["frueher"]["grund"], "braucht „Anfang“")
        self.assertEqual(g[c]["spaeter"]["grund"], "steht schon hinten")
        self.assertEqual((g[b]["frueher"]["art"], g[b]["frueher"]["x"]), ("braucht", "Anfang"))
        self.assertEqual({x["grund"] for x in self.geht(laeuft).values()}, {"läuft schon"})
        with self.assertRaisesRegex(kern.AmwFehler, "früher geht nicht: braucht „Anfang“"):
            self.schieben(b)
        ohne = self.paket("Ohne", bogen=None)
        self.assertTrue(self.geht(ohne)["frueher"]["geht"])                                         # A2669: auch ohne Meilenstein
        self.status(c, "fertig")
        self.assertEqual(self.geht(c)["spaeter"]["grund"], "ist schon fertig")
        with self.assertRaisesRegex(kern.AmwFehler, "gibt es nicht"):
            self.geht(99999)

    def test_abhaengigkeit_ueber_einen_anderen_meilenstein(self):
        b2 = planung.bogen_neu(self.con, self.pid, "TL", "Lieferung 2")
        a = self.paket("A", groesse="L")
        fern = self.paket("Fern", nach=[a], bogen=b2, groesse="S")
        c = self.paket("C", groesse="S", nach=[fern])
        self.assertEqual([x for x in self.reihe() if x in (a, c)], [a, c])
        self.assertEqual(self.geht(c)["frueher"]["grund"], "braucht „Fern“")                         # Fern steht jetzt mit im Ablauf

    def test_ueber_die_grenze_des_meilensteins(self):
        """A2669 (TH180 OP2): erlaubt, ohne Rückfrage – der Chip zeigt „vor M<n>“, solange keine Abhängigkeit verletzt ist."""
        a = self.paket("A")
        b2 = planung.bogen_neu(self.con, self.pid, "TL", "Lieferung 2")
        b = self.paket("B", bogen=b2)
        self.assertEqual(self.reihe(), [a, b])
        self.assertEqual(self.geht(a)["spaeter"]["mit"], b)
        self.schieben(b)
        self.assertEqual(self.reihe(), [b, a])
        d, hin = ablauf_api.ansicht(self.con, self.pid), {}
        chips = {c["aid"]: c for z in d["offen"] for c in z}
        self.assertEqual(ablauf_api.pruefen([[c["aid"] for c in z] for z in d["offen"]], chips, 1, hin), {})
        self.assertEqual(hin, {b: [["vor_m", {"n": 1}]]})

    def test_geparkt_anderes_projekt(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        with db.schreiben(self.con):
            self.con.execute("UPDATE aufgabe SET einstufung = 'geparkt' WHERE id = ?", (a,))
        self.assertEqual(self.geht(a)["frueher"]["grund"], "ist zurückgestellt")
        self.assertEqual(set(paket_schieben.moeglich_alle(self.con, self.pid)), {b})
        with self.assertRaisesRegex(kern.AmwFehler, "gibt es nicht"):
            paket_schieben.moeglich(self.con, self.fremd, b)


class Rechte(Grund):
    def test_mensch_und_lead(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        for k in ("CC1", "CC2"):
            with self.assertRaisesRegex(kern.AmwFehler, "der Mensch oder der Lead"):
                self.schieben(b, von=k)
        with self.assertRaisesRegex(kern.AmwFehler, "nur mit Grund"):
            self.schieben(b, von="TL", grund=" ")
        self.schieben(b, von=MENSCH, grund="")                                                      # der Mensch darf ohne
        self.assertEqual(self.reihe(), [b, a])
        n = self.con.execute("SELECT n.von, e.agent, n.kurz FROM nachricht n JOIN empfang e ON e.nachricht_id = n.id"
                             " WHERE n.kurz LIKE 'M1: A%früher%'").fetchone()
        self.assertEqual((n["von"], n["agent"]), (MENSCH, "TL"))                                       # der Lead erfährt es
        self.assertIn(f"A{b} früher – jetzt vor A{a}", n["kurz"])

    def test_lead_mit_grund_auch_gegen_den_menschen(self):
        """A2669 (TH180 OP5): kein Vorrang-Paar mehr – der Lead ändert per Befehl mit Grund, der Mensch sieht es in der Meldung und im Verlauf."""
        a, b = self.paket("A", groesse="L"), self.paket("B")
        self.schieben(b, von=MENSCH)
        self.assertTrue(self.geht(a, "TL")["frueher"]["geht"])
        with self.assertRaisesRegex(kern.AmwFehler, "nur mit Grund"):
            self.schieben(a, von="TL", grund="")
        self.schieben(a, von="TL", grund="eilig")
        self.assertEqual(self.reihe(), [a, b])

    def test_lead_paar_dreht_der_mensch_um(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        self.schieben(b, von="TL")
        self.schieben(a, von=MENSCH)
        self.assertEqual(self.reihe(), [a, b])

    def test_handordnung_der_neueste_gilt(self):
        a, b, c = self.paket("A", groesse="L"), self.paket("B"), self.paket("C", groesse="S")
        ids = lambda: [x["id"] for x in arbeitsliste.liste(self.con, self.pid, "CC1")]
        arbeitsliste.ordnen(self.con, self.pid, "TL", "CC1", [c, a, b], "so will es der Lead")
        self.schieben(b)                                                                             # in der Reihenfolge: b vor a
        self.assertEqual((ids(), self.reihe()), ([c, b, a], [c, b, a]))                             # A2566: die Handordnung ist Ablauf-Ordnung
        self.assertIsNotNone(arbeitsliste.liste(self.con, self.pid, "CC1")[0]["hand"])              # die übrige Handordnung bleibt
        arbeitsliste.ordnen(self.con, self.pid, MENSCH, "CC1", [a, b, c], "doch anders")             # der neueste Handgriff gilt
        self.assertEqual((ids(), self.reihe()), ([a, b, c], [a, b, c]))

    def test_agenten_ohne_gemeinsame_liste(self):
        a, b = self.paket("A", groesse="L", agent="CC1"), self.paket("B", agent="CC2")
        self.schieben(b)
        self.assertEqual(self.reihe(), [b, a])
        self.assertEqual({r["agent"] for r in self.con.execute("SELECT agent FROM aufgabe WHERE id = ?", (b,))}, {"CC2"})   # tauscht nie Agenten


class Halten(Grund):
    """Disponent, Verteilen, Weckruf und „schritt naechster“ folgen dem Handgriff."""
    def start(self):
        return [x["id"] for x in waechter.reihenfolge(self.con, self.pid)]

    def naechster(self, nehmen=False):
        n = planung.naechster(self.con, self.pid, "CC1", nehmen=nehmen)
        return n["id"] if n else None

    def test_startfolge_headless(self):
        a, b, c = self.p_paket("A", "L"), self.p_paket("B"), self.p_paket("C", "S")
        self.assertEqual(self.start(), [a, b, c])
        self.schieben(c)
        self.schieben(c)
        self.assertEqual(self.start(), [c, a, b])

    def test_runden_des_disponenten(self):
        a, b, c = self.p_paket("A", "L"), self.p_paket("B"), self.p_paket("C", "S")
        kern.projekt_einstellen(self.con, self.pid, MENSCH, platz_wurzel=os.path.join(self.ordner.name, "pl"), plaetze=3)
        kern.projekt_ordner_setzen(self.con, self.pid, self.ordner.name)
        self.schieben(c)
        folge = []

        def starten(con, pid, aid, *_a, **_k):
            folge.append(aid)
            arbeitspaket.zustand_setzen(con, pid, "AMW", aid, "laeuft")
            return f"A{aid} gestartet"
        with mock.patch("amw.disponent.starten", starten), mock.patch("amw.waechter.pruefen", return_value={"ok": True}), \
                mock.patch("amw.waechter.protokollieren"), mock.patch("amw.disponent.wochenbericht", return_value=None):
            disponent.runde(self.con)
            danach = self.start()
            disponent.runde(self.con)
            disponent.runde(self.con)
        self.assertEqual((folge, danach), ([a, c, b], [c, b]))
        self.assertEqual(self.meldungen(), [])                                                       # erfüllt: keine Meldung

    def test_vorderes_nicht_startbar_haelt_nichts_auf(self):
        a, b = self.p_paket("A", "L"), self.p_paket("B")
        self.schieben(b)
        with db.schreiben(self.con):
            altfall_entwickler(self.con, self.pid, b)                          # A2725: alter Grund „Entwickler“ – nicht startbar
        self.assertEqual(self.reihe()[0], b)                                                         # die Stelle bleibt
        with db.schreiben(self.con):
            self.con.execute("UPDATE paket SET zustand = 'blockiert' WHERE aufgabe_id = ?", (b,))
        self.assertEqual(self.start(), [a])                                                          # das hintere startet

    def test_verteilen(self):
        a, b = self.paket("A", agent=None, groesse="L"), self.paket("B", agent=None)
        ids = lambda: [x["id"] for x, _ in verteilen.kandidaten(self.con, self.pid)]
        self.assertEqual(ids(), [a, b])
        self.schieben(b)
        self.assertEqual(ids(), [b, a])

    def test_weckruf_und_naechster(self):
        a, b, c = (self.paket(t, groesse="M", rang=r) for t, r in (("A", 10), ("B", 20), ("C", 30)))
        frei = lambda: [x["id"] for x in wartegrund.freie_arbeit(self.con, self.pid, "CC1")]
        self.assertEqual((frei(), self.naechster()), ([a, b, c], a))
        self.schieben(b)
        self.assertEqual((frei(), self.naechster()), ([b, a, c], b))
        kern.aufgabe_status(self.con, self.pid, "CC1", c, "start")
        kern.aufgabe_status(self.con, self.pid, "CC1", c, "fertig", beleg="x", zusammenfassung="x")
        n = self.con.execute("SELECT kurz FROM nachricht WHERE kurz LIKE '%weiter in deiner Liste%' ORDER BY id DESC").fetchone()
        self.assertIn(f"weiter in deiner Liste: A{b}", n["kurz"])
        self.assertEqual(self.naechster(nehmen=True), b)

    def test_ohne_handgriff_bekommt_niemand_etwas_anderes(self):
        """Zufallsprobe gegen die alten Abfragen: freie_arbeit und naechster liefern ohne geltenden Handgriff genau dasselbe."""
        z = random.Random(7)
        b2 = planung.bogen_neu(self.con, self.pid, "TL", "Lieferung 2")
        planung.bogen_status(self.con, self.pid, "TL", b2, "aktiv")
        ids = []
        for i in range(14):
            nach = [z.choice(ids)] if ids and z.random() < .3 else None
            ids.append(self.paket(f"P{i}", agent=z.choice(["CC1", "CC2", None]), groesse=z.choice("SML"), rang=z.randint(1, 9) * 10, nach=nach,
                                  bogen=z.choice([self.bid, b2, None])))
        wartegrund_alt = lambda k: [r["id"] for r in self.con.execute(
            "SELECT * FROM aufgabe WHERE projekt_id = ? AND agent = ? AND einstufung = 'aktiv' AND status IN ('wartet', 'laeuft', 'blockiert')"
            " ORDER BY rang, id", (self.pid, k)) if not planung.offene_vorgaenger(self.con, r["id"])]
        naechster_alt = lambda k: next((r["id"] for r in self.con.execute(
            "SELECT a.* FROM aufgabe a LEFT JOIN bogen b ON b.id = a.bogen_id WHERE a.projekt_id = ? AND a.status = 'wartet'"
            " AND a.einstufung IN ('aktiv', 'keine_prio') AND (a.agent = ? OR a.agent IS NULL OR a.agent = '')"
            " AND (b.id IS NULL OR b.status = 'aktiv') ORDER BY (b.id IS NULL), b.nr, (a.agent IS NULL), a.rang, a.id", (self.pid, k))
            if not planung.offene_vorgaenger(self.con, r["id"])), None)

        def gleich():
            for k in ("CC1", "CC2"):
                self.assertEqual([x["id"] for x in wartegrund.freie_arbeit(self.con, self.pid, k)], wartegrund_alt(k))
                n = planung.naechster(self.con, self.pid, k)
                self.assertEqual(n["id"] if n else None, naechster_alt(k))
        gleich()
        geht = [(a, m) for a, m in paket_schieben.moeglich_alle(self.con, self.pid).items() if m["frueher"]["geht"]]
        self.assertTrue(geht)
        aid, m = geht[0]
        self.schieben(aid)
        ablauf_api.ordnung_verwerfen(self.con, self.pid, MENSCH)                                     # A2669: endet nur durch Verwerfen
        gleich()


@unittest.skipUnless(shutil.which("git") and os.name == "nt", "git/Windows fehlt")
class EchterStart(unittest.TestCase):
    """Der echte Weg: zwei Runden des Disponenten mit Arbeitsplätzen, Startern und der Arbeiter-Attrappe."""
    con: Any
    pid: Any
    setUp = test_disponent.Disponent.setUp
    plaetze = test_disponent.Disponent.plaetze
    paket = test_disponent.Disponent.paket
    zustand = test_disponent.Disponent.zustand
    warten = test_disponent.Disponent.warten

    def test_zwei_runden(self):
        self.plaetze(2)
        bid = planung.bogen_neu(self.con, self.pid, "TL", "Lieferung", abnahme="V")
        planung.bogen_status(self.con, self.pid, "TL", bid, "aktiv")
        a, b = self.paket(bogen=bid), self.paket(bereiche="lib2/", bogen=bid)
        self.assertEqual([x["id"] for x in waechter.reihenfolge(self.con, self.pid)], [a, b])
        paket_schieben.verschieben(self.con, self.pid, "TL", b, "frueher", "Messung zuerst")
        aus = disponent.runde(self.con, test_disponent.prog("bauen"))
        self.assertTrue(any(f"A{b} gestartet als Headless 1" in x for x in aus), aus)
        self.assertIn("von Hand früher (TL: Messung zuerst)", (disponent.warum(self.con, self.pid, b) or {})["grund"])
        aus = disponent.runde(self.con, test_disponent.prog("bauen"))
        self.assertTrue(any(f"A{a} gestartet als Headless 2" in x for x in aus), aus)
        for aid in (a, b):
            self.warten(aid, ("merge_reihe", "wartet_interaktiv", "abgebrochen", "unklar", "startklar", "zurueckgestellt"))


class Ordnung(Grund):
    """A2669: statt Verfall der Paare – die Ablauf-Ordnung bleibt, bis jemand verwirft; alte Paare aus A2094 wirken nicht mehr."""
    def test_bleibt_bis_verwerfen(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        self.schieben(b)
        kern.aufgabe_status(self.con, self.pid, "CC1", b, "start")
        self.assertEqual(self.reihe(), [b, a])
        self.assertIsNotNone(reihenfolge.ordnung(self.con, self.pid))
        ablauf_api.ordnung_verwerfen(self.con, self.pid, MENSCH)
        self.assertIsNone(reihenfolge.ordnung(self.con, self.pid))
        self.assertEqual(self.meldungen(), [])

    def test_neue_abhaengigkeit_ordnet_die_ansicht_um(self):
        """A2956 (Marcels Hinweis 13.12., KR28): die AMW löst den Konflikt selbst – die von Hand gespeicherte Ordnung (B vor A) verletzt
        die neue Abhängigkeit; die Ansicht ordnet um, die Prüfung meldet dafür nichts mehr."""
        a, b = self.paket("A", groesse="L"), self.paket("B")
        self.schieben(b)
        planung.abhaengigkeit_setzen(self.con, self.pid, "TL", b, [a])
        o = reihenfolge.ordnung(self.con, self.pid)
        assert o is not None
        self.assertEqual([x for z in o["zeilen"] for x in z], [b, a])                               # gespeichert bleibt, was gespeichert ist
        d = ablauf_api.ansicht(self.con, self.pid)
        zeilen = [[c["aid"] for c in z] for z in d["offen"]]
        self.assertEqual(zeilen, [[a], [b]])
        self.assertEqual(ablauf_api.pruefen(zeilen, {c["aid"]: c for z in d["offen"] for c in z}, 1), {})
        self.assertEqual(d["konflikte"], [])

    def test_was_sich_nicht_loesen_laesst_steht_mit_grund_in_den_daten(self):
        """A2956: ein Kreis von Abhängigkeiten (z. B. aus einer alten Sicherung) lässt sich nicht auflösen – welcher und warum."""
        a, b = self.paket("A"), self.paket("B", agent="CC2")
        with db.schreiben(self.con):
            self.con.execute("INSERT INTO abhaengigkeit (vor, nach, art) VALUES (?, ?, 'FS'), (?, ?, 'FS')", (a, b, b, a))
        d = ablauf_api.ansicht(self.con, self.pid)
        self.assertEqual(len(d["konflikte"]), 1, d["konflikte"])
        k = d["konflikte"][0]
        anderer = b if k["aid"] == a else a
        self.assertEqual((k["code"], k["werte"], k["grund"]), ("vor", {"a": anderer}, f"wartet auf A{anderer} – steht nicht davor"))

    def test_alte_paare_wirken_nicht(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        with db.schreiben(self.con):                                          # ein Paar aus A2094 (z. B. aus einer alten Sicherung)
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=db.jetzt(), von=MENSCH, art=paket_schieben.ART, aufgabe_id=b,
                         bogen_id=self.bid, text=json.dumps({"vor": b, "nach": a, "richtung": "frueher"}))
        self.assertEqual(self.reihe(), [a, b])

    def test_dienst_ohne_verfall(self):
        import inspect
        from amw import dienst
        self.assertNotIn("paket_schieben.abgelaufen", inspect.getsource(dienst))
        for weg in ("abgelaufen", "anwenden", "nachziehen", "geltende", "liste_geordnet"):
            self.assertFalse(hasattr(paket_schieben, weg), weg)


class Anzeige(Grund):
    def verlauf(self):
        return [(e["art"], e["rolle"], e["von"], e["text"]) for e in verlauf_quellen.gesamt(self.con, self.pid, [], lambda e: "umsetzung")
                if e["art"].startswith("schieben")]

    def test_verlauf(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        self.schieben(b, von="TL", grund="Messung zuerst")
        self.schieben(b, "spaeter", grund="")
        self.assertEqual(self.verlauf(), [("schieben", "agent", "TL", "M1: „B“ früher, vor „A“ – Messung zuerst"),
                                          ("schieben", "mensch", MENSCH, "M1: „B“ später, hinter „A“")])
        ohne = self.paket("Ohne", bogen=None, groesse="S")
        self.schieben(ohne, von="TL", grund="vorziehen")
        self.assertEqual(self.verlauf()[-1][3], "„Ohne“ früher, vor „B“ – vorziehen")                # A2669: auch ohne Meilenstein

    def test_planung_der_seite(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        s = workbench.daten_planung(self.con, self.pid)["schieben"]
        self.assertEqual((s[b]["frueher"]["geht"], s[b]["frueher"]["mit"], s[a]["frueher"]["grund"]), (True, a, "steht schon vorn"))

    def test_ein_fehler_steht_im_protokoll_und_die_planung_geht_trotzdem(self):
        self.paket("A")
        with mock.patch("amw.paket_schieben.moeglich_alle", side_effect=ValueError("kaputt")), self.assertLogs("amw.workbench", "WARNING") as log:
            d = workbench.daten_planung(self.con, self.pid)
        self.assertEqual(d["schieben"], {})
        self.assertIn("ValueError: kaputt", log.output[0])
        self.assertTrue(d["boegen"])

    def test_aktion_der_seite_pc_und_online(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        for kanal, richtung, reihe in (("seite", "frueher", [b, a]), ("netz", "spaeter", [a, b])):
            r = aktionen.ausfuehren(self.con, self.pid, "/api/plan/schieben", {"aufgabe": b, "richtung": richtung}, kanal)
            self.assertEqual((r["ok"], r["richtung"], self.reihe()), (True, richtung, reihe))
        with self.assertRaisesRegex(aktionen.Ungueltig, "steht schon hinten"):
            aktionen.ausfuehren(self.con, self.pid, "/api/plan/schieben", {"aufgabe": b, "richtung": "spaeter"})
        for d in ({}, {"aufgabe": b}, {"aufgabe": b, "richtung": "hoch"}):
            with self.assertRaises(aktionen.Ungueltig):
                aktionen.ausfuehren(self.con, self.pid, "/api/plan/schieben", d)

    def cli(self, *a):
        with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.redirect_stderr(io.StringIO()) as f:
            rc = cli.main(["--projekt", "Produkt", "--von", "TL", *a])
        return rc, o.getvalue() + f.getvalue()

    def test_befehl(self):
        a, b = self.paket("A", groesse="L"), self.paket("B")
        rc, aus = self.cli("aufgabe", "schieben", str(b))
        self.assertIn(f"früher: geht (tauscht mit A{a})", aus)
        self.assertIn("später: gesperrt – steht schon hinten", aus)
        rc, aus = self.cli("aufgabe", "frueher", str(b))
        self.assertTrue(rc)
        self.assertIn("nur mit Grund", aus)
        rc, aus = self.cli("aufgabe", "frueher", str(b), "--grund", "Messung")
        self.assertIn(f"A{b} früher: Platz 2 → 1", aus)
        self.assertEqual(self.reihe(), [b, a])
        rc, aus = self.cli("aufgabe", "spaeter", str(b), "--grund", "zurück")
        self.assertEqual(self.reihe(), [a, b])


class Zufall(Grund):
    def test_nur_der_tausch_nie_gegen_abhaengigkeit_oder_laufendes(self):
        for saat in range(4):
            z = random.Random(saat)
            with db.schreiben(self.con):
                self.con.execute("UPDATE aufgabe SET status = 'verworfen', beleg = 'x'")
            ablauf_api.ordnung_verwerfen(self.con, self.pid, MENSCH)
            b2 = planung.bogen_neu(self.con, self.pid, "TL", f"Zwei {saat}")
            ids, von = [], ("TL", MENSCH)
            for i in range(10):
                nach = z.sample(ids, min(len(ids), z.choice([0, 0, 1, 2])))
                ids.append(self.paket(f"P{i}", agent=z.choice(["CC1", "CC2", None]), groesse=z.choice("SML"), nach=nach or None,
                                      bogen=z.choice([self.bid, self.bid, b2])))
            frei = next(x for x in ids if not planung.offene_vorgaenger(self.con, x))
            self.status(frei, "laeuft")
            getan = 0
            for _ in range(25):
                aid, richtung, wer = z.choice(ids), z.choice(paket_schieben.RICHTUNGEN), z.choice(von)
                d = ablauf_api.ansicht(self.con, self.pid)
                vorher = [c["aid"] for r in d["offen"] for c in r]
                chips = {c["aid"]: c for r in d["offen"] for c in r}
                rot = ablauf_api.pruefen([[c["aid"] for c in r] for r in d["offen"]], chips, d["kopf"]["plaetze"])
                m = self.geht(aid, wer)[richtung]
                if not m["geht"]:
                    o = reihenfolge.ordnung(self.con, self.pid)
                    with self.assertRaises(kern.AmwFehler):
                        self.schieben(aid, richtung, wer)
                    self.assertEqual(reihenfolge.ordnung(self.con, self.pid), o)
                    continue
                with mock.patch("amw.paket_schieben._lage", return_value={}):
                    self.schieben(aid, richtung, wer)
                getan += 1
                o = reihenfolge.ordnung(self.con, self.pid)
                assert o is not None
                neu = [x for r in o["zeilen"] for x in r]
                i, j = vorher.index(aid), vorher.index(m["mit"])
                vorher[i], vorher[j] = vorher[j], vorher[i]
                self.assertEqual(neu, vorher, (saat, aid, richtung))                                # genau dieser Tausch, sonst nichts
                nachher = ablauf_api.pruefen(o["zeilen"], chips, d["kopf"]["plaetze"])
                for x, g in nachher.items():                                                         # nie eine neue verletzte Abhängigkeit
                    self.assertTrue(all(c != "vor" or [c, w] in rot.get(x, []) for c, w in g), (saat, x, g))
                self.assertEqual(self.reihe()[0], frei)                                              # das laufende bleibt vorn
            self.assertGreater(getan, 3, saat)


if __name__ == "__main__":
    unittest.main()
