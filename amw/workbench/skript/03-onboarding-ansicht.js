/* A2341 (TH177 F6 P5c): Onboarding-Ansicht im Assistenten „Neues Projekt“ – links der Chat mit dem Onboarding-Agenten, rechts
   die Felder des Projekts (Name, Beschreibung, Projektordner) mit „?“ und „Übernehmen“ am Vorschlag. Rückseite:
   A2340 (/api/onboarding/{neu,zeigen,frage,erklaeren,feld,uebernehmen,ordner}, nur am PC). Der Agent schlägt nur vor; was in
   einem Feld steht, entscheidet der Mensch. Kein Neuzeichnen (A2217): Chat wächst nur nach unten, Felder werden an Ort und
   Stelle geändert, nie neu aufgebaut. „Weiter im Assistenten“ trägt Name, Beschreibung und Projektordner in die Schritte ein. */
/* A2347 (Marcel W2526): Felder, Wahl-Knöpfe und ihre Wörter kommen nur aus der Feld-Beschreibung der Rückseite (z.maske,
   onboarding_agent.MASKE) – hier steht kein Feldname und kein Wert. Unter der jüngsten Antwort zeigt die Ansicht das
   Bedienelement, das der Agent angeboten hat (Wahl-Knöpfe, Ordner wählen, Feld bestätigen); der Klick geht als Antwort an ihn. */
const obWort = x => (x && (x[sprache] || x.de)) || "";
const obZeilen = b => b.werte.map((w, i) => `${i + 1} = ${obWort(w.wort)}`);
/* Marcel W2524: beginnt eine Antwort des Agenten mit der Stand-Zeile „Frage 3 · noch etwa 5 offen“ (Skill „Bestand sichten“,
   D2491), zeigt die Ansicht sie als Zeile über dem Chat. Nur genau diese erste Zeile zählt, sonst nichts (kein Raten aus Freitext).
   Wahl-Knöpfe 1/2/3 kommen seit A2347 nur über das Werkzeug bedienelement_anbieten, nie aus dem Freitext. */
const OB_STAND = /^(?:Frage|Question) (\d{1,3}) · (?:noch etwa|about) (\d{1,3}) (?:offen|left)$/;
function obStandLesen(text) {
  const z = String(text || "").replace(/\r/g, "").split("\n");
  const s = z.length ? z[0].trim().match(OB_STAND) : null;
  return s ? { stand: { frage: +s[1], offen: +s[2] }, text: z.slice(1).join("\n").trim() } : { stand: null, text: String(text || "") };
}
/* A2342 (TH177 F6 P5d, F8): nach dem Anlegen öffnet der Assistent dieselbe Ansicht mit co = { uid, wahl, app, fertig } – derselbe
   Chat, darunter die Wahl 1/2/3 (Wörter von der Rückseite, co_wahl_zeilen) und die Claude Desktop-App als zweiter Weg. Bei 3 ist
   der Agent der Co für das Konzept: rechts stehen Projekt (nur lesen) und die Themen, die er über die AMW anlegt. */
