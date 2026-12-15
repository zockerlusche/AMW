/* A2564 (TH180 F4 Schnitt P1, Mockup D2813 – B2975): Menü „Ablauf“ – nur lesen. Leitstand-Stil, eine Spalte senkrecht, am Handy gleich.
   Kopf: Kapazität als Werte. Drei Zonen von oben: gelaufen (zugeklappt; eine Zeile je Version, zurückgenommene Pakete rot mit Grund) ·
   läuft (Zustand wie in der Umsetzung, A3030) · offen (eine Zeile je geplanter Startminute). Chips brechen um: Nummer, Kurztitel, Agent als Name und
   Farbrand. Klick auf einen Chip → Seitenfenster wie im Leitstand (lsFenster). Daten: /api/ablauf (ablauf_api.ansicht).
   Regel 12: still im Takt (STILL_TAUSCHEN) – Knöpfe suchen Daten und Behälter beim Klick (zustand.ablauf, querySelector). */
const ALF_FARBEN = 8;
function alfFarbe(k) {
  if (!k) return "var(--sehrleise)";
  let h = 0;
  for (const c of k) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return `var(--alf-ag${h % ALF_FARBEN})`;
}
const alfUhr = iso => iso ? new Date(iso).toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit" }) : "–";
const alfWer = c => c.agent ? rufname(c.agent) : c.art === "headless" ? "Headless" : "–";
const alfMs = c => c.meilenstein != null ? "M" + c.meilenstein : null;
/* A3030 (TH200 G4/L): Zone „läuft“ – Zustand wie in Umsetzung und Leitstand (zustand.zustand, Texte fu_z_*), bei gesperrt und
   nachbessern mit Grund (wie der Hinweis der Umsetzung) */
const alfZustand = c => c.zustand ? t("fu_z_" + c.zustand) + (c.grund && (c.zustand === "gesperrt" || c.zustand === "nachbessern") ? ": " + c.grund : "") : "";
function alfUnter(c, zone) {
  if (zone === "gelaufen") return c.zurueck ? "✗ " + t("alf_zurueck") : [alfMs(c), c.groesse].filter(Boolean).join(" · ");
  if (zone === "laeuft") return alfZustand(c);
  if (zone === "ohne") return alfMs(c) || "";                                    /* A2960: ohne Agentenarbeit – keine Zeiten */
  if (c.zustand === "nicht_gestartet") return [alfMs(c), t("alf_nicht_gestartet")].filter(Boolean).join(" · ");   /* A2956: ohne Uhrzeit */
  if (c.wartet_auf) return t("lst_wartet_auf", { x: c.wartet_auf });
  return [alfMs(c), t("alf_ab", { x: alfUhr(c.start_utc) })].filter(Boolean).join(" · ");
}
function alfChip(c, zone, gruende, bewegt, hinweis) {
  const titel = c.zurueck ? `${t("alf_zurueck")}: ${c.zurueck}` : gruende ? gruende.map(g => "✗ " + alfGrundText(g)).join("\n")
    : bewegt ? "✓ " + t("alf_passt") : c.titel;
  return el("button", { type: "button", class: `alf-chip ${zone}` + (c.zurueck ? " zurueck" : "")
    + (c.zustand === "nicht_gestartet" ? " nicht-gestartet" : "")
    + (gruende ? " rot" : bewegt ? " gut" : ""), "data-aid": c.aid, "data-agent": c.agent || "", style: `--alf-ag:${alfFarbe(c.agent)}`, title: titel,
    onclick: () => { if (Date.now() - (zustand.alfNachZug || 0) > 400) alfFenster(c.aid); } },
    el("span", { class: "alf-n" }, zone === "offen" && !API ? el("span", { class: "alf-griff", title: t("alf_ziehen"), "aria-hidden": "true",
      onpointerdown: e => alfZiehStart(e, c.aid) }, "≡") : null,
      el("span", { class: "ref" }, kennung("A", c.aid)), el("span", { class: "alf-wer" }, alfWer(c))),
    el("span", { class: "alf-t" }, c.titel),
    el("span", { class: "alf-b" }, alfUnter(c, zone)),
    hinweis && !gruende ? el("span", { class: "alf-vm" }, hinweis.map(alfGrundText).join(" · ")) : null);   /* A2566: „vor M<n>“, grün */
}
function alfKopf(k) {
  if (!k) return null;
  const wert = (n, text) => el("span", {}, el("b", {}, String(n)), " ", text);
  return el("div", { class: "alf-kopf" },
    wert(k.agenten, t("alf_k_agenten")), wert(k.plaetze, t("alf_k_headless")),
    k.kerne ? el("span", {}, t("alf_k_kerne"), " ", el("b", {}, `${k.kerne_frei ?? "–"}/${k.kerne}`)) : null,
    k.andere_laeufe ? el("span", {}, t("alf_k_rechner"), " ", el("b", {}, String(k.andere_laeufe)), " ", t("alf_k_andere")) : null);
}
function alfZone(art, titel, ...rest) {
  return el("div", { class: "alf-zone " + art }, el("span", {}, titel), ...rest);
}
/* gelaufen und ohne Agentenarbeit (A2960) sind zugeklappt; der Knopf sucht seine Gruppe beim Klick (der stille Tausch kann sie ersetzt haben) */
const ALF_KLAPP = { gelaufen: "alfGelaufen", ohne: "alfOhne" };
function alfUmschalten(art) {
  const k = ALF_KLAPP[art];
  zustand[k] = !zustand[k];
  document.querySelector(".alf-" + art)?.classList.toggle("offen", !!zustand[k]);
  const b = document.querySelector(`.alf-zone.${art} button`);
  if (b) b.textContent = t(zustand[k] ? "alf_zu" : "alf_auf");
}
function alfKlappZone(art, titel, n) {
  return alfZone(art, titel, el("span", { class: "alf-zahl" }, String(n)),
    el("button", { type: "button", class: "klein-knopf", onclick: () => alfUmschalten(art) }, t(zustand[ALF_KLAPP[art]] ? "alf_zu" : "alf_auf")));
}
/* A3024 (TH180 OP4): ein gelaufener Haltepunkt ist verbraucht – eine Zeile in „gelaufen“ mit Art-Symbol, Art und Zeit des Weiter;
   nur ansehen (kein ✕, kein Weiter). Nach der Zeit zwischen den Versionen. */
