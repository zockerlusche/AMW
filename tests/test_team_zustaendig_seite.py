"""A1612: das Altfeld agent.grenzen ist aufgeräumt – die Team-Ansicht liest „Zuständig für“ jetzt unter seinem Namen (zustaendig,
nicht mehr als „grenzen“) und zeigt sie wie vorher; die Daten der Startseite und der Einstellungen tragen kein „grenzen“ mehr."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import db, kern, workbench
from tests.rundgang import Rundgang


class TeamZustaendig(Rundgang):
    def daten(self):                                                     # TL (Lead) legt schon das Gerüst an
        kern.agent_neu(self.con, self.pid, "Maler", rolle="Grafik", zustaendig="Karten-Look und Sprites")
        kern.agent_neu(self.con, self.pid, "Leer")
        with db.schreiben(self.con):                       # A2373: das Team zeigt nur Agenten, die laufen sollen (soll = aus fehlt dort)
            self.con.execute("UPDATE agent SET soll = 'an' WHERE projekt_id = ? AND kennung IN ('Maler', 'Leer')", (self.pid,))

    def test_daten_ohne_altnamen(self):
        a = {x["kennung"]: x for x in workbench.daten_start(self.con, self.pid)["agenten"]}
        self.assertEqual(a["Maler"]["zustaendig"], "Karten-Look und Sprites")
        self.assertNotIn("grenzen", a["Maler"])
        e = {x["kennung"]: x for x in workbench.daten_einstellungen(self.con, self.pid)["agenten"]}
        self.assertEqual(e["Maler"]["zustaendig"], "Karten-Look und Sprites")
        self.assertNotIn("grenzen", e["Maler"])

    def test_team_zeigt_keine_rollen(self):
        """A2381 (Mockup v5, B2953): im Team je Agent nur Fakten-Status, Bezug und Gedächtnis – die Zuständigkeit (Rollentext) steht in den
        Einstellungen des Agenten, nicht mehr in der Zeile (vorher A2373: test_team_zeigt_zustaendigkeit_wie_vorher)."""
        for g in ("pc", "handy"):
            with self.subTest(g=g):
                self.groesse(g)
                self.oeffnen("start", "document.querySelector('#team [data-k=Maler]')")
                self.assertNotIn("Karten-Look und Sprites", self.tab.js("document.querySelector('#team [data-k=Maler]').innerText"))
                self.assertFalse(self.tab.js("!!document.querySelector('#team .ls-auf')"))
