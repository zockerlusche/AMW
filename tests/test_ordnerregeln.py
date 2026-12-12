"""Ordnerregeln (Paket 2782, TH169, B2892): eine Prüffunktion für Pfade – erlaubt oder abgelehnt mit Grund.
- Nichts Neues direkt in F:\\ (kein Ordner und keine Datei unmittelbar unter der Laufwerkswurzel).
- Interaktive Agenten arbeiten unter dem Projektordner oder unter dem Work-Verzeichnis (F:\\amw-work).
- -p-Plätze liegen unter der Platz-Wurzel des Projekts (AMW: F:\\amw\\arbeitsplaetze\\platz<n>) und nur auf F:.
A2827: dazu pruefen(con) mit allen Pfaden aus den Einstellungen der AMW (Projektordner da, Wurzel gegen bekannte Einträge,
Agentenordner am Ort und mit AMW-Hook, Plätze), agent_hook, und die Startprofil-Vorabprüfung (startprofil_pruefung). Ordner
im Temp-Pfad des Tests."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import tempfile
import unittest
from unittest import mock

from amw import db, einrichtung, kern, startprofil_pruefung
from amw import ordnerregeln as o

PROJEKT, WORK, PLAETZE = "F:\\amw", "F:\\amw-work", "F:\\amw\\arbeitsplaetze"


class Laufwerkswurzel(unittest.TestCase):
    def test_nichts_neues_direkt_in_f(self):
        for pfad in ("F:\\neu", "F:\\neu\\", "f:/neu", "F:\\datei.txt"):
            with self.subTest(pfad=pfad):
                r = o.neu_anlegen(pfad)
                self.assertFalse(r["erlaubt"])
                self.assertIn("Laufwerkswurzel", r["grund"])

    def test_darunter_erlaubt(self):
        self.assertTrue(o.neu_anlegen("F:\\amw-work\\amw\\temp\\x")["erlaubt"])

    def test_die_wurzel_selbst_ist_kein_neuer_ordner(self):
        self.assertFalse(o.neu_anlegen("F:\\")["erlaubt"])


class Agent(unittest.TestCase):
    def pruefen(self, pfad):
        return o.agent_ordner(pfad, projektordner=PROJEKT, work=WORK)

    def test_unter_projekt_oder_work(self):
        for pfad in ("F:\\amw\\tests", "F:\\amw-work\\sdk\\a2782", "f:/amw-work/sdk/a2782"):
            with self.subTest(pfad=pfad):
                self.assertTrue(self.pruefen(pfad)["erlaubt"], pfad)

    def test_ausserhalb_abgelehnt_mit_grund(self):
        for pfad in ("F:\\anderes\\x", "C:\\Users\\x\\amw", "F:\\amw-workx\\a", "F:\\amwx\\y"):   # kein Präfix-Trick
            with self.subTest(pfad=pfad):
                r = self.pruefen(pfad)
                self.assertFalse(r["erlaubt"])
                self.assertIn("Projektordner", r["grund"])

    def test_auch_der_agent_nie_direkt_in_f(self):
        r = o.agent_ordner("F:\\neu", projektordner="F:\\", work=WORK)
        self.assertFalse(r["erlaubt"])
        self.assertIn("Laufwerkswurzel", r["grund"])

    def test_aufwaerts_zaehlt_nicht(self):
        self.assertFalse(self.pruefen("F:\\amw-work\\..\\anderes")["erlaubt"])


class Platz(unittest.TestCase):
    def pruefen(self, pfad, wurzel=PLAETZE):
        return o.platz_ordner(pfad, platz_wurzel=wurzel)

    def test_unter_der_platz_wurzel(self):
        self.assertTrue(self.pruefen("F:\\amw\\arbeitsplaetze\\platz1")["erlaubt"])

    def test_ausserhalb_der_platz_wurzel(self):
        r = self.pruefen("F:\\amw-work\\platz1")
        self.assertFalse(r["erlaubt"])
        self.assertIn("Platz-Wurzel", r["grund"])

    def test_nur_auf_f(self):
        r = self.pruefen("D:\\plaetze\\platz1", wurzel="D:\\plaetze")
        self.assertFalse(r["erlaubt"])
        self.assertIn("F:", r["grund"])

    def test_ohne_platz_wurzel_abgelehnt(self):
        r = self.pruefen("F:\\amw\\arbeitsplaetze\\platz1", wurzel="")
        self.assertFalse(r["erlaubt"])
        self.assertIn("Platz-Wurzel", r["grund"])


# --- A2827 -------------------------------------------------------------------------------------------

def hook_einrichten(ordner, ziel=None):
    """Claude-Einstellungen mit einem SessionStart-Hook auf amw-hook.py (ziel: anderer AMW-Ordner, z. B. ein Entwicklungsbaum)."""
    os.makedirs(os.path.join(ordner, ".claude"), exist_ok=True)
    befehl = f'python "{os.path.join(ziel or einrichtung.WURZEL, "amw-hook.py")}"'
    with open(os.path.join(ordner, ".claude", "settings.local.json"), "w", encoding="utf-8") as f:
        json.dump({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": befehl}]}]}}, f)


class GrundStart(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        p = mock.patch("amw.steuerung._claude_einstellungen", return_value=os.path.join(self.tmp.name, "keine.json"))
        p.start()
        self.addCleanup(p.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        self.amw = self.ordner("amw")
        self.work = self.ordner("amw-work")
        with db.schreiben(self.con):
            self.pid = db.einfuegen(self.con, "projekt", name="AMW", angelegt_utc=db.jetzt(),
                                    einstellungen=json.dumps({"ordner": self.amw, "platz_wurzel": self.work, "plaetze": 2}))
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        self.dev = self.ordner("amw-work", "dev")
        hook_einrichten(self.dev)
        self.agent("CC1", ordner=self.dev)
        lauf = mock.patch("amw.steuerung.laeuft", return_value=False)
        self.laeuft = lauf.start()
        self.addCleanup(lauf.stop)

    def ordner(self, *teile):
        p = os.path.join(self.tmp.name, "laufwerk", *teile)
        os.makedirs(p, exist_ok=True)
        return p

    def agent(self, kennung, **werte):
        with db.schreiben(self.con):
            self.con.execute(f"UPDATE agent SET {', '.join(k + ' = ?' for k in werte)} WHERE projekt_id = ? AND kennung = ?",
                             (*werte.values(), self.pid, kennung))

    def ergebnis(self, kennung="CC1"):
        return startprofil_pruefung.pruefen(self.con, self.pid, kennung)

    def je(self, r):
        return {b["pruefung"]: b for b in r["befunde"]}


class AgentHook(GrundStart):
    """Die ergänzte Ordnerregel: der Agentenordner hat den AMW-Hook, der auf den AMW-Ordner zeigt."""
    def test_hook_da(self):
        self.assertEqual(o.agent_hook(self.dev), {"erlaubt": True, "grund": ""})

    def test_hook_fehlt(self):
        r = o.agent_hook(self.ordner("amw-work", "ohne"))
        self.assertFalse(r["erlaubt"])
        self.assertIn("fehlt der AMW-Hook", r["grund"])

    def test_hook_aus_entwicklungsbaum_zaehlt_nicht(self):
        baum = self.ordner("amw-work", "baum")
        hook_einrichten(baum, ziel=self.ordner("amw-work", "anderer-amw"))
        r = o.agent_hook(baum)
        self.assertFalse(r["erlaubt"])
        self.assertIn("zeigt nicht auf den AMW-Ordner", r["grund"])

    def test_projektordner_selbst_ist_erlaubt(self):
        """Ein Agent im Projektordner selbst (F:\\amw liegt direkt in F:\\) – der Ordner ist da, nichts Neues (TH169)."""
        self.assertTrue(o.agent_ordner("F:\\amw", projektordner="F:\\amw", work="F:\\amw-work")["erlaubt"])
        self.assertTrue(o.agent_ordner("F:\\amw-work", projektordner="F:\\amw", work="F:\\amw-work")["erlaubt"])
        self.assertFalse(o.agent_ordner("F:\\neu", projektordner="F:\\", work="F:\\amw-work")["erlaubt"])


class Startprofil(GrundStart):
    def test_alles_gruen_start_ja(self):
        r = self.ergebnis()
        self.assertTrue(r["start"], r)
        self.assertEqual({b["befund"] for b in r["befunde"]}, {"ok"})
        self.assertEqual(set(self.je(r)), set(startprofil_pruefung.PRUEFUNGEN))
        self.assertTrue(all(b["grund"] for b in r["befunde"]))

    def test_laeuft_schon(self):
        self.laeuft.return_value = True
        r = self.ergebnis()
        self.assertFalse(r["start"])
        self.assertIn("läuft schon", self.je(r)["laeuft"]["grund"])

    def test_ordner_fehlt_oder_leer(self):
        self.agent("CC1", ordner=os.path.join(self.work, "weg"))
        r = self.ergebnis()
        self.assertFalse(r["start"])
        self.assertEqual(self.je(r)["ordner"]["befund"], "rot")
        self.agent("CC1", ordner="")
        self.assertIn("kein Ordner", self.je(self.ergebnis())["ordner"]["grund"])

    def test_ordner_am_falschen_ort(self):
        draussen = self.ordner("irgendwo", "x")
        hook_einrichten(draussen)
        self.agent("CC1", ordner=draussen)
        r = self.ergebnis()
        self.assertFalse(r["start"])
        self.assertEqual(self.je(r)["ort"]["befund"], "rot")
        self.assertIn("Projektordner", self.je(r)["ort"]["grund"])

    def test_zwilling_unter_fremdem_live_ordner(self):
        with mock.patch("amw.steuerung.zwilling", return_value="im Ordner X arbeitet gerade SP1 aus Projekt Spiel – fremder Live-Ordner"):
            r = self.ergebnis()
        self.assertFalse(r["start"])
        self.assertIn("fremder Live-Ordner", self.je(r)["zwilling"]["grund"])

    def test_ohne_hook_mit_einrichte_befehl(self):
        ohne = self.ordner("amw-work", "ohne")
        self.agent("CC1", ordner=ohne)
        r = self.ergebnis()
        self.assertFalse(r["start"])
        self.assertIn("einrichten agenten-ordner", self.je(r)["hook"]["grund"])

    def test_geheimnis_im_profil_ohne_wert(self):
        self.agent("CC1", startsatz="Lies weiter. Schlüssel: sk-ant-" + "a" * 30)
        r = self.ergebnis()
        self.assertFalse(r["start"])
        g = self.je(r)["geheimnis"]
        self.assertIn("anthropic", g["grund"])                                                  # Art aus amw/geheimnis.py (Paket 2826)
        self.assertNotIn("sk-ant-", g["grund"])

    def test_aendert_nichts(self):
        datei = os.path.join(self.dev, ".claude", "settings.local.json")
        with open(datei, encoding="utf-8") as f:
            vorher = f.read()
        self.ergebnis()
        with open(datei, encoding="utf-8") as f:
            self.assertEqual(f.read(), vorher)
        self.assertEqual(self.con.execute("SELECT count(*) FROM plan_ereignis").fetchone()[0], 0)


class GrundPruefen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.wurzel = os.path.join(self.tmp.name, "laufwerk")                    # steht für F:\
        u = mock.patch.dict(os.environ, {"AMW_DB": os.path.join(self.tmp.name, "amw.db")})
        u.start()
        self.addCleanup(u.stop)
        for k in ("AMW_AGENT", "AMW_PROJEKT"):
            os.environ.pop(k, None)
        p = mock.patch("amw.steuerung._claude_einstellungen", return_value=os.path.join(self.tmp.name, "keine.json"))
        p.start()
        self.addCleanup(p.stop)
        self.con = db.anlegen(os.environ["AMW_DB"])
        self.addCleanup(self.con.close)
        self.amw = self.ordner("amw")
        self.work = self.ordner("amw-work")
        self.spiel = self.ordner("Spiel")
        self.pid = self.projekt("AMW", self.amw, platz_wurzel=self.work)        # Plätze prüft test_plaetze (Laufwerk F: fest)
        self.p2 = self.projekt("Spiel", self.spiel)
        kern.agent_neu(self.con, self.pid, "TL", rolle="lead")
        kern.agent_neu(self.con, self.pid, "CC1")
        kern.agent_neu(self.con, self.p2, "SP1")
        self.dev = self.ordner("amw-work", "dev")
        hook_einrichten(self.dev)
        self.agent(self.pid, "CC1", ordner=self.dev)

    def ordner(self, *teile):
        p = os.path.join(self.wurzel, *teile)
        os.makedirs(p, exist_ok=True)
        return p

    def projekt(self, name, repo, **einst):
        with db.schreiben(self.con):
            return db.einfuegen(self.con, "projekt", name=name, angelegt_utc=db.jetzt(), einstellungen=json.dumps({"ordner": repo, **einst}))   # wie amw projekt ordner

    def agent(self, pid, kennung, **werte):
        with db.schreiben(self.con):
            self.con.execute(f"UPDATE agent SET {', '.join(k + ' = ?' for k in werte)} WHERE projekt_id = ? AND kennung = ?",
                             (*werte.values(), pid, kennung))

    def verstoesse(self, regel=None):
        return [(b["regel"], b["pfad"]) for b in o.pruefen(self.con) if not b["ok"] and (regel is None or b["regel"] == regel)]


class AusDenEinstellungen(GrundPruefen):
    def test_alles_in_ordnung(self):
        befunde = o.pruefen(self.con)
        self.assertEqual(self.verstoesse(), [], befunde)
        self.assertEqual({b["regel"] for b in befunde}, set(o.REGELN))                # je Regel ein Ergebnis
        self.assertTrue(all(b["grund"] for b in befunde))

    def test_projektordner_fehlt(self):
        with db.schreiben(self.con):
            self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"ordner": os.path.join(self.wurzel, "weg")}), self.p2))
        self.assertEqual(self.verstoesse("projektordner"), [("projektordner", os.path.join(self.wurzel, "weg"))])

    def test_neues_in_der_wurzel(self):
        fremd = self.ordner("neu-hier")
        with open(os.path.join(self.wurzel, "notiz.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        self.assertEqual(sorted(p for _, p in self.verstoesse("wurzel")), sorted([fremd, os.path.join(self.wurzel, "notiz.txt")]))

    def test_agentenordner_ausserhalb_und_ohne_hook(self):
        draussen = self.ordner("irgendwo")
        hook_einrichten(draussen)
        self.agent(self.pid, "TL", ordner=draussen)
        ohne = self.ordner("amw", "ohne-hook")
        self.agent(self.p2, "SP1", ordner=ohne)                                                  # unter einem fremden Projekt
        v = self.verstoesse("agentenordner")
        self.assertIn(("agentenordner", draussen), v)
        self.assertIn(("agentenordner", ohne), v)
        self.assertEqual(self.verstoesse("agentenhook"), [("agentenhook", ohne)])
        hook_einrichten(ohne, ziel=self.ordner("amw-work", "baum"))                                # Hook aus einem Entwicklungsbaum
        self.assertEqual(self.verstoesse("agentenhook"), [("agentenhook", ohne)])

    def test_entfernte_und_chat_agenten_zaehlen_nicht(self):
        self.agent(self.pid, "TL", ordner=self.ordner("irgendwo"), arbeitsweise="chat")
        self.agent(self.p2, "SP1", ordner=self.ordner("auch-draussen"), entfernt_utc=db.jetzt())
        self.assertEqual(self.verstoesse("agentenordner"), [])

    def test_plaetze_mit_wurzel_auf_f(self):
        """Ein Projekt mit Plätzen: Platz-Wurzel eingetragen und jeder Platz nach o.platz_ordner (unter der Wurzel, nur auf F:)."""
        def plaetze(einst):
            with db.schreiben(self.con):
                self.con.execute("UPDATE projekt SET einstellungen = ? WHERE id = ?", (json.dumps({"ordner": self.amw, "plaetze": 2, **einst}), self.pid))
            return self.verstoesse("plaetze")
        self.assertEqual(plaetze({}), [("plaetze", None)])                                                 # keine Platz-Wurzel
        self.assertEqual(plaetze({"platz_wurzel": "F:\\amw\\arbeitsplaetze"}), [])
        self.assertEqual(plaetze({"platz_wurzel": "D:\\plaetze"}), [("plaetze", "D:\\plaetze\\platz1"), ("plaetze", "D:\\plaetze\\platz2")])

    def test_aendert_nichts(self):
        vorher = sorted(os.listdir(self.wurzel))
        o.pruefen(self.con)
        self.assertEqual(sorted(os.listdir(self.wurzel)), vorher)


if __name__ == "__main__":
    unittest.main()