const ALF_HP_SYM = { stopp: "⏹", pruefpunkt: "✓", backup: "⤓", volltest: "▶", pause: "⏸", aufraeumung: "♻" };
function alfHpGelaufen(h) {
  return el("div", { class: "alf-zeile alf-hp-gelaufen", "data-hp": h.id },
    el("span", { class: "alf-version", title: zeit(h.zeit_utc) }, el("span", { class: "alf-hp-sym", "aria-hidden": "true" }, ALF_HP_SYM[h.art] || "⏸"),
      el("small", {}, alfUhr(h.zeit_utc))),
    el("span", { class: "alf-hp-name" }, t("alf_hp_" + h.art)));
}
function alfInhalt(d) {
  const g = d.gelaufen || [], hg = d.gelaufen_haltepunkte || [], n = g.reduce((s, z) => s + z.pakete.length, 0) + hg.length;
  const teile = [];
  if (g.length || hg.length) {
    const zeilen = [...g.map(z => [z.zeit_utc || "", el("div", { class: "alf-zeile", "data-version": z.version },
        el("span", { class: "alf-version", title: zeit(z.zeit_utc) }, z.version, el("small", {}, alfUhr(z.zeit_utc))),
        ...z.pakete.map(c => alfChip(c, "gelaufen")))]),
      ...hg.map(h => [h.zeit_utc || "", alfHpGelaufen(h)])].sort((a, b) => a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0);
    teile.push(alfKlappZone("gelaufen", t("alf_gelaufen"), n));
    teile.push(el("div", { class: "alf-gelaufen" + (zustand.alfGelaufen ? " offen" : "") }, ...zeilen.map(z => z[1])));
  }
  const vorne = alfHpVorne(d);                                                  /* A2568: Haltepunkte ohne sichtbaren Chip stehen vorne */
  if (vorne.length) teile.push(el("div", { class: "alf-halt" }, el("span", { class: "alf-halt-lbl" }, "⏸"), ...vorne.map(h => alfHpZeile(h, true))));
  const offen = d.offen || [], laeuft = d.laeuft || [];
  if (laeuft.length)
    teile.push(alfZone("laeuft", t("alf_laeuft")), el("div", { class: "alf-zeile" }, ...laeuft.map(c => alfStapel(c, "laeuft", d))),
      offen.length ? alfZwischen(d, laeuft) : null);
  if (offen.length) {                                                           /* A2565: Zeilen aus dem Entwurf, Prüfung live */
    const zeilen = alfZeilen(d), chips = alfChips(d), hin = {}, pr = alfPruefen(zeilen, chips, d.kopf?.plaetze, hin), bef = alfRot(d, pr);
    const bewegt = a => !!zustand.alfEntwurf && !!zustand.alfBewegt?.has(a);   /* grün nur, was der Mensch gezogen hat */
    teile.push(alfZone("offen", t("alf_offen")), alfGap(0), ...zeilen.flatMap((z, i) => [
      el("div", { class: "alf-zeile", "data-row": i }, ...z.map(a => alfStapel(chips[a], "offen", d, bef[a], bewegt(a), hin[a]))),
      i < zeilen.length - 1 ? alfZwischen(d, z.map(a => chips[a])) : null, alfGap(i + 1)]));
  }
  if (offen.length || laeuft.length || alfHpEnde(d).length) teile.push(alfEnde(d));   /* A2960: ＋ nach der letzten Zeile (A2959) */
  const ohne = d.ohne_agentenarbeit || [];                                      /* A2960 (A2956): eigene Gruppe, zugeklappt, ohne Zeiten */
  if (ohne.length) teile.push(alfKlappZone("ohne", t("alf_ohne"), ohne.length),
    el("div", { class: "alf-ohne" + (zustand.alfOhne ? " offen" : "") }, el("div", { class: "alf-zeile" }, ...ohne.map(c => alfChip(c, "ohne")))));
  return teile.filter(Boolean);
}
async function sichtAblauf() {
  let d;
  try { d = await holen("/api/ablauf"); } catch (e) { rahmen(t("n_ablauf")).append(el("div", { class: "leer" }, t("fehler", { x: e.message || e }))); return; }
  zustand.ablauf = d;
  if (zustand.alfEntwurf && !alfGeaendert()) alfEntwurfSetzen(null);        /* A2565: der Plan hat den Entwurf eingeholt */
  const m = rahmen(t("n_ablauf"));
  m.append(...[alfKopf(d.kopf), alfAgentWahl(d), alfLeiste(d), alfKonflikte(d)].filter(Boolean), el("section", { class: "karte alf-raster" }, ...alfInhalt(d)));
  alfFilter();
}
/* A2862 (F5570=A, Marcel 12.12.): die frühere Arbeitsliste je Agent (Seite #arbeit) als Filter „nach Agent“ – gewählt, zeigt der Ablauf nur
   dessen Pakete (gelaufen, läuft, offen); Zeilen ohne eines davon fallen weg. Ziehen nur ohne Filter: die Reihenfolge braucht den ganzen Plan.
   Nur lesen – darum auch online. Die Wahl steht in zustand.alfAgent und gilt nach jedem Neuzeichnen (alfNeu, stiller Tausch). */
