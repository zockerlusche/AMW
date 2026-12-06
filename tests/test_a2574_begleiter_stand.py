"""A2574, Teil „im echten Begleiter“ (Lead, P1453 Bild D3286): Der Begleiter-Kopf zeigte „Feinplan: noch kein Meilenstein mit
Paketen · wartet auf dich“ und „Nichts wartet auf dich“, obwohl M28 mit 12 Paketen wartete und das Menü 4 zeigte – sein Stand kam aus den
Tor-Texten, die Schrittzeilen aus pwWert und pw_dich. Jetzt: Stand-Zeilen und „wartet auf dich“ aus denselben Daten wie die Schrittzeilen
(die Seite rechnet sie und schickt sie mit jeder Frage mit; ohne sie zählt der PC mit pw_dich)."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import unittest
from unittest import mock

from amw import feinplanung, grobplan, kern, onboarding_agent, planer, planung, projektweg_seite
from tests.rundgang import Rundgang
from tests.test_a2408_begleiter import sitzung
from tests.test_projektweg_seite import Grund, demo


def lage(con, pid):
    """M1 läuft, M2 und M3 haben Pakete und warten auf das Ja zum Plan (wie SweepIt3D am 06.12.)."""
    demo(con, pid, "fein")
    ms = {f"M{r['nr']}": r["id"] for r in con.execute("SELECT id, nr FROM bogen WHERE projekt_id = ? AND status != 'verworfen'", (pid,))}
    feinplanung.plan_starten(con, pid, kern.ENTWICKLER, ms["M1"])
    for m in ("M2", "M3"):
        for i in (1, 2):
            planung.schritt_setzen(con, pid, "TL", titel=f"{m} Paket {i}", bogen_id=ms[m], groesse="S", art="oberflaeche", agent="CC1")
    return ms


class Daten(Grund):
    def test_stand_der_seite_nur_text_und_begrenzt(self):
        self.assertIsNone(onboarding_agent.stand_der_seite(None))
        self.assertIsNone(onboarding_agent.stand_der_seite("Feinplanung: x"))
        zeilen = onboarding_agent.stand_der_seite(["Feinplanung:  M28 · 12 Pakete\n· wartet auf dich (1)", 7, " "] + ["x" * 300] * 20)
        assert zeilen is not None
        self.assertEqual(zeilen[0], "Feinplanung: M28 · 12 Pakete · wartet auf dich (1)")
        self.assertEqual((len(zeilen), len(zeilen[-1])), (10, 200))

    def test_frage_nimmt_den_stand_der_seite(self):
        lage(self.con, self.pid)
        sid = sitzung(self.con, self.pid)
        gesehen = []
        onboarding_agent.frage(self.con, self.pid, sid, "Was wartet?", laeufer=lambda _p, _z, a: gesehen.append(a) or {"antwort": "M2."},
                               stand=["Feinplanung: M2 · 2 Pakete · wartet auf dich (2)"])
        self.assertIn("- Feinplanung: M2 · 2 Pakete · wartet auf dich (2)", gesehen[0])
        self.assertNotIn("noch kein Meilenstein mit Paketen", gesehen[0])

    def test_ohne_seite_zaehlt_der_pc_mit_pw_dich(self):
        lage(self.con, self.pid)
        pw = onboarding_agent._pw_dich(self.con, self.pid)
        assert pw is not None
        self.assertGreaterEqual(pw.get("fein", 0), 2, pw)
        zeilen = onboarding_agent.projektweg_stand(projektweg_seite.daten(self.con, self.pid), pw)
        fein = next(z for z in zeilen if z.startswith("Feinplan"))
        self.assertTrue(fein.endswith(f"wartet auf dich ({pw['fein']})"), fein)
        b = onboarding_agent.begleiter(self.con, self.pid)
        self.assertIn(fein, b["stand"])


class Seite(Rundgang):
    def daten(self):
        kern.agent_neu(self.con, self.pid, "CC1")
        for ziel in (grobplan, planer):
            p = mock.patch.object(ziel, "STARTER", lambda *a, **k: 4711)
            p.start()
            self.addCleanup(p.stop)
        lage(self.con, self.pid)
        sitzung(self.con, self.pid)
        self.anfragen = []
        p = mock.patch.object(onboarding_agent, "_zug_im_prozess", lambda py, z, anfrage: self.anfragen.append(anfrage) or {"antwort": "Gern."})
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(onboarding_agent, "_sdk_python", lambda con, pid: "python")
        p.start()
        self.addCleanup(p.stop)

    def test_begleiter_zeigt_den_stand_der_schrittzeilen(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-baum') && zustand.start && document.querySelector('.pjw-begleiter .pjw-bg-stand')")
        stand = self.tab.js("[...document.querySelectorAll('.pjw-begleiter .pjw-bg-stand > div')].map(x => x.textContent)")
        soll = self.tab.js("pwBgStand()")
        self.assertEqual(stand, soll)
        fein = next(z for z in stand if z.startswith(self.tab.js("t('pjw_s_fein')")))
        n = self.tab.js("zustand.start.pw_dich.fein")
        self.assertGreaterEqual(n, 2)
        self.assertIn(self.tab.js(f"t('pjw_wartet_dich_n', {{ n: {n} }})"), fein)               # wie an der Schrittzeile
        self.assertIn(self.tab.js("pwWert(zustand.pwDaten, 2)"), fein)
        self.assertNotIn("noch kein Meilenstein mit Paketen", " ".join(stand))
        self.assertEqual(self.tab.js("Object.values(zustand.start.pw_dich).reduce((a, b) => a + b, 0)"), self.tab.js("zustand.start.zaehler.projektweg"))

    def test_frage_schickt_den_stand_mit(self):
        self.groesse("pc")
        self.oeffnen("projektweg", "document.querySelector('.pjw-begleiter .pjw-bg-eingabe') && zustand.start")
        soll = self.tab.js("pwBgStand()")
        self.tab.js("(f => { f.value = 'Was wartet?'; f.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' })); })"
                    "(document.querySelector('.pjw-begleiter .pjw-bg-eingabe')); true")
        self.warten("document.querySelector('.pjw-begleiter').innerText.includes('Gern.')", 20)
        for z in soll:
            self.assertIn(f"- {z}", self.anfragen[0])


if __name__ == "__main__":
    unittest.main()
