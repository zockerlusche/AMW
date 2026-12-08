"""A2717 (SweepIt3D R87, CCswTL A2662): Bündel rot → Befund „rot“ für a2662@6988e8e; danach eine neue GRÜNE Prüfung auf genau diesem
SHA – das Paket ist wieder Kandidat. befund_offen verglich nur den Kopf; der Docstring verspricht „bis neuer Stand (neue grüne Prüfung
bzw. neuer Kopf)“. Zählt nur eine echte Prüfung nach dem Befund: nicht die eines Bündel-Zweigs, nicht die der AMW, nicht eine ältere."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json

from amw import buendel_auslieferung as ba, db
from tests.test_leitstand_daten import Grund

SHA = "6988e8e" + "0" * 33


class BefundUndNeuePruefung(Grund):
    def befund(self, aid, zeit, kopf=SHA, art="rot"):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=zeit, von="AMW", art=ba.BEFUND, aufgabe_id=aid,
                         text=json.dumps({"aufgabe": aid, "art": art, "kopf": kopf}))

    def pruefung(self, aid, ergebnis_utc, sha=SHA, zweig="a2662", bauer="CC1", ergebnis="gruen"):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "pruefung", projekt_id=self.pid, aufgabe_id=aid, zweig=zweig, sha=sha, bauer=bauer, pruefer="TL",
                         ergebnis=ergebnis, angefragt_utc=ergebnis_utc, ergebnis_utc=ergebnis_utc)

    def test_neue_gruene_pruefung_gleicher_sha_hebt_den_befund_auf(self):
        a = self.paket("Wartezeit")
        self.pruefung(a, "2026-12-08T10:00:00Z")                                 # die alte Prüfung vor dem Bündel
        self.befund(a, "2026-12-08T11:00:00Z")
        self.assertEqual(ba.befund_offen(self.con, self.pid, a, SHA), "rot")    # bleibt draußen
        self.pruefung(a, "2026-12-08T12:00:00Z")                                 # P1680 GRÜN auf genau diesem SHA
        self.assertIsNone(ba.befund_offen(self.con, self.pid, a, SHA))          # wieder Kandidat

    def test_zaehlt_nicht(self):
        a = self.paket("Wartezeit")
        self.befund(a, "2026-12-08T11:00:00Z")
        self.pruefung(a, "2026-12-08T12:00:00Z", zweig="buendel-0.41.3")         # Prüfung des Bündels
        self.pruefung(a, "2026-12-08T12:01:00Z", bauer="AMW")                    # Prüfung der AMW
        self.pruefung(a, "2026-12-08T12:02:00Z", sha="f" * 40)                   # anderer Stand
        self.pruefung(a, "2026-12-08T12:03:00Z", ergebnis="rot")                 # nicht grün
        self.assertEqual(ba.befund_offen(self.con, self.pid, a, SHA), "rot")

    def test_neuer_befund_nach_der_gruenen_pruefung_gilt_wieder(self):
        a = self.paket("Wartezeit")
        self.befund(a, "2026-12-08T11:00:00Z")
        self.pruefung(a, "2026-12-08T12:00:00Z")
        self.befund(a, "2026-12-08T13:00:00Z")                                   # das nächste Bündel ist wieder rot
        self.assertEqual(ba.befund_offen(self.con, self.pid, a, SHA), "rot")


if __name__ == "__main__":
    import unittest
    unittest.main()
