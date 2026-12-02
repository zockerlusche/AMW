/* A2006 (TH156 F10, Kleinprobe D1534 v4): der Leitstand – die Startseite. Von oben nach unten: Kopf (Zustand · Projektdetails ·
   Steuerung), Bänder nur bei Anlass, Fortschritt, Für dich, Agenten, Ressourcen, Zuletzt · Jetzt · Als Nächstes, Zeitplan,
   Entscheidungen der AMW, darunter die Steuerung. Sofort aus /api/start; was /api/leitstand liefert (Prognose, Zeitplan …), kommt
   in feste Plätze nach (kein Springen der Höhe) und wird nur bei neuem Stempel von arbeit/planung neu geholt (Lead #34060). */
const LS_ALTER_MS = 5 * 60 * 1000;                 /* Zeiten in der Prognose: spätestens alle 5 min neu, auch ohne Änderung */
function lsStempel(d) { return `${d?.stand?.arbeit || ""}|${d?.stand?.planung || ""}|${projekt || ""}`; }
async function lsDaten(d) {
  const c = zustand.leitstand, s = lsStempel(d);
  if (c && c.stempel === s && Date.now() - c.um < LS_ALTER_MS) return c.daten;
  const daten = await holen("/api/leitstand");
  zustand.leitstand = { stempel: s, um: Date.now(), daten };
  return daten;
}
/* A2235 (Leitstand v4): die neuen Bausteine kommen aus /api/leitstand_system (leitstand.system, eigene Obergrenze) – gleichzeitig
   mit /api/leitstand geholt; fehlt dieser Teil, steht der Rest trotzdem da und eine Zeile nennt die Lücke. Höchstens alle 30 s neu. */
const LS_SYS_MS = 30 * 1000;
async function lsSystemDaten() {
  const c = zustand.leitstandSystem;
  if (c && c.projekt === projekt && Date.now() - c.um < LS_SYS_MS) return c.daten;
  const daten = await holen("/api/leitstand_system");
  zustand.leitstandSystem = { projekt, um: Date.now(), daten };
  return daten;
}
const lsEigenesProjekt = () => (projekte.find(p => p.uid === projekt) || {}).name;
const lsMin = iso => Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
const lsDauer = m => m == null ? "–" : m < 90 ? t("lst_min", { n: m }) : t("lst_h", { n: zahlKurz(m / 60) });
const lsUhr = iso => new Date(iso).toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit" });
/* Seitenfenster wie im Projektweg (A2091): am PC fest rechts, am Handy über die ganze Breite; Esc und der Schleier schließen */
function lsFenster(titel, felder, ...teile) {
  document.getElementById("ls-fenster")?.remove();
  const zu = () => document.getElementById("ls-fenster")?.remove();
  $("#inhalt").append(el("div", { id: "ls-fenster" }, el("div", { class: "pjw-schleier", onclick: zu }),
    el("div", { class: "pjw-fenster", role: "dialog" },
      el("div", { class: "pjw-kopf" }, el("h3", {}, titel), el("button", { class: "knopf still pjw-zu", type: "button", onclick: zu, "aria-label": t("pjw_schliessen") }, "✕")),
      felder.length ? el("div", { class: "pjw-felder" }, felder.filter(Boolean).flatMap(([k, v]) => [el("span", {}, k), el("span", {}, v ?? "–")])) : null,
      ...teile)));
}
document.addEventListener("keydown", e => { if (e.key === "Escape") document.getElementById("ls-fenster")?.remove(); });
/* A2214 (W2500): Eck-Information – Zustand in einem Wort, Wochenverbrauch mit Grenze, „voraussichtlich leer am“, „neu am“.
   Farbe nur, wenn Marcel handeln muss (Dienst gestört, Platte knapp – TH156). */
