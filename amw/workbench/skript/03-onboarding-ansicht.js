/* A2341 (TH177 F6 P5c): Onboarding-Ansicht im Assistenten „Neues Projekt“ – links der Chat mit dem Onboarding-Agenten, rechts
   die Felder des Projekts (Name, Beschreibung, Projektordner) mit „?“ und „Übernehmen“ am Vorschlag. Rückseite:
   A2340 (/api/onboarding/{neu,zeigen,frage,erklaeren,feld,uebernehmen,ordner}, nur am PC). Der Agent schlägt nur vor; was in
   einem Feld steht, entscheidet der Mensch. Kein Neuzeichnen (A2217): Chat wächst nur nach unten, Felder werden an Ort und
   Stelle geändert, nie neu aufgebaut. „Weiter im Assistenten“ trägt Name, Beschreibung und Projektordner in die Schritte ein. */
/* Nur Felder, die beim Anlegen ankommen (TL #37523); Kennung und Sprache folgen, sobald /api/projekt/neu sie nimmt (A2342). */
const OB_FELDER = ["name", "beschreibung", "projektordner"];
/* Marcel W2524: beginnt eine Antwort des Agenten mit der Stand-Zeile „Frage 3 · noch etwa 5 offen“ (Skill „Bestand sichten“,
   D2491), zeigt die Ansicht sie als Zeile über dem Chat. Nur genau diese erste Zeile zählt, sonst nichts (kein Raten aus Freitext).
   Wahl-Knöpfe 1/2/3 kommen mit A2347 (Werkzeug bedienelement_anbieten); bis dahin steht die Wahl als nummerierter Text im Chat. */
