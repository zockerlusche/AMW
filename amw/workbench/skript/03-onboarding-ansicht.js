/* A2341 (TH177 F6 P5c) → A2407 (B2980 Paket 2, Mockup D2814, B2987): Onboarding als eigene Seite „Neues Projekt“ – links der
   Agent, rechts nur, was entsteht (Ordner, Themen mit Fundstellen, nur aufgelistet, offen, Team); Grunddaten als eine Zeile,
   die Felder öffnet ✎. A1–A5 laufen im Gespräch: Ordner → Sichtung → Grunddaten → Team → Anlegen → Konzept (Stufe von der
   Rückseite, onboarding_agent.stufe). Rückseite: /api/onboarding/{neu,zeigen,frage,erklaeren,antwort,feld,uebernehmen,ordner,
   team,co}, nur am PC. Der Agent schlägt nur vor; was in einem Feld steht, entscheidet der Mensch.
   EIN Fragemuster (B23/B9/B11/B20): jede Frage – vom Agenten (frage_stellen, bedienelement_anbieten) oder von der AMW (Ordner,
   Team, Anlegen, Konzept) – ist dieselbe Karte: Titel, Stand, nummerierte Wahlen mit Halbsatz zur Folge, Empfehlung; eine
   getippte Nummer gilt wie der Klick (B21a). Kein Neuzeichnen (A2217, TH156 Regel 10): der Chat wächst nur nach unten, alles
   andere ändert sich an Ort und Stelle. */
/* A2347 (Marcel W2526): Felder, Wahl-Knöpfe und ihre Wörter kommen nur aus der Feld-Beschreibung der Rückseite (z.maske). */
const obWort = x => (x && (x[sprache] || x.de)) || "";
const obZeilen = b => b.werte.map((w, i) => `${i + 1} = ${obWort(w.wort)}`);
/* Marcel W2524: beginnt eine Antwort mit der Stand-Zeile „Frage 3 · noch etwa 5 offen“, steht sie über dem Chat (nur ohne Karte). */
const OB_STAND = /^(?:Frage|Question) (\d{1,3}) · (?:noch etwa|about) (\d{1,3}) (?:offen|left)$/;
function obStandLesen(text) {
  const z = String(text || "").replace(/\r/g, "").split("\n");
  const s = z.length ? z[0].trim().match(OB_STAND) : null;
  return s ? { stand: { frage: +s[1], offen: +s[2] }, text: z.slice(1).join("\n").trim() } : { stand: null, text: String(text || "") };
}
/* Steht die Frage als Karte da, gehören Stand, Zeilen „1 = …“ und „Empfehlung: n“ nicht noch einmal in die Sprechblase (Regel 6). */
/* Namen der Stufen (onboarding_agent.STUFEN) */
const OB_STUFE = { ordner: "ob_stufe_ordner", sichtung: "ob_stufe_sichtung", grunddaten: "ob_stufe_grunddaten", team: "ob_stufe_team",
  anlegen: "ob_stufe_anlegen", konzept: "ob_stufe_konzept" };
const obOhneWahlzeilen = text => String(text || "").split("\n")
  .filter(z => !OB_STAND.test(z.trim()) && !/^\s*\d{1,2}\s*=\s/.test(z) && !/^\s*(?:Empfehlung|Recommendation):\s*\d/.test(z)).join("\n").trim();

