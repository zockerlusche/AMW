"""A2222 (Marcel 28.11.): jeder Eintrag in „Für dich“ öffnet genau die Stelle mit seinem Knopf – Grobplan: Projektweg › Grobplanung ›
Meilensteine mit diesem Meilenstein und „Freigeben“; Feinplan: Projektweg › Feinplanung mit diesem Meilenstein und „Plan … freigeben und
starten“ (A2389: die Einträge gibt es in „Fragen“ nicht mehr – die Tests öffnen die Stelle direkt). Überschriften: „Grobplan freigeben“ nur, solange der Grobplan offen ist. Online gibt es die Knöpfe nicht – dort steht statt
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


# A2389: Grob-/Feinplan und Start stehen nicht mehr in „Fragen“ – geöffnet wird Projektweg › Feinplanung mit dem Meilenstein
FEIN = "zustand.pwSicht = PW_SCHRITTE.indexOf('fein'); zustand.pwOffen = true; zustand.pwMs = {b}; pwStand = null; void zeige('projektweg', true)"


def feinplanung(test, b):
    test.oeffnen("projektweg", "document.querySelector('.pjw-schritt')")
    test.tab.js(FEIN.format(b=b))


class Daten(Rundgang):
    def daten(self):
        self.grob, self.fein, self.m_grob, self.m_fein = lage(self)

    def test_art_und_ziel_je_meilenstein(self):
        e = {x["id"]: x for x in fuer_dich.sammeln(self.con, self.pid)["eintraege"] if x["art"] in ("grob", "plan")}
        self.assertEqual((e[self.m_grob]["art"], e[self.m_grob]["ziel"]), ("plan", {"sicht": "projektweg", "schritt": "fein", "nr": self.grob}))
        self.assertEqual((e[self.m_fein]["art"], e[self.m_fein]["ziel"]), ("plan", {"sicht": "projektweg", "schritt": "fein", "nr": self.fein}))

    def test_ueberschriften(self):
        """A2389: „Fragen“ zeigt keine Pläne und keine Meilensteine mehr – weder Gruppe noch Zeile."""
        self.oeffnen("fuerdich", "zustand.start && document.querySelector('#fuer-dich')")
        self.assertEqual(self.tab.js("[...document.querySelectorAll('#fuer-dich .fd-gruppe')].map(g => g.dataset.art)"), ["frage"])
        for m in (self.m_grob, self.m_fein):
            self.assertFalse(self.tab.js(f"!!{ZEILE.format(id=m)}"), m)

    def test_meilenstein_noch_nicht_frei_oeffnet_die_feinplanung(self):
        feinplanung(self, self.grob)                                                     # A2389: direkt in der Feinplanung
        self.warten(f"zustand.sicht === 'projektweg' && zustand.pwSicht === 2 && zustand.pwMs === {self.grob}"   # A2569 (6): ein Knopf für beides
                    f" && [...document.querySelectorAll('#inhalt button')].some(b => b.textContent === t('pjw_ms_plan_starten', {{ n: '{self.m_grob[1:]}' }}))")

    def test_feinplan_oeffnet_den_meilenstein_mit_knopf(self):
        feinplanung(self, self.fein)                                                     # A2389: direkt in der Feinplanung
        self.warten(f"zustand.sicht === 'projektweg' && zustand.pwSicht === 2 && zustand.pwMs === {self.fein}"
                    f" && [...document.querySelectorAll('#inhalt button')].some(b => b.textContent === t('pjw_plan_starten', {{ n: '{self.m_fein[1:]}' }}))")

    def test_bilder(self):
        self.ueberall("projektweg", "a2222-fuer-dich", bereit="document.querySelector('.pjw-schritt')", tun=FEIN.format(b=self.fein),   # A2389
                      danach=f"zustand.pwMs === {self.fein} && document.querySelector('.pjw-ansicht .pjw-fein-ms.auf') && !document.getElementById('ladeanzeige')")


class Online(OnlineRundgang):
    def daten(self):
        self.grob, self.fein, self.m_grob, self.m_fein = lage(self)

    def test_online_der_satz_statt_sprung(self):
        """A2389: online steht der Plan in der Feinplanung. A2224 (TL #42147): mit Knopf für den System-Admin (der Zugang des Tests),
        vorher online nie ein Knopf; ein Bearbeiter sieht „Online nur für System-Admins“ (test_freigabe_online)."""
        feinplanung(self, self.fein)
        self.warten(f"[...document.querySelectorAll('.pjw-ansicht .pjw-fein-ms.auf .pjw-nr')].some(h => h.textContent === '{self.m_fein}')")
        self.assertTrue(self.tab.js(f"[...document.querySelectorAll('#inhalt button')].some(b => b.textContent === t('pjw_plan_starten', {{ n: '{self.m_fein[1:]}' }}))"))

    def test_bilder_online(self):
        self.ueberall("projektweg", "a2222-online", bereit="document.querySelector('.pjw-schritt')", tun=FEIN.format(b=self.fein),   # A2389
                      danach=f"zustand.pwMs === {self.fein} && document.querySelector('.pjw-ansicht .pjw-fein-ms.auf') && !document.getElementById('ladeanzeige')")
