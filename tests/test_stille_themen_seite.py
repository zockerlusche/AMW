"""Freigegebenes Thema bleibt nie still liegen (Paket 2738) auf der Seite: Projektweg Schritt 1 zeigt an jeder freigegebenen Themenzeile den
echten Plan-Zustand (Plan läuft / Plan wartet auf dich / Vermerk: nichts zu bauen / in M<n> / freigegeben · noch kein Plan), Schritt 2
nennt wartende Pläne, „Für dich“ zeigt die zwei neuen Fragen (Jetzt planen / Nichts zu bauen; Ja, anlegen / Neu planen).
Rundgang in allen Größen und Themen (Bilder mit AMW_RUNDGANG_BILDER)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import copy
import unittest

from amw import db, kern, planer, planung, themen
from tests.rundgang import Rundgang
from tests.test_planer import ERGEBNIS

SCHRITT1 = "(function k(){const b = document.querySelector('.pjw-schritt[data-schritt=konzept]'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); else if (!b) setTimeout(k, 50)})()"


class Seite(Rundgang):
    def daten(self):
        super().daten()
        m = planung.bogen_neu(self.con, self.pid, kern.ENTWICKLER, "Bestand")
        self.t = {}
        for name in ("Im Meilenstein", "Plan wartet", "Nichts zu bauen", "Plan läuft", "Noch kein Plan"):
            tid = themen.neu(self.con, self.pid, "TL", name, pfleger="CC1")
            themen.pflegen(self.con, self.pid, "CC1", tid, f"{name}: so soll es sein.")
            themen.freigeben(self.con, self.pid, kern.ENTWICKLER, tid)
            self.t[name] = tid
        a = planung.schritt_setzen(self.con, self.pid, "TL", titel="Gebaut", agent="CC1", bogen_id=m)
        themen.verweise_setzen(self.con, self.pid, "TL", a, [f"TH{self.t['Im Meilenstein']}"])
        planer.entwurf_eintragen(self.con, self.pid, self.t["Plan wartet"], 1, copy.deepcopy(ERGEBNIS), modell="sonnet", usd=0.42, lauf=7)
        themen.nichts_zu_bauen(self.con, self.pid, kern.ENTWICKLER, f"TH{self.t['Nichts zu bauen']}", "Für dich: nichts zu bauen")
        with db.schreiben(self.con):
            planer._ereignis(self.con, self.pid, "AMW", planer.ANGESTOSSEN, self.t["Plan läuft"], fassung=1, modell="sonnet")
        tt = {t["id"]: t for t in themen.liste(self.con, self.pid)}
        e = planer.letzter_entwurf(self.con, self.pid, self.t["Plan wartet"])
        planer._plan_frage(self.con, self.pid, tt[self.t["Plan wartet"]], e)
        planer._still_frage(self.con, self.pid, tt[self.t["Noch kein Plan"]], 1, "der Planer ist für dieses Projekt ausgeschaltet")

    def test_schritt_1_zeigt_den_plan_zustand(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-schritt[data-schritt=konzept]')")
        self.tab.js(SCHRITT1)
        self.warten("document.querySelector('.pjw-ast.auf[data-schritt=konzept]')")
        text = self.tab.js("document.querySelector('.pjw-ast.auf[data-schritt=konzept]').textContent")
        for teil in ("in M", "Plan wartet auf dich", "Vermerk: nichts zu bauen", "Plan läuft", "freigegeben · noch kein Plan"):
            self.assertIn(teil, text)
        self.assertIn("1 Plan wartet auf dich", self.tab.js("document.querySelector('.pjw-schritt[data-schritt=grob]').textContent"))

    def test_rundgang(self):
        self.ueberall("projektweg", ort="a2738-schritt1", bereit="document.querySelector('.pjw-schritt[data-schritt=konzept]')", tun=SCHRITT1,
                      danach="document.querySelector('.pjw-ast.auf[data-schritt=konzept]')")
        self.ueberall("fuerdich", ort="a2738-fragen", bereit="zustand.start && document.querySelector('#fuer-dich')")


if __name__ == "__main__":
    unittest.main()