/* Die eine Fragekarte. f = { titel, stand?, zitat?, wahlen: [{ wort, folge }], empfehlung? (1…n) }; waehlen(n) beim Klick. */
function obKarte(f, waehlen, art = "agent") {
  const kopf = el("div", { class: "ob-k-kopf" }, el("span", { class: "ob-k-titel" }, f.titel),
    f.stand ? el("span", { class: "ob-k-stand" }, typeof f.stand === "string" ? f.stand
      : t("ob_stand_frage", { n: f.stand.frage }) + " · " + t("ob_stand_offen", { m: f.stand.offen })) : null);
  const wahlen = el("div", { class: "ob-k-wahlen", role: "group", "aria-label": f.titel },
    ...f.wahlen.map((w, i) => el("button", { class: "ob-k-wahl" + (f.empfehlung === i + 1 ? " empfohlen" : ""), type: "button", "data-wahl": String(i + 1),
      onclick: () => waehlen(i + 1) },
      el("span", { class: "ob-k-nr" }, String(i + 1)), el("span", { class: "ob-k-wort" }, w.wort),
      f.empfehlung === i + 1 ? el("span", { class: "ob-k-emp" }, t("ob_empfohlen")) : null,
      w.folge ? el("span", { class: "ob-k-folge" }, w.folge) : null)));
  return el("div", { class: "ob-karte", "data-art": art }, kopf, f.zitat ? el("div", { class: "ob-k-zitat" }, f.zitat) : null, wahlen,
    el("div", { class: "ob-k-antwort", hidden: true }));
}
const obBeantwortet = (karte, text) => {           /* die Karte bleibt im Verlauf, klein, mit der Antwort */
  karte.classList.add("beantwortet");
  const a = karte.querySelector(".ob-k-antwort"), m = String(text || "").match(/^(\d{1,2}) = (.*)$/s);
  a.replaceChildren(...(m ? [el("b", {}, m[1] + " "), m[2]] : [text])); a.hidden = false;
  karte.querySelectorAll("button").forEach(b => { b.disabled = true; });
};