function lsEck(e) {
  if (!e || e.wert == null) return null;
  const tag = x => x ? new Date(x).toLocaleString(sprache === "en" ? "en-GB" : "de-DE", { weekday: "short", day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" }) : null;
  return el("span", { class: "ls-eck leise" }, [
    t(e.grenze ? "ls_eck_wert" : "ls_eck_ohne", { w: Math.round(e.wert), g: e.grenze }),
    e.leer_utc ? t("ls_eck_leer", { x: tag(e.leer_utc) }) : null,
    e.reset_utc ? t("ls_eck_neu", { x: tag(e.reset_utc) }) : null].filter(Boolean).join(" · "));
}
function lsKopfLeiste(d) {
  const pause = (d.halt || []).length > 0, e = d.eck || {}, z = e.zustand || (pause ? "pause" : "laeuft");
  return el("div", { class: "ls-leiste" },
    el("button", { type: "button", class: "ls-zustand", "data-zustand": z, title: t(pause ? "lst_weiter_h" : "lst_pause_h"), onclick: () => pause ? weiterGeben() : haltDialog() },
      el("span", { class: "punkt " + (e.dringend ? "rot" : z === "laeuft" ? "gruen" : "") }), el("b", {}, t("ls_z_" + z)),
      el("span", { class: "leise" }, " · " + t(pause ? "lst_weiter" : "lst_pausieren")), lsEck(e)),
    el("button", { type: "button", onclick: () => lsProjektdetails(d) }, t("lst_details")),
    el("button", { type: "button", id: "zur-steuerung", onclick: zurSteuerung }, t("ls_titel")));
}
/* A2371 (Leitstand neu 1/4, Mockup D2646 Fassung 6, Marcel B2954): oben nur die drei Knöpfe; ein Zustandswort nur, wenn die AMW
   nicht normal läuft (Pause, Wartung, Wochenlimit, aus, Halt) – im Normalbetrieb steht dort nichts (B2953: keine Erklärprosa). */
const LS_WORT = { pause: "lst_w_pause", wartung: "lst_w_wartung", limit: "lst_w_limit", aus: "lst_w_aus" };
function lsWort(d, s) {
  const k = (d.halt || []).length ? "lst_w_halt" : LS_WORT[s?.zustand];
  return k ? el("span", { class: "ls-wort", "data-zustand": s?.zustand || "halt" }, t(k)) : null;
}
function lsKopf(d) {
  return el("div", { class: "ls-kopf" }, el("span", { class: "ls-wort-platz" }),
    el("div", { class: "ls-knoepfe" },
      el("button", { type: "button", "data-eg": "pause", onclick: () => pauseDialog() }, t("lst_k_pausieren")),
      el("button", { type: "button", "data-eg": "schirm", onclick: () => schirmDialog() }, t(d.schirm?.frei ? "lst_k_schirm_zu" : "lst_k_schirm_frei")),
      el("button", { type: "button", class: "ls-not", "data-eg": "halt", onclick: () => haltDialog() }, t("lst_k_notbremse"))));
}
/* Warnungen als Werte statt Sätze („C: 39 GB frei (8,4 %)“); keine Warnung = kein Kasten */
const lsProzent = x => Number(x).toLocaleString(gebiet(), { maximumFractionDigits: 1 });
function lsWarnungen(d, s) {
  const w = [];
  for (const x of (d.rechner || {}).platte || []) w.push(t("lst_w_platte", { x: x.laufwerk, n: zahlKurz(x.frei_gb), p: lsProzent(x.frei_prozent) }));
  for (const a of d.agenten || []) {
    if (a.zustand === "aktiv" && (a.kontext_prozent || 0) >= 90) w.push(t("lst_w_gedaechtnis", { x: a.kennung, n: Math.round(a.kontext_prozent) }));
    if (a.zustand === "aktiv" && a.still_lang) w.push(`${a.kennung} · ${aktivText(a)}`);
  }
  for (const g of (s?.warten?.gruende || []).filter(g => g.art === "fehlserie")) w.push(t("lst_w_fehlserie", { x: g.bis ? zeit(g.bis) : "–" }));
  for (const x of d.warnungen || []) w.push(x.text);
  return w.length ? el("section", { class: "karte ls-warnungen" }, el("span", { class: "ls-lbl" }, t("lst_warnungen"), el("b", {}, String(w.length))),
    w.map(x => el("div", { class: "ls-w" }, x))) : null;
}
/* „Für dich“ im Leitstand nur als eine Zeile; die Einzelheiten stehen auf der eigenen Seite (TH179 F3 Seitenkarte) */
function lsFuerZeile(d) {
  const fd = d.fuer_dich || {}, n = fd.zahl || 0, geparkt = (fd.geparkt || []).length;
  return el("section", { class: "karte ls-fuer-zeile" }, el("span", { class: "ls-lbl" }, t("uk_fuer_dich"), el("b", {}, String(n))),
    geparkt ? el("span", { class: "leise" }, t("lst_fd_geparkt", { n: geparkt })) : null,                 // die Zahl steht schon am Namen (#38189)
    el("a", { class: "verweis", onclick: () => zeige("fuerdich") }, t("lst_fd_oeffnen")));
}
/* Zahlen-Zeile mit 5 Werten (W2547): Fortschritt · fertig etwa · Versionen heute · Woche (reicht bis / Reset) · Kosten heute (Woche) */
function lsZahlen(d, l, s) {
  if (!l) return el("section", { class: "karte ls-zahlen platz" }, [0, 1, 2, 3, 4].map(() => el("div", {}, el("b", {}, "…"), el("span", {}, " "))));
  const f = l.fortschritt || {}, e = d.eck || {}, k = s?.kosten ? (s.kosten.projekt || s.kosten.gesamt) : null;
  const heute = new Date().toDateString(), versionen = (l.zuletzt || []).filter(z => z.art === "version" && new Date(z.zeit_utc).toDateString() === heute).length;
  const tag = x => x ? new Date(x).toLocaleString(gebiet(), { weekday: "short", day: "numeric", month: "numeric" }) : null;
  const wert = (b, u) => el("div", {}, el("b", {}, b), el("span", {}, u || " "));
  return el("section", { class: "karte ls-zahlen" },
    wert(f.gesamt ? `${f.prozent} %` : "–", f.gesamt ? t("lst_von_paketen", { f: f.fertig, g: f.gesamt }) : null),
    wert(f.p50 ? datumKurz(f.p50) : "–", f.p85 ? t("lst_z_spaetestens", { x: datumKurz(f.p85) }) : t("lst_z_fertig")),
    wert(t(versionen === 1 ? "lst_z_version1" : "lst_z_versionen", { n: versionen }), t("lst_z_heute")),
    wert(e.wert == null ? "–" : t("lst_z_woche", { n: Math.round(e.wert) }), [e.leer_utc ? (e.reset_utc && e.leer_utc > e.reset_utc ? t("lst_z_reicht_reset") : t("lst_z_reicht", { x: tag(e.leer_utc) })) : null,
      e.reset_utc ? t("lst_z_reset", { x: tag(e.reset_utc) }) : null].filter(Boolean).join(" · ")),
    wert(k ? t("lst_z_kosten_heute", { x: lsDollar(k.heute) }) : "–", k ? t("lst_z_kosten_woche", { x: lsDollar(k.woche) }) : null));
}
/* A2372 (D2646 F6, W2546): die AMW-Karte – Ziel, Kette Start › Bündeln › Test › Freigabe › Live, Runden-Leiste, Herzschlag (Ich-Sätze
   mit Bezug M › TH › A, feste Höhe), Entscheidungen · Schritte, Maschinenraum. Daten: l.amw aus /api/leitstand (leitstand_amw.karte).
   Die 30-s-Aufsicht schreibt keinen Zeitpunkt: kein Countdown, das Herz schlägt bei einem neuen Satz (F5429 A). */
const LS_AMW_ZEILEN = () => (matchMedia("(max-width: 760px)").matches ? 5 : 8);
const LS_AMW_RUNDE = { verteilen: 9, pruefen: 7, buendel: 21, schlange: 5, wecken: 11, planen: 26, waechter: 19 };   /* Gruppe → Runde (0-basiert) */
function lsAmwSatz(z) {
  const w = { ...(z.w || {}) };
  if (w.bis) w.bis = lsUhr(w.bis);
  return t("amw_s_" + z.art, w);
}
function lsAmwKette(a) {
  const K = a.kette || [], hat = s => K.find(x => x.schritt === s), anstoss = hat("angestossen"), zus = hat("zusammengesetzt");
  const g = (k, text, tip) => el("span", { class: "ls-glied " + k, title: tip || "" }, text), pf = () => el("span", { class: "ls-pfeil" }, "›");
  const ok = (s, text) => (hat(s) ? "✓ " : "") + text, w = a.wartet;
  const start = a.offen || anstoss && !w ? g(anstoss ? "fertig" : "jetzt", ok("angestossen", t("amw_k_start")), anstoss?.grund)
    : g("", t("amw_k_start") + (w ? ` ${w.bereit}/${w.n}` : ""), w ? t("amw_tip_wartet", { k: w.bereit, n: w.n }) : "");
  let test;
  const gl = hat("gesamtlauf"), tl = a.test || {};
  if (gl) test = g(gl.rc === 0 ? "fertig" : "rot", (gl.rc === 0 ? "✓ " : "") + t("amw_k_test"), `L${gl.lauf} · ${lsUhr(gl.zeit)}`);
  else if (tl.lauf) {
    const lief = Math.max(0, Math.round((Date.now() - Date.parse(tl.start_utc)) / 60000));
    test = g("jetzt", tl.gesamt ? t("amw_k_test_n", { n: tl.n, g: tl.gesamt }) : tl.ueblich_min && lief < tl.ueblich_min ? t("amw_k_test_rest", { x: lsDauer(tl.ueblich_min - lief) })
      : t("amw_k_test_lief", { x: lsDauer(lief) }), `L${tl.lauf} · ${lsUhr(tl.start_utc)}` + (tl.ueblich_min ? " · " + t("amw_tip_ueblich", { x: lsDauer(tl.ueblich_min) }) : ""));
  } else test = g(a.offen && zus ? "jetzt" : "", t("amw_k_test"));
  const teilen = hat("teil") || hat("geteilt") ? [g(hat("geteilt") ? "fertig" : "rot", ok("geteilt", t("amw_k_teilen"))), pf()] : [];
  return el("div", { class: "ls-kette" },
    start, pf(), g(zus ? "fertig" : "", ok("zusammengesetzt", t("amw_k_buendeln")) + (zus ? ` ${(zus.aufgaben || []).length}` : ""),
      zus ? `${zus.version}: ${(zus.aufgaben || []).map(x => "A" + x).join(", ")}` : ""), pf(),
    test, pf(), ...teilen, g(hat("freigabe") ? "fertig" : "", ok("freigabe", t("amw_k_freigabe"))), pf(),
    g(hat("ausgeliefert") ? "fertig" : "", ok("ausgeliefert", t("amw_k_live")), hat("ausgeliefert") ? lsUhr(hat("ausgeliefert").zeit) : ""));
}
function lsAmwListe(a, art, n) {
  const quelle = art === "schritte" ? (a.schritte || []) : (a.herzschlag || []);
  return [...Array(n).keys()].map(i => { const z = quelle[i];
    if (!z) return el("li", { class: "ls-hl-leer" }, " ");          /* nicht „leer“/„schritt“: die gibt es seitenweit mit Rand */
    const s = lsAmwSatz(z);
    return el("li", { class: z.schritt ? "ls-hl-schritt" : "" }, el("span", { class: "zeit" }, lsUhr(z.zeit)), el("span", { class: "bezug", title: z.bezug || "" }, z.bezug || ""),
      el("span", { class: "satz", title: s }, s), el("span", { class: "art" }, t("amw_g_" + z.gruppe))); });
}
function lsAmw(d, a, status, teamHoehe) {
  if (!a) return el("section", { class: "karte ls-amw platz" });
  const handy = matchMedia("(max-width: 760px)").matches, hoch = handy ? null : Math.max(484, teamHoehe || 0);   /* B2954: so hoch wie das Team */
  const ziel = a.offen ? el("div", { class: "ls-ziel" }, t("amw_ziel", { v: a.ziel?.version || "" }))
    : el("div", { class: "ls-ziel" }, t("amw_ziel_naechste"), a.ziel?.letzte_utc ? el("small", {}, t("amw_spaetestens", { x: lsUhr(Date.parse(a.ziel.letzte_utc) + (a.ziel.x_h || 3) * 3600000) })) : null);
  const namen = t("amw_runden").split("|"), taten = new Set((a.herzschlag || []).filter(z => Date.now() - Date.parse(z.zeit) <= 1800000).map(z => LS_AMW_RUNDE[z.gruppe]));
  const art = zustand.amwArt || "herz", n = hoch ? Math.floor((hoch - LS_AMW_FEST) / 30) : LS_AMW_ZEILEN();   /* wächst das Team: mehr Herzschlag-Zeilen */
  const liste = el("ul", { class: "ls-herz-liste", style: `height:${n * 30}px` }, ...lsAmwListe(a, art, n));
  const knopf = (k, text) => el("button", { type: "button", class: art === k ? "an" : "", onclick: e => {
    zustand.amwArt = k; [...e.target.parentNode.children].forEach(b => b.classList.toggle("an", b === e.target)); liste.replaceChildren(...lsAmwListe(a, k, n)); } }, text);
  const neu = a.herzschlag?.[0]?.zeit, schlag = !!neu && zustand.amwHerz && zustand.amwHerz !== neu;
  zustand.amwHerz = neu || zustand.amwHerz;
  const wort = lsWort(d, status);
  return el("section", { class: "karte ls-amw", style: hoch ? `height:${hoch}px` : null },
    el("div", { class: "ls-amw-kopf" }, el("span", { class: "ls-herz" + (schlag ? " schlag" : "") }), el("span", { class: "ls-lbl" }, t("amw_titel")), wort,
      el("span", { class: "ls-takt" }, t("amw_stand", { x: lsUhr(new Date()) }))),
    ziel, lsAmwKette(a),
    el("div", { class: "ls-runden" }, ...namen.map((x, i) => el("i", { class: taten.has(i) ? "akt" : "", title: x }))),
    el("div", { class: "ls-runden-txt" }, el("span", {}, t("amw_aufsicht", { n: taten.size })), el("span", {}, "")),
    el("div", { class: "ls-live-kopf" }, el("span", { class: "ls-lbl" }, t("amw_herzschlag")),
      el("span", { class: "ls-schalter" }, knopf("herz", t("amw_entscheidungen")), knopf("schritte", t("amw_schritte")))),
    liste,
    el("div", { class: "ls-amw-unter" }, el("button", { type: "button", class: "ls-maschinenraum", onclick: () => lsMaschinenraum(a) }, t("amw_maschinenraum"))));
}
function lsMaschinenraum(a) {
  const B = a.bahnen || {};
  const bahn = (k, z) => el("div", { class: "ls-bahn" }, el("b", {}, t("amw_mr_" + k)), el("small", {}, t("amw_mr_" + k + "_txt")),
    el("small", {}, z ? t("amw_mr_zuletzt", { x: lsUhr(z) }) : z === null ? t("amw_mr_luecke") : null));
  lsFenster(t("amw_mr_titel"), [],
    el("div", { class: "ls-bahnen" }, bahn("sekunde", B.sekunde), bahn("aufsicht", null), bahn("zehn", B.zehn), bahn("faeden", B.faeden)),
    el("div", { class: "ls-mr-log" }, ...(a.schritte || []).map(z => el("div", {}, el("span", { class: "zeit" }, `${lsUhr(z.zeit)}  ${z.bezug ? z.bezug + "  " : ""}`),
      el("span", { class: z.schritt ? "leise" : "" }, lsAmwSatz(z))))));
}
/* A2373 (D2646 F6, Variante B): das Team in EINEM Rahmen neben der AMW – mit Fenster, ohne Fenster (SDK), belegte Plätze, laufende
   Arbeiter der AMW; je Zeile ein Fakten-Status (B2907) und der Bezug M › TH › A. Daten: d.agenten (/api/start), l.amw.team und
   sOk.plaetze – geholt über lsTeamDaten, damit A2154/A2156 später nur die Quelle tauschen. B2954: AMW und Team gleich hoch. */
const LS_TEAM_ZEILE = 58, LS_TEAM_KURZ = 58, LS_TEAM_KOPF = 52, LS_TEAM_GRUPPE = 26, LS_AMW_FEST = 244;   /* feste Höhen (px), siehe CSS */
function lsTeamDaten(d, l, s) {
  return { agenten: (d.agenten || []).filter(a => a.soll !== "aus" || a.zustand === "aktiv"), team: l?.amw?.team || { laeufe: [], kurz: [], pakete: {} },
           plaetze: s?.plaetze || [], halt: (d.halt || []).length > 0, wartend: d.rechner?.eigene_wartend || [] };
}
function lsTeamStatus(a, x) {
  const T = x.team, P = T.pakete || {}, min = z => Math.max(0, Math.round((Date.now() - Date.parse(z)) / 60000));
  const wartet = a.wartet_auf || [], wartetText = wartet.length ? t("lst_wartet_auf", { x: wartet.map(w => w === "Entwickler" ? t("lst_dich") : w).join(", ") }) : null;
  if (a.zustand !== "aktiv") return a.soll === "an" ? { s: t("beendet_soll"), f: "b", neben: wartetText }   /* A2006: auf wen er wartet, auch ohne Sitzung */
    : { s: t(a.arbeitsweise === "chat" ? "lt_s_chat_zu" : "lt_s_aus"), f: "", neben: wartetText };
  if (x.halt) return { s: t("lt_s_pausiert"), f: "b" };
  if (!a.aktiv_arbeitet && a.aktiv_seit && min(a.aktiv_seit) >= (T.ruhe_min || 15)) return { s: t("lt_s_still", { x: lsDauer(min(a.aktiv_seit)) }), f: "b" };
  const m = (a.taetigkeit || "").match(/^L(\d+)\b/), lf = m ? (T.laeufe || []).find(y => y.id === +m[1]) : null;
  const paket = lf?.aufgabe ? `A${lf.aufgabe}` : a.gerade_aufgabe ? `A${a.gerade_aufgabe}` : null;
  if (lf && lf.gesamt) return a.ereignis === "arbeitet" ? { s: t("lt_s_arbeitet"), f: "g" } : { s: t("lt_s_frei"), f: "" };   /* den Gesamtlauf führt die AMW (A2362) */
  if (lf && lf.status === "angemeldet") {
    const w = x.wartend.find(y => y.id === lf.id);
    return { s: t("lt_s_wartet_lauf", { l: lf.id }), f: "b", paket, neben: w?.platz ? t("lt_platz_von", { n: w.platz, m: x.wartend.length }) : null };
  }
  if (lf) return { s: t("lt_s_lauf", { l: lf.id }), f: "g", paket };
  if (a.gerade_aufgabe && a.gerade_gebaut) return { s: t("lst_gebaut_" + a.gerade_gebaut), f: "", paket };   /* A2168: gebaut, wartet auf … */
  if (paket && P[paket]?.buendel) return { s: t("lt_s_buendel"), f: "", paket };
  if (!paket && wartetText) return { s: wartetText, f: "b" };
  if (a.ereignis === "arbeitet" || a.aktiv_arbeitet) return { s: paket ? t("lt_s_baut", { a: paket }) : t("lt_s_arbeitet"), f: "g", paket };
  if (paket && P[paket]?.status === "laeuft") return { s: t("lt_s_frei_offen", { a: paket }), f: "", paket };
  if (a.arbeitsweise === "chat") return { s: t("lt_s_chat"), f: "" };
  return { s: t("lt_s_frei"), f: "", paket };
}
function lsTeamZeilen(x) {
  const P = x.team.pakete || {}, kurzSatz = (s, n = 60) => !s ? "" : s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s;
  const zeile = (k, name, st, bz, neben, kl, klick) => el(klick ? "button" : "div", { type: klick ? "button" : null, class: "ls-ag" + (klick ? " ls-agent" : "") + (kl ? " " + kl : ""),
      "data-k": klick ? k : null, "data-platz": klick ? null : k,
      onclick: klick || null },
    el("span", { class: "p " + (st.f || "") }), el("b", {}, name), el("span", { class: "st" + (st.f === "b" ? " b" : "") }, st.s),
    el("span", { class: "bz", title: bz || "" }, bz || " "), el("span", { class: "neben", title: neben || "" }, neben || " "));
  const ag = a => { const st = lsTeamStatus(a, x), p = st.paket ? P[st.paket] : null;
    const auf = a.gerade || a.zustaendig;                                    /* was der Agent sagt bzw. wofür er zuständig ist (wie die frühere Kachel) */
    const neben = [p ? `„${kurzSatz(p.satz)}“` : null, st.neben, p && a.gerade && a.gerade_veraltet ? t("k_veraltet") : null,
      a.zustand === "aktiv" && a.kontext_prozent != null ? t("lt_gedaechtnis", { n: Math.round(a.kontext_prozent) }) : null].filter(Boolean).join(" · ");
    const r = zeile(a.kennung, a.co ? [a.kennung, " ", el("small", { class: "leise" }, t("co_entwickler"))] : a.kennung, st, p ? p.bezug || st.paket : st.paket, neben, "", () => agentDialog(a.kennung));
    if (auf && !p) r.querySelector(".neben").replaceChildren(...[neben ? neben + " · " : null, el("span", { class: "ls-auf" }, auf + (a.gerade && a.gerade_veraltet ? " · " + t("k_veraltet") : ""))].filter(Boolean));
    return r; };
  const sdk = a => /SDK/.test(a.kennung) || a.arbeitsweise === "sdk";
  const gruppen = [];
  const mit = x.agenten.filter(a => !sdk(a)), ohne = x.agenten.filter(sdk);
  gruppen.push([t("lt_mit_fenster"), mit.map(ag)]);
  const belegt = x.plaetze.filter(p => p.belegt), frei = x.plaetze.filter(p => !p.belegt);
  const ohneZeilen = [...ohne.map(ag), ...belegt.map(p => zeile("platz" + p.nr, t("lt_platz", { n: p.nr }), { s: t("lt_s_baut", { a: p.nummer }), f: "g" },
      P[p.nummer]?.bezug || p.nummer, P[p.nummer] ? `„${kurzSatz(P[p.nummer].satz)}“` : kurzSatz(p.titel || "")))];
  if (frei.length) { const g = frei[0].grund;
    ohneZeilen.push(zeile("plaetze", t("lt_plaetze", { n: frei.length }), g ? { s: frei[0].frei_ab_utc ? t("lt_s_gesperrt_bis", { x: lsUhr(frei[0].frei_ab_utc) }) : t("lt_s_gesperrt"), f: "b" }
      : { s: t("lt_s_frei"), f: "" }, "", g ? t("lt_grund_" + (frei[0].art || g)) : "")); }
  ohneZeilen.push(...(x.team.kurz || []).map(k => zeile("L" + k.id, k.was.split(" ")[0], { s: t("lt_s_laeuft_seit", { x: lsUhr(k.start_utc) }), f: "g" }, k.bezug, kurzSatz(k.was), "kurz")));
  gruppen.push([t("lt_ohne_fenster"), ohneZeilen]);
  return gruppen;
}
function lsTeamHoehe(gruppen) {
  return LS_TEAM_KOPF + gruppen.reduce((s, [, z]) => s + LS_TEAM_GRUPPE + z.reduce((h, e) => h + (e.classList.contains("kurz") ? LS_TEAM_KURZ : LS_TEAM_ZEILE), 0), 0);
}
function lsTeam(x, hoehe) {
  if (!x) return el("section", { class: "karte ls-team platz" });
  const gruppen = lsTeamZeilen(x), n = gruppen.reduce((s, [, z]) => s + z.length, 0), handy = matchMedia("(max-width: 760px)").matches;
  return el("section", { class: "karte ls-team ls-innen", style: handy ? null : `height:${Math.max(484, hoehe || 0)}px` }, el("div", { class: "ls-team-kopf" }, el("span", { class: "ls-lbl" }, t("lt_titel"), el("b", {}, String(n)))),
    el("div", { id: "team", class: "ls-agenten" }, ...gruppen.flatMap(([g, z]) => [el("div", { class: "ls-grp" }, g), ...z])));
}
function lsFortschritt(f) {
  if (!f) return el("div", { class: "ls-fort platz" }, el("div", { class: "ls-zahl" }, "…"), el("div", { class: "ue-spur" }, el("i")));
  const v = f.verzug_tage;
  return el("div", { class: "ls-fort" },
    el("div", { class: "ls-fort-zeile" }, el("span", { class: "ls-zahl" }, `${f.prozent} %`),
      el("span", { class: "leise" }, t("lst_von_paketen", { f: f.fertig, g: f.gesamt })),
      f.p50 ? el("span", { class: "ls-prognose leise" }, t("lst_fertig_vor", { x: datumKurz(f.p50) }),
        v == null ? null : el("span", { class: v > 0 ? "bernstein-text" : "" }, " · " + (v > 0 ? t("lst_spaeter", { n: v }) : v < 0 ? t("lst_frueher", { n: -v }) : t("lst_wie_geplant")))) : null),
    el("div", { class: "ue-spur ls-spur" + (v > 0 ? " ueber" : "") }, el("i", { style: `width:${f.prozent}%` })));
}
function lsAgenten(d) {
  const a = d.agenten || [];
  if (!a.length) return null;
  return el("section", { class: "ls-block" }, el("h2", { class: "ls-lbl" }, t("lst_agenten")),
    el("div", { class: "ls-agenten", id: "team" }, a.map(x => {        /* id/data-k wie die frühere Team-Ansicht: Einstieg der Agenten-Wege */
      const lebt = x.zustand === "aktiv", wartet = (x.wartet_auf || []).length;
      return el("button", { type: "button", class: "ls-agent", "data-k": x.kennung, onclick: () => agentDialog(x.kennung) },
        el("b", {}, el("span", { class: "punkt " + (lebt ? (x.still_lang ? "bernstein" : "gruen") : "") }), x.kennung,
          lebt ? el("span", { class: "ls-akt sehrleise" }, aktivText(x)) : null),   /* A2316: arbeitet / still seit – aus echten Signalen */
        el("span", { class: "leise" }, [x.co ? t("co_entwickler") : x.rolle === "lead" ? t("lead") : x.fachgebiet, x.modell].filter(Boolean).join(" · ") || " "),
        el("span", {}, x.gerade_aufgabe && x.gerade_gebaut ? t("lst_gebaut_" + x.gerade_gebaut)   /* A2168: keine Arbeitszeit; die Nummer steht darunter */
          : x.gerade_aufgabe ? `A${x.gerade_aufgabe}` + (x.gerade_seit ? " · " + lsDauer(lsMin(x.gerade_seit)) : "")
          : wartet ? t("lst_wartet_auf", { x: x.wartet_auf.map(w => w === "Entwickler" ? t("lst_dich") : w).join(", ") }) : t(lebt ? "lst_frei" : x.soll === "an" ? "beendet_soll" : "lst_aus")),
        el("span", { class: "ls-auf sehrleise", title: x.gerade || x.zustaendig || "" }, (x.gerade || x.zustaendig || t("tm_keine")) + (x.gerade && x.gerade_veraltet ? " · " + t("k_veraltet") : "")));   /* wie die frühere Kachel */
    })));
}
function lsRessourcen(d, l) {
  const n = art => l ? l.jetzt.filter(j => j.art === art).length : null, s = d.schirm, tk = d.token?.wert, sp = d.speicher?.frei;
  const laeufe = l ? n("lauf") + l.jetzt.reduce((s, j) => s + (j.hintergrund || []).length, 0) : null;   /* A2214: auch die im Hintergrund */
  const laufen = x => x == null ? "…" : t(x === 1 ? "lst_laeuft1" : "lst_laufen", { n: x });
  const teil = (k, w) => w == null ? null : el("span", {}, el("span", { class: "leise" }, k + " "), el("b", {}, w));
  return el("div", { class: "ls-ressourcen" },
    teil(t("lst_r_fenster"), laufen(n("fenster"))),
    teil(t("lst_r_headless"), laufen(n("headless"))),
    teil(t("lst_r_lauf"), laufen(laeufe)),
    sp == null ? null : teil(t("lst_r_speicher"), t("uk_gb_frei", { n: zahlKurz(sp) })),
    s ? teil(t("lst_r_schirm"), t(s.frei ? "lst_schirm_frei" : "lst_schirm_dir")) : null,
    tk == null ? null : teil(t("lst_r_woche"), `${Math.round(tk)} %`));
}
function lsKarteOeffnen(x) {
  const nr = x.nummer || "";
  if (/^A\d+$/.test(nr)) return aufgabeDialog(+nr.slice(1));
  if (/^L\d+$/.test(nr)) return API ? zurSteuerung() : laufAusgabeDialog(+nr.slice(1));
  if (x.wer && (zustand.start?.agenten || []).some(a => a.kennung === x.wer)) return agentDialog(x.wer);
}
/* A2214 (8): statt „n gleichzeitig“ Zahlen mit Namen – „3 Coder, 1 Lauf“ (Läufe im Hintergrund zählen mit) */
function lsJetztZahlen(jetzt) {
  const n = { fenster: 0, headless: 0, lauf: 0 };
  for (const j of jetzt) { n[j.art] = (n[j.art] || 0) + 1; n.lauf += (j.hintergrund || []).length; }
  return [n.fenster ? t(n.fenster === 1 ? "ls_n_coder1" : "ls_n_coder", { n: n.fenster }) : null,
          n.headless ? t("ls_n_headless", { n: n.headless }) : null,
          n.lauf ? t(n.lauf === 1 ? "ls_n_lauf1" : "ls_n_laeufe", { n: n.lauf }) : null].filter(Boolean).join(", ");
}
function lsJetztKarte(j) {
  const min = lsMin(j.seit_utc), erw = j.erwartet_min, ueber = erw != null && min > erw;
  const anteil = erw ? Math.min(1, min / erw) : 0;
  return el("button", { type: "button", class: "ls-karte" + (ueber ? " ueber" : ""), "data-ref": j.nummer || "", onclick: () => lsKarteOeffnen(j) },
    el("div", { class: "ls-karte-kopf" }, el("b", {}, j.wer || "–"), el("span", { class: "chip" }, t("lst_art_" + j.art))),
    el("div", { class: "ls-titel" }, j.nummer ? el("span", { class: "ref" }, j.nummer + " ") : null, j.titel || ""),
    el("div", { class: "ue-spur ls-spur" + (ueber ? " ueber" : "") }, el("i", { style: `width:${Math.round(anteil * 100)}%` })),
    el("div", { class: "ls-karte-fuss mono" }, el("span", {}, t("lst_ab", { x: lsUhr(j.seit_utc) }) + " · " + (erw ? `${min} / ≈ ${erw} min` : lsDauer(min))),
      ueber ? el("span", { class: "bernstein-text" }, `+${min - erw} min`) : null),
    j.still_min ? el("div", { class: "ls-still leise" }, t("lst_still", { x: lsDauer(j.still_min) })) : null,   /* A2214: meldet sich nicht, bleibt stehen */
    (j.hintergrund || []).map(h => el("div", { class: "ls-hintergrund sehrleise" }, t("lst_hintergrund", { x: `${h.nummer} ${h.titel}` }))));
}
function lsZeile(x, unten, warten) {
  return el("button", { type: "button", class: "ls-zeile", "data-ref": x.nummer || "", onclick: () => lsKarteOeffnen(x) },
    el("div", {}, x.nummer ? el("span", { class: "ref" }, x.nummer + " ") : null, x.titel || ""),
    el("div", { class: "leise" }, unten, warten ? [" · ", warten] : null));
}
/* A2162: „wartet auf dich“ nur bei Gründen beim Menschen (Bernstein – Handlungsbedarf); sonst ruhig „wartet: <Grund kurz>“ */
function lsWartet(p) {
  if (p.wartet_mensch) return el("span", { class: "bernstein-text ls-wartet-dich" }, t("lst_wartet_dich"));
  const g = p.gesperrt;                                /* A2217: der Wächter hat den Start abgewiesen – sein Grund, nichts neu gerechnet */
  if (!p.wartet_grund && g) return el("span", { class: "ls-wartet" }, t("lst_wartet_grund", { x: g.bis
    ? t("lst_gesperrt_bis", { n: g.regel, x: lsUhr(g.bis) }) : t("lst_gesperrt", { n: g.regel }) }));
  if (!p.wartet_grund) return null;
  const m = /^pruefung:(P\d+)$/i.exec(p.wartet_grund);
  return el("span", { class: "ls-wartet" }, t("lst_wartet_grund", { x: m ? t("lst_pruefung_x", { x: m[1] }) : p.wartet_grund }));
}
const LS_EREIGNIS = ["halt_limit", "weiter_limit", "halt", "weiter", "pause_an", "pause_aus", "wartung_an", "wartung_aus"];
/* Zuletzt: die jüngsten drei direkt vor „Jetzt“ (älteste oben); die früheren hinter einem leisen Link – wie in der Kleinprobe */
const LS_ZULETZT = 3;
function lsZuletzt(zuletzt) {
  const titel = z => LS_EREIGNIS.includes(z.art) ? { ...z, titel: t("ls_e_" + z.art, { x: z.titel }) } : z;   /* A2214: Halt, Pause, Wartung */
  const zeile = z => lsZeile(titel(z), [z.wer, seit(z.zeit_utc)].filter(Boolean).join(" · "));
  const frueher = zuletzt.slice(0, Math.max(0, zuletzt.length - LS_ZULETZT)), linie = el("div", { class: "ls-linie" });
  const mehr = frueher.length ? el("button", { type: "button", class: "verweis ls-frueher", onclick: () => { mehr.remove(); linie.prepend(...frueher.map(zeile)); } },
    t("lst_frueher_n", { n: frueher.length })) : null;
  linie.append(...[mehr, ...zuletzt.slice(-LS_ZULETZT).map(zeile)].filter(Boolean));
  return linie;
}
function lsAblauf(l) {
  if (!l) return el("section", { class: "ls-block ls-platz" }, el("div", { class: "leise" }, t("lst_laedt")));
  const zuletzt = l.zuletzt || [], jetzt = l.jetzt || [], naechst = l.als_naechstes || [];
  return el("section", { class: "ls-ablauf" },
    zuletzt.length ? el("div", {}, el("h2", { class: "ls-lbl" }, t("lst_zuletzt")), lsZuletzt(zuletzt)) : null,
    el("h2", { class: "ls-lbl ls-jetzt" }, [t("lst_jetzt_um", { x: lsUhr(new Date().toISOString()) }), lsJetztZahlen(jetzt)].filter(Boolean).join(" · ")),
    jetzt.length ? el("div", { class: "ls-raster" }, jetzt.map(lsJetztKarte)) : el("p", { class: "leise" }, t("lst_nichts_laeuft")),
    naechst.length ? el("div", {}, el("h2", { class: "ls-lbl" }, t("lst_naechstes")),
      el("div", { class: "ls-linie" }, naechst.map(g => g.pakete.length > 1
        ? el("div", { class: "ls-gleichzeitig" },      /* A2214 (8): kein „gleichzeitig“ – jede Karte sagt, wer und ab wann */
            el("div", { class: "ls-raster" }, g.pakete.map(p => lsZeile(p, [p.wer || t("lst_frei_paket"), lsDauer(p.dauer_min), t("lst_ab", { x: lsUhr(g.start_utc) })].join(" · "), lsWartet(p)))))
        : lsZeile(g.pakete[0], [g.pakete[0].wer || t("lst_frei_paket"), lsDauer(g.pakete[0].dauer_min), t("lst_ab", { x: lsUhr(g.start_utc) }),
            g.pakete[0].wartet_auf ? t("lst_nach", { x: g.pakete[0].wartet_auf }) : null].filter(Boolean).join(" · "), lsWartet(g.pakete[0])))),
      el("a", { class: "verweis", href: "#projektweg", onclick: e => { e.preventDefault(); zeige("projektweg"); } }, t("lst_ganze_reihenfolge"))) : null);
}
/* P1001 (2): ohne Prognose sagen, was noch offen ist – „1 Paket offen“; nur ohne Pakete „noch ohne Prognose“ */
function lsOffen(m) {
  const n = (m.gesamt || 0) - (m.fertig || 0);
  return n > 0 ? t(n === 1 ? "lst_n_offen1" : "lst_n_offen", { n }) : t("lst_ohne_prognose");
}
function lsZeitplan(l) {
  const z = l?.zeitplan || [];
  if (!z.length) return null;
  const mit = z.filter(m => m.p50);                   /* A2235 (1): ohne Prognose bzw. vor der Freigabe ohne Balken und ohne Datum */
  const tag = x => Date.parse(x + "T12:00:00Z"), von = mit.length ? Math.min(...mit.map(m => tag(m.start || m.p50))) : 0,
    bis = mit.length ? Math.max(...mit.map(m => Math.max(tag(m.p85 || m.p50), m.ziel ? tag(m.ziel) : 0))) : 1, weit = Math.max(1, bis - von);
  const anteil = x => (tag(x) - von) / weit;          /* A2261: auf die Breite ohne Balken bzw. Strich – am rechten Rand bleibt beides in der Kachel */
  const pos = (x, rand) => `calc((100% - ${rand}px) * ${anteil(x).toFixed(4)})`;
  return el("section", { class: "ls-block" }, el("h2", { class: "ls-lbl" }, t("lst_zeitplan")),
    el("div", { class: "ls-zeitplan" }, z.map(m => el("div", { class: "ls-zp-zeile" + (m.wartet_freigabe ? " wartet" : "") },
      el("span", { class: "ls-zp-titel", title: `M${m.nr} ${m.titel}` }, `M${m.nr} ${m.titel}`),
      !m.p50 ? el("span", { class: "ls-zp-spur" }) : el("span", { class: "ls-zp-spur" },
        el("i", { class: m.verzug_tage > 0 ? "ueber" : "", style: `left:${pos(m.start || m.p50, 4)};width:calc((100% - 4px) * ${Math.max(0, anteil(m.p50) - anteil(m.start || m.p50)).toFixed(4)} + 4px)` }),
        m.ziel ? el("b", { title: t("lst_ziel", { x: datumKurz(m.ziel) }), style: `left:${pos(m.ziel, 2)}` }) : null),
      el("span", { class: "leise" }, m.wartet_freigabe ? t("lst_wartet_freigabe") : m.bereit ? t("lst_bereit") : !m.p50 ? lsOffen(m)
        : [datumKurz(m.p50), m.verzug_tage == null ? null : m.verzug_tage > 0
        ? t("lst_spaeter", { n: m.verzug_tage }) : m.verzug_tage < 0 ? t("lst_frueher", { n: -m.verzug_tage }) : t("lst_wie_geplant")].filter(Boolean).join(" · "))))));
}
/* A2170 (TH157 F7): die Lead-Aufgaben – was der Lead nacheinander abarbeitet; die zugeteilte vorn, gelesene warten auf den Lauf */
/* vorne nur die Nummer, die ein Mensch kennt: P… bzw. M…; der Planungs-Weckruf heißt „Planung“ (sein Schlüssel ist intern) */
function lsLeadRef(x) {
  return x.art === "planung" ? t("lst_la_planung") : x.art === "meilenstein" || x.art === "thema_ja" ? x.schluessel.split("-")[0] : x.schluessel;   /* A2351: TH…, nicht TH…-F8 */
}
const LS_LEAD_ERST = 6;                              /* wie „Für dich“ (A2113): höchstens 6, die übrigen hinter „n weitere ›“ (Lead #34945) */
function lsLeadAufgaben(l) {
  const a = l.lead_aufgaben || [];
  if (!a.length) return null;
  const reihe = [...a.filter(x => x.zugeteilt), ...a.filter(x => !x.zugeteilt)];          /* die zugeteilte und die gebündelten vorn */
  const zeile = x => el("button", { type: "button", class: "ls-zeile" + (x.zugeteilt ? " an" : ""), "data-ref": x.schluessel, title: x.stand || "",
      onclick: () => x.aufgabe_id ? aufgabeDialog(x.aufgabe_id) : null },
    el("span", { class: "ref" }, lsLeadRef(x)), el("span", { class: "ls-titel" }, x.kurz || x.titel),
    el("span", { class: "sehrleise" }, x.zugeteilt ? t("lst_la_zugeteilt") : x.gelesen ? t("lst_la_gelesen") : t("lst_la_wartet")));
  const rest = reihe.slice(LS_LEAD_ERST);
  return el("section", { class: "ls-block ls-lead" }, el("h2", { class: "ls-lbl" }, t("lst_lead_aufgaben", { n: a.length })),
    el("div", { class: "ls-liste" }, reihe.slice(0, LS_LEAD_ERST).map(zeile)),
    rest.length ? el("details", { class: "ls-lead-mehr" }, el("summary", { class: "verweis" }, t("pjw_n_weitere", { n: rest.length }) + " ›"),
      el("div", { class: "ls-liste" }, rest.map(zeile))) : null);
}
function lsEntscheidungen(l) {
  const e = l?.entscheidungen || [];
  if (!e.length) return null;
  return el("section", { class: "ls-block" }, el("h2", { class: "ls-lbl" }, t("lst_entscheidungen")),
    el("div", { class: "ls-entscheidungen" }, e.map(x => el("button", { type: "button", class: "ls-ent", "data-ref": x.nummer || "",
      onclick: () => x.projekt === (projekte.find(p => p.uid === projekt) || {}).name ? lsKarteOeffnen(x) : lsFenster(x.projekt, [[t("lst_wann"), zeit(x.zeit_utc)]], el("p", {}, x.text)) },
      el("span", { class: "mono leise" }, lsUhr(x.zeit_utc)), el("span", { class: "leise" }, x.projekt), el("span", {}, x.text)))));
}
function lsLeer(l, pw) {                            /* neues Projekt ohne Pakete (Themen aus dem Projektweg) · alles fertig */
  const f = l?.fortschritt;
  if (!f || f.gesamt) return null;
  const fertig = (l.zeitplan || []).length === 0 && (l.zuletzt || []).length > 0, k = pw?.konzept;
  return el("div", { class: "ls-leer" }, el("b", {}, t(fertig ? "lst_leer_fertig" : "lst_leer_neu")
      + (!fertig && k?.g ? " " + t("lst_themen_n", { n: k.n, g: k.g }) : "")),
    fertig ? null : el("a", { class: "verweis", href: "#projektweg", onclick: e => { e.preventDefault(); zeige("projektweg"); } }, t("lst_zum_konzept")));
}
async function lsProjektdetails(d) {
  const l = zustand.leitstand?.daten, f = l?.fortschritt, u = d.uebersicht || {};
  const felder = [[t("lst_erledigt"), f ? t("lst_von_paketen", { f: f.fertig, g: f.gesamt }) : null],
    [t("lst_voraus"), f?.p50 ? `${datumKurz(f.p50)} – ${datumKurz(f.p85)}` : null], [t("lst_ziel_k"), f?.ziel ? datumKurz(f.ziel) : null],
    [t("lst_fragen_offen"), String(d.fragen_anzahl ?? 0)], u.kosten_heute != null ? [t("lst_kosten_heute"), dollar(u.kosten_heute)] : null];
  let pw = null; try { pw = await holen("/api/projektweg"); } catch (e) {}   /* nur beim Öffnen – kostet die Startseite nichts */
  const schritt = pw?.schritte?.find(s => s.schritt === pw.dran), k = pw?.konzept;
  felder.push(schritt ? [t("lst_schritt"), t("pjw_s_" + schritt.schritt)] : null, k?.g ? [t("lst_themen"), t("lst_themen_frei", { n: k.n, g: k.g })] : null);
  const termine = (l?.zeitplan || []).filter(m => m.p50).map(m => [`M${m.nr} ${m.titel}`, (m.ziel ? t("lst_ziel", { x: datumKurz(m.ziel) }) + " · " : "") + t("lst_fertig_vor", { x: datumKurz(m.p50) })]);
  lsFenster(t("lst_details"), felder, termine.length ? el("div", {}, el("h4", {}, t("lst_termine")),
    el("div", { class: "pjw-felder" }, termine.flatMap(([k, v]) => [el("span", {}, k), el("span", {}, v)]))) : null,
    el("a", { class: "verweis", href: "#projektweg", onclick: e => { e.preventDefault(); document.getElementById("ls-fenster")?.remove(); zeige("projektweg"); } }, t("lst_zum_projektweg")));
}
/* A2190 (TH164 „Rückmeldung je Agent, bis alle stehen“, Marcel W2499): bei einer Pause je Agent, Headless-Paket und Lauf, wo er steht –
   oben im Pause-Kopf und auf der Agenten-Kachel; bis alle stehen, dann ein Satz. Daten nur aus /api/pause (pause.zustand). */
function lsPauseText(a) {
  return a.noch?.length ? t("lst_beendet_noch", { x: a.noch.map(n => n.ref).join(", ") }) : a.zustand === "pausiert" ? t("lst_steht") : t("lst_haelt_an");
}
function lsPause(p) {
  if (!p?.an) return null;
  if (p.alle_stehen) return el("section", { class: "ls-block ls-pause", "data-alle": "1" }, el("b", {}, el("span", { class: "punkt" }), t("lst_alle_stehen")));
  const genannt = new Set(p.agenten.flatMap(a => (a.noch || []).map(n => n.ref)));
  const zeilen = [...p.agenten.filter(a => a.zustand !== "pausiert").map(a => [a.kennung, lsPauseText(a), (a.noch || []).map(n => n.titel).filter(Boolean).join(" · ")]),
    ...p.pakete.filter(x => !genannt.has(`A${x.aid}`)).map(x => [`A${x.aid}`, t("lst_beendet_noch", { x: t("lst_headless_paket") }), x.titel]),
    ...p.laeufe.filter(x => x.zustand === "läuft zu Ende" && !genannt.has(`L${x.lauf}`)).map(x => [`L${x.lauf}`, t("lst_beendet_noch", { x: t("lst_lauf") }), x.beschreibung || ""])];
  return el("section", { class: "ls-block ls-pause" }, el("h2", { class: "ls-lbl" }, t("lst_pause_noch")),
    el("div", { class: "ls-pause-liste" }, zeilen.map(([wer, was, titel]) => el("div", { class: "ls-pause-zeile", "data-k": wer },
      el("b", {}, el("span", { class: "punkt bernstein" }), wer), el("span", {}, was), el("span", { class: "sehrleise" }, titel)))));
}
function lsPauseKacheln(p) {
  if (!p?.an) return;
  for (const a of p.agenten) {
    const k = $("#inhalt").querySelector(`.ls-agent[data-k="${CSS.escape(a.kennung)}"]`);   /* A2217: im stillen Neubau die unsichtbare Kopie */
    if (!k) continue;
    k.querySelector(".ls-pz")?.remove();
    const pz = el("span", { class: "ls-pz" + (a.zustand === "pausiert" ? " leise" : " bernstein-text") }, lsPauseText(a));
    const st = k.querySelector(".st");                                       /* A2373: im Team steht die Pause als Status der Zeile */
    if (st) st.replaceChildren(pz); else k.append(pz);
  }
}
/* ---- A2235: Leitstand v4 – Statuszeile, Systemzustand, Live-Protokoll, Worauf die AMW wartet, Headless-Plätze ---- */
const LS_ST_FARBE = { arbeitet: "gruen", wartet_mensch: "bernstein" };    /* Farbe nur bei Handlungsbedarf (TH156) */
/* Statuszeile: ein Satz, was die AMW gerade tut (A2225) – am Handy ganz oben. undefined: lädt noch (fester Platz) */
function lsStatus(s) {
  if (s === undefined) return el("div", { class: "ls-status platz" }, el("span", { class: "punkt" }), el("span", { class: "leise" }, t("lst_laedt")));
  if (!s) return null;
  const n = s.anzahl || 0, z = s.zustand;
  const satz = z === "aus" ? t("lst_st_aus")
    : z === "wartung" ? t(s.grund === "auslieferung" ? "lst_st_wartung_auslieferung" : "lst_st_wartung")
    : z === "pause" ? t(s.grund === "unklar" ? "lst_st_pause_unklar" : "lst_st_pause")
    : z === "limit" ? t(n === 1 ? "lst_st_limit1" : "lst_st_limit", { n })
    : z === "arbeitet" ? t(n === 1 ? "lst_st_arbeitet1" : "lst_st_arbeitet", { n })
    : z === "wartet_mensch" ? t(n === 1 ? "lst_st_frage1" : "lst_st_fragen", { n }) : t("lst_st_ruhig");
  const zusatz = [s.seit_utc ? t("lst_st_seit", { x: zeit(s.seit_utc) }) : null, s.bis_utc ? t("lst_st_bis", { x: zeit(s.bis_utc) }) : null,
    z !== "wartet_mensch" && s.fragen_offen ? t(s.fragen_offen === 1 ? "lst_st_auch_frage1" : "lst_st_auch_fragen", { n: s.fragen_offen }) : null].filter(Boolean);
  return el("div", { class: "ls-status", "data-zustand": z, title: s.grund_text || "" },
    el("span", { class: "punkt " + (LS_ST_FARBE[z] || "") }), el("b", {}, satz), zusatz.length ? el("span", { class: "leise" }, zusatz.join(" · ")) : null);
}
function lsKachel(wert, was, warn, auf) {
  return el(auf ? "button" : "div", { class: "ls-kz" + (warn ? " warn" : ""), type: auf ? "button" : null, onclick: auf || null },
    el("b", { title: wert }, wert), el("span", {}, was));
}
/* Summe ohne einen einzigen Posten (n = 0) heißt: nichts verbraucht – 0 $, kein „–“; ein „–“ nur, wenn Posten den Betrag nicht kennen */
const lsDollar = s => s.usd != null ? dollar(s.usd) : s.n === 0 ? dollar(0) : "–";
/* Systemzustand: was die Ressourcen-Zeile (A2214) nicht schon zeigt – Laufwerk, Warteschlange, Online-Sync, Claude Code, Heimnetz,
   Kosten heute · Woche, Konzeptänderung. Ohne /api/leitstand_system nur die Kacheln aus /api/start (keine leeren). */
function lsSystem(d, s) {
  const r = d.rechner || {}, knapp = r.platte || [], k = [];
  k.push(lsKachel(knapp.length ? knapp.map(x => t("lst_kz_platte_frei", { x: x.laufwerk, n: zahlKurz(x.frei_gb) })).join(" · ") : t("lst_kz_platte_ok"),
    t("lst_kz_platte"), knapp.length > 0, () => zeige("betrieb")));
  k.push(lsKachel(!r.laufen && !r.warten ? t("re_frei") : [r.laufen ? t(r.laufen === 1 ? "re_laeuft1" : "re_laeuft", { n: r.laufen }) : null,
    r.warten ? t(r.warten === 1 ? "re_wartet1" : "re_wartet", { n: r.warten }) : null].filter(Boolean).join(" · "), t("lst_kz_schlange"), false, zurSteuerung));
  if (s?.sync) {
    const y = s.sync, vor = y.alter_s == null ? null : lsDauer(Math.round(y.alter_s / 60));
    k.push(lsKachel(y.zustand === "aus" ? t("lst_kz_sync_aus") : y.zustand === "fehler" ? t("lst_kz_sync_fehler", { x: zeit(y.fehler_seit_utc) })
      : vor ? t("lst_kz_vor", { x: vor }) : "–", t("lst_kz_sync"), y.zustand === "fehler" || y.zustand === "verspaetet"));
  }
  if (s?.version) {
    const v = s.version, p = v.probe?.zustand;
    k.push(lsKachel(v.version || "–", v.gesperrt ? t(p === "laeuft" ? "lst_kz_cc_probe" : "lst_kz_cc_gesperrt") : v.geprueft ? t("lst_kz_cc_geprueft") : t("lst_kz_cc"),
      v.gesperrt && p !== "laeuft"));
  }
  k.push(lsKachel(t(d.heimnetz ? "lst_kz_heim_an" : "lst_kz_heim_aus"), t("lst_kz_heim"), false));
  if (s?.kosten) {
    const p = s.kosten.projekt || s.kosten.gesamt, g = s.kosten.gesamt;
    k.push(lsKachel(p.woche.usd == null ? t("lst_kz_kosten_keine") : `${lsDollar(p.heute)} · ${lsDollar(p.woche)}`,
      t(s.kosten.projekt ? "lst_kz_kosten" : "lst_kz_kosten_alle"), false, () => zeige("betrieb")));
    if (s.kosten.projekt && (g.woche.usd || 0) !== (p.woche.usd || 0))
      k.push(lsKachel(`${lsDollar(g.heute)} · ${lsDollar(g.woche)}`, t("lst_kz_kosten_alle"), false, () => zeige("betrieb")));
  }
  if (s?.konzept) {
    const th = s.konzept.themen || [];
    k.push(lsKachel(s.konzept.laeuft ? th.map(x => x.nummer).join(", ") : t("lst_kz_konzept_keine"), t("lst_kz_konzept"), false,
      s.konzept.laeuft ? () => zeige("projektweg") : null));
  }
  return el("section", { class: "ls-block ls-system" }, el("h2", { class: "ls-lbl" }, t("lst_systemzustand")), el("div", { class: "ls-kacheln" }, k));
}
/* Live-Protokoll (A2228): neueste zuerst; Uhrzeit, Nummer, was passiert ist und – wenn es einen gibt – der Grund */
const LS_P_ZEIGEN = 8;
const LSP = ["entscheidung_headless_start", "pruefung_gestellt", "pruefung_gruen", "pruefung_rot", "pruefung_ersetzt", "lauf_gestartet",
  "halt_halt", "halt_weiter", "halt_pause", "halt_pause_aus", "halt_wartung", "abschluss_erfuellt", "abschluss_nicht_erfuellt",
  "abschluss_nicht_pruefbar", "abschluss_nacharbeit", "abschluss_fehler", "abschluss_bericht"];
function lsProtokollText(x) {
  if (x.art === "lauf" && x.was === "fertig") return t(x.status === "abgebrochen" ? "lsp_lauf_abgebrochen" : x.rc === 0 ? "lsp_lauf_gruen" : "lsp_lauf_rot", { n: x.rc ?? "?" });
  if (x.art === "rueckmeldung") return t("lsp_rueckmeldung", { x: x.was });
  if (x.art === "waechter") return t("lsp_waechter", { n: x.regel ?? "?" });
  if (x.art === "entscheidung" && x.was === "verteilt") return t("lsp_entscheidung_verteilt", { x: x.agent || "–" });
  const k = `${x.art}_${x.was}`;
  return LSP.includes(k) ? t("lsp_" + k) : t("lsp_sonst", { x: `${x.art} ${x.was}` });
}
function lsProtokollZeile(x) {
  const ref = x.art === "lauf" ? x.gegenstand : x.paket || x.gegenstand;     /* ein Lauf heißt L…, sonst das Paket */
  return el("button", { type: "button", class: "ls-pz-zeile mit-uhr", "data-ref": ref || "", title: x.grund || "", onclick: () => ref ? lsKarteOeffnen({ nummer: ref }) : null },
    el("span", { class: "mono leise" }, lsUhr(x.zeit_utc)), el("span", { class: "ref" }, ref || ""),
    el("span", { class: "ls-p-text" }, lsProtokollText(x), x.agent && x.art !== "entscheidung" ? el("span", { class: "leise" }, " · " + x.agent) : null,
      x.grund ? el("span", { class: "ls-p-grund sehrleise" }, x.grund) : null));
}
function lsMehr(rest, zeile) {
  return rest.length ? el("details", { class: "ls-lead-mehr" }, el("summary", { class: "verweis" }, t("pjw_n_weitere", { n: rest.length }) + " ›"),
    el("div", { class: "ls-liste" }, rest.map(zeile))) : null;
}
function lsProtokoll(p) {
  if (!p) return null;
  return el("section", { class: "ls-block ls-box ls-protokoll" }, el("h2", { class: "ls-lbl" }, t("lst_protokoll")),
    p.length ? el("div", { class: "ls-liste" }, p.slice(0, LS_P_ZEIGEN).map(lsProtokollZeile)) : el("p", { class: "leise" }, t("lst_protokoll_leer")),
    lsMehr(p.slice(LS_P_ZEIGEN), lsProtokollZeile));
}
/* Worauf die AMW wartet (A2229): je Grund seit wann und – wenn bekannt – bis wann */
function lsWartenText(g) {
  return g.art === "headless_gesperrt" ? t(g.bezug === "probe" ? "lsw_headless_probe" : "lsw_headless_aus") : t("lsw_" + g.art, { x: g.bezug || "" });
}
function lsSeitBis(seit, bis) {
  return [seit ? t("lst_st_seit", { x: zeit(seit) }) : null, bis ? t("lst_st_bis", { x: zeit(bis) }) : null].filter(Boolean).join(" · ");
}
/* P1001 (1): je Paket EINE Zeile – mehrere Gründe eines Pakets werden zusammengefasst („wartet auf 9 Pakete: A2172, A2225 …“,
   seit dem frühesten), ein Klick klappt die einzelnen auf. Gründe ohne Paket (Pause, Wartung …) bleiben je eine Zeile. */
function lsWartenGruppen(g) {
  const gruppen = [], je = new Map();
  for (const x of g) {
    if (!x.aid) { gruppen.push([x]); continue; }
    if (!je.has(x.aid)) { je.set(x.aid, []); gruppen.push(je.get(x.aid)); }
    je.get(x.aid).push(x);
  }
  return gruppen;
}
function lsWartenSammel(l) {
  const pakete = l.every(x => x.art === "wartet_paket"), namen = l.map(x => pakete ? x.bezug : lsWartenText(x)).filter(Boolean);
  return t(pakete ? "lsw_wartet_n_pakete" : "lsw_n_gruende", { n: l.length, x: namen.slice(0, 3).join(pakete ? ", " : " · ") + (namen.length > 3 ? " …" : "") });
}
function lsWarten(w) {
  if (!w) return null;
  const teile = (x, text, seit, bis) => [el("span", { class: "ref" }, x.aid ? `A${x.aid}` : ""), el("span", { class: "ls-p-text" }, text),
    el("span", { class: "leise ls-p-zeit" }, lsSeitBis(seit, bis))];
  const einzel = x => el("button", { type: "button", class: "ls-pz-zeile", "data-ref": x.aid ? `A${x.aid}` : "", onclick: () => x.aid ? aufgabeDialog(x.aid) : null },
    ...teile(x, lsWartenText(x), x.seit, x.bis));
  const zeile = l => {
    if (l.length === 1) return einzel(l[0]);
    const seit = l.map(x => x.seit).filter(Boolean).sort()[0], bis = l.every(x => x.bis) ? l.map(x => x.bis).sort().pop() : null;
    return el("details", { class: "ls-w-gruppe", "data-ref": `A${l[0].aid}` }, el("summary", { class: "ls-pz-zeile" }, ...teile(l[0], lsWartenSammel(l), seit, bis)),
      el("div", { class: "ls-liste ls-w-teile" }, l.map(einzel)));
  };
  const g = lsWartenGruppen(w.gruende || []);
  return el("section", { class: "ls-block ls-box ls-warten" }, el("h2", { class: "ls-lbl" }, t("lst_warten")),
    !w.aktiv ? el("p", { class: "leise" }, t("lsw_keine_plaetze")) : g.length ? el("div", { class: "ls-liste" }, g.slice(0, LS_P_ZEIGEN).map(zeile))
      : el("p", { class: "leise" }, t("lsw_nichts")), lsMehr(g.slice(LS_P_ZEIGEN), zeile));
}
/* Headless-Plätze (A2230): belegt seit bzw. frei ab, mit Grund. Pakete anderer Projekte: online ohne Namen (abgleich) */
function lsPlaetze(p) {
  if (!p) return null;
  const eigen = lsEigenesProjekt();
  const zeile = x => {
    const text = x.belegt ? (x.nummer ? [x.titel, x.projekt && x.projekt !== eigen ? x.projekt : null].filter(Boolean).join(" · ") : t("lsh_anderes_projekt"))
      : x.grund ? t("lsh_gesperrt_" + x.grund) + (x.art ? " · " + t("lsh_art_" + x.art) : "") : t("lsh_frei");
    const wann = x.belegt ? (x.seit_utc ? t("lst_st_seit", { x: zeit(x.seit_utc) }) : "") : x.frei_ab_utc ? t("lsh_frei_ab", { x: zeit(x.frei_ab_utc) }) : "";
    return el("button", { type: "button", class: "ls-pz-zeile", "data-ref": x.nummer || "", onclick: () => x.nummer ? lsKarteOeffnen({ nummer: x.nummer }) : null },
      el("span", { class: "ref" }, x.nummer || t("lsh_platz", { n: x.nr })), el("span", { class: "ls-p-text" }, text), el("span", { class: "leise ls-p-zeit" }, wann));
  };
  return el("section", { class: "ls-block ls-box ls-plaetze" }, el("h2", { class: "ls-lbl" }, t("lst_plaetze")),
    p.length ? el("div", { class: "ls-liste" }, p.map(zeile)) : el("p", { class: "leise" }, t("lsw_keine_plaetze")));
}
/* Abschlussprüfungen (A2231) gehen in „Zuletzt“ ein – nach der Zeit einsortiert, kein eigener Block */
function lsMitAbschluss(zuletzt, a) {
  if (!a?.length) return zuletzt;
  const neu = a.map(x => ({ zeit_utc: x.zeit_utc, art: "abschluss", nummer: `M${x.nr}`, wer: t("lst_pruefer"),
    titel: t("lsa_" + x.ergebnis, { x: x.titel || "" }) + (x.nacharbeit ? " · " + t("lsa_nacharbeit", { n: x.nacharbeit }) : "") }));
  return [...zuletzt, ...neu].sort((p, q) => Date.parse(p.zeit_utc) - Date.parse(q.zeit_utc));
}
const LS_SYS_TEILE = ["status", "sync", "version", "protokoll", "warten", "plaetze", "abschluss", "konzept", "kosten"];
function lsSystemLuecke(fehlt) {
  const namen = fehlt.includes("alles") ? t("lst_sys_alles") : fehlt.filter(f => LS_SYS_TEILE.includes(f)).map(f => t("lst_sys_" + f)).join(", ");
  return el("p", { class: "ls-luecke leise" }, t("lst_sys_fehlt", { x: namen }));
}
/* Bänder (Halt, Dienst, Bildschirm, nächster Test, nicht angemeldet, Achtung): nur bei Anlass – wie bisher, aus startBaender */
async function sichtLeitstand(d, m) {
  const leer = el("div"), ress = el("div", {}, lsRessourcen(d, null));
  const ablauf = el("div", {}, lsAblauf(null)), rest = el("div"), pz = el("div");
  /* A2371 (D2646 F6): Warnungen als Werte · „Für dich“ als Zeile · Zahlen-Zeile – feste Plätze, beim Nachladen springt nichts (A2217);
     Statuszeile, Fortschritt und „Für dich“-Karte stehen nicht mehr hier (Seitenkarte TH179 F3: „Für dich“ eigene Seite) */
  const warn = el("div", { class: "ls-warn-platz" }, lsWarnungen(d, null) || ""), zahlen = el("div", { class: "ls-zahlen-platz" }, lsZahlen(d, null, null));
  const sys = el("div", { class: "ls-sys-platz" }, lsSystem(d, null));
  const zwei = el("div", { class: "ls-zwei" }), luecke = el("div");
  const amw = el("div", { class: "ls-amw-platz" }, lsAmw(d, null, null));            /* A2372: AMW-Karte neben dem Team */
  const team = el("div", { class: "ls-team-platz" }, lsTeam(null));                    /* A2373: das Team in einem Rahmen */
  m.append(pz, warn, lsFuerZeile(d), zahlen, el("div", { class: "ls-amw-reihe" }, amw, team), leer, ress, sys, ablauf, zwei, luecke, rest);
  const sysHolen = lsSystemDaten().catch(e => ({ fehler: e.message || String(e) }));   /* gleichzeitig mit /api/leitstand */
  let pause = null;                                  /* A2373: das Team kommt später – die Pause dann auch dort eintragen */
  if ((d.halt || []).length) holen("/api/pause").then(p => { if (zustand.sicht !== "start") return; pause = p; pz.replaceChildren(...[lsPause(p)].filter(Boolean)); lsPauseKacheln(p); })
    .catch(() => {});                                /* A2190: nur bei Halt fragen – ohne Pause ändert sich nichts */
  let l = null;
  try { l = await lsDaten(d); } catch (e) { ablauf.replaceChildren(el("p", { class: "leise" }, t("fehler", { x: e.message || e }))); return; }
  if (zustand.sicht !== "start") return;
  const s = await sysHolen;
  if (zustand.sicht !== "start") return;
  const sOk = s && !s.fehler ? s : null, fehlt = sOk ? sOk.fehlt || [] : ["alles"];
  document.querySelector(".ls-wort-platz")?.replaceChildren(...[lsWort(d, sOk?.status)].filter(Boolean));
  warn.replaceChildren(...[lsWarnungen(d, sOk)].filter(Boolean));
  sys.replaceChildren(lsSystem(d, sOk));
  zwei.replaceChildren(...[lsProtokoll(sOk?.protokoll), lsWarten(sOk?.warten), lsPlaetze(sOk?.plaetze)].filter(Boolean));
  luecke.replaceChildren(...(fehlt.length ? [lsSystemLuecke(fehlt)] : []));
  if (sOk?.abschluss?.length) l = { ...l, zuletzt: lsMitAbschluss(l.zuletzt || [], sOk.abschluss) };
  let pw = null;                                    /* nur ohne Pakete: der Projektweg nennt die Themen (x von y) */
  if (!l.fortschritt?.gesamt) { try { pw = await holen("/api/projektweg"); } catch (e) {} }
  if (zustand.sicht !== "start") return;
  zahlen.replaceChildren(lsZahlen(d, l, sOk));
  const tx = lsTeamDaten(d, l, sOk), th = lsTeamHoehe(lsTeamZeilen(tx));
  amw.replaceChildren(lsAmw(d, l.amw, sOk?.status, th));
  team.replaceChildren(lsTeam(tx, th));
  if (pause) lsPauseKacheln(pause);
  leer.replaceChildren(...[lsLeer(l, pw)].filter(Boolean));
  ress.replaceChildren(lsRessourcen(d, l));
  ablauf.replaceChildren(lsAblauf(l));
  rest.replaceChildren(...[lsLeadAufgaben(l), lsZeitplan(l), sOk?.protokoll ? null : lsEntscheidungen(l)].filter(Boolean));   /* A2235: das Protokoll enthält die Entscheidungen */
}
/* A2217: Nachladen ohne Springen – der stille Neubau des Leitstands (15-s-Takt, nach Aktionen) zeichnet in eine unsichtbare
   Kopie von #inhalt; danach wandern nur die geänderten Teile in die sichtbare Seite (Vergleich je Knoten mit isEqualNode, gleiche
   Behälter werden innen weiter verglichen). Was gleich bleibt, bleibt dasselbe Element: Scroll-Stelle, aufgeklappte Abschnitte,
   ein offenes Seitenfenster und der Fokus bleiben. Spät nachgeladene Teile (z. B. „Seit du weg warst“) wartet sie kurz ab. */
const LS_RUHE_MS = 150, LS_TIEFE = 8;
/* Einheiten werden nur als Ganzes getauscht, nie innen: ihre Knöpfe greifen auf die eigene Karte bzw. Zeile zu (L4761: ein neuer
   „Parken“-Knopf in einer alten Karte versteckte die neue, unsichtbare Karte) – Karten, Zeilen von „Für dich“, Knöpfe, Links. */
const LS_EINHEIT_TAG = new Set(["BUTTON", "A", "LABEL", "SUMMARY", "INPUT", "SELECT", "TEXTAREA", "FORM"]);
const lsEinheit = x => LS_EINHEIT_TAG.has(x.nodeName) || (!x.classList.contains("ls-innen")    /* A2373: ein Rahmen aus Einheiten (Team) tauscht innen */
  && [...x.classList].some(k => k === "karte" || k.endsWith("-karte") || k === "ls-linie" || k.startsWith("fd-")));
/* TH156 Regel 10 (W2530): was der Mensch bearbeitet, bleibt stehen, bis er fertig ist – ein Teil mit Fokus in einem Feld oder mit
   geänderter Eingabe (Text, Auswahl, Haken; el() setzt Startwerte als Attribut) wird im Takt nicht getauscht – gesperrte Felder zählen
   nicht (schon abgeschickt, z. B. eine Rückfrage: die Karte muss frisch kommen, damit „Parken“ wieder frei wird). Wird ein Teil getauscht,
   bleiben seine aufgeklappten Abschnitte offen. */
const LS_FELD = "input, textarea, select, [contenteditable]";
function lsBearbeitet(a) {
  if (a.nodeType !== 1) return false;
  const f = document.activeElement;
  if (f && f !== document.body && a.contains(f) && f.matches(LS_FELD)) return true;
  return [a, ...a.querySelectorAll("input, textarea, select")].filter(x => x.matches?.("input, textarea, select") && !x.disabled).some(x =>
    x.type === "checkbox" || x.type === "radio" ? x.checked !== x.defaultChecked
      : x.nodeName === "SELECT" ? [...x.options].some(o => o.selected !== o.defaultSelected) : x.value !== x.defaultValue);
}
function lsOffenLassen(a, n) {
  if (a.nodeType !== 1 || n.nodeType !== 1) return;
  const da = [...a.querySelectorAll("details")], dn = [...n.querySelectorAll("details")];
  if (da.length === dn.length) dn.forEach((d, i) => { d.open = da[i].open; });
}
function lsSchatten() {
  const echt = $("#inhalt"), s = document.createElement("main");
  s.className = echt.className; s.setAttribute("aria-hidden", "true");
  s.style.cssText = `position:fixed;left:-20000px;top:0;visibility:hidden;pointer-events:none;width:${echt.clientWidth}px;height:${echt.clientHeight}px;overflow:auto`;
  echt.removeAttribute("id"); s.id = "inhalt"; echt.after(s);
  return { echt, s };
}
/* A2366 (Marcel 18:30, D2623–D2626): fertig erst, wenn keine Abrufe des Neubaus (Lade-Nummer nr) mehr offen sind und danach LS_RUHE_MS
   nichts mehr dazukam. Vorher galt „150 ms ruhig“ schon während langsamer Abrufe – dann wanderten die Platzhalter („Lädt …“) in die
   sichtbare Seite. Keine eigene Obergrenze mehr: endet der Neubau nie, bricht die Wache (LS_GRENZE_MS) ab und die Seite bleibt, wie sie ist. */
function lsRuhig(s, nr, gilt) {
  return new Promise(fertig => {
    let zuletzt = Date.now();
    const b = new MutationObserver(() => { zuletzt = Date.now(); });
    b.observe(s, { childList: true, subtree: true, attributes: true, characterData: true });
    const uhr = setInterval(() => {
      if (gilt() && (holenOffen.get(nr) || Date.now() - zuletzt < LS_RUHE_MS)) return;
      clearInterval(uhr); b.disconnect(); fertig();
    }, 50);
  });
}
/* A2366: nie einen gefüllten Teil gegen einen Platzhalter tauschen (Schutz, falls ein Block doch noch leer ist) */
const lsPlatz = x => x.nodeType === 1 && x.matches(".platz, .ls-platz");
function lsAbgleich(alt, neu, tiefe = 0) {
  const bleibt = [...alt.children].filter(x => x.id === "ls-fenster");          /* offenes Seitenfenster gehört nicht zum Neubau */
  const A = [...alt.childNodes].filter(x => !bleibt.includes(x)), N = [...neu.childNodes];
  for (let i = 0; i < Math.max(A.length, N.length); i++) {
    const a = A[i], n = N[i];
    if (!n) { if (!lsBearbeitet(a)) a.remove(); continue; }
    if (!a) { bleibt.length ? bleibt[0].before(n) : alt.append(n); continue; }
    if (a.nodeName === "DETAILS" && n.nodeName === "DETAILS") n.open = a.open;    /* aufgeklappt bleibt aufgeklappt */
    if (a.isEqualNode(n) || (lsPlatz(n) && !lsPlatz(a))) continue;
    const gleicheHuelle = a.nodeType === 1 && n.nodeType === 1 && a.nodeName === n.nodeName && a.attributes.length === n.attributes.length
      && [...a.attributes].every(x => n.getAttribute(x.name) === x.value) && a.childNodes.length && n.childNodes.length;
    if (gleicheHuelle && tiefe < LS_TIEFE && !lsEinheit(a)) lsAbgleich(a, n, tiefe + 1);
    else if (!lsBearbeitet(a)) { lsOffenLassen(a, n); a.replaceWith(n); }
  }
}
/* Ein abgebrochener Neubau zeichnet nicht weiter: wechselNr hochzählen – seine noch offenen Abrufe enden still (veraltet), sonst
   zählte sein rahmen() später hoch und der nächste Neubau wartete ewig (L4885: echte Daten, Abrufe ~3 s, zwei Neubauten überlappen).
   Und nie ein hängender Schatten: endet das Zeichnen nicht binnen LS_GRENZE_MS, bleibt die sichtbare Seite, wie sie ist. */
let LS_GRENZE_MS = 30000;
let lsTausch = null;                                     /* der laufende stille Neubau – ein Wechsel der Seite bricht ihn ab */
function lsTauschAbbrechen() {
  if (!lsTausch) return;
  const { echt, s } = lsTausch; lsTausch = null; wechselNr++;
  s.removeAttribute("id"); s.remove(); echt.id = "inhalt";
}
async function lsStillTauschen(zeichnen) {
  lsTauschAbbrechen();
  const t0 = lsTausch = lsSchatten(), { echt, s } = t0;
  const wache = setTimeout(() => { if (lsTausch === t0) lsTauschAbbrechen(); }, LS_GRENZE_MS);
  let gut = false;                                       /* A2366: wirft der Neubau, wird nichts getauscht – die Seite bleibt */
  try { await zeichnen(); await lsRuhig(s, wechselNr, () => lsTausch === t0); gut = true; }
  finally {
    clearTimeout(wache);
    if (lsTausch === t0 && !gut) lsTauschAbbrechen();
    else if (lsTausch === t0) {
      lsTausch = null; s.removeAttribute("id"); echt.id = "inhalt"; echt.className = s.className;
      lsAbgleich(echt, s); s.remove();
    const k = echt.querySelector(":scope > .seitenkopf");                      /* die Größe des Seitenkopfs wieder am sichtbaren messen */
      if (k) { kopfStand.groesse.disconnect(); kopfStand.groesse.observe(k); }
    }
  }
}
