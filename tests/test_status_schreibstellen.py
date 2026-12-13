"""A2927 (TH200 J1): Alle Schreibstellen des Meilenstein-Status laufen über den Sollwert (planung.bogen_soll, A2926). Ein Aufrufer
nennt nur noch seine Entscheidung (Plan-Ja → aktiv, Abnahme → fertig, verwerfen, zurückstellen); sie steht im Verlauf
(plan_ereignis bogen_status). Gespeichert wird, was die Sollwert-Funktion daraus und aus den Arbeitsgängen ergibt. Keine Stelle
schreibt bogen.status selbst – außer dem einen Schreiber in amw/planung.py."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import inspect
import os
import re

from amw import db, kern, planansicht, planung
from tests.test_leitstand_daten import Grund

AMW = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "amw")


class Schreiber(Grund):
    def bid(self, **kw):
        return planung.bogen_neu(self.con, self.pid, "TL", "Kern", ziel="Z", abnahme="Vorführung", **kw)

    def gespeichert(self, bid):
        return planung.bogen_zeile(self.con, self.pid, bid)["status"]

    def entscheidungen(self, bid):
        return [t for (t,) in self.con.execute("SELECT text FROM plan_ereignis WHERE bogen_id = ? AND art = 'bogen_status' ORDER BY id",
                                               (bid,))]

    def test_gespeichert_wird_der_sollwert_nicht_der_uebergebene_wert(self):
        """Entscheidung „geplant“, aber ein Arbeitsgang läuft schon: der Sollwert ist aktiv – das wird gespeichert."""
        bid = self.bid()
        aid = self.paket("läuft schon", bogen=bid)
        self.setzen(aid, status="laeuft", begonnen_utc=db.jetzt())
        r = planung.bogen_status(self.con, self.pid, "TL", bid, "geplant") or {}
        self.assertEqual(self.gespeichert(bid), "aktiv")
        self.assertEqual(self.gespeichert(bid), planung.bogen_soll(self.con, bid)[0])
        self.assertEqual((r["entscheidung"], r["status"]), ("geplant", "aktiv"))
        self.assertIn("begonnen", r["grund"])
        self.assertEqual(self.entscheidungen(bid)[-1], "geplant → geplant")              # die Entscheidung steht im Verlauf

    def test_entscheidungen_der_aufrufer_landen_als_sollwert(self):
        bid = self.bid(zieldatum="2027-03-01")
        for entscheidung, erwartet in (("aktiv", "aktiv"), ("zurueckgestellt", "zurueckgestellt"), ("aktiv", "aktiv"),
                                       ("verworfen", "verworfen")):
            with self.subTest(entscheidung=entscheidung):
                r = planung.bogen_status(self.con, self.pid, "TL", bid, entscheidung) or {}
                self.assertEqual((r["status"], self.gespeichert(bid)), (erwartet, erwartet))
        self.assertEqual(planung.bogen_zeile(self.con, self.pid, bid)["baseline_datum"], "2027-03-01")   # beim Aktivieren eingefroren

    def test_fertig_setzt_fertig_utc_und_zuruecknehmen_leert_es(self):
        bid = self.bid()
        planung.bogen_status(self.con, self.pid, kern.ENTWICKLER, bid, "fertig", erzwingen=True)
        b = planung.bogen_zeile(self.con, self.pid, bid)
        self.assertEqual(b["status"], "fertig")
        self.assertTrue(b["fertig_utc"])
        planansicht.abnahme_zuruecknehmen(self.con, self.pid, kern.ENTWICKLER, bid, "Knopf fehlt")
        b = planung.bogen_zeile(self.con, self.pid, bid)
        self.assertEqual((b["status"], b["fertig_utc"]), ("aktiv", None))
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis WHERE bogen_id = ? AND art = ?",
                                          (bid, planung.ABGLEICH)).fetchone()[0], 0)    # eine Entscheidung, keine Korrektur

    def test_pruefungen_bleiben(self):
        bid = self.bid()
        self.paket("offen", bogen=bid)
        with self.assertRaisesRegex(kern.AmwFehler, "offenes Paket"):
            planung.bogen_status(self.con, self.pid, "TL", bid, "fertig")
        with self.assertRaises(kern.AmwFehler):
            planung.bogen_status(self.con, self.pid, "TL", bid, "laeuft")
        self.assertEqual(self.gespeichert(bid), "geplant")
        self.assertEqual(self.entscheidungen(bid), [])


class Quelltext(Grund):
    """Keine zweite Schreibstelle: bogen.status schreibt nur _soll_setzen in planung.py; die Aufrufer rufen bogen_status."""

    def test_nur_ein_schreiber_fuer_bogen_status(self):
        stellen = []
        for name in sorted(os.listdir(AMW)):
            if not name.endswith(".py"):
                continue
            with open(os.path.join(AMW, name), encoding="utf-8") as f:
                quelle = f.read()
            for m in re.finditer(r"UPDATE bogen SET ([^\"]*)", quelle):
                if "status" in m.group(1) or "{" in m.group(1):
                    stellen.append(name)
        self.assertEqual(sorted(set(stellen)), ["planung.py"])
        writer = inspect.getsource(planung._soll_setzen)
        self.assertIn("UPDATE bogen SET", writer)
        for f in (planung.bogen_status, planung._soll_schreiben, planansicht.abnahme_zuruecknehmen):
            with self.subTest(f=f.__name__):
                self.assertNotIn("UPDATE bogen", inspect.getsource(f))

    def test_aufrufer_gehen_ueber_den_zentralen_schreiber(self):
        for name in ("cli.py", "aktionen.py", "reihenfolge.py", "planautomatik.py", "planansicht.py", "projektweg_seite.py"):
            with open(os.path.join(AMW, name), encoding="utf-8") as f:
                quelle = f.read()
            with self.subTest(datei=name):
                self.assertIn("planung.bogen_status(", quelle)
                self.assertNotRegex(quelle, r"UPDATE bogen SET[^\"]*status")