function onboardingAnsicht(weg, { zurueck, weiter, abbrechen, co = null }) {
  const SPEICHER = "amw-onboarding-" + weg;                       /* dieselbe Sitzung nach Schließen und Wiederöffnen (Verlauf bleibt) */
  let z = null, warten = false, gezeigt = 0, offen = null, nachsehen = null, coWahlKasten = null;
  const alsCo = () => z?.rolle === "co";
  const api = (aktion, daten = {}) => schicken("/api/onboarding/" + aktion, { id: z?.id, ...daten });

  /* --- links: Chat ------------------------------------------------------------------------------------------------- */
  const verlauf = el("div", { class: "ob-verlauf", role: "log", "aria-live": "polite" },
    el("div", { class: "ob-nachricht ob-agent" }, t(weg === "bestand" ? "ob_hallo_bestand" : "ob_hallo_leer")));
  const denkt = el("div", { class: "ob-nachricht ob-agent ob-denkt", hidden: true }, el("span", { class: "ob-punkte" }), t("ob_denkt"));
  const eingabe = el("textarea", { rows: 2, placeholder: t("ob_eingabe_ph"), "aria-label": t("ob_eingabe_ph") });
  const senden = el("button", { class: "knopf haupt", type: "button", onclick: () => fragen("frage", { text: eingabe.value.trim() }, eingabe.value.trim()) }, t("ob_senden"));
  eingabe.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); senden.click(); } });
  const kosten = el("div", { class: "sehrleise ob-kosten" });
  const standZeile = el("div", { class: "ob-stand", hidden: true, "aria-live": "polite" });
  const chat = el("section", { class: "ob-chat", "aria-label": t("ob_chat") }, standZeile, verlauf,
    el("div", { class: "ob-unten" }, el("div", { class: "ob-eingabe" }, eingabe, senden), kosten));
  verlauf.append(denkt);

  /* --- rechts: Felder aus der Feld-Beschreibung (einmal gebaut, danach nur an Ort und Stelle geändert) ------------------- */
  const felder = {};
  let maske = [];
  const setzen = async (f, wert) => {
    try {
      zeichnen(await api("feld", { feld: f, wert }));
      if (felder[f].b.art === "ordner" && felder[f].b.nur_wenn && wert) fragen("frage", { text: t("ob_ordner_gewaehlt") }, t("ob_ordner_gewaehlt"));
    } catch (e) { toast(t("fehler", { x: e.message }), true); zeichnen(z); }
  };
  const ordnerDialog = async (b, start) => {                      /* A2335: Windows „Ordner auswählen“ über den Dienst */
    try { return (await schicken("/api/ordner/waehlen", { titel: obWort(b.name), start: start || "" })).pfad || ""; }
    catch (e) { toast(t("fehler", { x: e.message }), true); return ""; }
  };
  const feldBauen = b => {
    const f = b.feld, name = obWort(b.name);
    let x, knoepfe = null;
    if (b.art === "wahl") {
      knoepfe = b.werte.map((w, i) => el("button", { class: "klein-knopf ob-wahl-f", type: "button", "data-wert": w.wert,
        onclick: () => setzen(f, w.wert) }, `${i + 1} = ${obWort(w.wort)}`));
      x = el("div", { class: "ob-wahl-zeile", role: "group", "aria-label": name }, ...knoepfe);
    } else {
      x = (b.max || 0) > 100 && b.art === "text" ? el("textarea", { rows: 3, maxlength: b.max })
        : el("input", { autocomplete: "off", maxlength: b.max || 260, ...(b.art === "ordner" ? { placeholder: t("np_ordner_ph") } : {}) });
      x.addEventListener("change", () => { if (z) setzen(f, x.value); });
    }
    x.id = "ob-f-" + f;
    const zeile = b.art === "ordner" ? el("div", { class: "ob-ordner-zeile" }, x,
      el("button", { class: "knopf ob-ordner-k", type: "button", onclick: async () => { const p = await ordnerDialog(b, x.value.trim()); if (p) { x.value = p; setzen(f, p); } } },
        t("np_ordner_waehlen"))) : x;
    const was = el("span", { class: "ob-v-wert" }), grund = el("span", { class: "sehrleise ob-v-grund" });
    const nehmen = el("button", { class: "klein-knopf", type: "button", onclick: async () => {
      try { const r = await api("uebernehmen", { feld: f }); zeichnen(r); x.classList.remove("ob-neu"); void x.offsetWidth; x.classList.add("ob-neu"); }
      catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("ob_uebernehmen"));
    const vorschlag = el("div", { class: "ob-vorschlag", hidden: true }, el("span", {}, t("ob_vorschlag")), was, nehmen, grund);
    /* A2466 (TL #41254): Probelauf des Gesundheits-Checks nur auf Klick – als Lauf über die Schlange, Ergebnis hier am Feld */
    const probe = f === "gesundheit_befehl" ? el("div", { class: "ob-probe" },
      el("button", { class: "klein-knopf", type: "button", onclick: async () => {
        try { zeichnen(await api("probelauf")); } catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("ob_probelauf")),
      el("span", { class: "sehrleise ob-probe-text", style: "margin-left:8px" })) : null;
    const frage = el("button", { class: "klein-knopf hilfe-knopf ob-frage", type: "button", title: obWort(b.hilfe), "aria-label": t("ob_frage_h") + ": " + name,
      onclick: () => fragen("erklaeren", { feld: f }, t("ob_was_heisst", { x: name })) }, "?");
    const kasten = el("div", { class: "feld ob-feld", "data-feld": f, "data-art": b.art },
      el("label", b.art === "wahl" ? {} : { for: x.id }, name, b.pflicht ? el("span", { class: "ob-pflicht", "aria-hidden": "true" }, " *") : null, " ", frage),
      el("div", {}, zeile, vorschlag, probe));
    felder[f] = { b, x, knoepfe, was, grund, vorschlag, kasten, probe };
    return kasten;
  };
  const rechts = el("section", { class: "ob-felder", "aria-label": t("ob_felder") });
  const themenListe = el("ul", { class: "ob-themen-liste" });
  const themenKasten = el("div", { class: "ob-themen", hidden: true }, el("h4", {}, t("ob_themen")), themenListe);
  const felderBauen = m => {
    maske = m;
    rechts.replaceChildren(...m.flatMap(s => [el("h4", {}, obWort(s.titel)), ...s.felder.map(feldBauen)]), themenKasten);
    rolle("ziel")?.kasten.querySelector(":scope > div").append(poHinweis);
    rolle("arbeit")?.kasten.after(uebKasten, uebFertig);
  };

  /* --- A2406 (D2816, Marcel B2987): Bestand übernehmen in einem Schritt -------------------------------------------------
     Welche Felder Projektordner (ziel) und Arbeitsordner (arbeit) sind, sagt die Feld-Beschreibung (uebernahme) – hier steht
     kein Feldname (A2347). Am Projektordner: Hinweis (Vorschlag aus dem Bestand · leer); darunter – liegt der Bestand woanders
     und ist der Projektordner leer – der Kasten „Bestand übernehmen?“ mit den sechs Schritten und Ja/Nein. Ist der Projektordner
     nicht leer und weicht ab, fragt der Chat nach (1 = er ist schon das Projekt, 2 = anderen wählen). */
  const rolle = r => Object.values(felder).find(x => x.b.uebernahme === r);
  const poHinweis = el("div", { class: "ob-hinweis-v", hidden: true });
  const idName = el("input", { autocomplete: "off", "aria-label": t("ob_ue_name"), placeholder: t("ob_ue_name") });
  const idMail = el("input", { autocomplete: "off", type: "email", "aria-label": t("ob_ue_email"), placeholder: t("ob_ue_email") });
  const idFehlt = el("span", { class: "ob-id-h" }, t("ob_ue_fehlt"));
  const uebLage = el("p", { class: "ob-ueb-lage" }), uebKopie = el("li", {}), uebArbeit = el("li", {});
  const uebFehler = el("p", { class: "ob-hinweis-v ob-hinweis-warn", hidden: true });   /* A2431: Platz-Wurzel – schon vor „Ja“ */
  let uebNein = false;
  const uebJa = el("button", { class: "knopf haupt", type: "button", onclick: async () => {
    if (!z || warten) return;
    uebJa.disabled = true;
    try {
      for (const x of [rolle("ziel"), rolle("arbeit")])               /* was gerade getippt wurde, gilt (change kommt evtl. erst danach) */
        if (x && x.x.value.trim() !== (z.felder[x.b.feld] || "")) zeichnen(await api("feld", { feld: x.b.feld, wert: x.x.value.trim() }));
      if (!z.arbeitsordner_fehler)                                     /* A2431: abgelehnt – steht schon im Kasten */
        zeichnen(await api("uebernahme", { git_name: idName.value.trim(), git_email: idMail.value.trim(), text: t("ob_ue_ja") }));
    } catch (e) { toast(t("fehler", { x: e.message }), true); }
    uebJa.disabled = !!z?.arbeitsordner_fehler; } }, t("ob_ue_ja"));
  const uebKasten = el("div", { class: "karte ob-ueb", hidden: true },
    el("h4", {}, t("ob_ue_titel")), uebLage, uebFehler,
    el("ol", {}, uebKopie, el("li", {}, t("ob_ue_s2")),
      el("li", {}, t("ob_ue_s3"), el("div", { class: "ob-id" }, idName, idMail, idFehlt)),
      el("li", {}, t("ob_ue_s4")), el("li", {}, t("ob_ue_s5")), uebArbeit),
    el("div", { class: "aktionen" }, uebJa, el("button", { class: "knopf", type: "button", onclick: () => { uebNein = true; zeichnen(z); } }, t("ob_ue_nein"))));
  const uebListe = el("ol", { class: "ob-ueb-fertig" });
  const uebFertig = el("div", { class: "karte ob-ueb ok", hidden: true }, el("h4", {}, t("ob_ue_fertig")), uebListe);
  let abweichKasten = null, abweichFuer = "";
  const abweichBauen = (lage, p) => el("div", { class: "ob-abweich" },
    el("div", { class: "ob-nachricht ob-amw" }, t("ob_ue_anders", { p, x: lage.inhalt.join(", "), b: z.ordner })),
    el("div", { class: "ob-angebot", "data-art": "abweich" }, el("div", { class: "ob-angebot-k" },
      el("button", { class: "knopf ob-wahl-k", type: "button", "data-wahl": "1", onclick: async () => {
        try { zeichnen(await api("projektordner_gilt")); } catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("ob_ue_anders_1", { p })),
      el("button", { class: "knopf ob-wahl-k", type: "button", "data-wahl": "2", onclick: async () => {
        const ziel = rolle("ziel"), n = await ordnerDialog(ziel.b, ""); if (n) { ziel.x.value = n; setzen(ziel.b.feld, n); } } }, t("ob_ue_anders_2")))));
  const uebZeichnen = () => {
    const ziel = rolle("ziel"), arbeit = rolle("arbeit");
    if (!ziel) return;
    const lage = z.ordner_lage, p = z.felder[ziel.b.feld] || "", co = alsCo();
    if (arbeit) arbeit.x.readOnly = co || !!z.uebernahme;
    const hinweis = co || !lage ? "" : [z.projektordner_vorschlag ? t("ob_ue_vorschlag") : "", lage.art === "leer" ? t("ob_ue_leer")
      : lage.art === "anders" ? t("ob_ue_nicht_leer", { x: lage.inhalt.join(", ") }) : ""].filter(Boolean).join(" · ");
    if (poHinweis.textContent !== hinweis) poHinweis.textContent = hinweis;
    if (poHinweis.hidden === !!hinweis) poHinweis.hidden = !hinweis;
    poHinweis.classList.toggle("ob-hinweis-warn", lage?.art === "anders");
    const anbieten = !co && !uebNein && !z.uebernahme && lage?.art === "leer";
    if (uebKasten.hidden === anbieten) uebKasten.hidden = !anbieten;
    if (anbieten) {
      uebLage.textContent = t("ob_ue_lage", { b: z.ordner, p });
      const fehler = z.arbeitsordner_fehler ? t("ob_ue_platz", { x: z.arbeitsordner_fehler }) : "";
      if (uebFehler.textContent !== fehler) uebFehler.textContent = fehler;
      if (uebFehler.hidden === !!fehler) uebFehler.hidden = !fehler;
      uebJa.disabled = !!fehler;
      uebKopie.textContent = t("ob_ue_s1", { n: lage.dateien });
      uebArbeit.textContent = t("ob_ue_s6", { x: (arbeit && z.felder[arbeit.b.feld]) || "–" });
      const g = z.git || {};
      if (!idName.value && g.name && document.activeElement !== idName) idName.value = g.name;
      if (!idMail.value && g.email && document.activeElement !== idMail) idMail.value = g.email;
      idName.classList.toggle("fehlt", !g.name); idMail.classList.toggle("fehlt", !g.email);
      idFehlt.hidden = !!(g.name && g.email);
    }
    const fertig = !!z.uebernahme && !co;
    if (uebFertig.hidden === fertig) uebFertig.hidden = !fertig;
    if (fertig && uebListe.childElementCount !== z.uebernahme.schritte.length)
      uebListe.replaceChildren(...z.uebernahme.schritte.map(s => el("li", {}, s)));
    const nachfragen = !co && lage?.art === "anders" && !z.projektordner_gilt;
    if (nachfragen && (!abweichKasten || abweichFuer !== p)) { abweichKasten?.remove(); abweichKasten = abweichBauen(lage, p); abweichFuer = p; }
    if (!nachfragen && abweichKasten) { abweichKasten.remove(); abweichKasten = null; abweichFuer = ""; }
    if (abweichKasten && abweichKasten.nextElementSibling !== denkt) denkt.before(abweichKasten);   /* bleibt unter der jüngsten Nachricht */
  };
  const themenZeichnen = l => {                                   /* A2342: an Ort und Stelle – je Thema eine Zeile, nie neu aufgebaut */
    if (themenKasten.hidden === !!l.length) themenKasten.hidden = !l.length;
    for (const x of l) {
      const id = String(x.nr ?? x.name);
      let li = themenListe.querySelector(`[data-nr="${CSS.escape(id)}"]`);
      if (!li) { li = el("li", { "data-nr": id }, el("b", {}), el("span", { class: "sehrleise" })); themenListe.append(li); li.classList.add("ob-neu"); }
      const zeile = (x.text || "").split("\n")[0];
      if (li.firstChild.textContent !== x.name) li.firstChild.textContent = x.name;
      if (li.lastChild.textContent !== zeile) { li.lastChild.textContent = zeile; li.classList.remove("ob-neu"); void li.offsetWidth; li.classList.add("ob-neu"); }
    }
  };
  const coWahlBauen = () => {                                     /* TH177 F8: 1/2/3 unter dem Chat, dazu die Claude Desktop-App */
    const zeilen = (z.co_wahl_zeilen || {})[sprache] || (z.co_wahl_zeilen || {}).de || [];
    return el("div", { class: "ob-angebot ob-co-wahl", "data-art": "co" }, el("div", { class: "ob-angebot-k" },
      ...zeilen.map((zeile, i) => el("button", { class: "knopf ob-wahl-k", type: "button", "data-wahl": String(i + 1), onclick: async () => {
        const w = String(i + 1);
        if (w === "3") return fragen("co", { uid: co.uid, wahl: w }, zeile);
        try { await api("co", { uid: co.uid, wahl: w }); co.wahl(w); } catch (e) { toast(t("fehler", { x: e.message }), true); } } }, zeile)),
      el("button", { class: "knopf ob-co-app", type: "button", onclick: () => co.app() }, t("ob_co_app"))));
  };
  const beschreibung = f => felder[f]?.b;

  /* --- unter der Frage: das angebotene Bedienelement (nur unter der jüngsten Antwort, solange nichts danach kam) ---------- */
  let angebotKasten = null;
  const angebotBauen = a => {
    const b = beschreibung(a.feld);
    if (!b) return null;
    const name = obWort(b.name);
    let teile = [];
    if (a.art === "wahl") teile = obZeilen(b).map((zeile, i) => el("button", { class: "knopf ob-wahl-k", type: "button", "data-wert": b.werte[i].wert,
      onclick: () => fragen("antwort", { feld: a.feld, wert: b.werte[i].wert, sprache }, zeile) }, zeile));
    else if (a.art === "ordner") teile = [el("button", { class: "knopf ob-ordner-k", type: "button", onclick: async () => {
      const p = await ordnerDialog(b, z.felder[a.feld]);
      if (p) fragen("antwort", { feld: a.feld, wert: p }, `${name}: ${p}`); } }, t("np_ordner_waehlen"))];
    else if (a.art === "bestaetigen") {
      const v = z.vorschlaege[a.feld];
      if (!v) return null;
      teile = [el("button", { class: "knopf ob-bestaetigen-k", type: "button",
        onclick: () => fragen("antwort", { feld: a.feld, bestaetigen: true }, t("ob_uebernommen", { x: name, w: v.wert })) }, t("ob_uebernehmen_w", { w: v.wert }))];
    }
    return el("div", { class: "ob-angebot", "data-art": a.art, "data-feld": a.feld, ...(a.art === "wahl" ? { "data-gleich": a.gleich ? "ja" : "nein" } : {}) },
      a.hinweis ? el("div", { class: "leise ob-angebot-h" }, a.hinweis) : null, el("div", { class: "ob-angebot-k" }, ...teile));
  };

  /* --- Zeichnen: nur was sich geändert hat ------------------------------------------------------------------------- */
  const blase = (n, juengste) => {
    if (n.wer !== "agent") return el("div", { class: "ob-nachricht ob-" + (n.wer === "mensch" ? "mensch" : "amw") }, n.text || "");
    const f = obStandLesen(n.text);
    if (juengste) {
      standZeile.hidden = !f.stand;
      if (f.stand) standZeile.replaceChildren(el("b", {}, t("ob_stand_frage", { n: f.stand.frage })), " · ", t("ob_stand_offen", { m: f.stand.offen }));
    }
    /* TL P1140 (TH156 Regel 1/6): der Stand steht nur einmal – im Kopf des Chats, nicht noch in der Sprechblase */
    return el("div", { class: "ob-nachricht ob-agent" }, mitAuszeichnung(f.text));
  };
  function zeichnen(neu) {
    z = neu;
    if (z.maske && !maske.length) felderBauen(z.maske);
    if (offen) { offen.remove(); offen = null; }
    const unten = verlauf.scrollHeight - verlauf.scrollTop - verlauf.clientHeight < 40;
    if (gezeigt < z.verlauf.length) {
      if (angebotKasten) { angebotKasten.remove(); angebotKasten = null; }          /* etwas Neues kam: das alte Angebot gilt nicht mehr */
      const juengste = z.verlauf.map(n => n.wer).lastIndexOf("agent");
      for (; gezeigt < z.verlauf.length; gezeigt++) denkt.before(blase(z.verlauf[gezeigt], gezeigt === juengste));
      const letzte = z.verlauf[z.verlauf.length - 1];
      if (letzte?.wer === "agent" && letzte.angebot) { angebotKasten = angebotBauen(letzte.angebot); if (angebotKasten) denkt.before(angebotKasten); }
    }
    for (const s of maske) for (const { feld: f } of s.felder) {
      const { b, x, knoepfe, was, grund, vorschlag, kasten } = felder[f], wert = z.felder[f] || "";
      if (b.nur_wenn) { const sichtbar = Object.entries(b.nur_wenn).every(([k, w]) => z.felder[k] === w); if (kasten.hidden === sichtbar) kasten.hidden = !sichtbar; }
      if (knoepfe) knoepfe.forEach(k => { const an = k.dataset.wert === wert; if (k.classList.contains("gewaehlt") !== an) { k.classList.toggle("gewaehlt", an); k.setAttribute("aria-pressed", an); } });
      else if (document.activeElement !== x && x.value !== wert) {
        x.value = wert;
        if (wert) { x.classList.remove("ob-neu"); void x.offsetWidth; x.classList.add("ob-neu"); }  /* füllt sich sichtbar */
      }
      const v = z.vorschlaege[f];
      const zeigen = !!v && v.wert !== wert;
      if (vorschlag.hidden === zeigen) vorschlag.hidden = !zeigen;
      if (zeigen && was.textContent !== v.wert) {
        const w = b.art === "wahl" ? b.werte.find(x => x.wert === v.wert) : null;
        was.textContent = w ? obWort(w.wort) : v.wert; }
      const g = zeigen && v.grund ? "· " + v.grund : "";                 /* A2466: auch ein neuer Grund zum selben Wert */
      if (grund.textContent !== g) grund.textContent = g;
      if (felder[f].probe) {
        const s = felder[f].probe.querySelector(".ob-probe-text"), tx = z.probelauf ? z.probelauf.text : t("ob_probelauf_h");
        if (s.textContent !== tx) s.textContent = tx;
      }
    }
    if (co) {                                                     /* A2342: Wahl zeigen, bis der Co im Chat weitermacht */
      const offenWahl = !(alsCo() && z.co_wahl === "3");
      if (offenWahl && !coWahlKasten) { coWahlKasten = coWahlBauen(); denkt.before(coWahlKasten); }
      else if (!offenWahl && coWahlKasten) { coWahlKasten.remove(); coWahlKasten = null; }
    }
    if (rechts.classList.contains("ob-co") !== alsCo()) rechts.classList.toggle("ob-co", alsCo());
    themenZeichnen(z.themen || []);
    if (maske.length) uebZeichnen();
    kosten.textContent = z.kosten_usd ? t("ob_kosten", { x: z.kosten_usd.toFixed(2), g: z.grenze_usd }) : "";
    laeuft(warten || !!z.laeuft);
    if (unten) verlauf.scrollTop = verlauf.scrollHeight;
    clearTimeout(nachsehen);                                    /* antwortet der Agent noch (z. B. nach Wiederöffnen): nachsehen */
    if (z.laeuft && !warten) nachsehen = setTimeout(() => api("zeigen").then(zeichnen).catch(() => {}), 2000);
    else if (z.probelauf?.offen) nachsehen = setTimeout(() => api("zeigen").then(zeichnen).catch(() => {}), 5000);   /* A2466 */
  }
  function laeuft(an) {
    denkt.hidden = !an;
    senden.disabled = an;
    rechts.querySelectorAll(".ob-frage, .ob-vorschlag button, .ob-wahl-f, .ob-ordner-k").forEach(b => { b.disabled = an || alsCo(); });
    rechts.querySelectorAll("input, textarea").forEach(x => { x.readOnly = alsCo(); });   /* als Co: das Projekt steht, rechts nur lesen */
    coWahlKasten?.querySelectorAll("button").forEach(b => { b.disabled = an; });
    angebotKasten?.querySelectorAll("button").forEach(b => { b.disabled = an; });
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
  /* --- Start: vorhandene Sitzung weiter, sonst neu ------------------------------------------------------------------ */
  (async () => {
    let sid = null; try { sid = sessionStorage.getItem(SPEICHER); } catch (e) {}
    try {
      let r = null;
      if (sid) { try { r = await schicken("/api/onboarding/zeigen", { id: sid }); } catch (e) { r = null; } }
      if (!r) r = await schicken("/api/onboarding/neu", { weg });
      try { sessionStorage.setItem(SPEICHER, r.id); } catch (e) {}
      zeichnen(r);
      eingabe.focus();
    } catch (e) { denkt.before(el("div", { class: "ob-nachricht ob-amw" }, e.message)); }
  })();

  const neuBeginnen = () => { try { sessionStorage.removeItem(SPEICHER); } catch (e) {} };
  const aktionen = co ? el("div", { class: "aktionen ob-aktionen" },
    el("button", { class: "knopf haupt", type: "button", onclick: () => co.fertig() }, t("ob_fertig")),
    el("button", { class: "knopf", type: "button", onclick: abbrechen }, t("abbrechen")))
  : el("div", { class: "aktionen ob-aktionen" },
    el("button", { class: "knopf", type: "button", onclick: zurueck }, t("npw_zurueck")),
    el("button", { class: "knopf haupt", type: "button", onclick: () => weiter(z ? { ...z.felder, onboarding: z.id,   /* A2406: Sitzung und Themen-Entwurf */
      themen: ((z.themen_vorschlag || {}).themen || []).map(x => x.name) } : {}, neuBeginnen) }, t("ob_weiter")),
    el("button", { class: "knopf", type: "button", onclick: abbrechen }, t("abbrechen")));
  return el("div", { class: "ob", "data-weg": weg }, el("div", { class: "ob-raster" }, chat, rechts), aktionen);
}
