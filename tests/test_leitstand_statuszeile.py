"""A2225: Statuszeile im Leitstand v4 als ein Satz (amw/leitstand_statuszeile.py) – Werte und Text-Schlüssel, keine sichtbaren Texte;
der Zustand kommt aus der AMW selbst (B2907)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import datetime
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import arbeitspaket as ap, db, kern, leitstand_statuszeile as sz, pause, waechter

JETZT = datetime.datetime(2026, 11, 28, 10, 0, tzinfo=datetime.timezone.utc)
FELDER = {"zustand", "grund", "grund_text", "seit_utc", "bis_utc", "anzahl", "fragen_offen", "schalter", "schluessel", "grund_schluessel"}


def um(minuten):
    return (JETZT + datetime.timedelta(minutes=minuten)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Statuszeile(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.ordner.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.ordner.name, "amw.db"), "LOCALAPPDATA": os.path.join(self.ordner.name, "lad")})
        u.start()
        self.addCleanup(u.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="P", angelegt_utc=db.jetzt(), einstellungen="{}")
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.pid, "CC2")

    def zeile(self):
        return sz.statuszeile(self.con, self.pid, jetzt=JETZT)

    def aufgabe(self, titel, agent: str | None = "CC1", **spalten):
        aid = kern.aufgabe_neu(self.con, self.pid, "TL", titel, agent=agent)
        if spalten:
            with db.schreiben(self.con):
                self.con.execute(f"UPDATE aufgabe SET {', '.join(k + ' = ?' for k in spalten)} WHERE id = ?", (*spalten.values(), aid))
        return aid

    def headless(self, titel, zustand, begonnen):
        aid = self.aufgabe(titel, agent=None)
        ap.setzen(self.con, self.pid, "TL", aid, art="p")
        with db.schreiben(self.con):
            self.con.execute("UPDATE paket SET zustand = ? WHERE aufgabe_id = ?", (zustand, aid))
            self.con.execute("UPDATE aufgabe SET status = ?, begonnen_utc = ? WHERE id = ?", (ap.spiegel(zustand), begonnen, aid))
        return aid

    def lauf(self, beschreibung, start, status="laeuft", ende=None):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "lauf", projekt_id=self.pid, agent="CC1", beschreibung=beschreibung, status=status,
                                angemeldet_utc=start, start_utc=start, ende_utc=ende)

    def frage(self, zeit, an="entwickler", **spalten):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "frage", projekt_id=self.pid, an=an, von="TL", zeit_utc=zeit, kurz="Welche Farbe?", **spalten)

    def halt(self, wer, seit, von="AMW", text="Wochenlimit bei 96 %"):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "sperre", projekt_id=self.pid, art="halt", gilt_fuer=wer, von=von, text=text, seit_utc=seit)

    # --- Form ------------------------------------------------------------------------------------------------------------

    def test_ruhig_ohne_alles(self):
        z = self.zeile()
        self.assertEqual(set(z), FELDER)
        self.assertEqual((z["zustand"], z["grund"], z["seit_utc"], z["grund_schluessel"]), ("ruhig", None, None, None))
        self.assertEqual((z["schluessel"], z["schalter"], z["fragen_offen"]), ("leitstand.status.ruhig", "an", 0))

    def test_ruhig_seit_dem_letzten_ende(self):
        self.lauf("Gesamtlauf", um(-90), status="fertig", ende=um(-60))
        self.aufgabe("Erledigt", status="fertig", fertig_utc=um(-30), beleg="abc1234")
        self.assertEqual(self.zeile()["seit_utc"], um(-30))

    def test_schluessel_passen_zu_den_listen(self):
        z = self.zeile()
        self.assertIn(z["zustand"], sz.ZUSTAENDE)
        self.lauf("Gesamtlauf", um(-5))
        z = self.zeile()
        self.assertIn(z["grund"], sz.GRUENDE)
        self.assertEqual(z["grund_schluessel"], "leitstand.status.grund.lauf")

    # --- Arbeitet --------------------------------------------------------------------------------------------------------

    def test_arbeitet_seit_dem_aeltesten_stueck(self):
        self.aufgabe("Anmeldung", status="laeuft", begonnen_utc=um(-15))
        self.headless("Texte", "abnahme", um(-40))
        self.lauf("Gesamtlauf", um(-5))
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["seit_utc"], z["anzahl"]), ("arbeitet", "headless", um(-40), 3))

    def test_headless_nicht_doppelt_und_gemergt_arbeitet_nicht(self):
        self.headless("Texte", "laeuft", um(-20))
        self.headless("Fertig gebaut", "merge_reihe", um(-90))
        z = self.zeile()
        self.assertEqual((z["grund"], z["anzahl"], z["seit_utc"]), ("headless", 1, um(-20)))

    def test_aufgabe_des_menschen_ist_keine_arbeit_der_amw(self):
        self.aufgabe("Ansehen", agent=kern.ENTWICKLER, status="laeuft", begonnen_utc=um(-9))
        self.assertEqual(self.zeile()["zustand"], "ruhig")

    def test_arbeitet_zaehlt_offene_fragen_mit(self):
        self.aufgabe("Anmeldung", status="laeuft", begonnen_utc=um(-15))
        self.frage(um(-3))
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["fragen_offen"]), ("arbeitet", "fenster", 1))

    # --- Wartet auf den Menschen -----------------------------------------------------------------------------------------

    def test_wartet_mensch_nur_offene_ungeparkte_fragen_an_ihn(self):
        self.frage(um(-50))
        self.frage(um(-20))
        self.frage(um(-90), an="tl")
        self.frage(um(-80), geparkt_utc=um(-70))
        self.frage(um(-100), status="beantwortet")
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["seit_utc"], z["anzahl"], z["fragen_offen"]), ("wartet_mensch", "frage", um(-50), 2, 2))

    # --- Halt, Pause, Wartung, Schalter ----------------------------------------------------------------------------------

    def test_wochenlimit_halt(self):
        self.lauf("Gesamtlauf", um(-5))
        self.halt("CC1", um(-12))
        self.halt("CC2", um(-10))
        self.halt("CC1", um(-30), von="TL", text="Wochenlimit von Hand")      # kein Halt der AMW
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["seit_utc"], z["anzahl"]), ("limit", "wochenlimit", um(-12), 2))
        self.assertEqual(z["grund_text"], "Wochenlimit bei 96 %")

    def test_aufgehobener_halt_zaehlt_nicht(self):
        h = self.halt("CC1", um(-12))
        with db.schreiben(self.con):
            self.con.execute("UPDATE sperre SET aufgehoben_utc = ? WHERE id = ?", (um(-1), h))
        self.assertEqual(self.zeile()["zustand"], "ruhig")

    def test_pause_von_hand_mit_grund_und_ende(self):
        bis = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.halt("CC1", um(-12))
        pause.an(self.con, self.pid, kern.ENTWICKLER, bis=bis, grund="Mittag")
        z = sz.statuszeile(self.con, self.pid)
        self.assertEqual((z["zustand"], z["grund"], z["grund_text"], z["bis_utc"]), ("pause", "von_hand", "Mittag", bis))
        self.assertTrue(z["seit_utc"])
        self.assertEqual(z["schluessel"], "leitstand.status.pause")

    def test_pause_mit_abgelaufenem_ende_gilt_nicht(self):
        with db.schreiben(self.con):
            db.einfuegen(self.con, "plan_ereignis", projekt_id=self.pid, zeit_utc=um(-60), von="TL", art="pause_an",
                         text=json.dumps({"art": "pause_an", "bis": um(-1), "grund": "kurz"}))
        self.assertEqual(self.zeile()["zustand"], "ruhig")

    def test_waechter_pause_nach_zweimal_unklar(self):
        waechter.pause_an("zweimal unklar")
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["grund_text"]), ("pause", "unklar", "zweimal unklar"))

    def test_wartung_vor_pause(self):
        waechter.pause_an("zweimal unklar")
        waechter.wartung_an("Auslieferung 1.204.0", kette=os.getpid())
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["grund_text"]), ("wartung", "auslieferung", "Auslieferung 1.204.0"))
        waechter.wartung_an("Umbau")
        self.assertEqual(self.zeile()["grund"], "von_hand")

    def test_schalter_aus_ist_nur_ein_wert(self):
        """A2430 (B2985): der Schalter sperrt seit A2419 nichts – „aus“ ist kein Zustand mehr, die Wartung zeigt sich wie sonst."""
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"schalter": "aus"}), self.pid))
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["schalter"]), ("ruhig", None, "aus"))
        waechter.wartung_an("Umbau")
        z = self.zeile()
        self.assertEqual((z["zustand"], z["grund"], z["schalter"]), ("wartung", "von_hand", "aus"))
        self.assertNotIn("aus", sz.ZUSTAENDE)

    def test_probe_ist_nur_ein_wert(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"schalter": "probe"}), self.pid))
        z = self.zeile()
        self.assertEqual((z["zustand"], z["schalter"]), ("ruhig", "probe"))

    def test_keine_sichtbaren_texte(self):
        """Nur Schlüssel und Werte aus den Quellen – kein eigener Satz der Statuszeile."""
        self.lauf("Gesamtlauf", um(-5))
        z = self.zeile()
        for feld in ("zustand", "grund", "schluessel", "grund_schluessel"):
            self.assertRegex(z[feld], r"^[a-z_.]+$")
        self.assertIsNone(z["grund_text"])


if __name__ == "__main__":
    unittest.main()