function onboardingAnsicht(weg, { abbrechen } = {}) {
  const SPEICHER = "amw-onboarding-" + weg;                       /* dieselbe Sitzung nach Schließen und Wiederöffnen (Verlauf bleibt) */
  let zumProjekt = null;
  let z = null, warten = false, gezeigt = 0, offen = null, nachsehen = null, amwKarte = null, amwArt = "", angelegt = null;
  const alsCo = () => z?.rolle === "co";
  const api = (aktion, daten = {}) => schicken("/api/onboarding/" + aktion, { id: z?.id, ...daten });
  try { angelegt = JSON.parse(sessionStorage.getItem(SPEICHER + "-projekt") || "null"); } catch (e) {}

  /* --- oben: Grunddaten als eine Zeile, Stufen, ✎ öffnet die Felder ------------------------------------------------- */
  const chipName = el("b", { class: "ob-g-name" }), chipKennung = el("span", { class: "chip mono ob-g-kennung" }),
    chipSprache = el("span", { class: "chip ob-g-sprache" }), chipOrdner = el("span", { class: "chip mono ob-g-ordner" });
  const stift = el("button", { class: "klein-knopf ob-stift", type: "button", title: t("ob_felder"), "aria-label": t("ob_felder"),
    "aria-expanded": "false", onclick: () => felderAuf(rechts.hidden) }, "✎");
  const kosten = el("span", { class: "sehrleise mono ob-kosten" });
  const grund = el("div", { class: "ob-grund" }, chipName, chipKennung, chipSprache, chipOrdner, stift, kosten);
  const stufenZeile = el("div", { class: "ob-stufen", "aria-live": "polite" });

  /* --- links: Chat ------------------------------------------------------------------------------------------------- */
  const verlauf = el("div", { class: "ob-verlauf", role: "log", "aria-live": "polite" },
    el("div", { class: "ob-nachricht ob-agent" }, t(weg === "bestand" ? "ob_hallo_bestand" : "ob_hallo_leer")));
  const denkt = el("div", { class: "ob-nachricht ob-agent ob-denkt", hidden: true }, el("span", { class: "ob-punkte" }), t("ob_denkt"));
  const eingabe = el("textarea", { rows: 1, placeholder: t("ob_eingabe_ph"), "aria-label": t("ob_eingabe_ph") });
  const senden = el("button", { class: "knopf haupt", type: "button", onclick: () => absenden() }, t("ob_senden"));
  eingabe.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); senden.click(); } });
  const standZeile = el("div", { class: "ob-stand", hidden: true, "aria-live": "polite" });
  const chat = el("section", { class: "ob-chat", "aria-label": t("ob_chat") }, standZeile, verlauf,
    el("div", { class: "ob-unten" }, el("div", { class: "ob-eingabe" }, eingabe, senden)));
  verlauf.append(denkt);

  /* --- Felder (hinter ✎): aus der Feld-Beschreibung, einmal gebaut, danach nur an Ort und Stelle geändert ---------------- */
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
    const was = el("span", { class: "ob-v-wert" }), grundText = el("span", { class: "sehrleise ob-v-grund" });
    const nehmen = el("button", { class: "klein-knopf", type: "button", onclick: async () => {
      try { const r = await api("uebernehmen", { feld: f }); zeichnen(r); x.classList.remove("ob-neu"); void x.offsetWidth; x.classList.add("ob-neu"); }
      catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("ob_uebernehmen"));
    const vorschlag = el("div", { class: "ob-vorschlag", hidden: true }, el("span", {}, t("ob_vorschlag")), was, nehmen, grundText);
    /* A2466 (TL #41254): Probelauf des Gesundheits-Checks nur auf Klick – als Lauf über die Schlange, Ergebnis hier am Feld */
    const probe = b.probe ? el("div", { class: "ob-probe" },
      el("button", { class: "klein-knopf", type: "button", onclick: async () => {
        try { zeichnen(await api("probelauf")); } catch (e) { toast(t("fehler", { x: e.message }), true); } } }, t("ob_probelauf")),
      el("span", { class: "sehrleise ob-probe-text", style: "margin-left:8px" })) : null;
    const frage = el("button", { class: "klein-knopf hilfe-knopf ob-frage", type: "button", title: obWort(b.hilfe), "aria-label": t("ob_frage_h") + ": " + name,
      onclick: () => fragen("erklaeren", { feld: f }, t("ob_was_heisst", { x: name })) }, "?");
    const kasten = el("div", { class: "feld ob-feld", "data-feld": f, "data-art": b.art },
      el("label", b.art === "wahl" ? {} : { for: x.id }, name, b.pflicht ? el("span", { class: "ob-pflicht", "aria-hidden": "true" }, " *") : null, " ", frage),
      el("div", {}, zeile, vorschlag, probe));
    felder[f] = { b, x, knoepfe, was, grund: grundText, vorschlag, kasten, probe };
    return kasten;
  };
  const rechts = el("section", { class: "ob-felder", "aria-label": t("ob_felder"), hidden: true });
  const felderAuf = auf => { rechts.hidden = !auf; stift.setAttribute("aria-expanded", String(auf)); stift.classList.toggle("an", auf); };
  const felderBauen = m => {
    maske = m;
    rechts.replaceChildren(...m.flatMap(s => [el("h4", {}, obWort(s.titel)), ...s.felder.map(feldBauen)]));
    rolle("ziel")?.kasten.querySelector(":scope > div").append(poHinweis);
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
    for (const k of [uebKasten, uebFertig]) if (!k.hidden && k.nextElementSibling !== denkt) denkt.before(k);   /* A2407: Karte im Gespräch, unter der jüngsten Nachricht */
  };
  /* --- rechts: was entsteht (an Ort und Stelle; aufgeklappte Themen bleiben offen) ------------------------------------- */
  const leiste = el("button", { class: "ob-leiste", type: "button", "aria-expanded": "false", onclick: () => {
    const auf = !entsteht.classList.contains("auf"); entsteht.classList.toggle("auf", auf); leiste.setAttribute("aria-expanded", String(auf)); } });
  const bOrdner = el("div", { class: "ob-block", "data-block": "ordner" }), bThemen = el("div", { class: "ob-block", "data-block": "themen" }),
    bListe = el("div", { class: "ob-block", "data-block": "liste" }), bTeam = el("div", { class: "ob-block", "data-block": "team" });
  const entsteht = el("aside", { class: "ob-entsteht", "aria-label": t("ob_entsteht") }, leiste, bOrdner, bThemen, bListe, bTeam);
  const gemalt = {};
  const blockMalen = (b, schluessel, daten, bauen) => {           /* nur neu, wenn sich die Daten geändert haben */
    const j = JSON.stringify(daten);
    if (gemalt[schluessel] === j) return;
    gemalt[schluessel] = j;
    const auf = new Set([...b.querySelectorAll(".ob-thema.auf")].map(x => x.dataset.nr));
    b.replaceChildren(...bauen());
    b.querySelectorAll(".ob-thema").forEach(x => { if (auf.has(x.dataset.nr)) x.classList.add("auf"); });
  };
  const kopf4 = (text, zahl, zusatz) => el("h4", {}, el("span", {}, text), zahl != null ? el("span", { class: "ob-zahl" }, String(zahl)) : null,
    zusatz ? el("span", { class: "sehrleise" }, zusatz) : null);
  const zeileKV = (k, v, ok) => el("div", { class: "ob-kv" }, el("span", { class: "leise" }, k), el("span", { class: "mono" }, v || "–", ok ? el("span", { class: "ob-ok" }, " ✓") : null));
  const themenDaten = () => {
    if ((z.themen || []).length) return z.themen.map(x => ({ nr: "TH" + x.nr, name: x.name, fund: [] }));
    return ((z.themen_vorschlag || {}).themen || []).map(x => ({ nr: x.nr, name: x.name, fund: x.fundstellen || [] }));
  };
  function entstehtZeichnen() {
    const tv = z.themen_vorschlag || {}, th = themenDaten(), liste = (tv.nur_aufgelistet || []).map(x => x.pfad);
    blockMalen(bOrdner, "ordner", [z.ordner, z.kopf.projektordner, z.kopf.bestand], () => [kopf4(t("ob_b_ordner")),
      ...(z.kopf.bestand ? [zeileKV(t("ob_b_bestand"), z.ordner)] : []), zeileKV(t("np_ordner"), z.kopf.projektordner)]);
    blockMalen(bThemen, "themen", th, () => th.length ? [kopf4(t("ob_themen"), th.length, t("ob_entwurf")),
      ...th.map(x => {
        const k = el("div", { class: "ob-thema", "data-nr": x.nr });
        k.append(el("button", { type: "button", class: "ob-thema-k", onclick: () => k.classList.toggle("auf") },
            el("span", { class: "ob-th-nr mono" }, x.nr), el("span", { class: "ob-th-name" }, x.name),
            x.fund.length ? el("span", { class: "sehrleise ob-th-z" }, t("ob_fundstellen", { n: x.fund.length })) : null),
          el("div", { class: "ob-fund mono" }, ...x.fund.map(p => el("div", {}, p))));
        return k; })] : []);
    blockMalen(bListe, "liste", [liste, tv.offen ?? null, !!z.themen_vorschlag], () => z.themen_vorschlag ? [
      kopf4(t("ob_nur_aufgelistet"), liste.length), ...liste.map(p => el("div", { class: "mono ob-pfad" }, p)),
      kopf4(t("ob_offen"), tv.offen ?? 0)] : []);
    const team = z.team?.bestaetigt ? z.team : null;
    blockMalen(bTeam, "team", team, () => team ? [kopf4(t("ob_team")), el("div", {}, team.lead + " · " + t("ob_lead")), ...team.agenten.map(a => el("div", {}, a))] : []);
    const lz = th.length ? t("ob_l_themen", { n: th.length, m: liste.length }) : (z.ordner || z.kopf.projektordner || t("ob_b_ordner"));
    if (leiste.textContent !== lz) leiste.textContent = lz;
  }
  function grundZeichnen() {
    const k = z.kopf;                                             /* Werte fertig von der Rückseite – hier steht kein Feldname */
    const setze = (x, v) => { if (x.textContent !== v) x.textContent = v; };
    setze(chipName, k.name || angelegt?.name || ""); chipName.hidden = !chipName.textContent;   /* der Titel steht schon oben */
    setze(chipKennung, k.kennung); chipKennung.hidden = !k.kennung;
    chipKennung.classList.toggle("vor", k.kennung_vorschlag); chipKennung.title = k.kennung_vorschlag ? t("ob_vorschlag").replace(/:$/, "") : "";
    setze(chipSprache, k.sprache ? obWort(k.sprache) : ""); chipSprache.hidden = !k.sprache;
    setze(chipOrdner, k.projektordner); chipOrdner.hidden = !k.projektordner;
    setze(kosten, z.kosten_usd ? t("ob_kosten", { x: z.kosten_usd.toFixed(2), g: z.grenze_usd }) : "");
    const st = angelegt && !alsCo() ? "konzept" : z.stufe, i = z.stufen.indexOf(st);
    const n = z.stufen.map((s, j) => (j < i ? "f" : j === i ? "j" : "o") + s).join();
    if (stufenZeile.dataset.n !== n) {
      stufenZeile.dataset.n = n;
      stufenZeile.replaceChildren(...z.stufen.map((s, j) => el("span", { class: j < i ? "fertig" : j === i ? "jetzt" : "offen", "data-stufe": s }, t(OB_STUFE[s] || s))),
        el("span", { class: "ob-stufe-zahl" }, `${i + 1} / ${z.stufen.length}`));
    }
  }

  /* --- Verlauf: Sprechblasen und Fragekarten ------------------------------------------------------------------------ */
  const beschreibung = f => felder[f]?.b;
  const karteVomAgenten = a => {                                  /* jedes Angebot des Agenten im selben Muster */
    if (a.art === "frage") return obKarte(a, n => fragen("antwort", { wahl: n }, `${n} = ${a.wahlen[n - 1].wort}`));
    const b = beschreibung(a.feld);
    if (!b) return null;
    const name = obWort(b.name);
    if (a.art === "wahl") return obKarte({ titel: a.hinweis || name, wahlen: b.werte.map(w => ({ wort: obWort(w.wort) })) },
      n => fragen("antwort", { feld: a.feld, wert: b.werte[n - 1].wert, sprache }, obZeilen(b)[n - 1]));
    if (a.art === "ordner") return obKarte({ titel: a.hinweis || name, wahlen: [{ wort: t("np_ordner_waehlen"), folge: obWort(b.hilfe) }], empfehlung: 1 },
      async () => { const p = await ordnerDialog(b, z.felder[a.feld]); if (p) fragen("antwort", { feld: a.feld, wert: p }, `${name}: ${p}`); });
    const v = z.vorschlaege[a.feld];
    if (a.art !== "bestaetigen" || !v) return null;
    return obKarte({ titel: a.hinweis || name, zitat: v.wert, wahlen: [{ wort: t("ob_uebernehmen"), folge: t("ob_f_uebernehmen", { x: name }) },
      { wort: t("ob_aendern"), folge: t("ob_f_aendern") }], empfehlung: 1 },
      n => n === 1 ? fragen("antwort", { feld: a.feld, bestaetigen: true }, t("ob_uebernommen", { x: name, w: v.wert }))
        : (felderAuf(true), felder[a.feld]?.x.focus?.()));
  };
  const blase = (n, juengste) => {
    if (n.wer !== "agent") return el("div", { class: "ob-nachricht ob-" + (n.wer === "mensch" ? "mensch" : "amw") }, n.text || "");
    const f = obStandLesen(n.text);
    if (juengste) {
      const zeigen = !!f.stand && !n.angebot;
      standZeile.hidden = !zeigen;
      if (zeigen) standZeile.replaceChildren(el("b", {}, t("ob_stand_frage", { n: f.stand.frage })), " · ", t("ob_stand_offen", { m: f.stand.offen }));
    }
    const text = n.angebot ? obOhneWahlzeilen(n.text) : f.text;
    return text ? el("div", { class: "ob-nachricht ob-agent" }, mitAuszeichnung(text)) : null;
  };
  let offeneKarte = null;                                         /* Karte des Agenten unter der jüngsten Antwort */
  function verlaufZeichnen() {
    if (gezeigt >= z.verlauf.length) return;
    const juengste = z.verlauf.map(n => n.wer).lastIndexOf("agent");
    for (; gezeigt < z.verlauf.length; gezeigt++) {
      const n = z.verlauf[gezeigt], vorige = z.verlauf[gezeigt - 1];
      if (n.wer === "mensch" && offeneKarte && vorige?.angebot) {  /* die Antwort auf eine Karte steht in der Karte */
        obBeantwortet(offeneKarte, n.text); offeneKarte = null; continue;
      }
      if (offeneKarte) { offeneKarte.remove(); offeneKarte = null; }
      const b = blase(n, gezeigt === juengste);
      if (b) denkt.before(b);
      if (n.wer === "agent" && n.angebot) { offeneKarte = karteVomAgenten(n.angebot); if (offeneKarte) denkt.before(offeneKarte); }
    }
  }

  /* --- Karten der AMW: Ordner, Team, Anlegen, Konzept – nur, wenn keine Frage des Agenten offen ist (B2) ----------------- */
  const teamForm = () => {
    const tm = z.team || {};
    const lead = el("input", { value: tm.lead || "", maxlength: 30, "aria-label": t("np_lead") });
    const ag = el("input", { value: (tm.agenten || []).join(", "), "aria-label": t("np_agenten") });
    const ke = el("input", { value: z.kopf.kennung || tm.kennung || "", maxlength: 40, "aria-label": t("npw_kennung") });
    const ok = el("button", { class: "knopf haupt", type: "button", onclick: () => teamSetzen({ lead: lead.value, agenten: ag.value, kennung: ke.value }) }, t("ob_uebernehmen"));
    return el("div", { class: "ob-team-form" }, el("label", {}, t("np_lead"), lead), el("label", {}, t("np_agenten"), ag), el("label", {}, t("npw_kennung"), ke), ok);
  };
  async function teamSetzen(daten) {
    try { zeichnen(await api("team", daten)); } catch (e) { toast(t("fehler", { x: e.message }), true); }
  }
  async function anlegen() {
    if (warten) return;
    warten = true; laeuft(true);
    try {
      const tm = z.team;
      let rw = null; try { rw = await abrufen("/api/regelwerk?sprache=" + sprache); } catch (e) {}
      const farbe = Object.keys(FARBEN).find(x => !projekte.some(p => p.farbe === x)) || "bernstein";
      /* wie der Assistent: Grund-Regelwerk mit der Vorgabe, Rechte nach Vorgabe, eine freie Farbe; das Projekt bleibt pausiert */
      const r = await schicken("/api/projekt/neu", { ...z.anlegen, lead: tm.lead, agenten: tm.agenten.join(","),
        lead_chat: false, rechte: "vorgabe", farbe, regeln_von: "", ...(rw ? { regelwerk: { sprache, auswahl: rw.vorgabe, texte: {} } } : {}) });
      angelegt = { uid: r.uid, name: z.anlegen.name, konzept: r.konzept || null };
      try { sessionStorage.setItem(SPEICHER + "-projekt", JSON.stringify(angelegt)); } catch (e) {}
      denkt.before(el("div", { class: "ob-nachricht ob-amw" }, t("ob_angelegt_amw", { n: r.schritte.length })));
    } catch (e) { toast(t("fehler", { x: e.message }), true); }
    warten = false; laeuft(false); zeichnen(z);
  }
  const amwKarteBauen = art => {
    const tm = z.team || {}, of = z.ordner_feld;
    if (art === "ordner") {
      const b = beschreibung(of);
      return b ? obKarte({ titel: t("ob_k_ordner"), wahlen: [{ wort: t("np_ordner_waehlen"), folge: obWort(b.hilfe) }], empfehlung: 1 },
        async () => { const p = await ordnerDialog(b, z.felder[of]); if (p) setzen(of, p); }, "amw") : null;
    }
    if (art === "team") {
      const k = obKarte({ titel: t("ob_k_team"), stand: t("ob_stufe_team"), zitat: [tm.kennung, tm.lead + " (" + t("ob_lead") + ")", ...tm.agenten].join(" · "),
        wahlen: [{ wort: t("ob_so_uebernehmen"), folge: t("ob_f_team", { x: [tm.lead, ...tm.agenten].join(", ") }) }, { wort: t("ob_namen_aendern"), folge: t("ob_f_namen") }],
        empfehlung: 1 }, n => {
          if (n === 1) return teamSetzen({ lead: tm.lead, agenten: tm.agenten, kennung: z.kopf.kennung });
          if (!k.querySelector(".ob-team-form")) k.append(teamForm());
          k.querySelector(".ob-team-form input").focus(); }, "amw");
      return k;
    }
    if (art === "anlegen") {
      const th = themenDaten().length;
      return obKarte({ titel: t("ob_k_anlegen", { x: z.anlegen.name }), stand: t("ob_stufe_anlegen"),
        zitat: [z.anlegen.ordner, th ? t("ob_l_themen", { n: th, m: ((z.themen_vorschlag || {}).nur_aufgelistet || []).length }) : null,
          [tm.lead, ...tm.agenten].join(", ")].filter(Boolean).join(" · "),
        wahlen: [{ wort: t("np_anlegen"), folge: t("ob_f_anlegen", { n: 1 + tm.agenten.length }) }, { wort: t("ob_noch_aendern"), folge: t("ob_f_aendern") }],
        empfehlung: 1 }, n => n === 1 ? anlegen() : felderAuf(true), "amw");
    }
    if (art === "konzept") {
      const k = el("div", { class: "ob-angelegt" }, el("h3", {}, t("ob_angelegt", { x: angelegt.name })),
        el("div", { class: "sehrleise" }, [themenDaten().length ? t("ob_l_themen", { n: themenDaten().length, m: 0 }).split(" · ")[0] : null,
          z.kosten_usd ? z.kosten_usd.toFixed(2) + " $" : null].filter(Boolean).join(" · ")));
      const wege = [["3", "ob_w_luecken", "ob_f_luecken"], ["1", "ob_w_selbst", "ob_f_selbst"], ["2", "ob_w_bearbeiten", "ob_f_bearbeiten"], ["app", "ob_w_app", "ob_f_app"]];
      const karte = obKarte({ titel: t("ob_k_konzept"), stand: t("ob_stufe_konzept"), wahlen: wege.map(([, w, f]) => ({ wort: t(w), folge: t(f) })), empfehlung: 1 },
        n => konzeptWahl(wege[n - 1][0], t(wege[n - 1][1])), "amw");
      return el("div", { class: "ob-konzept" }, k, karte);
    }
    return null;
  };
  async function konzeptWahl(w, text) {
    const uid = angelegt.uid;
    if (w === "app") { dialog(t("ob_w_app"), projektWeiterSeite(uid, () => projektWechseln(uid, "projektweg"))); return; }
    if (w === "3") { await fragen("co", { uid, wahl: "3", sprache }, text); return; }   /* die Zeile im Gespräch wie der Knopf */
    try { await api("co", { uid, wahl: w }); } catch (e) { toast(t("fehler", { x: e.message }), true); return; }
    fertig(); projektWechseln(uid, w === "1" ? "themen" : "projektweg");
  }
  function amwKarteZeichnen() {
    const offenAgent = !!offeneKarte;
    const art = offenAgent || warten || z.laeuft ? "" : angelegt && !alsCo() ? "konzept"
      : ["ordner", "team", "anlegen"].includes(z.stufe) ? z.stufe : "";
    const schluessel = art + "|" + (art === "team" ? JSON.stringify(z.team) : art === "anlegen" ? JSON.stringify([z.anlegen, z.team]) : "");
    if (schluessel === amwArt) return;
    amwArt = schluessel;
    if (amwKarte) { amwKarte.remove(); amwKarte = null; }
    if (art) { amwKarte = amwKarteBauen(art); if (amwKarte) { amwKarte.classList.add("ob-amw-karte"); denkt.before(amwKarte); } }
  }

  /* --- Zeichnen: nur was sich geändert hat ------------------------------------------------------------------------- */
  function zeichnen(neu) {
    z = neu;
    if (z.maske && !maske.length) felderBauen(z.maske);
    if (offen) { offen.remove(); offen = null; }
    const unten = verlauf.scrollHeight - verlauf.scrollTop - verlauf.clientHeight < 40;
    verlaufZeichnen();
    for (const s of maske) for (const { feld: f } of s.felder) {
      const { b, x, knoepfe, was, grund: gt, vorschlag, kasten } = felder[f], wert = z.felder[f] || "";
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
      if (gt.textContent !== g) gt.textContent = g;
      if (felder[f].probe) {
        const s = felder[f].probe.querySelector(".ob-probe-text"), tx = z.probelauf ? z.probelauf.text : t("ob_probelauf_h");
        if (s.textContent !== tx) s.textContent = tx;
      }
    }
    if (rechts.classList.contains("ob-co") !== alsCo()) rechts.classList.toggle("ob-co", alsCo());
    grundZeichnen();
    entstehtZeichnen();
    amwKarteZeichnen();
    if (maske.length) uebZeichnen();
    if (zumProjekt && zumProjekt.hidden === alsCo()) zumProjekt.hidden = !alsCo();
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
    rechts.querySelectorAll("input, textarea").forEach(x => { x.readOnly = alsCo(); });   /* als Co: das Projekt steht, nur lesen */
    for (const k of [offeneKarte, amwKarte]) k?.querySelectorAll(".ob-k-wahl").forEach(b => { b.disabled = an; });
    if (an) verlauf.scrollTop = verlauf.scrollHeight;
  }
  /* B21a: eine getippte Nummer, die zu einer Karte der AMW passt, gilt wie der Klick; zu einer Karte des Agenten prüft es die
     Rückseite (onboarding_agent.getippte_wahl) – dort steht sie dann wie geklickt im Verlauf. */
  function absenden() {
    const text = eingabe.value.trim(), m = text.match(/^(\d{1,2})\.?$/);
    const k = !offeneKarte && amwKarte ? amwKarte.querySelector(`.ob-k-wahl[data-wahl="${m ? +m[1] : 0}"]`) : null;
    if (k && !k.disabled) { eingabe.value = ""; k.click(); return; }
    fragen("frage", { text }, text);
  }
  async function fragen(aktion, daten, text) {
    if (!z || warten || !text) return;
    warten = true;
    if (amwKarte) { amwKarte.remove(); amwKarte = null; amwArt = ""; }
    offen = el("div", { class: "ob-nachricht ob-mensch" }, text);   /* sofort sichtbar; die Antwort ersetzt sie durch den Verlauf */
    if (offeneKarte && aktion === "antwort") { obBeantwortet(offeneKarte, text); offen = null; }
    else denkt.before(offen);
    if (aktion === "frage") eingabe.value = "";
    laeuft(true);
    try { const r = await api(aktion, daten); warten = false; zeichnen(r); }
    catch (e) {
      warten = false;
      if (offen) { offen.remove(); offen = null; }
      if (aktion === "antwort" && offeneKarte) {                  /* nicht angekommen: die Karte gilt wieder */
        offeneKarte.classList.remove("beantwortet"); offeneKarte.querySelector(".ob-k-antwort").hidden = true;
        offeneKarte.querySelectorAll("button").forEach(b => { b.disabled = false; }); }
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
      if (sid) { try { r = await schicken("/api/onboarding/zeigen", { id: sid }, projekt, true); } catch (e) { r = null; } }
      if (!r) r = await schicken("/api/onboarding/neu", { weg }, projekt, true);   /* A2680: beim Öffnen, kein Klick */
      try { sessionStorage.setItem(SPEICHER, r.id); } catch (e) {}
      zeichnen(r);
      eingabe.focus();
    } catch (e) { denkt.before(el("div", { class: "ob-nachricht ob-amw" }, e.message)); }
  })();

  const fertig = () => { try { sessionStorage.removeItem(SPEICHER); sessionStorage.removeItem(SPEICHER + "-projekt"); } catch (e) {} };
  const weg_ = el("button", { class: "klein-knopf ob-abbrechen", type: "button", onclick: () => { fertig(); (abbrechen || (() => zeige("start")))(); } }, t("abbrechen"));
  /* als Co: ein Knopf in den Projektweg des neuen Projekts (dort geht es mit dem Begleiter weiter, A2408) */
  zumProjekt = el("button", { class: "knopf haupt ob-zum-projekt", type: "button", hidden: true,
    onclick: () => { const uid = angelegt?.uid || z?.projekt?.uid; fertig(); if (uid) projektWechseln(uid, "projektweg"); } }, t("ob_fertig"));
  return el("div", { class: "ob ob-seite", "data-weg": weg },
    el("div", { class: "ob-oben" }, grund, el("div", { class: "ob-stufen-zeile" }, stufenZeile, zumProjekt, weg_)), rechts,
    el("div", { class: "ob-raster" }, chat, entsteht));
}
/* A2407: die Seite „Neues Projekt“ (#neu) – nur am PC (online gibt es den Agenten nicht: dort der Assistent ohne Agent). */
function sichtNeuesProjekt() {
  if (API) { zeige("start"); projektNeuDialog(); return; }
  let weg = zustand.obWeg; try { weg = weg || sessionStorage.getItem("amw-ob-weg"); } catch (e) {}
  rahmen(t("np_titel")).append(onboardingAnsicht(weg === "bestand" ? "bestand" : "leer"));
}