function alfAgentWahl(d) {
  const ks = [...new Set([...(d.gelaufen || []).flatMap(z => z.pakete), ...(d.laeuft || []), ...(d.offen || []).flat(), ...(d.ohne_agentenarbeit || [])]
    .map(c => c.agent).filter(Boolean))].sort();
  if (zustand.alfAgent && !ks.includes(zustand.alfAgent)) zustand.alfAgent = "";
  return el("label", { class: "alf-filter" }, el("span", {}, t("alf_nach_agent")),                  /* A2960 (TH156): lesbar, hell und dunkel */
    el("select", { class: "alf-agent", onchange: e => { zustand.alfAgent = e.target.value; alfFilter(); } },
      el("option", { value: "" }, t("alle_agenten")),
      ks.map(k => el("option", { value: k, ...(k === zustand.alfAgent ? { selected: true } : {}) }, rufname(k)))));
}
function alfFilter() {
  const r = document.querySelector("#inhalt .alf-raster"), k = zustand.alfAgent || "";
  if (!r) return;
  r.classList.toggle("gefiltert", !!k);
  const sel = ".alf-stapel, .alf-gelaufen .alf-chip, .alf-ohne .alf-chip";
  for (const s of r.querySelectorAll(sel)) s.hidden = !!k && s.dataset.agent !== k;
  for (const z of r.querySelectorAll(".alf-zeile")) z.hidden = !!k && ![...z.querySelectorAll(sel)].some(s => !s.hidden);
}
/* Seitenfenster: sofort die Werte aus dem Ablauf, danach Auftrag, Wartegründe, Läufe und Prüfungen aus /api/aufgabe */
function alfFinden(aid) {
  const d = zustand.ablauf || {};
  for (const z of d.gelaufen || []) { const c = z.pakete.find(x => x.aid === aid); if (c) return [c, "gelaufen", z]; }
  const l = (d.laeuft || []).find(x => x.aid === aid);
  if (l) return [l, "laeuft", null];
  for (const z of d.offen || []) { const c = z.find(x => x.aid === aid); if (c) return [c, "offen", null]; }
  const o = (d.ohne_agentenarbeit || []).find(x => x.aid === aid);
  if (o) return [o, "ohne", null];
  return [{ aid, titel: "" }, "offen", null];
}
async function alfFenster(aid) {
  const [c, zone, v] = alfFinden(aid);
  const felder = [[t("alf_f_agent"), alfWer(c)], alfMs(c) ? [t("alf_f_meilenstein"), alfMs(c)] : null,
    zone === "laeuft" ? [t("alf_f_zustand"), alfZustand(c)] : null,
    v ? [t("alf_f_live"), `${v.version} · ${zeit(v.zeit_utc)}`] : null,
    c.zurueck ? [t("alf_zurueck"), c.zurueck] : null,
    zone !== "gelaufen" && c.start_utc ? [t("alf_f_zeit"), c.wartet_auf ? t("lst_wartet_auf", { x: c.wartet_auf }) : `${alfUhr(c.start_utc)}–${alfUhr(c.ende_utc)}`] : null,
    c.zustand === "nicht_gestartet" ? [t("alf_f_zeit"), t("alf_nicht_gestartet")] : zone === "ohne" ? [t("alf_f_zeit"), t("alf_ohne")] : null,
    (c.nach || []).length ? [t("alf_f_nach"), c.nach.map(x => kennung("A", x)).join(", ")] : null];
  lsFenster(`${kennung("A", aid)} · ${c.titel}`, felder, ...(zone === "offen" ? [alfFensterOrdnen(aid)] : []), el("div", { class: "alf-mehr" }));
  let a;
  try { a = await holen("/api/aufgabe?id=" + aid); } catch (e) { return; }
  const box = document.querySelector("#ls-fenster .alf-mehr");
  if (!box || !a) return;
  const block = (titel, zeilen) => zeilen.length ? el("div", { class: "au-block" }, el("h4", {}, titel), ...zeilen) : null;
  const gruen = (a.pruefungen || []).filter(p => p.ergebnis === "gruen").pop();
  if (v && gruen?.ergebnis_utc) box.append(el("div", { class: "pjw-felder" }, el("span", {}, t("alf_f_gruen")), el("span", {}, zeit(gruen.ergebnis_utc))));
  box.append(...[a.auftrag ? el("div", { class: "au-auftrag" }, markdown(a.auftrag)) : null,
    block(t("au_wartegruende"), (a.wartegruende || []).filter(w => !w.erledigt_utc).map(w => el("div", { class: "au-zeile" }, "⇢ " + grundText(w.bezug)))),
    block(t("au_laeufe", { n: (a.laeufe || []).length }), (a.laeufe || []).slice(-5).map(l => el("div", { class: "au-zeile" },
      `L${l.id} · ${l.status}` + (l.rc != null ? ` · rc ${l.rc}` : "") + ` · ${l.beschreibung}`))),
    block(t("au_pruefungen", { n: (a.pruefungen || []).length }), (a.pruefungen || []).slice(-3).map(p => el("div", { class: "au-zeile" },
      `P${p.id} · ${p.ergebnis}` + (p.ergebnis_utc ? ` · ${zeit(p.ergebnis_utc)}` : "")))),
    el("a", { class: "verweis", onclick: () => aufgabeDialog(aid) }, t("uk_ansehen"))].filter(Boolean));
}
/* A2568 (TH180 Teil 3, Mockup D2813): Haltepunkte ohne Wortprosa – ＋ am Chip (danach: Stopp oder Prüfpunkt), darunter „↳ Stopp“ mit ✕
   (entfernt einen, der noch nichts tut) bzw. „Weiter“ am erreichten. Die Regeln rechnet die AMW (haltepunkte.py); ein Verstoß kommt als
   Meldung. Nur am PC (wie die Reihenfolge) – online nur ansehen. Daten: /api/ablauf „haltepunkte“ (die noch etwas halten). */
