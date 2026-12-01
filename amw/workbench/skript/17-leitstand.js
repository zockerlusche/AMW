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
    if (a.zustand === "aktiv" && a.still_lang && a.in_arbeit) w.push({ text: `${a.kennung} ${aktivText(a)}`, an: a.kennung });
  }
  for (const g of (s?.warten?.gruende || []).filter(g => g.art === "fehlserie")) w.push(t("lst_w_fehlserie", { x: g.bis ? zeit(g.bis) : "–" }));
  /* A2374 (F5430 A): was früher eine Kachel war, steht nur noch bei Störung hier – als Wert */
  const y = s?.sync, v = s?.version, r = d.rechner || {}, e = d.eck || {};
  if (y && y.zustand === "fehler") w.push(t("lst_w_sync_fehler", { x: zeit(y.fehler_seit_utc) }));
  else if (y && y.zustand === "verspaetet") w.push(t("lst_w_sync_spaet", { x: y.alter_s == null ? "–" : lsDauer(Math.round(y.alter_s / 60)) }));
  if (v && v.gesperrt && v.probe?.zustand !== "laeuft") w.push(t("lst_w_cc", { v: v.version || "–" }));
  if (s?.konzept?.laeuft) w.push(t("lst_w_konzept", { x: (s.konzept.themen || []).map(x => x.nummer).join(", ") || "–" }));
  if (r.warten && !r.laufen) w.push(t("lst_w_schlange", { n: r.warten }));
  if (e.dringend && e.wert != null) w.push(t("lst_w_woche", { n: Math.round(e.wert) }));
  /* A2374 (Lead #38562, P1173): früher je eine Karte über dem Leitstand – jetzt EINE Zeile mit Werten; gleiche Art zusammengefasst
     („Zwei Fenster 5 (…)“), ohne PID und Lauf-Titel (die stehen im Tooltip); betrifft ein Wert einen Agenten, öffnet ein Klick ihn */
  const fall = (liste, k, h) => { if (liste.length) w.push({ text: t(k, { n: liste.length }), title: t(h),
    namen: liste.map(u => ({ k: u.kennung || "?", an: u.kennung, title: `${t("sitzung_pid", { s: u.sitzung, p: u.pid })} · ${u.ordner}` })) }); };
  fall((d.unangemeldet || []).filter(u => u.doppelt), "lst_w_zwei_fenster", "zf_h");
  fall((d.unangemeldet || []).filter(u => !u.doppelt), "lst_w_nicht_verbunden", "nicht_angemeldet_h");
  for (const x of d.warnungen || []) w.push(x.art === "lauf" && x.lauf
    ? { text: t(x.erwartet ? "lst_w_lauf" : "lst_w_lauf_ohne", { l: "L" + x.lauf, n: x.min, e: x.erwartet }), an: x.an, title: x.text }
    : { text: x.text, an: x.an });
  if (!w.length) return null;
  const bekannt = k => !!k && (d.agenten || []).some(a => a.kennung === k);
  const verweis = (text, an, title) => bekannt(an) ? el("a", { class: "verweis", title: title || null, onclick: () => agentDialog(an) }, text)
    : el("span", { title: title || null }, text);
  const werte = w.map(x => typeof x === "string" ? el("span", { class: "ls-w" }, x)
    : x.namen ? el("span", { class: "ls-w", title: x.title }, x.text, " (", ...x.namen.flatMap((n, i) => [i ? ", " : "", verweis(n.k, n.an, n.title)]), ")")
    : el("span", { class: "ls-w" }, verweis(x.text, x.an, x.title)));
  return el("section", { class: "karte ls-warnungen" }, el("span", { class: "ls-lbl" }, t("lst_warnungen"), el("b", {}, String(w.length))),
    el("div", { class: "ls-w-zeile" }, ...werte.flatMap((e, i) => [i ? el("span", { class: "ls-w-trenner" }, " · ") : "", e])));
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
    wert(e.wert == null ? "–" : t("lst_z_woche", { n: Math.round(e.wert) }),           /* P1173: „reicht bis“ nur, wenn es vor dem Reset leer wird */
      [e.leer_utc && !(e.reset_utc && e.leer_utc > e.reset_utc) ? t("lst_z_reicht", { x: tag(e.leer_utc) }) : null,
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
  if (z.art === "runde_zehn" || z.art === "faden") w.was = t("amw_was_" + w.was);      /* A2381: Stichwort aus der Art */
  return t("amw_s_" + z.art + (z.art === "weckruf" && w.n === 1 ? "1" : ""), w);
}
const lsUhrSek = iso => new Date(iso).toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit", second: "2-digit" });   /* A2381: Schritte mit Sekunden */
function lsAmwKette(a) {
  const K = a.offen ? (a.kette || []) : [], hat = s => K.find(x => x.schritt === s), anstoss = hat("angestossen"), zus = hat("zusammengesetzt");   /* A2381: nur das aktuelle Bündel */
  const g = (k, text, tip) => el("span", { class: "ls-glied " + k, title: tip || "" }, text), pf = () => el("span", { class: "ls-pfeil" }, "›");
  const ok = (s, text) => (hat(s) ? "✓ " : "") + text, w = a.wartet;
  const start = a.offen || anstoss && !w ? g(anstoss ? "fertig" : "jetzt", ok("angestossen", t("amw_k_start")), anstoss?.grund)
    : g("", t("amw_k_start") + (w ? ` ${w.bereit}/${w.n}` : ""), w ? t("amw_tip_wartet", { k: w.bereit, n: w.n }) : "");
  const gl = K.filter(x => x.schritt === "gesamtlauf").pop();                 /* A2385 (P1209 b): der letzte Gesamtlauf; neu eingereiht ist kein Ergebnis */
  const test = lsTestGlied(gl && !gl.neu_eingereiht ? gl : null, a.test || {}, a.offen && zus);
  const teilen = hat("teil") || hat("geteilt") ? [g(hat("geteilt") ? "fertig" : "rot", ok("geteilt", t("amw_k_teilen"))), pf()] : [];
  return el("div", { class: "ls-kette" },
    start, pf(), g(zus ? "fertig" : "", ok("zusammengesetzt", zus ? t((zus.aufgaben || []).length === 1 ? "amw_k_buendeln_1" : "amw_k_buendeln_n", { n: (zus.aufgaben || []).length }) : t("amw_k_buendeln")),
      zus ? `${zus.version}: ${(zus.aufgaben || []).map(x => "A" + x).join(", ")}` : ""), pf(),
    test, pf(), ...teilen, g(hat("freigabe") ? "fertig" : "", ok("freigabe", t("amw_k_freigabe"))), pf(),
    g(hat("ausgeliefert") ? "fertig" : "", ok("ausgeliefert", t("amw_k_live")), hat("ausgeliefert") ? lsUhr(hat("ausgeliefert").zeit) : ""));
}
/* A2385 (W2563): Test in Prozent, die Module im Tooltip; läuft ein Gesamtlauf, fragt die Seite alle 10 s nur /api/testlauf und tauscht
   dieses eine Glied (kein Neubau, keine Ladeanzeige) */
function lsTestGlied(gl, tl, wartet) {
  const g = (k, text, tip) => el("span", { class: "ls-glied " + k, title: tip || "", "data-glied": "test" }, text);
  if (gl) return g(gl.rc === 0 ? "fertig" : "rot", (gl.rc === 0 ? "✓ " : "") + t("amw_k_test"), `L${gl.lauf} · ${lsUhr(gl.zeit)}`);
  if (!tl.lauf) return g(wartet ? "jetzt" : "", t("amw_k_test"));
  const lief = Math.max(0, Math.round((Date.now() - Date.parse(tl.start_utc)) / 60000));
  const tip = `L${tl.lauf} · ${lsUhr(tl.start_utc)}` + (tl.gesamt ? " · " + t("amw_tip_module", { n: tl.n, g: tl.gesamt }) : "")
    + (tl.ueblich_min ? " · " + t("amw_tip_ueblich", { x: lsDauer(tl.ueblich_min) }) : "");
  return g("jetzt", tl.gesamt ? t("amw_k_test_p", { p: Math.round(100 * tl.n / tl.gesamt) }) : tl.ueblich_min && lief < tl.ueblich_min
    ? t("amw_k_test_rest", { x: lsDauer(tl.ueblich_min - lief) }) : t("amw_k_test_lief", { x: lsDauer(lief) }), tip);
}
function lsTestZeigen(tl) {
  const alt = document.querySelector("#inhalt .ls-amw .ls-glied[data-glied=test]");
  if (!alt || alt.classList.contains("fertig") || alt.classList.contains("rot")) return;
  if (zustand.lsAmw?.a) zustand.lsAmw.a.test = tl;
  const neu = lsTestGlied(null, tl || {}, alt.classList.contains("jetzt"));
  if (!alt.isEqualNode(neu)) alt.replaceWith(neu);
}
setInterval(async () => {
  if (API || document.hidden || zustand.sicht !== "start" || !zustand.lsAmw?.a?.test?.lauf) return;
  try { const r = await lesenMitWiederholung(ziel("/api/testlauf")); if (r.ok) lsTestZeigen(await r.json()); } catch (e) { /* der nächste Takt zeichnet ohnehin */ }
}, 10000);
function lsAmwListe(a, art, n) {
  const quelle = art === "schritte" ? (a.schritte || []) : (a.herzschlag || []);
  return [...Array(n).keys()].map(i => { const z = quelle[i];
    if (!z) return el("li", { class: "ls-hl-leer" }, " ");          /* nicht „leer“/„schritt“: die gibt es seitenweit mit Rand */
    const s = lsAmwSatz(z);
    return el("li", { class: z.schritt ? "ls-hl-schritt" : "" }, el("span", { class: "zeit" }, art === "schritte" ? lsUhrSek(z.zeit) : lsUhr(z.zeit)),
      el("span", { class: "bezug", title: lsZeilenBezug(z) }, lsZeilenBezug(z)),
      el("span", { class: "satz", title: s }, s), el("span", { class: "art" }, t("amw_g_" + z.gruppe))); });
}
/* A2385 (P1209 d, Marcel): der Bezug einer Zeile ist immer dreistellig – ohne Paket der Lauf als dritter Teil, sonst „–“ */
const lsZeilenBezug = z => z.bezug || "– › – › " + (z.w?.lauf ? "L" + z.w.lauf : "–");
function lsAmw(d, a, status, teamHoehe) {
  if (!a) return el("section", { class: "karte ls-amw platz" });
  const handy = matchMedia("(max-width: 760px)").matches, hoch = handy ? null : Math.max(484, teamHoehe || 0);   /* B2954: so hoch wie das Team */
  const ziel = a.offen ? el("div", { class: "ls-ziel" }, t("amw_ziel", { v: a.ziel?.version || "" }))
    : el("div", { class: "ls-ziel" }, t("amw_ziel_naechste"), a.ziel?.letzte_utc ? el("small", {}, t("amw_spaetestens", { x: lsUhr(Date.parse(a.ziel.letzte_utc) + (a.ziel.x_h || 3) * 3600000) })) : null);
  const namen = t("amw_runden").split("|"), taten = new Set((a.herzschlag || []).filter(z => Date.now() - Date.parse(z.zeit) <= 1800000).map(z => LS_AMW_RUNDE[z.gruppe]));
  const art = zustand.amwArt || "herz", n = hoch ? Math.floor((hoch - LS_AMW_FEST) / 30) : LS_AMW_ZEILEN();   /* wächst das Team: mehr Herzschlag-Zeilen */
  const liste = el("ul", { class: "ls-herz-liste" + (art === "schritte" ? " sek" : ""), style: `height:${n * 30}px` }, ...lsAmwListe(a, art, n));
  const knopf = (k, text) => el("button", { type: "button", class: art === k ? "an" : "", onclick: e => {
    zustand.amwArt = k; [...e.target.parentNode.children].forEach(b => b.classList.toggle("an", b === e.target)); liste.classList.toggle("sek", k === "schritte");
    liste.replaceChildren(...lsAmwListe(a, k, n)); } }, text);
  const neu = a.herzschlag?.[0]?.zeit, schlag = !!neu && zustand.amwHerz && zustand.amwHerz !== neu;
  zustand.amwHerz = neu || zustand.amwHerz;
  zustand.lsAmw = { a, n, liste };                                                  /* A2381: für die Ereignisse aus dem Strom (A2156) */
  const wort = lsWort(d, status);
  return el("section", { class: "karte ls-amw", style: hoch ? `height:${hoch}px` : null },
    el("div", { class: "ls-amw-kopf" }, el("span", { class: "ls-herz" + (schlag ? " schlag" : "") }), el("span", { class: "ls-lbl" }, t("amw_titel")), wort,
      el("span", { class: "ls-takt" }, lsRing(), el("span", { class: "ls-takt-txt" }, lsTaktText()))),
    ziel, lsAmwKette(a),
    lsRundenLeiste(namen, taten),
    el("div", { class: "ls-live-kopf" }, el("span", { class: "ls-lbl" }, t("amw_herzschlag")),
      el("span", { class: "ls-schalter" }, knopf("herz", t("amw_entscheidungen")), knopf("schritte", t("amw_schritte")))),
    liste,
    el("div", { class: "ls-amw-unter" }, el("button", { type: "button", class: "ls-maschinenraum", onclick: () => lsMaschinenraum(a) }, t("amw_maschinenraum"))));
}
/* A2385 Punkt 9 (Marcel 07:23): die Runden-Leiste läuft bei jedem aufsicht_ende (A2156) in ~1,5 s von links nach rechts durch – jedes
   Kästchen füllt sich, Runden mit Tat (Herzschlag-Zeilen dieser Aufsicht) leuchten orange; das Ergebnis bleibt stehen bis zur nächsten
   Aufsicht, auch über den stillen Neubau (zustand.lsRunde). Ohne Strom: die Runden mit Tat der letzten 30 min. Keine Textzeile darunter. */
const LS_DURCHLAUF_MS = 1500;
function lsRundenLeiste(namen, taten) {
  const R = zustand.lsRunde;
  return el("div", { class: "ls-runden" }, ...namen.map((x, i) => el("i", { class: R ? (R.bis > i ? "voll" + (R.taten.has(i) ? " akt" : "") : "")
    : taten.has(i) ? "akt" : "", title: x })));
}
/* L5327: das i-te Kästchen jeder Runden-Leiste auf der Seite – sichtbar und im stillen Neubau */
const lsRundenKaestchen = i => [...document.querySelectorAll(".ls-amw .ls-runden")].map(r => r.children[i]).filter(Boolean);
function lsRundeStart() { zustand.lsRundeNeu = new Set(); }
function lsRundeTat(gruppe) {
  const i = LS_AMW_RUNDE[gruppe]; if (i == null) return;
  (zustand.lsRundeNeu ||= new Set()).add(i);
  const R = zustand.lsRunde;                                              /* kommt die Zeile erst nach dem Durchlauf: gleich orange */
  if (R && R.taten === zustand.lsRundeNeu && R.bis > i) lsRundenKaestchen(i).forEach(x => x.classList.add("akt"));
}
function lsRundeDurchlauf() {                                               /* L5327: auch ohne Leiste im Moment (stiller Neubau) */
  const N = t("amw_runden").split("|").length;
  const R = zustand.lsRunde = { taten: zustand.lsRundeNeu || new Set(), bis: 0 };
  zustand.lsRundeNeu = R.taten;
  const fuellen = i => lsRundenKaestchen(i).forEach(x => { x.className = "voll" + (R.taten.has(i) ? " akt" : ""); });
  document.querySelectorAll(".ls-amw .ls-runden i").forEach(x => x.classList.remove("voll", "akt"));
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) { R.bis = N; for (let i = 0; i < N; i++) fuellen(i); return; }
  const schritt = () => { if (zustand.lsRunde !== R) return; fuellen(R.bis); if (++R.bis < N) setTimeout(schritt, LS_DURCHLAUF_MS / N); };
  schritt();
}
/* A2381 (Punkt 8): je Bahn ein Lämpchen (grün, solange der letzte Zeitpunkt in ihrem Takt liegt), „zuletzt hh:mm“ und ein Stichwort –
   keine Erklärsätze. Die Aufsicht hat ihren Zeitpunkt nur aus dem Strom (A2156); der Mitschnitt sind alle Schritte, mit Sekunden. */
