"""A2161 (TL #34095): Ein gebautes Paket (offene Prüfbitte, Grund Prüfung oder stapel:buendel, Lauf auf seinem Stand) steht nicht mehr als
Arbeit in der Reihe seines Bauers – es bekommt nur die Restzeit bis zur Auslieferung (Median „abgegeben → gemergt“). Nicht zugeteilte
Pakete warten auf den nächsten freien Coder statt pauschal auf „morgen“. Feste Uhr."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import contextlib
import datetime
import unittest
from unittest import mock

from amw import db, einmal, kern, planung
from tests import test_eingriff_verschieben

JETZT = datetime.datetime(2026, 11, 26, 10, 0, tzinfo=datetime.timezone.utc)
HEUTE = JETZT.date()
LANGSAM = [0] * 9 + [1]                     # CC1: etwa ein Paket in zehn Tagen – das große dauert


def um(stunden):
    return (JETZT + datetime.timedelta(hours=stunden)).strftime("%Y-%m-%dT%H:%M:%SZ")


def tag(n):
    return (HEUTE + datetime.timedelta(days=n)).isoformat()


class Grund(test_eingriff_verschieben.Grund):
    raten = {"CC1": LANGSAM}

    def setUp(self):
        super().setUp()
        u = mock.patch("amw.planung.durchsatz", side_effect=lambda con, pid, b, **kw: self.raten.get(b, [1]))
        u.start()
        self.addCleanup(u.stop)

    def setze(self, aid, **w):
        with db.schreiben(self.con):
            self.con.execute(f"UPDATE aufgabe SET {', '.join(k + ' = ?' for k in w)} WHERE id = ?", (*w.values(), aid))

    def pruefbitte(self, aid, vor_h=1, ergebnis="offen"):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=f"paket-A{aid}", sha="abc1234", bauer="CC1",
                         pruefer="TL", ergebnis=ergebnis, angefragt_utc=um(-vor_h))

    def grund(self, aid, bezug, art="monitor", vor_h=1):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "wartegrund", projekt_id=self.pid, aufgabe_id=aid, art=art, bezug=bezug, angelegt_utc=um(-vor_h),
                         angelegt_von="CC1")

    def ausgeliefert(self, stunden, vor_tagen=2):
        """Ein früheres Paket: abgegeben, nach `stunden` gemergt (fertig)."""
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", "früher", "CC2")
        fertig = JETZT - datetime.timedelta(days=vor_tagen)
        abgabe = fertig - datetime.timedelta(hours=stunden)
        f = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.setze(aid, status="fertig", beleg="x", begonnen_utc=f(abgabe - datetime.timedelta(hours=3)), fertig_utc=f(fertig))
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig="z", sha="s", bauer="CC2", pruefer="TL",
                         ergebnis="gruen", angefragt_utc=f(abgabe))
        return aid

    def prognose(self):
        return planung.prognose(self.con, self.pid, laeufe=200, heute=HEUTE, jetzt=JETZT)


class Gebaut(Grund):
    """Groß (L) vorn in der Reihe von CC1 im aktiven Meilenstein; dahinter das gebaute Paket im nächsten (M14)."""

    def setUp(self):
        super().setUp()
        self.m14 = planung.bogen_neu(self.con, self.pid, "TL", "M14")
        self.gross = self.paket("Groß", groesse="L", rang=1)
        self.fertig_gebaut = self.paket("Gebaut", bogen=self.m14, rang=2)
        for h in (40, 48, 60):                                     # Median „abgegeben → gemergt“: 48 h
            self.ausgeliefert(h)

    def test_ohne_beleg_steht_es_hinter_dem_grossen(self):
        g = self.prognose()
        self.assertNotIn("gebaut", g["schritte"][self.fertig_gebaut])
        self.assertGreater(g["boegen"][self.m14]["p50"], g["schritte"][self.gross]["p50"])

    def test_offene_pruefbitte_meilenstein_auf_auslieferung(self):
        self.pruefbitte(self.fertig_gebaut, vor_h=1)                # 48 h − 1 h → zwei Tage
        g = self.prognose()
        self.assertEqual(g["schritte"][self.fertig_gebaut]["gebaut"], "pruefung")
        self.assertEqual((g["boegen"][self.m14]["p50"], g["boegen"][self.m14]["p85"]), (tag(2), tag(2)))
        self.assertGreater(g["schritte"][self.gross]["p50"], tag(5))   # das große braucht weiter seine Zeit
        self.assertEqual(g["boegen"][self.m14]["start"], tag(0))

    def test_restzeit_zaehlt_ab_der_abgabe(self):
        self.pruefbitte(self.fertig_gebaut, vor_h=30)               # 48 h − 30 h → ein Tag
        self.assertEqual(self.prognose()["boegen"][self.m14]["p50"], tag(1))
        with db.schreiben(self.con):
            self.con.execute("UPDATE pruefung SET angefragt_utc = ? WHERE aufgabe_id = ?", (um(-200), self.fertig_gebaut))
        self.assertEqual(self.prognose()["boegen"][self.m14]["p50"], tag(1))   # überfällig: frühestens morgen

    def test_buendel_und_pruefgrund(self):
        for bezug, art in (("stapel:buendel", "buendel"), ("pruefung:P1", "pruefung")):
            with self.subTest(bezug=bezug):
                aid = self.paket("Gebaut " + art, rang=2)                 # ebenfalls hinter dem großen bei CC1
                self.grund(aid, bezug, vor_h=1)
                g = self.prognose()["schritte"][aid]
                self.assertEqual((g["gebaut"], g["p50"]), (art, tag(2)))

    def test_lauf_auf_seinem_stand(self):
        with db.schreiben(self.con):
            lid = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Gesamtlauf", status="laeuft",
                               angemeldet_utc=um(-1), aufgabe_id=self.fertig_gebaut)
            fremd = db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung="Versuch", status="laeuft",
                                 angemeldet_utc=um(-1))
        self.grund(self.fertig_gebaut, f"L{fremd}", art="lauf")
        self.assertNotIn("gebaut", self.prognose()["schritte"][self.fertig_gebaut])   # ein fremder Lauf belegt keinen Stand
        self.grund(self.fertig_gebaut, f"L{lid}", art="lauf")
        g = self.prognose()
        self.assertEqual(g["schritte"][self.fertig_gebaut]["gebaut"], "lauf")
        self.assertEqual(g["boegen"][self.m14]["p50"], tag(2))

    def test_kein_gebauter_stand(self):
        cases = {
            "rot": lambda a: self.pruefbitte(a, ergebnis="rot"),
            "läuft": lambda a: (self.pruefbitte(a), self.setze(a, status="laeuft", begonnen_utc=um(-5))),
            "Antwort offen": lambda a: (self.pruefbitte(a), self.grund(a, "TL", art="agent")),
            "fremder Lauf": lambda a: self.grund(a, "L999", art="lauf"),
        }
        for name, vorbereiten in cases.items():
            with self.subTest(name):
                aid = self.paket(name, rang=2)
                vorbereiten(aid)
                self.assertIsNone(planung.gebaut_wartet(self.con, aid))
                self.assertNotIn("gebaut", self.prognose()["schritte"][aid])

    def test_gebautes_belegt_den_bauer_nicht(self):
        danach = self.paket("Danach", bogen=self.m14, rang=3)
        vorher = self.prognose()["schritte"][danach]["p50"]
        self.pruefbitte(self.fertig_gebaut)
        self.assertLess(self.prognose()["schritte"][danach]["p50"], vorher)   # ein Paket weniger in der Reihe von CC1


class Auslieferung(Grund):
    def test_median_und_vorgabe(self):
        self.assertEqual(planung.auslieferung_s(self.con, self.pid, JETZT), planung.AUSLIEFERUNG_S)
        for h in (10, 20, 90):
            self.ausgeliefert(h)
        self.ausgeliefert(1, vor_tagen=planung.AUSLIEFERUNG_TAGE + 5)  # zu alt: zählt nicht
        self.assertEqual(planung.auslieferung_s(self.con, self.pid, JETZT), 20 * 3600)

    def test_ohne_messung_ein_tag(self):
        aid = self.paket("Gebaut")
        self.paket("Groß", groesse="L", rang=1)
        self.pruefbitte(aid, vor_h=1)
        self.assertEqual(self.prognose()["schritte"][aid]["p50"], tag(1))


class NichtZugeteilt(Grund):
    raten = {}                                                       # alle: ein Paket je Tag

    def setUp(self):
        super().setUp()
        for i in range(3):
            self.paket(f"CC1-{i}", rang=1)
        for i in range(2):
            self.paket(f"CC2-{i}", agent="CC2", rang=1)
        self.frei = self.paket("Frei", agent=None, rang=5)

    def test_wartet_auf_den_naechsten_freien_coder(self):
        self.assertEqual(self.prognose()["schritte"][self.frei]["p50"], tag(3))   # CC2 ist nach zwei Tagen frei

    def test_freier_coder_sofort(self):
        kern.agent_neu(self.con, self.pid, "CC3")
        self.assertEqual(self.prognose()["schritte"][self.frei]["p50"], tag(1))

    def test_mehrere_freie_verteilen_sich(self):
        zwei = self.paket("Frei 2", agent=None, rang=6)
        g = self.prognose()["schritte"]
        self.assertEqual((g[self.frei]["p50"], g[zwei]["p50"]), (tag(3), tag(4)))   # CC2 nimmt das erste, CC1 und CC2 sind dann gleich

    def test_rest_des_tages_nimmt_ein_freies(self):
        self.raten = {"CC2": [3]}                                    # CC2 schafft drei je Tag: am ersten Tag bleibt einer übrig
        self.assertEqual(self.prognose()["schritte"][self.frei]["p50"], tag(1))

    def test_ohne_coder_team_durchsatz(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE agent SET soll = 'aus' WHERE projekt_id = ? AND kennung IN ('CC1', 'CC2')", (self.pid,))
        self.assertEqual(self.prognose()["schritte"][self.frei]["p50"], tag(1))


class Abfragen(Grund):
    """A2261 (Gesamtlauf L4283 rot, 593 > 88 Abfragen im Leitstand): gebaut_wartet und auslieferung_s lesen für alle Pakete des
    Projekts mit festen Abfragen – die Zahl wächst nicht mit den Paketen; das Ergebnis bleibt wie mit den Einzelabfragen."""

    def gebaute(self, n):
        aus = []
        for i in range(n):
            aid = self.paket(f"Gebaut {i}")
            self.setze(aid, status="wartet")
            self.pruefbitte(aid, vor_h=1 + i % 3)
            self.grund(aid, "pruefung:P1")
            aus.append(aid)
            self.ausgeliefert(10 + i)
        return aus

    def zaehlen(self, tun):
        n = []
        self.con.set_trace_callback(n.append)
        try:
            with einmal.merken(self.con, schnappschuss=True):          # wie der Dienst je Anfrage (Leitstand, A2081)
                tun()
        finally:
            self.con.set_trace_callback(None)
        return len(n)

    def test_gleich_viele_bei_wenigen_und_vielen(self):
        self.gebaute(3)
        wenig = self.zaehlen(lambda: planung.prognose(self.con, self.pid, laeufe=5, heute=HEUTE, jetzt=JETZT))
        aus_wenig = self.zaehlen(lambda: planung.auslieferung_s(self.con, self.pid, JETZT))
        self.gebaute(30)
        viel = self.zaehlen(lambda: planung.prognose(self.con, self.pid, laeufe=5, heute=HEUTE, jetzt=JETZT))
        self.assertEqual(self.zaehlen(lambda: planung.auslieferung_s(self.con, self.pid, JETZT)), aus_wenig)
        self.assertLessEqual(viel, wenig + 2, (wenig, viel))

    def test_gleiches_ergebnis_wie_einzeln(self):
        from amw import messung
        ids = self.gebaute(4)
        daten = planung._gebaut_daten(self.con, self.pid)
        for aid in ids + [self.paket("ohne Beleg")]:
            zeile = self.con.execute("SELECT status, wartet_auf, geaendert_utc FROM aufgabe WHERE id = ?", (aid,)).fetchone()
            self.assertEqual(planung.gebaut_wartet(self.con, aid, daten, zeile), planung.gebaut_wartet(self.con, aid))
        zeilen = self.con.execute("SELECT a.id, a.status, a.wartet_auf, a.geaendert_utc" + planung.GEBAUT_SPALTEN +
                                  " FROM aufgabe a WHERE a.projekt_id = ?", (self.pid,)).fetchall()
        for merker in (False, True):                     # wie in prognose: Spalten der Paketabfrage, Gründe aus dem Merker bzw. einzeln
            with (einmal.merken(self.con, schnappschuss=True) if merker else contextlib.nullcontext()):
                aus_zeilen = planung._gebaut_daten(self.con, self.pid, zeilen)
                for z in zeilen:
                    self.assertEqual(planung.gebaut_wartet(self.con, z["id"], aus_zeilen, z), planung.gebaut_wartet(self.con, z["id"]),
                                     (merker, z["id"]))
        fertige = [r[0] for r in self.con.execute("SELECT id FROM aufgabe WHERE status = 'fertig'")]
        einzeln = sorted(messung.zeiten(self.con, self.pid, a, JETZT)["abgabe_s"] for a in fertige)
        self.assertEqual(planung.auslieferung_s(self.con, self.pid, JETZT), einzeln[len(einzeln) // 2] if len(einzeln) % 2 else
                         (einzeln[len(einzeln) // 2 - 1] + einzeln[len(einzeln) // 2]) / 2)


if __name__ == "__main__":
    unittest.main()
