"""A2572 (TH156 Fassung 12, Nacharbeit zu A2358): Wächter für die sichtbaren Texte der Workbench – amw/workbench/texte/de.json
und en.json, aus denen PC und Online-Seite ihre Texte nehmen. Bezeichner im Code und Inhalte von Menschen oder Agenten zählen nicht.

Drei Regeln:
  Regel 1 – keine internen Begriffe: „Bündel“ (bundle), L-Nummern („L12“, auch „L{l}“, das als L-Nummer erscheint), „Rhythmus“,
            „Tor“ und „Phase“ für einen Schritt, „Platz“ und „Einmal-Agent“ für Headless, interne Kennungen wie „Lücke L1“.
  Regel 4 – keine Erklärprosa: keine Leersätze („Nichts für dich.“, „Keine … vorhanden“, „Noch kein …“) und keine Sätze, die
            einen Status nacherzählen („Die AMW wartet gerade auf nichts“). Erlaubt ist nur die kleine Liste AUSNAHMEN unten.
  Regel 8 – keine „0 von 0“.

Sperrklinke (Lead 19:55): Die heutigen Treffer stehen in BEKANNT, je mit dem Paket, das sie behebt. Rot wird der Test nur bei
NEUEN Treffern – und wenn ein bekannter Eintrag nicht mehr vorkommt: Die Liste darf nur schrumpfen, also den Eintrag streichen.
Der ältere Wächter tests/test_oberflaeche_begriffe.py bleibt daneben bestehen."""
import tests.abschotten  # noqa: F401 – immer als erster Import: Tests nie im echten Zugangs-Ordner
import json
import os
import re
import unittest

TEXTE = os.path.join(os.path.dirname(__file__), "..", "amw", "workbench", "texte")
SPRACHEN = ("de", "en")
PLATZHALTER = re.compile(r"\{\w+\}")


def _woerter(liste):                                    # ganze Wörter, auch als Teil eines Bindestrich-Worts („Bündel-Prüfung“)
    return re.compile(r"(?i)(?<!\w)(" + "|".join(liste) + r")(?!\w)")


# Regel 1 – interne Begriffe. Geprüft wird der Text ohne Platzhalter; nur die L-Nummer prüft „L{l}“ mit, denn das zeigt „L12“.
BEGRIFFE = {
    "de": _woerter([r"(ge)?bündel\w*", r"Rhythmus\w*", r"Tore?", r"Phasen?", r"Platz", r"Plätzen?", r"Einmal-Agent\w*"]),
    "en": _woerter([r"bundl\w*", r"rhythms?", r"gates?", r"phases?", r"slots?", r"one-shot agents?", r"single-use agents?"]),
}
L_NUMMER = re.compile(r"(?<![\w{])L(\d+|\{\w+\})(?!\w)")  # „L12“, „L{lauf}“ – nicht „HTML5“, nicht „{L}“

# Regel 4 – Leersätze und nacherzählter Status. Nur Texte aus mindestens zwei Wörtern: ein einzelnes „keine“ ist ein Wert.
LEERSATZ = {
    "de": re.compile(r"(?i)" + "|".join([
        r"^nichts\b",                                   # „Nichts für dich.“
        r"^noch (nichts|kein\w*)\b",                    # „Noch nichts passiert“, „Noch kein Agent …“
        r"\bnoch nichts\b",                             # „Heute ist noch nichts gelaufen.“
        r"^kein\w* [^.·–(]*\b(vorhanden|gefunden|eingerichtet|da|offen|möglich)\b",   # „Keine Lücken gefunden.“
        r"\bkein\w*\b[^.·–]*\bvorhanden\b",             # „… keine … vorhanden“
        r"^(es|hier) (gibt|ist|sind|liegt|liegen|läuft|steht) (gerade |noch |hier |derzeit )*(nichts|kein\w*)\b",
        r"\bgerade (auf )?(nichts|kein\w*)\b",          # „Die AMW wartet gerade auf nichts“, „Es läuft gerade keine Sitzung.“
        r"\bderzeit (nichts|kein\w*)\b",
    ])),
    "en": re.compile(r"(?i)" + "|".join([
        r"^nothing\b",                                  # „Nothing for you.“
        r"^(not )?no \w+( \w+)? (yet|available|found|set up|here|open|possible)\b",  # „No gaps found.“
        r"^none (yet|available|found)\b",
        r"\b(no|none)\b[^.·–]*\bavailable\b",
        r"^there (is|are|'s) (nothing|no)\b",
        r"\bnothing (yet|here|has happened|happened)\b",
        r"\b(currently|right now) (nothing|no|not)\b",
        r"\b(is|are|waits?|waiting) (currently |right now )?(for |on )?nothing\b",
    ])),
}