const LS_BAHN_MIN = { sekunde: 2, aufsicht: 2, zehn: 15, faeden: 90 };
function lsMaschinenraum(a) {
  const B = { ...(a.bahnen || {}), aufsicht: zustand.lsTakt?.zeit || null };
  const bahn = k => { const z = B[k], frisch = z && Date.now() - Date.parse(z) <= LS_BAHN_MIN[k] * 60000;
    return el("div", { class: "ls-bahn", "data-bahn": k }, el("b", {}, el("span", { class: "p " + (frisch ? "g" : "") }), t("amw_mr_" + k)),
      el("small", {}, t("amw_mr_" + k + "_wort")), el("small", {}, z ? t("amw_mr_zuletzt", { x: lsUhr(z) }) : "")); };     /* ohne Zeitpunkt leer (B2953) */
  lsFenster(t("amw_mr_titel"), [],
    el("div", { class: "ls-bahnen" }, ...["sekunde", "aufsicht", "zehn", "faeden"].map(bahn)),
    el("div", { class: "ls-mr-log" }, ...(a.schritte || []).map(z => el("div", {}, el("span", { class: "zeit" }, `${lsUhrSek(z.zeit)}  ${z.bezug ? z.bezug + "  " : ""}`),
      el("span", { class: z.schritt ? "leise" : "" }, lsAmwSatz(z))))));
}
/* A2381 (Punkt 7): Herzschlag-Kopf – Herz-Punkt je Aufsicht und Ring „nächster Takt in n s“. Ohne Strom (Online-Seite, Schalter
   seite_push aus) bleibt „Stand hh:mm“. Die Ereignisse schickt A2156 als window-Event „amw-strom“ {art, daten, pid}. */
