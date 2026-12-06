/* A2564 (TH180 F4 Schnitt P1, Mockup D2813 – B2975): Menü „Ablauf“ – nur lesen. Leitstand-Stil, eine Spalte senkrecht, am Handy gleich.
   Kopf: Kapazität als Werte. Drei Zonen von oben: gelaufen (zugeklappt; eine Zeile je Version, zurückgenommene Pakete rot mit Grund) ·
   läuft (Stufe nach TH188) · offen (eine Zeile je geplanter Startminute). Chips brechen um: Nummer, Kurztitel, Agent als Name und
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
function alfUnter(c, zone) {
  if (zone === "gelaufen") return c.zurueck ? "✗ " + t("alf_zurueck") : [alfMs(c), c.groesse].filter(Boolean).join(" · ");
  if (zone === "laeuft") return t("alf_s_" + c.stufe);
  if (c.wartet_auf) return t("lst_wartet_auf", { x: c.wartet_auf });
  return [alfMs(c), t("alf_ab", { x: alfUhr(c.start_utc) })].filter(Boolean).join(" · ");
}
function alfChip(c, zone) {
  return el("button", { type: "button", class: `alf-chip ${zone}` + (c.zurueck ? " zurueck" : "") + (c.stufe ? " stufe-" + c.stufe : ""),
    "data-aid": c.aid, style: `--alf-ag:${alfFarbe(c.agent)}`, title: c.zurueck ? `${t("alf_zurueck")}: ${c.zurueck}` : c.titel,
    onclick: () => alfFenster(c.aid) },
    el("span", { class: "alf-n" }, el("span", { class: "ref" }, kennung("A", c.aid)), el("span", { class: "alf-wer" }, alfWer(c))),
    el("span", { class: "alf-t" }, c.titel),
    el("span", { class: "alf-b" }, alfUnter(c, zone)));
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
/* gelaufen ist zugeklappt; der Knopf sucht seine Zone beim Klick (der stille Tausch kann sie ersetzt haben) */
function alfGelaufenUmschalten() {
  zustand.alfGelaufen = !zustand.alfGelaufen;
  document.querySelector(".alf-gelaufen")?.classList.toggle("offen", !!zustand.alfGelaufen);
  const b = document.querySelector(".alf-zone.gelaufen button");
  if (b) b.textContent = t(zustand.alfGelaufen ? "alf_zu" : "alf_auf");
}
function alfInhalt(d) {
  const g = d.gelaufen || [], n = g.reduce((s, z) => s + z.pakete.length, 0);
  const teile = [];
  if (g.length) {
    teile.push(alfZone("gelaufen", t("alf_gelaufen"), el("span", { class: "alf-zahl" }, String(n)),
      el("button", { type: "button", class: "klein-knopf", onclick: alfGelaufenUmschalten }, t(zustand.alfGelaufen ? "alf_zu" : "alf_auf"))));
    teile.push(el("div", { class: "alf-gelaufen" + (zustand.alfGelaufen ? " offen" : "") },
      ...g.map(z => el("div", { class: "alf-zeile", "data-version": z.version },
        el("span", { class: "alf-version", title: zeit(z.zeit_utc) }, z.version, el("small", {}, alfUhr(z.zeit_utc))),
        ...z.pakete.map(c => alfChip(c, "gelaufen"))))));
  }
  if ((d.laeuft || []).length)
    teile.push(alfZone("laeuft", t("alf_laeuft")), el("div", { class: "alf-zeile" }, ...d.laeuft.map(c => alfChip(c, "laeuft"))));
  if ((d.offen || []).length)
    teile.push(alfZone("offen", t("alf_offen")), ...d.offen.map(z => el("div", { class: "alf-zeile" }, ...z.map(c => alfChip(c, "offen")))));
  return teile;
}
async function sichtAblauf() {
  let d;
  try { d = await holen("/api/ablauf"); } catch (e) { rahmen(t("n_ablauf")).append(el("div", { class: "leer" }, t("fehler", { x: e.message || e }))); return; }
  zustand.ablauf = d;
  const m = rahmen(t("n_ablauf"));
  m.append(...[alfKopf(d.kopf)].filter(Boolean), el("section", { class: "karte alf-raster" }, ...alfInhalt(d)));
}
/* Seitenfenster: sofort die Werte aus dem Ablauf, danach Auftrag, Wartegründe, Läufe und Prüfungen aus /api/aufgabe */
function alfFinden(aid) {
  const d = zustand.ablauf || {};
  for (const z of d.gelaufen || []) { const c = z.pakete.find(x => x.aid === aid); if (c) return [c, "gelaufen", z]; }
  const l = (d.laeuft || []).find(x => x.aid === aid);
  if (l) return [l, "laeuft", null];
  for (const z of d.offen || []) { const c = z.find(x => x.aid === aid); if (c) return [c, "offen", null]; }
  return [{ aid, titel: "" }, "offen", null];
}
async function alfFenster(aid) {
  const [c, zone, v] = alfFinden(aid);
  const felder = [[t("alf_f_agent"), alfWer(c)], alfMs(c) ? [t("alf_f_meilenstein"), alfMs(c)] : null,
    zone === "laeuft" ? [t("alf_f_stufe"), t("alf_s_" + c.stufe)] : null,
    v ? [t("alf_f_live"), `${v.version} · ${zeit(v.zeit_utc)}`] : null,
    c.zurueck ? [t("alf_zurueck"), c.zurueck] : null,
    zone !== "gelaufen" && c.start_utc ? [t("alf_f_zeit"), c.wartet_auf ? t("lst_wartet_auf", { x: c.wartet_auf }) : `${alfUhr(c.start_utc)}–${alfUhr(c.ende_utc)}`] : null,
    (c.nach || []).length ? [t("alf_f_nach"), c.nach.map(x => kennung("A", x)).join(", ")] : null];
  lsFenster(`${kennung("A", aid)} · ${c.titel}`, felder, el("div", { class: "alf-mehr" }));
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