# Regel 8 – „0 von 0“ (auch „0/0“).
NULL_VON_NULL = re.compile(r"(?i)(?<![\d.,])0 ?(von|of|/) ?0(?![\d.,])")

# Regel 1 – „Platz“/„slot“ im gewöhnlichen Sinn (Stelle in einer Schlange, Platz auf der Platte, Arbeitsspeicher) ist kein
# interner Begriff; dieselben Schlüssel erlaubt auch tests/test_oberflaeche_begriffe.py.
PLATZ_GEWOEHNLICH = {
    "lst_kz_platte_ok": "Platz auf der Platte",
    "e_vr_platz": "Arbeitsspeicher für einen Lauf mit Vorrang freihalten",
    "re_platz": "Stelle in der Schlange der Läufe",
    "tm_platz": "Stelle in der Schlange der Läufe",
    "tm_platz_hinter": "Stelle in der Schlange der Läufe",
    "mk_lauf_platz": "Stelle in der Schlange der Läufe",
}

# Regel 4 – begründete Ausnahmen: (Sprache, Schlüssel) → warum der Satz kein Leersatz ist.
AUSNAHMEN = {
    ("de", "pm_entwurf_nichts"): "„nichts zu bauen“ ist der Name des Vermerks an einem Thema, kein Satz über einen leeren Zustand",
    ("en", "pm_entwurf_nichts"): "„nothing to build“ ist der Name des Vermerks an einem Thema, kein Satz über einen leeren Zustand",
    ("de", "pv_zugang_f"): "Ergebnis eines Tests, den du selbst anstößt: nennt, woran die Verbindung scheitert",
    ("en", "pv_zugang_f"): "Ergebnis eines Tests, den du selbst anstößt: nennt, woran die Verbindung scheitert",
    ("de", "pv_adresse_f"): "Ergebnis eines Tests, den du selbst anstößt: nennt, woran die Prüfung der Seite scheitert",
    ("en", "pv_adresse_f"): "Ergebnis eines Tests, den du selbst anstößt: nennt, woran die Prüfung der Seite scheitert",
    ("de", "ae_vorschlag_nichts"): "Antwort auf den Knopf „Vorschlag aus der Datenbank“, mit Grund ({x})",
    ("en", "ae_vorschlag_nichts"): "Antwort auf den Knopf „Vorschlag aus der Datenbank“, mit Grund ({x})",
    ("en", "e_web_ohne"): "Folge einer Einstellung (ohne Online-Speicher keine Online-Seite), kein leerer Zustand; deutsch kein Treffer",
}