function lsRing() {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "ls-ring"); svg.setAttribute("viewBox", "0 0 20 20"); svg.setAttribute("aria-hidden", "true");
  for (const k of ["grund", "rest"]) { const c = document.createElementNS(ns, "circle");
    c.setAttribute("cx", "10"); c.setAttribute("cy", "10"); c.setAttribute("r", "8"); c.setAttribute("class", k); svg.append(c); }
  lsRingStellen(svg);
  return svg;
}
function lsRingStellen(svg) {
  const T = zustand.lsTakt, rest = svg.querySelector(".rest"), u = 2 * Math.PI * 8;
  const anteil = T ? Math.max(0, Math.min(1, (T.bis - Date.now()) / (T.s * 1000))) : 0;
  rest.setAttribute("stroke-dasharray", String(u)); rest.setAttribute("stroke-dashoffset", String(u * (1 - anteil)));
}
function lsTaktText() {
  const T = zustand.lsTakt;
  return T ? t("amw_naechster_takt", { n: Math.max(0, Math.ceil((T.bis - Date.now()) / 1000)) }) : t("amw_stand", { x: lsUhr(new Date()) });
}
function lsHerzSchlag(zeit, takt_s) {
  zustand.lsTakt = { zeit, s: takt_s || 30, bis: Date.now() + (takt_s || 30) * 1000 };
  const herz = document.querySelector(".ls-amw-kopf .ls-herz");
  if (herz) { herz.classList.remove("schlag"); void herz.offsetWidth; herz.classList.add("schlag"); }
  lsTaktZeichnen();
}
function lsTaktZeichnen() {
  const txt = document.querySelector(".ls-amw-kopf .ls-takt-txt"), ring = document.querySelector(".ls-amw-kopf .ls-ring");
  if (txt) txt.textContent = lsTaktText();
  if (ring) lsRingStellen(ring);
}
function lsZeileVorn(z) {
  const L = zustand.lsAmw; if (!L || !L.liste?.isConnected) return;
  const art = zustand.amwArt || "herz";
  const ein = (liste) => { const i = liste.findIndex(y => (y.zeit || "") <= (z.zeit || "")); return i < 0 ? [...liste, z] : [...liste.slice(0, i), z, ...liste.slice(i)]; };
  if (!z.schritt) L.a.herzschlag = ein(L.a.herzschlag || []);                 /* A2385 (P1209 c): nach der angezeigten Zeit, nicht nach Ankunft */
  L.a.schritte = ein(L.a.schritte || []);
  if (z.schritt && art !== "schritte") return;
  L.liste.replaceChildren(...lsAmwListe(L.a, art, L.n));
}
setInterval(() => { if (zustand.lsTakt) lsTaktZeichnen(); }, 1000);
window.addEventListener("amw-strom", e => {
  const { art, daten } = e.detail || {};
  if (!daten) return;
  if (art === "aufsicht_start") { lsHerzSchlag(daten.zeit, daten.takt_s); lsRundeStart(); }
  else if (art === "aufsicht_ende") {
    lsRundeDurchlauf();                                                     /* A2385 Punkt 9 */
    const n = (daten.taten || {})[String(e.detail.pid)] || 0;
    lsZeileVorn({ zeit: daten.zeit, gruppe: "takt", art: "takt", w: { nr: daten.nr, n }, bezug: "", schritt: true });   /* Punkt 10: Takt-Zeile */
  } else if (art === "herzschlag" && daten.zeile) { lsRundeTat(daten.zeile.gruppe); lsZeileVorn(daten.zeile); }
});
/* A2373 (D2646 F6, Variante B): das Team in EINEM Rahmen neben der AMW – mit Fenster, ohne Fenster (SDK), belegte Plätze, laufende
   Arbeiter der AMW; je Zeile ein Fakten-Status (B2907) und der Bezug M › TH › A. Daten: d.agenten (/api/start), l.amw.team und
   sOk.plaetze – geholt über lsTeamDaten, damit A2154/A2156 später nur die Quelle tauschen. B2954: AMW und Team gleich hoch. */
