"""A2222 (Marcel 28.11.): jeder Eintrag in „Für dich“ öffnet genau die Stelle mit seinem Knopf – Grobplan: Projektweg › Grobplanung ›
Meilensteine mit diesem Meilenstein und „Freigeben“; Feinplan: Projektweg › Feinplanung mit diesem Meilenstein und „Plan … freigeben und
starten“. Überschriften: „Grobplan freigeben“ nur, solange der Grobplan offen ist. Online gibt es die Knöpfe nicht – dort steht statt
eines stummen Sprungs der Satz, wo es geht. A2353: ein Meilenstein mit Plan ist EIN Eintrag „M<n> starten?“ (Meilenstein und Plan in
einem Klick) – auch der, dessen Meilenstein noch nicht frei ist; er öffnet die Feinplanung."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
from amw import fuer_dich, kern, planansicht, planung
from tests.rundgang import OnlineRundgang, Rundgang


def lage(test):
    """Ein Meilenstein mit offenem Grobplan und einer, dessen Grobplan frei ist (jetzt wartet sein Feinplan)."""
    kern.agent_neu(test.con, test.pid, "CC1")
    grob = planung.bogen_neu(test.con, test.pid, "TL", "Anmelden", ziel="Z", abnahme="Vorführung")
    planung.schritt_setzen(test.con, test.pid, "TL", titel="Anmeldung bauen", bogen_id=grob, agent="CC1")
    fein = planung.bogen_neu(test.con, test.pid, "TL", "Speichern", ziel="Z", abnahme="Vorführung")
    planung.schritt_setzen(test.con, test.pid, "TL", titel="Spielstand speichern", bogen_id=fein, agent="CC1")
    planansicht.freigeben(test.con, test.pid, kern.ENTWICKLER, fein, "grob")          # Grobplan frei → jetzt wartet der Feinplan
    nr = {b: test.con.execute("SELECT nr FROM bogen WHERE id = ?", (b,)).fetchone()[0] for b in (grob, fein)}
    return grob, fein, f"M{nr[grob]}", f"M{nr[fein]}"


ZEILE = "document.querySelector('#fuer-dich .fd-zeile[data-id=\"{id}\"]')"


def tippe(test, mid):
    """Die Zeile erst in den sichtbaren Bereich holen – tippen trifft die Mitte des Elements auf dem Schirm."""
    test.tab.js(ZEILE.format(id=mid) + ".scrollIntoView({block: 'center'})")
    test.tippen(f"#fuer-dich .fd-zeile[data-id=\"{mid}\"]")


class Daten(Rundgang):
    def daten(self):
        self.grob, self.fein, self.m_grob, self.m_fein = lage(self)

    def test_art_und_ziel_je_meilenstein(self):
        e = {x["id"]: x for x in fuer_dich.sammeln(self.con, self.pid)["eintraege"] if x["art"] in ("grob", "plan")}
        self.assertEqual((e[self.m_grob]["art"], e[self.m_grob]["ziel"]), ("plan", {"sicht": "projektweg", "schritt": "fein", "nr": self.grob}))
        self.assertEqual((e[self.m_fein]["art"], e[self.m_fein]["ziel"]), ("plan", {"sicht": "projektweg", "schritt": "fein", "nr": self.fein}))

    def test_ueberschriften(self):
        self.oeffnen("fuerdich", "document.querySelector('#fuer-dich .fd-gruppe[data-art=plan]')")
        h = self.tab.js("Object.fromEntries([...document.querySelectorAll('#fuer-dich .fd-gruppe')].map(g => [g.dataset.art, g.textContent]))")
        self.assertNotIn("grob", h)                                                      # A2353: kein eigener Schritt für den Meilenstein
        self.assertIn("Pläne freigeben und starten", h["plan"])
        self.assertIn(self.m_grob, h["plan"])
        self.assertIn(self.m_fein, h["plan"])

    def test_meilenstein_noch_nicht_frei_oeffnet_die_feinplanung(self):
        self.oeffnen("fuerdich", ZEILE.format(id=self.m_grob))
        tippe(self, self.m_grob)
        self.warten(f"zustand.sicht === 'projektweg' && zustand.pwSicht === 2 && zustand.pwMs === {self.grob}")

    def test_feinplan_oeffnet_den_meilenstein_mit_knopf(self):
        self.oeffnen("fuerdich", ZEILE.format(id=self.m_fein))
        tippe(self, self.m_fein)
        self.warten(f"zustand.sicht === 'projektweg' && zustand.pwSicht === 2 && zustand.pwMs === {self.fein}"
                    f" && [...document.querySelectorAll('#inhalt button')].some(b => b.textContent === t('pjw_plan_starten', {{ n: '{self.m_fein[1:]}' }}))")

    def test_bilder(self):
        self.ueberall("fuerdich", "a2222-fuer-dich", bereit=ZEILE.format(id=self.m_fein) + " && !document.getElementById('ladeanzeige')")


class Online(OnlineRundgang):
    def daten(self):
        self.grob, self.fein, self.m_grob, self.m_fein = lage(self)

    def test_online_der_satz_statt_sprung(self):
        self.oeffnen("fuerdich", ZEILE.format(id=self.m_fein))
        tippe(self, self.m_fein)
        self.warten("document.querySelector('.fd-nur-pc')")
        satz = self.tab.js("document.querySelector('.fd-nur-pc').textContent")
        self.assertEqual(satz, f"Freigeben geht nur in der Workbench am PC: Projektweg › Feinplanung › {self.m_fein} › Plan {self.m_fein} freigeben und starten")
        self.assertEqual(self.tab.js("zustand.sicht"), "fuerdich")                                  # kein stummer Sprung

    def test_bilder_online(self):
        self.ueberall("fuerdich", "a2222-online", bereit=ZEILE.format(id=self.m_fein) + " && !document.getElementById('ladeanzeige')",
                      tun=f"document.querySelector('#fuer-dich .fd-zeile[data-id=\"{self.m_fein}\"]').click()", danach="document.querySelector('.fd-nur-pc')")