# Sperrklinke: heutige Treffer → Paket, das sie behebt. Nur streichen, nie ergänzen.
BUENDEL = "M27 A2514–A2516"                             # Bündel-Begriffe und L-Nummern
LEERSAETZE = "A2573"
_BEGRIFFE_HEUTE = [                                     # in de und en dieselben Schlüssel
    "amw_g_buendel", "amw_k_buendeln", "amw_k_buendeln_1", "amw_k_buendeln_n", "amw_mr_faeden_wort", "amw_rn_angestossen",
    "amw_rn_nichts", "amw_rn_wartet", "amw_rn_zusammengesetzt", "amw_s_angestossen", "amw_s_angestossen0", "amw_s_freigabe",
    "amw_s_freigabe0", "amw_s_gesamtlauf_gruen", "amw_s_gesamtlauf_rot", "amw_s_gesamtlauf_rot_m", "amw_s_geteilt",
    "amw_s_geteilt0", "amw_s_lauf_gruen", "amw_s_lauf_rot", "amw_s_lauf_rot_m", "amw_s_lauf_start", "amw_s_nichts",
    "amw_s_nichts_raus", "amw_s_wackelt", "amw_s_wartet", "amw_s_zusammengesetzt", "amw_s_zusammengesetzt_raus",
    "amw_takt_test", "amw_takt_test_p", "amw_tip_gruen", "amw_tip_rot", "amw_was_buendel_ablauf", "bt2_naechste_hand",
    "bt2_stand_im_buendel", "e_alt_gesperrt", "e_alt_h", "e_buendel_ausliefern", "e_buendel_ausliefern_h", "egr_lauf",
    "la_titel", "lst_gebaut_buendel", "lt_s_buendel", "lw_buendel", "pjw_e_git_h", "pjw_test_gruen", "pjw_test_gruen1",
    "pjw_test_rot", "re_dl_eigen", "re_dl_eigen_o", "re_vorgezogen", "re_vorziehen_frage", "vt_g_wartet_stapel",
]
BEKANNT = {
    "begriffe": {                                       # BUENDEL
        "de": set(_BEGRIFFE_HEUTE),
        "en": set(_BEGRIFFE_HEUTE),
    },
    "leersatz": {                                       # LEERSAETZE
        "de": {
            "ae_keiner", "anl_leer", "ba_h_ungewaehlt", "bn_keine", "bt2_keine_sicherung", "bt2_noch_keine", "bt2_steht_h",
            "bt_p_leer", "dk_kein_gespraech", "dk_leer", "dk_nichts_geaendert", "e_mcp_fehlt", "e_noch_keine", "e_token_neu",
            "f_keine_erledigt", "fd_empf_keine", "fd_nichts", "k_aufwand_leer", "k_zustand_leer", "kein_abgleich",
            "keine_releases", "keine_sitzung", "ki_keine_auftraege", "kz_keine", "kz_nichts_laeuft", "la_leer", "li_leer",
            "ls_sichern_keiner", "lst_kz_kosten_keine", "lst_leer_neu", "lst_protokoll_leer", "lsw_keine_plaetze",
            "lsw_nichts", "nichts_gefunden", "nichts_offen", "nr_leer", "nr_leer_offen", "nr_zu_leer", "p_leer",
            "pjw_a_leer", "pjw_f_leer", "pjw_g_bestand", "pjw_g_bestand1", "pjw_g_leer", "pjw_k_leer_wege", "pjw_nichts",
            "pjw_rf_leer", "pjw_v_leer", "pk_leer", "pk_ml_leer", "pl_check_ok", "pl_keine_boegen", "pl_keine_schritte",
            "pm_keine_themen", "pm_leer", "rd_leer", "rh_leer", "sb_keine_sitzung", "sb_nie", "sgw_noch_keiner",
            "sgw_ohne_schluessel", "tc_leer", "th2_leer", "th2_ohne_text", "th_keine_zf", "verbrauch_leer", "vl_leer",
            "vt_k_keine", "vt_leer", "ws_leer_beschluesse", "ws_leer_regeln", "ws_leer_wortlaut",
        },
        "en": {
            "ae_keiner", "bn_keine", "bt2_keine_sicherung", "bt2_noch_keine", "bt2_steht_h", "bt_p_leer",
            "dk_kein_gespraech", "dk_leer", "dk_nichts_geaendert", "e_mcp_fehlt", "e_noch_keine", "e_token_neu",
            "egr_ag_nichts_laeuft", "f_keine_erledigt", "fd_nichts", "g_leer", "k_aufwand_leer", "k_zustand_leer",
            "keine_releases", "keine_sitzung", "ki_keine_auftraege", "kz_keine", "kz_nichts_laeuft", "la_leer", "li_leer",
            "lst_frei_paket", "lst_kz_kosten_keine", "lst_leer_neu", "lst_nichts_laeuft", "lst_ohne_prognose",
            "lst_protokoll_leer", "lsw_keine_plaetze", "nichts_gefunden", "nichts_offen", "nr_leer", "nr_leer_offen",
            "p_leer", "pjw_a_leer", "pjw_f_leer", "pjw_f_ohne_plan", "pjw_f_ohne_plan_lang", "pjw_g_bestand",
            "pjw_g_bestand1", "pjw_g_leer", "pjw_k_leer_wege", "pjw_nichts", "pjw_ohne_agent", "pjw_rf_leer",
            "pjw_test_kein", "pjw_v_leer", "pjw_vb_kein_gesamttest", "pjw_vb_kein_gesamttest1", "pk_ml_leer", "pl_check_ok",
            "pl_keine_boegen", "pl_keine_schritte", "pm_leer", "rd_leer", "rh_leer", "sb_fehlt", "sb_keine_sitzung",
            "sb_nie", "sgw_ohne_schluessel", "tc_leer", "th2_leer", "th2_ohne_text", "th_keine_zf", "ue_ohne_prognose",
            "verbrauch_leer", "vl_leer", "vt_k_keine", "vt_leer", "ws_leer_beschluesse", "ws_leer_wortlaut",
        },
    },
}
PAKET = {"begriffe": BUENDEL, "leersatz": LEERSAETZE}


def texte(sprache):
    with open(os.path.join(TEXTE, f"{sprache}.json"), encoding="utf-8") as f:
        return json.load(f)


def funde(sprache):
    """Alle Treffer als {(Regel, Schlüssel): Text}."""
    aus = {}
    for k, roh in texte(sprache).items():
        if not isinstance(roh, str):
            continue
        ohne = PLATZHALTER.sub("", roh)
        if L_NUMMER.search(roh) or (k not in PLATZ_GEWOEHNLICH and BEGRIFFE[sprache].search(ohne)):
            aus[("begriffe", k)] = roh
        if len(ohne.split()) >= 2 and LEERSATZ[sprache].search(ohne.strip()) and (sprache, k) not in AUSNAHMEN:
            aus[("leersatz", k)] = roh
        if NULL_VON_NULL.search(roh):
            aus[("null_von_null", k)] = roh
    return aus