const LS_TEAM_ZEILE = 58, LS_TEAM_KURZ = 58, LS_TEAM_KOPF = 52, LS_TEAM_GRUPPE = 26, LS_AMW_FEST = 226;   /* feste Höhen (px), siehe CSS */
function lsTeamDaten(d, l, s) {
  return { agenten: (d.agenten || []).filter(a => a.soll !== "aus" || a.zustand === "aktiv"), team: l?.amw?.team || { laeufe: [], kurz: [], pakete: {} },
           plaetze: s?.plaetze || [], halt: (d.halt || []).length > 0, wartend: d.rechner?.eigene_wartend || [] };
}
function lsTeamStatus(a, x) {
  const T = x.team, P = T.pakete || {}, min = z => Math.max(0, Math.round((Date.now() - Date.parse(z)) / 60000));
  const wartet = a.wartet_auf || [], wartetText = wartet.length ? t("lst_wartet_auf", { x: wartet.map(w => w === "Entwickler" ? t("lst_dich") : w).join(", ") }) : null;
  if (a.zustand !== "aktiv") return a.arbeitsweise === "chat" || a.chat ? { s: t("lt_s_chat"), f: "", neben: wartetText }   /* A2385: im Chat – keine Sitzung erwartet */
    : a.soll === "an" ? { s: t("beendet_soll"), f: "b", neben: wartetText }   /* A2006: auf wen er wartet, auch ohne Sitzung */
    : { s: t("lt_s_aus"), f: "", neben: wartetText };
  if (x.halt) return { s: t("lt_s_pausiert"), f: "b" };
  if (a.in_arbeit && !a.aktiv_arbeitet && a.aktiv_seit && min(a.aktiv_seit) >= (T.ruhe_min || 15)) return { s: t("lt_s_still", { x: lsDauer(min(a.aktiv_seit)) }), f: "b" };
  const m = (a.taetigkeit || "").match(/^L(\d+)\b/), lf = m ? (T.laeufe || []).find(y => y.id === +m[1])
    : (T.laeufe || []).find(y => y.agent === a.kennung && y.status === "laeuft" && !y.gesamt) || null;   /* A2374: sein laufender Lauf (früher „Lauf im Hintergrund“) */
  const paket = lf?.aufgabe ? `A${lf.aufgabe}` : a.gerade_aufgabe && !a.gerade_geparkt ? `A${a.gerade_aufgabe}` : null;   /* A2385: geparkt ist keine Arbeit */
  const woran = ((a.gerade && !a.gerade_veraltet ? a.gerade : null)                  /* A2381: „arbeitet“ nur mit Woran – was er selbst sagt, */
    || (a.taetigkeit && !/^L\d+\b/.test(a.taetigkeit) ? a.taetigkeit : null) || "").slice(0, 48) || null;   /* sonst seine Tätigkeit */
  if (lf && lf.gesamt) return a.ereignis === "arbeitet" && woran ? { s: woran, f: "g" } : { s: t("lt_s_frei"), f: "" };   /* den Gesamtlauf führt die AMW (A2362) */
  if (lf && lf.status === "angemeldet") {
    const w = x.wartend.find(y => y.id === lf.id);
    return { s: t("lt_s_wartet_lauf", { l: lf.id }), f: "b", paket, neben: w?.platz ? t("lt_platz_von", { n: w.platz, m: x.wartend.length }) : null };
  }
  if (lf) return { s: t("lt_s_lauf", { l: lf.id }), f: "g", paket };
  if (paket && a.gerade_gebaut) return { s: t("lst_gebaut_" + a.gerade_gebaut), f: "", paket };   /* A2168; A2385 (P1214): nur mit eigenem Paket */
  if (paket && P[paket]?.buendel) return { s: t("lt_s_buendel"), f: "", paket };
  if (paket && P[paket]?.status === "wartet" && P[paket].worauf?.length)      /* A2385 (P1209 e): wartet auf Lauf, Paket, Prüfung – Arbeit, nicht „frei“ */
    return { s: t("lst_wartet_auf", { x: P[paket].worauf.map(w => w.split(":").pop()).join(", ") }), f: "", paket };
  if (!paket && wartetText) return { s: wartetText, f: "b" };
  const woranPaket = (woran || "").match(/^A(\d+)\b/), wp = woranPaket && P["A" + woranPaket[1]] ? "A" + woranPaket[1] : null;   /* A2385 (P1214): nennt er ein Paket, dann mit Bezug */
  if (a.ereignis === "arbeitet" || a.aktiv_arbeitet) return paket ? { s: t("lt_s_baut", { a: paket }), f: "g", paket } : woran ? { s: woran, f: "g", paket: wp } : { s: t("lt_s_frei"), f: "" };
  if (paket && P[paket]?.status === "laeuft") return { s: t("lt_s_frei_offen", { a: paket }), f: "", paket };
  if (a.arbeitsweise === "chat") return { s: t("lt_s_chat"), f: "" };
  return { s: t("lt_s_frei"), f: "", paket: P[paket] ? paket : null };          /* A2381: ein geparktes Paket ist kein Bezug */
}
function lsTeamZeilen(x) {
  const P = x.team.pakete || {}, kurzSatz = (s, n = 60) => !s ? "" : s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s;
  const zeile = (k, name, st, bz, neben, kl, klick) => el(klick ? "button" : "div", { type: klick ? "button" : null, class: "ls-ag" + (klick ? " ls-agent" : "") + (kl ? " " + kl : ""),
      "data-k": klick ? k : null, "data-platz": klick ? null : k,
      onclick: klick || null },
    el("span", { class: "p " + (st.f || "") }), el("b", {}, name), el("span", { class: "st" + (st.f === "b" ? " b" : "") }, st.s),
    el("span", { class: "bz", title: bz || "" }, bz || " "), el("span", { class: "neben", title: neben || "" }, neben || " "));
  /* A2381 (Punkt 3, Mockup v5): Name | Fakten-Status, darunter Bezug | Gedächtnis – keine Rollentexte, kein Satz zum Paket */
  const ag = a => { const st = lsTeamStatus(a, x), p = st.paket ? P[st.paket] : null;
    const neben = [st.neben, a.zustand === "aktiv" && a.kontext_prozent != null ? t("lt_gedaechtnis", { n: Math.round(a.kontext_prozent) }) : null].filter(Boolean).join(" · ");
    return zeile(a.kennung, a.kennung, st, p ? p.bezug || st.paket : st.paket, neben, "", () => agentDialog(a.kennung)); };
  const sdk = a => /SDK/.test(a.kennung) || a.arbeitsweise === "sdk";
  const gruppen = [];
  const mit = x.agenten.filter(a => !sdk(a)), ohne = x.agenten.filter(sdk);
  gruppen.push([t("lt_mit_fenster"), mit.map(ag)]);
  /* A2385 (Mockup): Platz 1, Platz 2 … einzeln – frei (oder gesperrt mit Grund) bzw. das Paket mit Bezug */
  const ohneZeilen = [...ohne.map(ag), ...[...x.plaetze].sort((p, q) => p.nr - q.nr).map(p => p.belegt
    ? zeile("platz" + p.nr, t("lt_platz", { n: p.nr }), { s: t("lt_s_baut", { a: p.nummer }), f: "g" }, P[p.nummer]?.bezug || p.nummer, "")
    : zeile("platz" + p.nr, t("lt_platz", { n: p.nr }), p.grund ? { s: p.frei_ab_utc ? t("lt_s_gesperrt_bis", { x: lsUhr(p.frei_ab_utc) }) : t("lt_s_gesperrt"), f: "b" }
      : { s: t("lt_s_frei"), f: "" }, "", p.grund ? t("lt_grund_" + (p.art || p.grund)) : ""))];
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
/* A2374 (D2646 F6, B2954): Pakete – „Als Nächstes“ und „Heute fertig“ (ohne „In Arbeit“: das steht im Team). Je Paket der Satz für den
   Menschen (hinweis), fehlt er: der Titel gekürzt mit Lücken-Marke; rechts der Zustand als Wert. Daten: l.als_naechstes, l.zuletzt, l.amw. */
function lsPaketZustand(p, a) {
  const nr = +String(p.nummer).slice(1), T = a?.team || {}, lf = (T.laeufe || []).find(x => x.aufgabe === nr && !x.gesamt);
  const imTest = a?.offen && (a.kette || []).some(s => s.schritt === "zusammengesetzt" && (s.aufgaben || []).includes(nr));
  if (imTest) return t("lp_im_gesamttest");
  if (lf) return t(lf.status === "laeuft" ? "lp_lauf" : "lp_wartet_lauf", { l: lf.id });
  if (p.wartet_mensch) return t("lp_wartet_dich");
  if (p.gesperrt) return p.gesperrt.bis ? t("lp_gesperrt_bis", { n: p.gesperrt.regel, x: lsUhr(p.gesperrt.bis) }) : t("lp_gesperrt", { n: p.gesperrt.regel });   /* A2217: Wächter */
  if (p.wartet_grund) return t("lst_wartet_auf", { x: p.wartet_grund });
  return p.wer ? t("lp_bei", { x: p.wer }) : t("lp_naechster");
}
function lsPaketSatz(nummer, titel, a, n) {
  const satz = a?.saetze?.[nummer];
  if (satz) return [satz.length > n ? satz.slice(0, n - 1).trimEnd() + "…" : satz];
  const k = (titel || nummer).length > 48 ? (titel || nummer).slice(0, 47).trimEnd() + "…" : (titel || nummer);
  return [k, " ", el("span", { class: "ls-luecke-marke", title: t("lp_luecke") }, "◌")];
}
function lsPakete(l) {
  if (!l) return el("section", { class: "karte ls-pakete platz" });
  const a = l.amw, heute = new Date().toDateString();
  const naechst = (l.als_naechstes || []).flatMap(g => g.pakete).slice(0, 5).map(p => el("div", { class: "ls-pk", "data-nr": p.nummer },
    el("div", {}, ...lsPaketSatz(p.nummer, p.titel, a, 90), " ", el("span", { class: "ref" }, p.nummer)), el("span", { class: "r" }, lsPaketZustand(p, a))));
  const fertig = (l.zuletzt || []).filter(z => ["paket", "version"].includes(z.art) && new Date(z.zeit_utc).toDateString() === heute);
  return el("section", { class: "karte ls-pakete" }, el("span", { class: "ls-lbl" }, t("lp_titel")),
    el("div", { class: "ls-grp" }, t("lp_naechstes")), naechst.length ? naechst : el("div", { class: "sehrleise" }, t("lp_nichts")),
    el("div", { class: "ls-grp" }, t("lp_heute", { n: fertig.length })),
    el("ul", { class: "ls-heute" }, ...fertig.map(z => el("li", {}, z.art === "version" ? t("lp_version", { v: z.nummer })      /* A2381: je Zeile Satz + A-Nr. */
      : [...lsPaketSatz(z.nummer, z.titel, a, 90), " ", el("span", { class: "ref" }, z.nummer)]))));
}
/* A2190 (TH164 „Rückmeldung je Agent, bis alle stehen“, Marcel W2499): bei einer Pause je Agent, Headless-Paket und Lauf, wo er steht –
   oben im Pause-Kopf und auf der Agenten-Kachel; bis alle stehen, dann ein Satz. Daten nur aus /api/pause (pause.zustand). */
function lsPauseText(a) {
  return a.noch?.length ? t("lst_beendet_noch", { x: a.noch.map(n => refZeigen(n.ref)).join(", ") }) : a.zustand === "pausiert" ? t("lst_steht") : t("lst_haelt_an");
}
function lsPause(p) {
  if (!p?.an) return null;
  if (p.alle_stehen) return el("section", { class: "ls-block ls-pause", "data-alle": "1" }, el("b", {}, el("span", { class: "punkt" }), t("lst_alle_stehen")));
  const genannt = new Set(p.agenten.flatMap(a => (a.noch || []).map(n => n.ref)));
  const zeilen = [...p.agenten.filter(a => a.zustand !== "pausiert").map(a => [a.kennung, lsPauseText(a), (a.noch || []).map(n => n.titel).filter(Boolean).join(" · ")]),
    ...p.pakete.filter(x => !genannt.has(`A${x.aid}`)).map(x => [kennung("A", x.aid), t("lst_beendet_noch", { x: t("lst_headless_paket") }), x.titel]),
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
/* Summe ohne einen einzigen Posten (n = 0) heißt: nichts verbraucht – 0 $, kein „–“; ein „–“ nur, wenn Posten den Betrag nicht kennen */
const lsDollar = s => s.usd != null ? dollar(s.usd) : s.n === 0 ? dollar(0) : "–";
const LS_SYS_TEILE = ["status", "sync", "version", "protokoll", "warten", "plaetze", "abschluss", "konzept", "kosten"];
function lsSystemLuecke(fehlt) {
  const namen = fehlt.includes("alles") ? t("lst_sys_alles") : fehlt.filter(f => LS_SYS_TEILE.includes(f)).map(f => t("lst_sys_" + f)).join(", ");
  return el("p", { class: "ls-luecke leise" }, t("lst_sys_fehlt", { x: namen }));
}
/* Bänder (Halt, Dienst, Bildschirm, nächster Test, nicht angemeldet, Achtung): nur bei Anlass – wie bisher, aus startBaender */
async function sichtLeitstand(d, m) {
  /* TH179 Endzustand (Mockup D2646 F6, F5430 A): Kopf · Warnungen · Für dich · Zahlen · AMW | Team · Pakete – feste Plätze, beim Nachladen
     springt nichts (A2217). Die früheren Blöcke (Ressourcen, Systemkacheln, Ablauf, Protokoll, Warten, Plätze, Lead-Aufgaben, Zeitplan,
     Entscheidungen) stehen als Wert in den Warnungen, sobald gestört, oder anderswo (Steuerung, Projektweg, Betrieb, Maschinenraum). */
  const pz = el("div"), luecke = el("div");
  const warn = el("div", { class: "ls-warn-platz" }, lsWarnungen(d, null) || ""), zahlen = el("div", { class: "ls-zahlen-platz" }, lsZahlen(d, null, null));
  const amw = el("div", { class: "ls-amw-platz" }, lsAmw(d, null, null));            /* A2372: AMW-Karte neben dem Team */
  const team = el("div", { class: "ls-team-platz" }, lsTeam(null));                    /* A2373: das Team in einem Rahmen */
  const pakete = el("div", { class: "ls-pakete-platz" }, lsPakete(null));            /* A2374: Als Nächstes · Heute fertig */
  m.append(pz, warn, lsFuerZeile(d), zahlen, el("div", { class: "ls-amw-reihe" }, amw, team), pakete, luecke);
  const sysHolen = lsSystemDaten().catch(e => ({ fehler: e.message || String(e) }));   /* gleichzeitig mit /api/leitstand */
  let pause = null;                                  /* A2373: das Team kommt später – die Pause dann auch dort eintragen */
  if ((d.halt || []).length) holen("/api/pause").then(p => { if (zustand.sicht !== "start") return; pause = p; pz.replaceChildren(...[lsPause(p)].filter(Boolean)); lsPauseKacheln(p); })
    .catch(() => {});                                /* A2190: nur bei Halt fragen – ohne Pause ändert sich nichts */
  let l = null;
  try { l = await lsDaten(d); } catch (e) { luecke.replaceChildren(el("p", { class: "leise" }, t("fehler", { x: e.message || e }))); return; }
  if (zustand.sicht !== "start") return;
  const s = await sysHolen;
  if (zustand.sicht !== "start") return;
  const sOk = s && !s.fehler ? s : null, fehlt = sOk ? sOk.fehlt || [] : ["alles"];
  document.querySelector(".ls-wort-platz")?.replaceChildren(...[lsWort(d, sOk?.status)].filter(Boolean));
  warn.replaceChildren(...[lsWarnungen(d, sOk)].filter(Boolean));
  luecke.replaceChildren(...(fehlt.length ? [lsSystemLuecke(fehlt)] : []));
  zahlen.replaceChildren(lsZahlen(d, l, sOk));
  const tx = lsTeamDaten(d, l, sOk), th = lsTeamHoehe(lsTeamZeilen(tx));
  amw.replaceChildren(lsAmw(d, l.amw, sOk?.status, th));
  team.replaceChildren(lsTeam(tx, th));
  if (pause) lsPauseKacheln(pause);
  pakete.replaceChildren(lsPakete(l));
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
var lsTausch = null;                                     /* der laufende stille Neubau – ein Wechsel der Seite bricht ihn ab;
   var: abrufen() fragt ihn schon beim ersten Abruf der Projektliste, vor dieser Zeile (A2385, L5304) */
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