const OB_STAND = /^(?:Frage|Question) (\d{1,3}) · (?:noch etwa|about) (\d{1,3}) (?:offen|left)$/;
function obStandLesen(text) {
  const z = String(text || "").replace(/\r/g, "").split("\n");
  const s = z.length ? z[0].trim().match(OB_STAND) : null;
  return s ? { stand: { frage: +s[1], offen: +s[2] }, text: z.slice(1).join("\n").trim() } : { stand: null, text: String(text || "") };
}
function onboardingAnsicht(weg, { zurueck, weiter, abbrechen }) {
  const SPEICHER = "amw-onboarding-" + weg;                       /* dieselbe Sitzung nach Schließen und Wiederöffnen (Verlauf bleibt) */
  let z = null, warten = false, gezeigt = 0, offen = null, nachsehen = null;
  const api = (aktion, daten = {}) => schicken("/api/onboarding/" + aktion, { id: z?.id, ...daten });

  /* --- links: Chat ------------------------------------------------------------------------------------------------- */
  const verlauf = el("div", { class: "ob-verlauf", role: "log", "aria-live": "polite" },
    el("div", { class: "ob-nachricht ob-agent" }, t(weg === "bestand" ? "ob_hallo_bestand" : "ob_hallo_leer")));
  const denkt = el("div", { class: "ob-nachricht ob-agent ob-denkt", hidden: true }, el("span", { class: "ob-punkte" }), t("ob_denkt"));
  const eingabe = el("textarea", { rows: 2, placeholder: t("ob_eingabe_ph"), "aria-label": t("ob_eingabe_ph") });
  const senden = el("button", { class: "knopf haupt", type: "button", onclick: () => fragen("frage", { text: eingabe.value.trim() }, eingabe.value.trim()) }, t("ob_senden"));
  eingabe.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); senden.click(); } });
  const ordnerFeld = el("input", { placeholder: t("ob_ordner_ph"), autocomplete: "off", "aria-label": t("ob_ordner") });
  const ordnerKnopf = el("button", { class: "knopf", type: "button", onclick: () => ordnerSetzen() }, t("ob_ordner_setzen"));
  ordnerFeld.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); ordnerSetzen(); } });
  const ordnerZeile = el("div", { class: "ob-ordner" }, el("label", {}, t("ob_ordner")),
    el("div", { class: "ob-ordner-zeile" }, ordnerFeld, ordnerKnopf), el("div", { class: "sehrleise ob-ordner-h" }, t("ob_ordner_h")));
  ordnerZeile.hidden = weg !== "bestand";
  const kosten = el("div", { class: "sehrleise ob-kosten" });
  const standZeile = el("div", { class: "ob-stand", hidden: true, "aria-live": "polite" });
  const chat = el("section", { class: "ob-chat", "aria-label": t("ob_chat") }, standZeile, verlauf,
    el("div", { class: "ob-unten" }, ordnerZeile, el("div", { class: "ob-eingabe" }, eingabe, senden), kosten));
  verlauf.append(denkt);

  /* --- rechts: Felder ----------------------------------------------------------------------------------------------- */
  const felder = {};
  const feldBauen = f => {
    const x = f === "beschreibung" ? el("textarea", { rows: 3, maxlength: 300 })
      : el("input", { autocomplete: "off", maxlength: f === "projektordner" ? 260 : 60, ...(f === "projektordner" ? { placeholder: t("np_ordner_ph") } : {}) });
    x.id = "ob-f-" + f;
    x.addEventListener("change", async () => {
      if (!z) return;
      try { zeichnen(await api("feld", { feld: f, wert: x.value })); }
      catch (e) { toast(t("fehler", { x: e.message }), true); x.value = z.felder[f] || ""; }
    });
    const was = el("span", { class: "ob-v-wert" }), grund = el("span", { class: "sehrleise ob-v-grund" });
    const nehmen = el("button", { class: "klein-knopf", type: "button", onclick: async () => {
      try { const r = await api("uebernehmen", { feld: f }); zeichnen(r); x.classList.remove("ob-neu"); void x.offsetWidth; x.classList.add("ob-neu"); }
      catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("ob_uebernehmen"));
    const vorschlag = el("div", { class: "ob-vorschlag", hidden: true }, el("span", {}, t("ob_vorschlag")), was, nehmen, grund);
    const frage = el("button", { class: "klein-knopf hilfe-knopf ob-frage", type: "button", title: t("ob_frage_h"), "aria-label": t("ob_frage_h") + ": " + t("ob_f_" + f),
      onclick: () => fragen("erklaeren", { feld: f }, t("ob_was_heisst", { x: t("ob_f_" + f) })) }, "?");
    felder[f] = { x, was, grund, vorschlag };
    return el("div", { class: "feld ob-feld", "data-feld": f }, el("label", { for: x.id }, t("ob_f_" + f), " ", frage), el("div", {}, x, vorschlag));
  };
  const rechts = el("section", { class: "ob-felder", "aria-label": t("ob_felder") },
    el("h4", {}, t("ob_projekt")), el("p", { class: "leise ob-satz" }, t("ob_felder_h")), ...OB_FELDER.map(feldBauen));

  /* --- Zeichnen: nur was sich geändert hat ------------------------------------------------------------------------- */
  const blase = (n, juengste) => {
    if (n.wer !== "agent") return el("div", { class: "ob-nachricht ob-" + (n.wer === "mensch" ? "mensch" : "amw") }, n.text || "");
    const f = obStandLesen(n.text);
    if (juengste) {
      standZeile.hidden = !f.stand;
      if (f.stand) standZeile.replaceChildren(el("b", {}, t("ob_stand_frage", { n: f.stand.frage })), " · ", t("ob_stand_offen", { m: f.stand.offen }));
    }
    return el("div", { class: "ob-nachricht ob-agent" },
      f.stand ? el("div", { class: "sehrleise ob-b-stand" }, t("ob_stand", { n: f.stand.frage, m: f.stand.offen })) : null, mitAuszeichnung(f.text));
  };
  function zeichnen(neu) {
    z = neu;
    if (offen) { offen.remove(); offen = null; }
    const unten = verlauf.scrollHeight - verlauf.scrollTop - verlauf.clientHeight < 40;
    if (gezeigt < z.verlauf.length) {
      const juengste = z.verlauf.map(n => n.wer).lastIndexOf("agent");
      for (; gezeigt < z.verlauf.length; gezeigt++) denkt.before(blase(z.verlauf[gezeigt], gezeigt === juengste));
    }
    for (const f of OB_FELDER) {
      const { x, was, grund, vorschlag } = felder[f], wert = z.felder[f] || "";
      if (document.activeElement !== x && x.value !== wert) {
        x.value = wert;
        if (wert) { x.classList.remove("ob-neu"); void x.offsetWidth; x.classList.add("ob-neu"); }  /* füllt sich sichtbar */
      }
      const v = z.vorschlaege[f];
      const zeigen = !!v && v.wert !== wert;
      if (vorschlag.hidden === zeigen) vorschlag.hidden = !zeigen;
      if (zeigen && was.textContent !== v.wert) { was.textContent = v.wert; grund.textContent = v.grund ? "· " + v.grund : ""; }
    }
    if (z.ordner && document.activeElement !== ordnerFeld) ordnerFeld.value = z.ordner;
    kosten.textContent = z.kosten_usd ? t("ob_kosten", { x: z.kosten_usd.toFixed(2), g: z.grenze_usd }) : "";
    laeuft(warten || !!z.laeuft);
    if (unten) verlauf.scrollTop = verlauf.scrollHeight;
    clearTimeout(nachsehen);                                    /* antwortet der Agent noch (z. B. nach Wiederöffnen): nachsehen */
    if (z.laeuft && !warten) nachsehen = setTimeout(() => api("zeigen").then(zeichnen).catch(() => {}), 2000);
  }
  function laeuft(an) {
    denkt.hidden = !an;
    senden.disabled = an; ordnerKnopf.disabled = an;
    rechts.querySelectorAll(".ob-frage, .ob-vorschlag button").forEach(b => { b.disabled = an; });
    if (an) verlauf.scrollTop = verlauf.scrollHeight;
  }
  async function fragen(aktion, daten, text) {
    if (!z || warten || !text) return;
    warten = true;
    offen = el("div", { class: "ob-nachricht ob-mensch" }, text);   /* sofort sichtbar; die Antwort ersetzt sie durch den Verlauf */
    denkt.before(offen);
    if (aktion === "frage") eingabe.value = "";
    laeuft(true);
    try { const r = await api(aktion, daten); warten = false; zeichnen(r); }
    catch (e) {
      warten = false;
      if (offen) { offen.remove(); offen = null; }
      if (aktion === "frage") eingabe.value = text;
      denkt.before(el("div", { class: "ob-nachricht ob-amw" }, e.message));
      laeuft(false);
    }
  }
  async function ordnerSetzen() {
    const p = ordnerFeld.value.trim();
    if (!p) { ordnerFeld.focus(); return; }
    try {
      zeichnen(await api("ordner", { ordner: p }));
      fragen("frage", { text: t("ob_ordner_gewaehlt") }, t("ob_ordner_gewaehlt"));
    } catch (e) { toast(t("fehler", { x: e.message }), true); }
  }

  /* --- Start: vorhandene Sitzung weiter, sonst neu ------------------------------------------------------------------ */
  (async () => {
    let sid = null; try { sid = sessionStorage.getItem(SPEICHER); } catch (e) {}
    try {
      let r = null;
      if (sid) { try { r = await schicken("/api/onboarding/zeigen", { id: sid }); } catch (e) { r = null; } }
      if (!r) r = await schicken("/api/onboarding/neu", {});
      try { sessionStorage.setItem(SPEICHER, r.id); } catch (e) {}
      zeichnen(r);
      (weg === "bestand" && !r.ordner ? ordnerFeld : eingabe).focus();
    } catch (e) { denkt.before(el("div", { class: "ob-nachricht ob-amw" }, e.message)); }
  })();

  const neuBeginnen = () => { try { sessionStorage.removeItem(SPEICHER); } catch (e) {} };
  const aktionen = el("div", { class: "aktionen ob-aktionen" },
    el("button", { class: "knopf", type: "button", onclick: zurueck }, t("npw_zurueck")),
    el("button", { class: "knopf haupt", type: "button", onclick: () => weiter(z ? z.felder : {}, neuBeginnen) }, t("ob_weiter")),
    el("button", { class: "knopf", type: "button", onclick: abbrechen }, t("abbrechen")));
  return el("div", { class: "ob", "data-weg": weg }, el("div", { class: "ob-raster" }, chat, rechts), aktionen);
}