def bekannt(sprache):
    return {(regel, k) for regel, je in BEKANNT.items() for k in je.get(sprache, ())}


class InterneBegriffe(unittest.TestCase):
    maxDiff = None

    def test_keine_neuen_treffer(self):
        for sprache in SPRACHEN:
            with self.subTest(sprache=sprache):
                f = funde(sprache)
                neu = sorted(f"{sprache} {regel} {k}: „{f[(regel, k)]}“" for regel, k in set(f) - bekannt(sprache))
                self.assertEqual(neu, [], "neue Treffer – Text ändern, nicht die Liste BEKANNT erweitern")

    def test_bekannt_schrumpft_nur(self):
        """Ist ein bekannter Treffer behoben, fliegt er aus BEKANNT – sonst bleibt die Liste nicht ehrlich."""
        for sprache in SPRACHEN:
            with self.subTest(sprache=sprache):
                weg = sorted(f"{sprache} {regel} {k} (behoben durch {PAKET[regel]})"
                             for regel, k in bekannt(sprache) - set(funde(sprache)))
                self.assertEqual(weg, [], "behoben – bitte aus BEKANNT streichen")

    def test_bekannt_hat_ein_paket(self):
        self.assertEqual(set(BEKANNT), set(PAKET))      # „0 von 0“ hat keine Sperrklinke: muss heute schon leer sein
        for regel, je in BEKANNT.items():
            self.assertLessEqual(set(je), set(SPRACHEN), regel)
            for sprache, schluessel in je.items():      # bekannt und zugleich Ausnahme wäre doppelt
                self.assertEqual(sorted(k for k in schluessel if (sprache, k) in AUSNAHMEN), [], f"{regel} {sprache}")

    def test_ausnahmen_gibt_es_noch(self):
        """Die Ausnahmen bleiben ehrlich: jeder Schlüssel steht noch in seiner Sprache und hat einen Grund."""
        for (sprache, k), grund in AUSNAHMEN.items():
            self.assertIn(k, texte(sprache), f"{sprache} {k}")
            self.assertTrue(grund.strip(), f"{sprache} {k}")
        for sprache in SPRACHEN:
            self.assertEqual(sorted(set(PLATZ_GEWOEHNLICH) - set(texte(sprache))), [], sprache)

    def test_muster_greift(self):
        """Der Wächter selbst."""
        for satz in ("Bündel", "Bündel-Prüfung", "gebündelt wird von Hand", "Kein Bündel", "Rhythmus", "Diff-Tor", "Phase 3",
                     "Headless-Plätze", "ein Einmal-Agent"):
            self.assertTrue(BEGRIFFE["de"].search(satz), satz)
        for satz in ("Bundle", "bundled by hand", "bundles", "Release rhythm", "Gate", "headless slots", "a one-shot agent"):
            self.assertTrue(BEGRIFFE["en"].search(satz), satz)
        self.assertFalse(BEGRIFFE["de"].search("Torte, Phasenwechsel, Platzhalter, Bundesland"))
        self.assertFalse(BEGRIFFE["en"].search("gateway, slotted, bun"))
        for satz in ("Lücke L1", "L12 grün", "Test L{lauf} rot", "Ausgabe – L{l}"):
            self.assertTrue(L_NUMMER.search(satz), satz)
        for satz in ("HTML5", "Lauf 12", "{L}", "Level", "XL2"):
            self.assertFalse(L_NUMMER.search(satz), satz)
        for satz in ("Nichts für dich.", "Keine Pakete vorhanden", "Noch kein Agent – links einen anlegen.",
                     "Keine Lücken gefunden.", "Die AMW wartet gerade auf nichts", "Es läuft gerade keine Sitzung.",
                     "Heute ist noch nichts gelaufen."):
            self.assertTrue(LEERSATZ["de"].search(satz), satz)
        for satz in ("Nothing for you.", "No packages available", "No gaps found.", "The AMW is waiting for nothing",
                     "There is no session running."):
            self.assertTrue(LEERSATZ["en"].search(satz), satz)
        for satz in ("Kein Arbeitsordner im Profil – erst das Profil einrichten", "keine Aufgabe", "3 Pakete offen"):
            self.assertFalse(LEERSATZ["de"].search(satz), satz)
        for satz in ("0 von 0", "0 of 0", "0/0", "(0 von 0 fertig)"):
            self.assertTrue(NULL_VON_NULL.search(satz), satz)
        for satz in ("10 von 20", "0 von 3", "100/0", "1.0 von 0.5"):
            self.assertFalse(NULL_VON_NULL.search(satz), satz)


if __name__ == "__main__":
    unittest.main()