const ALF_HP_CHIP = ["stopp", "pruefpunkt", "aufraeumung"];             /* A2960: pruefpunkt heißt auf der Seite „Benutzer-Test“ */
const alfHpAm = (d, aid) => (d.haltepunkte || []).filter(h => h.stelle[0] === "paket" && h.stelle[1] === aid);
/* für alle zwischen Zeilen: die Stelle ist das letzte Paket der Zeile ("A<aid>" – die AMW findet die Zeile, in der es gerade steht) */
const ALF_HP_ALLE = ["pruefpunkt", "backup", "aufraeumung", "volltest", "pause", "stopp"];
const alfHpPaket = h => h.stelle[0] === "paket" ? h.stelle[1] : /^A\d+$/.test(String(h.stelle[1])) ? Number(String(h.stelle[1]).slice(1)) : null;
function alfHpVorne(d) {
  const sichtbar = new Set([...(d.laeuft || []), ...(d.offen || []).flat()].map(c => c.aid));
  return (d.haltepunkte || []).filter(h => h.stelle[0] !== "ende" && !sichtbar.has(alfHpPaket(h)));
}
/* A2960 (A2959): am Ende – nach der letzten Zeile; erreicht, wenn alles davor fertig ist. ＋ wie zwischen den Zeilen (alle Arten). */
const alfHpEnde = d => (d.haltepunkte || []).filter(h => h.stelle[0] === "ende");
function alfEnde(d) {
  const hp = alfHpEnde(d), schon = hp.map(h => h.art);
  const menue = e => alfMenue(e, ALF_HP_ALLE, schon, (art, bis) => alfHpTun("setzen", { nach: { ende: true }, art, ...(bis ? { bis } : {}) }), t("alf_hp_menue_ende"));
  if (!hp.length)
    return API ? null : el("button", { type: "button", class: "alf-luecke alf-ende", title: t("alf_hp_am_ende"), "aria-label": t("alf_hp_am_ende"), onclick: menue }, el("span", {}, "＋"));
  return el("div", { class: "alf-halt alf-ende" }, el("span", { class: "alf-halt-lbl" }, "⏸"), ...hp.map(h => alfHpZeile(h, false)),
    !API && ALF_HP_ALLE.some(a => !schon.includes(a)) ? el("button", { type: "button", class: "alf-plus", title: t("alf_hp_am_ende"), "aria-label": t("alf_hp_am_ende"), onclick: menue }, "＋") : null);
}
function alfZwischen(d, zeile) {
  const ids = new Set(zeile.map(c => c.aid)), nach = zeile[zeile.length - 1].aid;
  const hp = (d.haltepunkte || []).filter(h => h.stelle[0] === "zeile" && ids.has(alfHpPaket(h))), schon = hp.map(h => h.art);
  const menue = e => alfMenue(e, ALF_HP_ALLE, schon, (art, bis) => alfHpTun("setzen", { nach: { zeile: "A" + nach }, art, ...(bis ? { bis } : {}) }), t("alf_hp_menue_alle"));
  if (!hp.length)
    return API ? null : el("button", { type: "button", class: "alf-luecke", "data-nach": nach, title: t("alf_hp_fuer_alle"), "aria-label": t("alf_hp_fuer_alle"), onclick: menue }, el("span", {}, "＋"));
  return el("div", { class: "alf-halt", "data-nach": nach }, el("span", { class: "alf-halt-lbl" }, "⏸"), ...hp.map(h => alfHpZeile(h, false)),
    !API && ALF_HP_ALLE.some(a => !schon.includes(a)) ? el("button", { type: "button", class: "alf-plus", title: t("alf_hp_fuer_alle"), "aria-label": t("alf_hp_fuer_alle"), onclick: menue }, "＋") : null);
}
const alfBis = b => /^\d{4}-\d\d-\d\dT/.test(b || "") ? alfUhr(b) : b || "";
function alfHpZeile(h, mitStelle) {
  const erreicht = h.zustand === "erreicht" || h.zustand === "rot";
  const lage = h.zustand === "rot" ? t("alf_hp_rot") : h.ergebnis === "laeuft" ? t("alf_hp_laeuft") : h.zustand === "erreicht" ? t("alf_hp_wartet") : "";
  const wo = h.stelle[0] === "paket" ? kennung("A", h.stelle[1]) : h.stelle[0] === "ende" ? t("alf_hp_am_ende") : t("alf_hp_zeile", { n: h.stelle[1] });
  const name = t("alf_hp_" + h.art) + (h.art === "pause" && h.bis ? " " + t("alf_hp_bis", { x: alfBis(h.bis) }) : "");
  return el("div", { class: `alf-hp ${h.zustand}`, "data-hp": h.id },
    h.art === "pruefpunkt" ? el("button", { type: "button", class: "alf-hp-name alf-hp-anleitung", title: t("alf_bt_anleitung"),   /* A2960 (A2958) */
      onclick: e => { e.stopPropagation(); alfAnleitung(h); } }, (mitStelle ? wo + " " : "") + "↳ " + name + " · " + t("alf_bt_punkte", { n: (h.anleitung || []).length }))
      : el("span", { class: "alf-hp-name" }, (mitStelle ? wo + " " : "") + "↳ " + name),
    lage ? el("span", { class: "alf-hp-zustand" }, lage) : null,
    !API && erreicht ? el("button", { type: "button", class: "knopf haupt alf-hp-weiter",                 /* Entscheidung gefüllt (B3037) */ onclick: e => { e.stopPropagation(); alfHpTun("weiter", { id: h.id }); } }, t("alf_hp_weiter")) : null,
    !API && !erreicht ? el("button", { type: "button", class: "alf-hp-x", title: t("alf_hp_weg"), "aria-label": t("alf_hp_weg"),
      onclick: e => { e.stopPropagation(); alfHpTun("entfernen", { id: h.id }); } }, "✕") : null);
}
/* A2960 (A2958): der Benutzer-Test – je Paket ein Punkt: Was (Satz für die Versionshinweise, sonst Titel), Wo (Bilder, Mockups) */
function alfAnleitung(h) {
  const p = h.anleitung || [];
  const wo = h.stelle[0] === "ende" ? t("alf_hp_am_ende") : h.stelle[0] === "paket" ? kennung("A", h.stelle[1]) : t("alf_hp_zeile", { n: h.stelle[1] });
  lsFenster(t("alf_hp_pruefpunkt"), [[t("alf_bt_stelle"), wo]],
    el("ol", { class: "alf-anleitung" }, ...(p.length ? p.map(x => el("li", { "data-aid": x.aid, class: x.fertig ? "fertig" : "" },
      el("a", { class: "ref", onclick: () => alfFenster(x.aid) }, kennung("A", x.aid)), " ", x.was,
      x.wo.length ? el("div", { class: "leise" }, t("alf_bt_wo"), " ", ...x.wo.flatMap((w, i) => [i ? " · " : "", el("a", { class: "verweis", onclick: () => dokumentDialog(w.id) }, w.text)])) : null,
      x.klickweg ? el("div", { class: "leise" }, t("alf_bt_klickweg"), " ", x.klickweg) : null)) : [el("li", { class: "leise" }, t("alf_bt_leer"))])));
}
function alfStapel(c, zone, d, gruende, bewegt, hinweis) {
  const hp = alfHpAm(d, c.aid), schon = hp.map(h => h.art);
  return el("div", { class: "alf-stapel", "data-aid": c.aid, "data-agent": c.agent || "" }, alfChip(c, zone, gruende, bewegt, hinweis), ...hp.map(h => alfHpZeile(h, false)),
    !API && ALF_HP_CHIP.some(a => !schon.includes(a)) ? el("button", { type: "button", class: "alf-plus", title: t("alf_hp_nach_paket"), "aria-label": t("alf_hp_nach_paket"),
      onclick: e => alfMenue(e, ALF_HP_CHIP, schon, art => alfHpTun("setzen", { nach: { paket: c.aid }, art }), t("alf_hp_menue_chip", { x: kennung("A", c.aid) })) }, "＋") : null);
}
function alfMenue(e, arten, schon, wahl, titel) {
  e.stopPropagation();
  document.querySelector(".alf-menue")?.remove();
  const bisFrage = () => {                         /* eine Pause braucht ihr Ende: Uhrzeit im Menü, dann OK */
    const feld = el("input", { type: "time", class: "alf-bis", "aria-label": t("alf_hp_pause_bis") });
    const ok = () => { if (!feld.value) { feld.focus(); return; } m.remove(); wahl("pause", feld.value); };
    m.replaceChildren(el("small", {}, t("alf_hp_pause_bis")), el("div", { class: "alf-bis-zeile" }, feld,
      el("button", { type: "button", class: "klein-knopf alf-bis-ok", onclick: ev => { ev.stopPropagation(); ok(); } }, t("alf_hp_ok"))));
    feld.addEventListener("keydown", ev => { if (ev.key === "Enter") ok(); });
    feld.focus();
  };
  const m = el("div", { class: "alf-menue", role: "menu", onclick: ev => ev.stopPropagation() }, el("small", {}, titel),
    ...arten.map(a => el("button", { type: "button", role: "menuitem", class: "alf-menue-p" + (schon.includes(a) ? " aus" : ""), "data-art": a, disabled: schon.includes(a),
      onclick: ev => { ev.stopPropagation(); if (a === "pause") { bisFrage(); return; } m.remove(); wahl(a); } }, t("alf_hp_" + a) + (schon.includes(a) ? " · " + t("alf_hp_schon") : ""))));
  document.body.append(m);
  const r = e.currentTarget.getBoundingClientRect();
  m.style.left = Math.max(8, Math.min(r.left, innerWidth - 248)) + "px";
  m.style.top = Math.max(8, Math.min(r.bottom + 4, innerHeight - m.offsetHeight - 8)) + "px";
  setTimeout(() => document.addEventListener("click", () => m.remove(), { once: true }));
}
async function alfHpTun(aktion, daten) {
  try { await schicken("/api/ablauf/haltepunkt-" + aktion, daten); } catch (e) { toast(fehlerSatz(e), true); return; }
  if (zustand.sicht === "ablauf") await sichtAblauf();
}
/* A2565 (TH180 Teil 2 Nr. 5–7, Mockup D2813): Ordnen. Ziehen am Griff ≡ nur rauf/runter (kein Agentenwechsel): auf eine Zeile loslassen =
   in diese Zeile, zwischen zwei Zeilen = eigene Zeile. Prüfung live: Chip rot mit Grund im Tooltip, verschoben und passend grün. Entwurf
   nur in der Seite (zustand.alfEntwurf – der stille Tausch zeichnet ihn aus dem Zustand weiter, ungespeichert hält er das Neuladen an);
   „Speichern“ gesperrt, solange ein Chip rot ist; „Verwerfen“ nimmt den Entwurf zurück, ohne Entwurf die gespeicherte Ordnung (dann
   rechnet wieder die AMW). Nur am PC (wie Haltepunkte) – online nur ansehen. Dieselbe Prüfung rechnet der Dienst beim Speichern
   (ablauf_api.pruefen, gleiche Codes; der Test vergleicht beide über node). */
/* A2565-PRUEFUNG-ANFANG */
function alfBereichNorm(b) {
  let n = String(b).split("\\").join("/");
  while (n.startsWith("./")) n = n.slice(2);
  return n.toLowerCase();
}
function alfGemeinsam(a, b) {
  for (const x of a) for (const y of b) {
    const x2 = alfBereichNorm(x), y2 = alfBereichNorm(y);
    if (x2 === y2 || x2.startsWith(y2.replace(/\*+$/, "")) || y2.startsWith(x2.replace(/\*+$/, ""))) return x;
  }
  return null;
}
function alfPruefen(zeilen, chips, plaetze, hinweise) {
  const bef = {}, dazu = (aid, code, werte) => (bef[aid] ||= []).push([code, werte]);
  const wo = {}, grenze = Math.max(Number(plaetze) || 0, 1);
  zeilen.forEach((z, i) => z.forEach(a => { wo[a] = i; }));
  zeilen.forEach((z, i) => {
    const je = new Map();
    for (const a of z) {
      const c = chips[a], wer = c.art === "headless" ? "headless" : c.agent;
      if (wer) { if (!je.has(wer)) je.set(wer, []); je.get(wer).push(a); }
    }
    for (const [wer, ids] of je) {
      if (wer === "headless" && ids.length > grenze) ids.forEach(a => dazu(a, "headless", { n: grenze }));
      else if (wer !== "headless" && ids.length > 1) ids.forEach(a => dazu(a, "agent", { x: wer }));
    }
    z.forEach((a, n) => z.slice(n + 1).forEach(b => {
      const ca = chips[a], cb = chips[b], g = alfGemeinsam(ca.bereiche || [], cb.bereiche || []);
      if (g) { dazu(a, "bereich", { x: g, a: b }); dazu(b, "bereich", { x: g, a: a }); }
      if ((ca.nie || []).includes(b) || (cb.nie || []).includes(a)) { dazu(a, "nie", { a: b }); dazu(b, "nie", { a: a }); }
      const r = (ca.ressource || "").trim();
      if (r && r.toLowerCase() === (cb.ressource || "").trim().toLowerCase()) { dazu(a, "ressource", { x: r, a: b }); dazu(b, "ressource", { x: r, a: a }); }
    }));
    for (const a of z) for (const v of chips[a].nach || []) if ((wo[v] ?? -1) >= i) dazu(a, "vor", { a: v });
  });
  if (hinweise) zeilen.forEach((z, i) => z.forEach(a => {                     /* A2566 (TH180 OP2): „vor M<n>“, solange nicht „vor“-rot */
    const m = chips[a].meilenstein;
    if (m == null || (bef[a] || []).some(g => g[0] === "vor")) return;
    const kleiner = zeilen.slice(i + 1).flat().filter(b => !chips[b].meilenstein_zu)     /* A2957: nicht auf verworfene/fertige */
      .map(b => chips[b].meilenstein).filter(x => x != null && x < m);
    if (kleiner.length) hinweise[a] = [["vor_m", { n: Math.min(...kleiner) }]];
  }));
  return bef;
}
function alfVerschoben(zeilen, aid, ziel) {
  const r = zeilen.map(z => z.filter(x => x !== aid));
  if (ziel.row != null) r[ziel.row].push(aid); else r.splice(ziel.gap, 0, [aid]);
  return r.filter(z => z.length);
}
/* A2565-PRUEFUNG-ENDE */
const alfGrundText = ([code, w]) => t("alf_p_" + code, { ...w, ...(w.a != null ? { a: kennung("A", w.a) } : {}) });   /* auch t("alf_p_vor_m") */
const alfServerZeilen = d => (d.offen || []).map(z => z.map(c => c.aid));
const alfChips = d => Object.fromEntries((d.offen || []).flat().map(c => [c.aid, c]));
/* Zeilen der Zone „offen“: der Entwurf (ohne inzwischen fertige Pakete), neue Pakete in den Zeilen der AMW dahinter */
function alfZeilen(d) {
  const e = zustand.alfEntwurf, server = alfServerZeilen(d);
  if (!e) return server;
  const da = new Set(server.flat()), zeilen = e.map(z => z.filter(a => da.has(a))).filter(z => z.length), drin = new Set(zeilen.flat());
  for (const z of server) { const neu = z.filter(a => !drin.has(a)); if (neu.length) zeilen.push(neu); }
  return zeilen;
}
function alfGeaendert() {
  const d = zustand.ablauf;
  return !!(d && zustand.alfEntwurf && JSON.stringify(alfZeilen(d)) !== JSON.stringify(alfServerZeilen(d)));
}
function alfEntwurfSetzen(zeilen, aid) {
  zustand.alfEntwurf = zeilen;
  if (aid != null) (zustand.alfBewegt ||= new Set()).add(aid);
  if (!alfGeaendert()) { zustand.alfEntwurf = null; zustand.alfBewegt = null; }
}
/* A2960: rot ist ohne Entwurf, was die AMW nicht lösen konnte (d.konflikte); mit Entwurf rechnet die Seite (alfPruefen) */
function alfRot(d, pr) {
  if (alfGeaendert()) return pr ?? alfPruefen(alfZeilen(d), alfChips(d), d.kopf?.plaetze);
  const aus = {};
  for (const k of d.konflikte || []) (aus[k.aid] ||= []).push([k.code, k.werte || {}]);
  return aus;
}
function alfKonflikte(d) {
  const k = d.konflikte || [];
  if (!k.length) return null;
  return el("div", { class: "alf-konflikte" }, ...k.map(x => el("button", { type: "button", class: "alf-konflikt", "data-aid": x.aid, onclick: () => alfFenster(x.aid) },
    el("span", { class: "ref" }, kennung("A", x.aid)), el("span", {}, "✗ " + alfGrundText([x.code, x.werte || {}])))));
}
const alfGap = i => API ? null : el("div", { class: "alf-gap", "data-gap": i }, el("span", {}));
/* Leiste über dem Raster: Lage (Plan der AMW / von Hand geordnet / Entwurf gültig / n Konflikte) · Verwerfen · Speichern */
function alfLeiste(d) {
  if (API) return null;
  const n = Object.keys(alfRot(d)).length, g = alfGeaendert(), rot = n > 0;
  const [art, text] = g ? (rot ? ["rot", t("alf_e_rot", { n })] : ["ok", t("alf_e_gut")])
    : rot ? ["rot", t("alf_e_konflikt", { n })] : d.ordnung ? ["hand", t("alf_e_hand", { x: zeit(d.ordnung.zeit_utc) })] : ["ok", t("alf_e_amw")];
  return el("div", { class: "alf-leiste" }, el("span", { class: "alf-lage " + art }, text),
    el("button", { type: "button", class: "knopf alf-verwerfen", disabled: !g && !d.ordnung, title: g ? null : t("alf_verwerfen_plan"), onclick: alfVerwerfen },
      t("alf_verwerfen")),
    el("button", { type: "button", class: "knopf haupt alf-speichern", disabled: !g || rot, onclick: alfSpeichern }, t("alf_speichern")));
}
/* ohne Abruf neu zeichnen (nach Ziehen und Knöpfen) – Behälter beim Aufruf suchen (Regel 12: der stille Tausch kann sie ersetzt haben) */
function alfNeu() {
  const d = zustand.ablauf, r = document.querySelector("#inhalt .alf-raster");
  if (!d || !r) return;
  r.replaceChildren(...alfInhalt(d));
  alfFilter();
  const l = document.querySelector("#inhalt .alf-leiste"), neu = alfLeiste(d);
  if (l && neu) l.replaceWith(neu);
  const k = document.querySelector("#inhalt .alf-konflikte"), kn = alfKonflikte(d);
  if (k && kn) k.replaceWith(kn); else if (k) k.remove();
}
async function alfSpeichern() {
  const d = zustand.ablauf;
  if (!d) return;
  try { await schicken("/api/ablauf/ordnung-speichern", { zeilen: alfZeilen(d) }); } catch (e) { toast(fehlerSatz(e), true); return; }
  alfEntwurfSetzen(null);
  toast(t("alf_gespeichert"));
  if (zustand.sicht === "ablauf") await sichtAblauf();
}
async function alfVerwerfen() {
  if (alfGeaendert()) { alfEntwurfSetzen(null); alfNeu(); return; }
  try { await schicken("/api/ablauf/ordnung-verwerfen", {}); } catch (e) { toast(fehlerSatz(e), true); return; }
  if (zustand.sicht === "ablauf") await sichtAblauf();
}
/* Ziehen: ein Geist folgt dem Zeiger; das Ziel (Zeile oder Lücke) zeigt vorab grün/rot, ob der Chip dort passt */
function alfZiehStart(e, aid) {
  if (API || e.button > 0 || zustand.alfAgent) return;                  /* A2862: mit Filter kein Ziehen */
  e.preventDefault(); e.stopPropagation();
  const chip = e.currentTarget.closest(".alf-chip"), r = chip.getBoundingClientRect(), g = chip.cloneNode(true);
  g.classList.add("alf-geist"); g.classList.remove("rot", "gut"); g.style.width = r.width + "px";
  document.body.append(g);
  zustand.alfZug = { aid, g, ziel: null };
  document.body.classList.add("alf-zieht"); chip.classList.add("alf-weg");
  alfZiehen(e);
  addEventListener("pointermove", alfZiehen);
  addEventListener("pointerup", alfZiehEnde, { once: true });
  addEventListener("pointercancel", alfZiehEnde, { once: true });
}
function alfZiehen(e) {
  const z = zustand.alfZug, d = zustand.ablauf;
  if (!z || !d) return;
  gedrueckt = Date.now();                                           /* solange gezogen wird, zeichnet der Takt nicht neu (A2117) */
  z.g.style.left = (e.clientX - 20) + "px"; z.g.style.top = (e.clientY - 16) + "px";
  for (const x of document.querySelectorAll(".alf-ziel-ok, .alf-ziel-rot")) { x.classList.remove("alf-ziel-ok", "alf-ziel-rot"); if (x.dataset.gap != null) x.firstChild.textContent = ""; }
  const ziel = document.elementFromPoint(e.clientX, e.clientY)?.closest("#inhalt .alf-raster [data-row], #inhalt .alf-raster [data-gap]");
  z.ziel = null;
  if (ziel) {
    z.ziel = ziel.dataset.row != null ? { row: +ziel.dataset.row } : { gap: +ziel.dataset.gap };
    const ok = !alfPruefen(alfVerschoben(alfZeilen(d), z.aid, z.ziel), alfChips(d), d.kopf?.plaetze)[z.aid];
    ziel.classList.add(ok ? "alf-ziel-ok" : "alf-ziel-rot");
    if (ziel.dataset.gap != null) ziel.firstChild.textContent = ok ? "✓" : "✗";
  }
  const rand = 60, schritt = e.clientY < rand ? -14 : e.clientY > innerHeight - rand ? 14 : 0;
  if (schritt) { $("#inhalt").scrollBy(0, schritt); window.scrollBy(0, schritt); }
}
function alfZiehEnde() {
  removeEventListener("pointermove", alfZiehen);
  removeEventListener("pointerup", alfZiehEnde); removeEventListener("pointercancel", alfZiehEnde);
  const z = zustand.alfZug;
  zustand.alfZug = null; zustand.alfNachZug = Date.now();
  document.body.classList.remove("alf-zieht");
  if (!z) return;
  z.g.remove();
  if (z.ziel && zustand.ablauf) alfEntwurfSetzen(alfVerschoben(alfZeilen(zustand.ablauf), z.aid, z.ziel), z.aid);
  alfNeu();
}
/* Seitenfenster eines offenen Chips: Befund der Prüfung, dazu ▲ früher · ▼ später · allein (dasselbe wie Ziehen, auch am Handy ohne Ziehen) */
function alfFensterOrdnen(aid) {
  const d = zustand.ablauf, gruende = d ? alfRot(d)[aid] : null;
  const befund = el("div", { class: "alf-befund" }, ...(gruende ? gruende.map(g => el("div", { class: "rot" }, "✗ " + alfGrundText(g)))
    : [el("div", { class: "ok" }, "✓ " + t("alf_passt"))]));
  if (API) return befund;
  const knopf = (text, f) => el("button", { type: "button", class: "klein-knopf", onclick: () => alfSchieben(aid, f) }, t(text));
  return el("div", { class: "alf-ordnen" }, befund, el("div", { class: "alf-aktionen" }, knopf("alf_frueher", -1), knopf("alf_spaeter", 1), knopf("alf_allein", 0)));
}
function alfSchieben(aid, f) {
  const d = zustand.ablauf;
  if (!d) return;
  const zeilen = alfZeilen(d), i = zeilen.findIndex(z => z.includes(aid)), j = i + f;
  if (i < 0) return;
  const ziel = f === 0 ? { gap: i } : j < 0 ? { gap: 0 } : j >= zeilen.length ? { gap: zeilen.length } : { row: j };
  alfEntwurfSetzen(alfVerschoben(zeilen, aid, ziel), aid);
  alfNeu();
  alfFenster(aid);
}
