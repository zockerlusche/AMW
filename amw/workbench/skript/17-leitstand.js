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
   nicht normal läuft (Pause, Wartung, Wochenlimit, Halt; A2430: kein „aus“ – der Schalter sperrt nichts) – im Normalbetrieb steht dort nichts (B2953: keine Erklärprosa). */
const LS_WORT = { pause: "lst_w_pause", wartung: "lst_w_wartung", limit: "lst_w_limit" };
function lsWort(d, s) {
  const k = (d.halt || []).length ? "lst_w_halt" : LS_WORT[s?.zustand];
  return k ? el("span", { class: "ls-wort", "data-zustand": s?.zustand || "halt" }, t(k)) : null;
}
function lsKopf(d) {
  return el("div", { class: "ls-kopf" }, el("span", { class: "ls-wort-platz" }),
    el("div", { class: "ls-knoepfe" },                                       /* A2433 Punkt 4: Pausieren und Bildschirm stehen in der Kopfleiste */
      el("button", { type: "button", class: "ls-not", "data-eg": "halt", onclick: () => haltDialog() }, t("lst_k_notbremse"))));
}
/* Warnungen als Werte statt Sätze („C: 39 GB frei (8,4 %)“); keine Warnung = kein Kasten */
const lsProzent = x => Number(x).toLocaleString(gebiet(), { maximumFractionDigits: 1 });
/* A2677 (TH179 F5 LEITSTAND Punkt 2): eine Zeile mit der Zahl wie am Menüpunkt (fragen_anzahl) und „Öffnen ›“ zu „Für dich“ – bei 0 nichts */
function lsFuerZeile(d) {
  const n = d.fragen_anzahl || 0;
  if (!n) return null;
  return el("section", { class: "karte ls-fuer-zeile" }, el("span", { class: "ls-lbl" }, t("uk_fuer_dich"), el("b", {}, String(n))),
    el("a", { class: "verweis", onclick: () => zeige("fuerdich") }, t("lst_fd_oeffnen")));
}
function lsWarnungen(d, s) {
  const w = [];
  for (const x of (d.rechner || {}).platte || []) w.push(t("lst_w_platte", { x: x.laufwerk, n: zahlKurz(x.frei_gb), p: lsProzent(x.frei_prozent) }));
  for (const a of d.agenten || []) {
    if (a.zustand === "aktiv" && (a.kontext_prozent || 0) >= 90) w.push(t("lst_w_gedaechtnis", { x: a.kennung, n: Math.round(a.kontext_prozent) }));
    if (a.zustand === "aktiv" && a.still_lang && a.in_arbeit) w.push({ text: `${a.kennung} ${aktivText(a)}`, an: a.kennung });
    else if (a.zustand === "aktiv" && a.hook_fehlt && a.in_arbeit) w.push({ text: `${a.kennung} ${t("lst_hook_fehlt")}`, an: a.kennung });   /* A2658 */
  }
  for (const g of (s?.warten?.gruende || []).filter(g => g.art === "fehlserie")) w.push(t("lst_w_fehlserie", { x: g.bis ? zeit(g.bis) : "–" }));
  for (const g of (s?.warten?.gruende || []).filter(g => g.art === "lead_entscheid")) w.push(t("lst_w_lead", { a: "A" + g.aid, x: zeit(g.seit) }));   /* A2671 */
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
    : x.art === "frage" ? { text: x.text, frage: x.frage }                       /* A2532: Entscheidung des Menschen → „Für dich“ */
    : { text: x.text, an: x.an });
  if (!w.length) return null;
  const bekannt = k => !!k && (d.agenten || []).some(a => a.kennung === k);
  const verweis = (text, an, title) => bekannt(an) ? el("a", { class: "verweis", title: title || null, onclick: () => agentDialog(an) }, text)
    : el("span", { title: title || null }, text);
  const werte = w.map(x => typeof x === "string" ? el("span", { class: "ls-w" }, x)
    : x.namen ? el("span", { class: "ls-w", title: x.title }, x.text, " (", ...x.namen.flatMap((n, i) => [i ? ", " : "", verweis(n.k, n.an, n.title)]), ")")
    : x.frage ? el("span", { class: "ls-w" }, el("a", { class: "verweis", "data-frage": x.frage, onclick: () => zeige("fuerdich") }, x.text))
    : el("span", { class: "ls-w" }, verweis(x.text, x.an, x.title)));
  return el("section", { class: "karte ls-warnungen" }, el("span", { class: "ls-lbl" }, t("lst_warnungen"), el("b", {}, String(w.length))),
    el("div", { class: "ls-w-zeile" }, ...werte.flatMap((e, i) => [i ? el("span", { class: "ls-w-trenner" }, " · ") : "", e])));
}
/* Zahlen-Zeile mit 5 Werten (W2547): Fortschritt · fertig etwa · Versionen heute · Woche (reicht bis / Reset) · Kosten heute (Woche) */
function lsZahlen(d, l, s) {
  if (!l) return el("section", { class: "karte ls-zahlen platz" }, [0, 1, 2, 3, 4, 5].map(() => el("div", {}, el("b", {}, "…"), el("span", {}, " "))));
  const f = l.fortschritt || {}, e = d.eck || {}, k = s?.kosten ? (s.kosten.projekt || s.kosten.gesamt) : null;
  const versionen = l.heute?.versionen ?? 0;                                   /* A2522: vom Server, ohne Grenze, mit Versions-Tags von heute */
  const tag = x => x ? new Date(x).toLocaleString(gebiet(), { weekday: "short", day: "numeric", month: "numeric" }) : null;
  const wert = (b, u) => el("div", {}, el("b", {}, b), el("span", {}, u || " "));
  return el("section", { class: "karte ls-zahlen" },
    wert(f.gesamt ? `${f.prozent} %` : "–", f.gesamt ? t("lst_von_paketen", { f: f.fertig, g: f.gesamt }) : null),
    wert(f.p50 ? datumKurz(f.p50) : "–", f.p85 ? t("lst_z_spaetestens", { x: datumKurz(f.p85) }) : t("lst_z_fertig")),
    wert(t(versionen === 1 ? "lst_z_version1" : "lst_z_versionen", { n: versionen }), t("lst_z_heute")),
    wert(e.wert == null ? "–" : t("lst_z_woche", { n: Math.round(e.wert) }),           /* P1173: „reicht bis“ nur, wenn es vor dem Reset leer wird */
      [e.leer_utc && !(e.reset_utc && e.leer_utc > e.reset_utc) ? t("lst_z_reicht", { x: tag(e.leer_utc) }) : null,
        e.reset_utc ? t("lst_z_reset", { x: tag(e.reset_utc) }) : null].filter(Boolean).join(" · ")),
    wert(k ? t("lst_z_kosten_heute", { x: lsDollar(k.heute) }) : "–", k ? t("lst_z_kosten_woche", { x: lsDollar(k.woche) }) : null),
    lsPlanerWert(l.amw?.team));
}
/* A2678 (TH179 F5 Punkt 5): Planer-Kosten heute/Tagesgrenze als Schlagzahl – „3,20 / 5 $ heute“, an der Grenze rot, ein Klick öffnet die
   Frage unter „Für dich“ (A2532); die Gegenleser von heute daneben. Im Team stehen keine Kostenzeilen mehr (jede Sache an einem Ort). */
function lsPlanerWert(team) {
  const pl = team?.planer, gl = team?.gegenleser;
  const b = !pl ? "–" : pl.grenze == null ? t("lst_z_planer_usd", { a: lsUsd(pl.heute_usd, 2) })   /* kurz: am Handy passt es in die Spalte */
    : t("lst_z_planer_wert", { a: lsUsd(pl.heute_usd, 2), b: lsUsd(pl.grenze, 0) });
  const unter = gl ? t("lst_z_planer_gegen", { x: lsUsd(gl, 2) }) : t("lst_z_planer");
  const weg = pl && pl.erreicht && pl.frage;
  return el("div", { class: "ls-z-planer" + (weg ? " klickbar" : ""), "data-k": "planer", title: pl && pl.erreicht ? t("lt_planer_grenze") : null,
    onclick: weg ? () => zeige("fuerdich") : null }, el("b", { class: pl && pl.erreicht ? "r" : null }, b), el("span", {}, unter));
}
/* A2372 (D2646 F6, W2546): die AMW-Karte – Ziel, Kette Start › Bündeln › Test › Freigabe › Live, Takt-Zeile, Herzschlag (Fakten mit
   Bezug M › TH › A, feste Höhe), Entscheidungen · Schritte, Maschinenraum. Daten: l.amw aus /api/leitstand (leitstand_amw.karte).
   A2389 (B2967 Punkt 2/5): jede Zeile ist ein Fakt in Stichwörtern („Bündel angestoßen · 5 bereit (ab 4)“) – kein „ich“, keine Sätze. */
const LS_AMW_ZEILEN = () => (matchMedia("(max-width: 760px)").matches ? 5 : 8);
function lsAnlass(w) {                                                      /* A2389: Anlass eines Anstoßes aus Werten, in der Sprache der Seite */
  if (w.wer) return t(w.wer === "du" ? "amw_gr_du" : "amw_gr_lead");
  return [w.bereit != null ? t("amw_gr_anzahl", { n: w.bereit, ab: w.ab }) : null, w.h != null ? t("amw_gr_zeit", { x: lsProzent(w.h) }) : null,
    w.leerlauf ? t("amw_gr_leerlauf") : null, w.blockiert ? t("amw_gr_blockiert", { x: w.blockiert }) : null].filter(Boolean).join(" · ");
}
function lsAmwSatz(z) {
  const w = { ...(z.w || {}) };
  if (w.bis) w.bis = lsUhr(w.bis);
  if (z.art === "runde_zehn" || z.art === "faden") w.was = t("amw_was_" + w.was);      /* A2381: Stichwort aus der Art */
  if (z.art === "angestossen") { const g = lsAnlass(w); return g ? t("amw_s_angestossen", { grund: g }) : t("amw_s_angestossen0"); }
  const k = ["weckruf", "gegengelesen"].includes(z.art) && w.n === 1 ? z.art + "1" : ["gesamtlauf_rot", "lauf_rot"].includes(z.art) && w.module ? z.art + "_m"
    : ["freigabe", "geteilt"].includes(z.art) && !w.v ? z.art + "0" : z.art;
  return t("amw_s_" + k, w);
}
const lsUhrSek = iso => new Date(iso).toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit", second: "2-digit" });   /* A2381: Schritte mit Sekunden */
/* A2389 (Punkt 10, Marcel 21:02): je Glied ✓ fertig (grün), ✗ rot, der aktuelle Schritt blinkt (Punkt vor dem Wort, 1 s an/aus, der Rahmen
   glimmt). Nur das aktuelle Bündel und sein aktueller Versuch: läuft ein Teil-Lauf, steht er beim Teilen, nicht beim Test; „Versuch n“
   zählt die Gesamtläufe dieser Version (a.versuche), die früheren stehen im Tooltip. Ausgeliefert oder abgebrochen bleibt stehen, bis
   die nächste Bündel-Runde wartet („Start 2/4“, dahinter leere Glieder). */
function lsWann(w) {
  return w.wann === "live" ? " · " + t("amw_k_wann_live") : "";     /* A2467 (B3010 Punkt 1): grün geht in der nächsten Runde live */
}
/* A2456 (A2433 Punkt 5/6): das Glied „Start“ beim Sammeln – wie viele, wie viele fehlen, wann; der Tooltip nennt welche und bis wann */
function lsSammelt(w) {
  const k = w.bereit || 0, f = (w.fehlen || []).length;
  return t(k === 1 ? "amw_k_sammelt_1" : k ? "amw_k_sammelt" : "amw_k_sammelt_0", { k }) + (f ? " · " + t("amw_k_fehlen", { n: f }) : "") + lsWann(w);
}
function lsSammeltTip(w) {
  const A = x => "A" + x;
  return [(w.pakete || []).map(x => "✓ " + A(x)).join(" ") || null,
    (w.fehlen || []).length ? t("amw_tip_fehlen", { x: w.fehlen.map(A).join(", ") }) : null].filter(Boolean).join(" · ");
}

function lsAmwKette(a) {
  const alle = a.kette || [], letzt = alle[alle.length - 1], w = a.wartet;
  const neuerWartet = !!w && (!letzt || (w.zeit || "") > (letzt.zeit || ""));
  const zeigen = a.offen || (!!letzt && ["abgebrochen", "ausgeliefert"].includes(letzt.schritt) && !neuerWartet);
  const K = zeigen ? alle : [], hat = s => K.find(x => x.schritt === s), abbruch = !!hat("abgebrochen");
  const V = a.versuche || [], tl = a.test || {}, laeuft = !!tl.lauf && !abbruch;
  const frueher = laeuft ? V.filter(v => !v.laeuft) : V.slice(0, -1);       /* der aktuelle Versuch steht im Glied, die früheren im Tooltip */
  const versuchTip = frueher.map(v => t(v.rc === 0 ? "amw_tip_gruen" : "amw_tip_rot", { l: v.lauf })).join(" · ");
  const lauftext = (wort, wortP) => (tl.gesamt ? t(wortP, { p: Math.round(100 * tl.n / tl.gesamt) }) : t(wort)) + (V.length > 1 ? " · " + t("amw_k_versuch", { n: V.length }) : "");
  const lauftip = () => [`L${tl.lauf} · ${lsUhr(tl.start_utc)}`, tl.gesamt ? t("amw_tip_module", { n: tl.n, g: tl.gesamt }) : null,
    tl.ueblich_min ? t("amw_tip_ueblich", { x: lsDauer(tl.ueblich_min) }) : null, versuchTip || null].filter(Boolean).join(" · ");
  const anstoss = hat("angestossen"), zus = hat("zusammengesetzt"), teil = hat("teil"), geteilt = hat("geteilt");
  const fixA = anstoss?.art === "fix" ? (anstoss.fix || []).map(x => "A" + x).join(", ") : "";
  const gl = K.filter(x => x.schritt === "gesamtlauf" && !x.neu_eingereiht).pop();     /* A2385 (P1209 b): neu eingereiht ist kein Ergebnis */
  const glieder = [
    /* A2456: sammeln (wie viele, wann) – ein Fix mit OK des Menschen nennt sein Paket */
    ["start", anstoss ? "fertig" : "", anstoss ? (fixA ? t("amw_k_fix", { a: fixA }) + (zus ? "" : " · " + t("amw_k_startet")) : t("amw_k_start"))
      : w && !zeigen ? lsSammelt(w) : t("amw_k_start"),
      anstoss ? lsUhr(anstoss.zeit) : w && !zeigen ? lsSammeltTip(w) : ""],
    ["buendeln", zus ? "fertig" : "", zus ? t((zus.aufgaben || []).length === 1 ? "amw_k_buendeln_1" : "amw_k_buendeln_n", { n: (zus.aufgaben || []).length }) : t("amw_k_buendeln"),
      zus ? `${zus.version}: ${(zus.aufgaben || []).map(x => "A" + x).join(", ")}` : ""],
    ["test", gl ? (gl.rc === 0 ? "fertig" : "rot") : "", gl ? t("amw_k_test") : zus && laeuft && !teil ? lauftext("amw_k_test", "amw_k_test_p") : t("amw_k_test"),
      gl ? [`L${gl.lauf} · ${lsUhr(gl.zeit)}`, versuchTip].filter(Boolean).join(" · ") : zus && laeuft && !teil ? lauftip() : ""],
    ...(teil || geteilt ? [["teilen", geteilt ? ((geteilt.frei || []).length ? "fertig" : "rot") : "", !geteilt && laeuft ? lauftext("amw_k_teilen", "amw_k_teilen_p") : t("amw_k_teilen"),
      !geteilt && laeuft ? lauftip() : ""]] : []),
    ["freigabe", hat("freigabe") ? "fertig" : "", t("amw_k_freigabe"), ""],
    ["live", hat("ausgeliefert") ? "fertig" : "", hat("ausgeliefert") ? t("amw_k_live_um", { x: lsUhr(hat("ausgeliefert").zeit) }) : t("amw_k_live"), ""]];
  /* der erste offene Schritt nach dem letzten erledigten: blinkt im laufenden Ablauf, ist rot nach einem Abbruch; wartet: der Start */
  const i = glieder.findIndex(x => !x[1]), roh = glieder.some(x => x[1] === "rot");
  const erledigt = x => x[1] === "fertig" || (x[0] === "test" && x[1] === "rot" && !!(teil || geteilt));   /* rot + Teilen: weiter beim Teilen */
  if (i >= 0 && (zeigen || (w && i === 0)) && glieder.slice(0, i).every(erledigt)) glieder[i][1] = abbruch ? (roh ? "" : "rot") : zeigen ? "jetzt" : "sammelt";   /* A2456: blinkt nur bei Arbeit */
  const g = ([k, f, text, tip]) => el("span", { class: "ls-glied " + f, title: tip || "", "data-glied": k }, (f === "fertig" ? "✓ " : f === "rot" ? "✗ " : "") + text);
  const pf = () => el("span", { class: "ls-pfeil" }, "›");
  return el("div", { class: "ls-kette" }, ...glieder.flatMap((x, n) => n ? [pf(), g(x)] : [g(x)]));
}
/* A2385 (W2563): läuft ein Gesamtlauf, fragt die Seite alle 10 s nur /api/testlauf und tauscht die Kette (kein Neubau, keine
   Ladeanzeige); A2389: bei offenem Maschinenraum alle 3 s, dort mit den Testzeilen des Laufs (Punkt 9) */
function lsTestZeigen(tl) {
  const L = zustand.lsAmw; if (!L?.a) return;
  L.a.test = tl || {};
  for (const alt of document.querySelectorAll(".ls-amw .ls-kette")) { const neu = lsAmwKette(L.a); if (!alt.isEqualNode(neu)) alt.replaceWith(neu); }
  lsTaktZeichnen();
  const mr = document.querySelector("#ls-fenster .ls-mr-test");
  if (mr) mr.replaceWith(lsMrTest(L.a.test));
}
let lsTestUm = 0;
setInterval(async () => {
  if (API || document.hidden || zustand.sicht !== "start" || !zustand.lsAmw?.a?.test?.lauf) return;
  if (Date.now() - lsTestUm < (document.querySelector("#ls-fenster .ls-mr-test") ? 3000 : 10000)) return;
  lsTestUm = Date.now();
  try { const r = await lesenMitWiederholung(ziel("/api/testlauf")); if (r.ok) lsTestZeigen(await r.json()); } catch (e) { /* der nächste Takt zeichnet ohnehin */ }
}, 1000);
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
    lsTaktZeile(a),
    el("div", { class: "ls-live-kopf" }, el("span", { class: "ls-lbl" }, t("amw_herzschlag")),
      el("span", { class: "ls-schalter" }, knopf("herz", t("amw_entscheidungen")), knopf("schritte", t("amw_schritte")))),
    liste,
    el("div", { class: "ls-amw-unter" }, el("button", { type: "button", class: "ls-maschinenraum", onclick: () => lsMaschinenraum(a) }, t("amw_maschinenraum"))));
}
/* A2389 (B2967 Punkt 1, 9, 11; ersetzt die Runden-Leiste aus A2385): EINE Takt-Zeile – Uhrzeit · die Taten dieses Takts als eckige
   Chips (Stichwort, der ganze Fakt im Tooltip). Bei aufsicht_ende baut sie sich von links nach rechts auf: ein Chip je Sekunde, bei
   vielen auf 25 s verteilt, mindestens 0,8 s; die volle Zeile rutscht nach links (links weich ausgeblendet) und steht bis zum nächsten
   Takt, der leer neu beginnt. Kein Zähler, feste Höhe, kein Umbruch, Hover zeigt alle. Ohne Tat: der laufende Gesamtlauf („L5352 ·
   Test 62 % · 210/339“), sonst „–“ und die letzte Tat mit Uhrzeit. Läuft mit Timern, nicht mit CSS-Animation – auch bei
   prefers-reduced-motion (Punkt 11: Marcel hat die Windows-Animationen aus). Die Takt-Zeile bleibt über den stillen Neubau
   (zustand.lsTaktZeile); in die Schritte-Liste kommt kein Takt (Punkt 8: dort nur, was auch /api/leitstand liefert). */
const LS_TAKT = { schritt: 1000, gesamt: 25000, min: 800 };
const lsTaktAbstand = n => n > 0 ? Math.max(LS_TAKT.min, Math.min(LS_TAKT.schritt, LS_TAKT.gesamt / n)) : 0;
/* A2433 Punkt 1 (B2989/B2990, D2914): je Aufsichtsrunde mit Tat EIN Chip mit dem kurzen Namen der Runde – aus der Art der Zeile
   (amw_rn_<art>, DE/EN), nicht aus dem Satz; Einzahl-/Varianten-Endungen zählen zur selben Runde, unbekannte Art: „Tat“. Kein Text, kein
   Zähler. Die Chips kommen 1/s (bei vielen auf ≤ 25 s verteilt) rechts dazu, ist die Zeile voll, rutscht alles nach links hinaus; sie
   BLEIBEN STEHEN, bis ein Takt mit Tat neue bringt. Tooltip: alle Namen, je Chip der ganze Satz. */
const LS_RUNDE_VARIANTE = /(_m|0|1|_raus|_bis|_lead|_push|_E\d+)$/;         /* entscheidung_E5 … ist die Runde „Entscheidung“ */
function lsRunde(z) {
  const k = "amw_rn_" + String(z?.art || "").replace(LS_RUNDE_VARIANTE, "");
  return (TEXTE[sprache][k] ?? TEXTE.de[k]) != null ? t(k) : t("amw_rn_sonst");
}
function lsTaktTest(a) {                                                    /* Kopf des laufenden Testlaufs im Maschinenraum */
  const tl = a?.test || {};
  return tl.lauf ? t(tl.gesamt ? "amw_takt_test_p" : "amw_takt_test", { l: tl.lauf, p: tl.gesamt ? Math.round(100 * tl.n / tl.gesamt) : 0, n: tl.n, g: tl.gesamt }) : "";
}
function lsTaktRunden(zeilen) {                                             /* je Runde ein Chip, in der Reihenfolge ihrer ersten Tat */
  const m = new Map();
  for (const z of zeilen) { const r = lsRunde(z); if (!m.has(r)) m.set(r, []); m.get(r).push(z); }
  return [...m];
}
function lsTaktFuellen(box, a) {
  const T = zustand.lsTaktZeile, runden = T ? lsTaktRunden(T.zeilen.slice(0, T.gezeigt)) : [];
  box.title = runden.map(([r]) => r).join(", ");
  const zeit = el("span", { class: "zeit" }, T ? lsUhrSek(T.zeit) : "");
  if (!runden.length) {                                                      /* A2389 (Punkt 9): ohne Chip steht dort der laufende Test */
    const test = lsTaktTest(a);
    box.replaceChildren(zeit, ...(test ? [el("span", { class: "leise ls-takt-test" }, test)] : []));
    return;
  }
  const band = el("div", { class: "ls-takt-band" }, ...runden.map(([r, zs]) => el("span", { class: "ls-chip", title: zs.map(lsAmwSatz).join("\n") }, r)));
  const chips = el("div", { class: "ls-takt-chips" }, band);
  box.replaceChildren(zeit, chips);
  const schieben = () => { const ueber = band.scrollWidth - chips.clientWidth;
    chips.classList.toggle("voll", ueber > 0); band.style.transform = ueber > 0 ? `translateX(-${ueber}px)` : ""; };
  if (box.isConnected) requestAnimationFrame(schieben); else setTimeout(schieben, 0);
}
function lsTaktZeile(a) { const box = el("div", { class: "ls-takt-zeile" }); lsTaktFuellen(box, a); return box; }
function lsTaktZeichnen() { for (const b of document.querySelectorAll(".ls-amw .ls-takt-zeile")) lsTaktFuellen(b, zustand.lsAmw?.a); }
function lsTaktStart() { zustand.lsTaktNeu = []; }
function lsTaktTat(z) {
  const ab = Date.parse(zustand.lsTakt?.zeit || "");                          /* P1246: nur Schritte dieses Takts – ältere Zeilen sind kein Chip */
  if (!(Date.parse(z?.zeit || "") >= ab)) return;
  (zustand.lsTaktNeu ||= []).push(z);
  const T = zustand.lsTaktZeile;                                             /* kommt die Zeile nach dem Aufbau: gleich zeigen */
  if (T && T.zeilen === zustand.lsTaktNeu && T.fertig) { T.gezeigt = T.zeilen.length; lsTaktZeichnen(); }
}
function lsTaktAufbau(zeit, n) {
  const neu = zustand.lsTaktNeu || [];
  if (!n && !neu.length && zustand.lsTaktZeile) return;                      /* Takt ohne Tat: die Chips des letzten Takts bleiben stehen */
  const T = zustand.lsTaktZeile = { zeit, zeilen: neu, n: n || 0, gezeigt: 0, fertig: false };
  zustand.lsTaktNeu = T.zeilen;                                              /* Zeilen dieses Takts, die noch kommen, gehören dazu */
  const d = lsTaktAbstand(Math.max(T.n, T.zeilen.length));
  const schritt = () => {
    if (zustand.lsTaktZeile !== T) return;
    if (T.gezeigt < T.zeilen.length) { T.gezeigt++; lsTaktZeichnen(); }
    if (T.gezeigt < Math.max(T.n, T.zeilen.length)) setTimeout(schritt, d); else T.fertig = true;
  };
  lsTaktZeichnen();
  if (d) schritt(); else T.fertig = true;
}
/* A2381 (Punkt 8), A2389 (Punkt 3): je Bahn eine Zeile – Lämpchen (grün, solange der letzte Zeitpunkt in ihrem Takt liegt) · Name ·
   Stichwort · zuletzt hh:mm; darunter der laufende Gesamtlauf mit seinen Testzeilen (Punkt 9) und das Protokoll über die übrige Höhe. */
const LS_BAHN_MIN = { sekunde: 2, aufsicht: 2, zehn: 15, faeden: 90 };
function lsMrTest(tl) {
  if (!tl?.lauf) return el("div", { class: "ls-mr-test", hidden: true });
  return el("div", { class: "ls-mr-test" }, el("b", {}, lsTaktTest({ test: tl })), ...(tl.zeilen || []).map(z => el("div", {}, z)));
}
function lsMaschinenraum(a) {
  const B = { ...(a.bahnen || {}), aufsicht: zustand.lsTakt?.zeit || null };
  const bahn = k => { const z = B[k], frisch = z && Date.now() - Date.parse(z) <= LS_BAHN_MIN[k] * 60000;
    return el("div", { class: "ls-bahn", "data-bahn": k }, el("span", { class: "p " + (frisch ? "g" : "") }), el("b", {}, t("amw_mr_" + k)),
      el("span", { class: "wort" }, t("amw_mr_" + k + "_wort")), el("small", {}, z ? t("amw_mr_zuletzt", { x: lsUhr(z) }) : "")); };     /* ohne Zeitpunkt leer (B2953) */
  lsFenster(t("amw_mr_titel"), [],
    el("div", { class: "ls-bahnen" }, ...["sekunde", "aufsicht", "zehn", "faeden"].map(bahn)),
    lsMrTest(a.test),
    el("div", { class: "ls-mr-log" }, ...(a.schritte || []).map(z => el("div", {}, el("span", { class: "zeit" }, `${lsUhrSek(z.zeit)}  ${z.bezug ? z.bezug + "  " : ""}`),
      el("span", { class: z.schritt ? "leise" : "" }, lsAmwSatz(z))))));
  lsTestUm = 0;                                                               /* gleich die Testzeilen holen */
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
  svg.classList.toggle("ueber", lsTaktUeber());                               /* A2522: der Takt ist überfällig – die Runde läuft noch */
}
/* A2522 (TL #41505): kommt nach Ablauf des Takts kein neuer, rechnet die Hauptschleife noch – „Runde läuft …“ statt „in 0 s“ zu hängen */
const lsTaktUeber = () => !!zustand.lsTakt && Date.now() > zustand.lsTakt.bis;
function lsTaktText() {
  const T = zustand.lsTakt;
  if (T && lsTaktUeber()) return t("amw_runde_laeuft", { n: Math.floor((Date.now() - T.zeit_ms) / 1000) });
  return T ? t("amw_naechster_takt", { n: Math.max(0, Math.ceil((T.bis - Date.now()) / 1000)) }) : t("amw_stand", { x: lsUhr(new Date()) });
}
function lsHerzSchlag(zeit, takt_s) {
  zustand.lsTakt = { zeit, s: takt_s || 30, bis: Date.now() + (takt_s || 30) * 1000, zeit_ms: Date.now() };
  const herz = document.querySelector(".ls-amw-kopf .ls-herz");
  if (herz) { herz.classList.remove("schlag"); void herz.offsetWidth; herz.classList.add("schlag"); }
  lsRingZeichnen();
}
function lsRingZeichnen() {
  const txt = document.querySelector(".ls-amw-kopf .ls-takt-txt"), ring = document.querySelector(".ls-amw-kopf .ls-ring");
  if (txt) txt.textContent = lsTaktText();
  if (ring) lsRingStellen(ring);
}
/* Eine neue Zeile aus dem Strom: nach ihrer Zeit einsortiert (A2385, P1209 c). A2389 (Punkt 8): nur Zeilen, die auch /api/leitstand
   liefert – keine Takt-Zeilen; dieselbe Meldung wie eine der letzten sechs fällt weg (wie dort), sonst springt die Liste beim Neubau. */
function lsZeileVorn(z) {
  const L = zustand.lsAmw; if (!L || !L.liste?.isConnected) return;
  const art = zustand.amwArt || "herz", gleich = y => y.art === z.art && JSON.stringify(y.w || {}) === JSON.stringify(z.w || {});
  const ein = (liste) => { if (liste.slice(0, 6).some(gleich)) return liste;
    const i = liste.findIndex(y => (y.zeit || "") <= (z.zeit || "")); return i < 0 ? [...liste, z] : [...liste.slice(0, i), z, ...liste.slice(i)]; };
  L.a.herzschlag = ein(L.a.herzschlag || []);
  L.a.schritte = ein(L.a.schritte || []);
  L.liste.replaceChildren(...lsAmwListe(L.a, art, L.n));
}
setInterval(() => { if (zustand.lsTakt) lsRingZeichnen(); }, 1000);
window.addEventListener("amw-strom", e => {
  const { art, daten } = e.detail || {};
  if (!daten) return;
  if (art === "aufsicht_start") { lsHerzSchlag(daten.zeit, daten.takt_s); lsTaktStart(); }
  else if (art === "aufsicht_ende") lsTaktAufbau(daten.zeit, (daten.taten || {})[String(e.detail.pid)] || 0);   /* A2389 Punkt 1 */
  else if (art === "herzschlag" && daten.zeile) { lsTaktTat(daten.zeile); lsZeileVorn(daten.zeile); }
});
/* A2373 (D2646 F6, Variante B): das Team in EINEM Rahmen neben der AMW – mit Fenster, ohne Fenster (SDK), belegte Plätze, laufende
   Arbeiter der AMW; je Zeile ein Fakten-Status (B2907) und der Bezug M › TH › A. Daten: d.agenten (/api/start), l.amw.team und
   sOk.plaetze – geholt über lsTeamDaten, damit A2154/A2156 später nur die Quelle tauschen. B2954: AMW und Team gleich hoch. */
const LS_TEAM_ZEILE = 58, LS_TEAM_KURZ = 58, LS_TEAM_KOPF = 52, LS_TEAM_GRUPPE = 26, LS_AMW_FEST = 239;   /* feste Höhen (px), siehe CSS */
function lsTeamDaten(d, l, s) {
  return { agenten: (d.agenten || []).filter(a => a.soll !== "aus" || a.zustand === "aktiv"), team: l?.amw?.team || { laeufe: [], kurz: [], pakete: {} },
           plaetze: s?.plaetze || [], halt: (d.halt || []).length > 0, wartend: d.rechner?.eigene_wartend || [] };
}
/* A2433 Punkt 2/3 (B2992): Wartegründe in Klartext – nie interne Schlüssel wie „stapel:buendel“, „pruefung:P1292“ oder „L5645“ */
function lsWorauf(liste) {
  const wort = w => { const k = String(w || "");
    return /^(pruefung:)?P\d+$/.test(k) ? t("lw_pruefung") : /^L\d+$/.test(k) ? t("lw_test") : /^stapel:/.test(k) ? t("lw_buendel")
      : /^F\d+$/.test(k) ? t("lw_frage") : /^Monitor:/.test(k) ? k.slice(8) : k === "Entwickler" ? t("lst_dich") : k; };
  return [...new Set((liste || []).map(wort).filter(Boolean))].join(", ");
}
function lsTeamStatus(a, x) {
  const T = x.team, P = T.pakete || {}, min = z => Math.max(0, Math.round((Date.now() - Date.parse(z)) / 60000));
  const wartet = a.wartet_auf || [], wartetText = wartet.length ? t("lst_wartet_auf", { x: lsWorauf(wartet) }) : null;
  if (a.zustand !== "aktiv") return a.arbeitsweise === "chat" || a.chat ? { s: t("lt_s_chat"), f: "", neben: wartetText }   /* A2385: im Chat – keine Sitzung erwartet */
    : a.soll === "an" ? { s: t("beendet_soll"), f: "b", neben: wartetText }   /* A2006: auf wen er wartet, auch ohne Sitzung */
    : { s: t("lt_s_aus"), f: "", neben: wartetText };
  if (x.halt) return { s: t("lt_s_pausiert"), f: "b" };
  const m = (a.taetigkeit || "").match(/^L(\d+)\b/), lf = m ? (T.laeufe || []).find(y => y.id === +m[1])
    : (T.laeufe || []).find(y => y.agent === a.kennung && y.status === "laeuft" && !y.gesamt) || null;   /* A2374: sein laufender Lauf (früher „Lauf im Hintergrund“) */
  const paket = lf?.aufgabe ? `A${lf.aufgabe}` : a.gerade_aufgabe && !a.gerade_geparkt ? `A${a.gerade_aufgabe}` : null;   /* A2385: geparkt ist keine Arbeit */
  if (a.in_arbeit && a.hook_fehlt) return { s: t("lst_hook_fehlt"), f: "b", paket };                    /* A2658: statt „still“; A2670: Bezug bleibt */
  if (a.in_arbeit && !a.aktiv_arbeitet && a.aktiv_seit && min(a.aktiv_seit) >= (T.ruhe_min || 15)) return { s: t("lt_s_still", { x: lsDauer(min(a.aktiv_seit)) }), f: "b" };
  /* A2533 (Abnahme A2526): nennt die Tätigkeit ein Paket, das das Team nicht kennt (fertig – der Dienst schickt nur offene), zählt die
     Notiz nicht – nie „programmiert A…“ für ein fertiges Paket; die AMW fragt den Agenten einmal nach (leitstand_amw.taetigkeit_fertig_fragen) */
  const notiz = a.taetigkeit && !/^L\d+\b/.test(a.taetigkeit) ? a.taetigkeit : null, notizA = (notiz || "").match(/^A(\d+)\b/);
  const woran = ((a.gerade && !a.gerade_veraltet ? a.gerade : null)                  /* A2381: „arbeitet“ nur mit Woran – was er selbst sagt, */
    || (notiz && !(notizA && (!P["A" + notizA[1]] || P["A" + notizA[1]].status === "fertig")) ? notiz : null) || "").slice(0, 48) || null;   /* sonst seine Tätigkeit */
  /* A2433 Punkt 2 (B2992): Tätigkeit in Klartext – Testlauf läuft · programmiert · wartet auf Test · frei · im Chat; kein „Platz x von y“,
     keine L-Nummer (was er selbst sagt, steht im Tooltip) */
  if (lf && lf.gesamt) return a.ereignis === "arbeitet" && woran ? { s: t("lt_s_programmiert"), f: "g", tip: woran } : { s: t("lt_s_frei"), f: "" };   /* den Gesamtlauf führt die AMW (A2362) */
  if (lf && lf.status === "angemeldet") return { s: t("lt_s_wartet_test"), f: "b", paket };
  if (lf) return { s: t("lt_s_testlauf"), f: "g", paket };
  if (paket && a.gerade_gebaut) return { s: t("lst_gebaut_" + a.gerade_gebaut), f: "", paket };   /* A2168; A2385 (P1214): nur mit eigenem Paket */
  if (paket && P[paket]?.buendel) return { s: t("lt_s_buendel"), f: "", paket };
  if (paket && P[paket]?.status === "wartet" && P[paket].worauf?.length)      /* A2385 (P1209 e): wartet auf Lauf, Paket, Prüfung – Arbeit, nicht „frei“ */
    return { s: t("lst_wartet_auf", { x: lsWorauf(P[paket].worauf) }), f: "", paket };
  if (!paket && wartetText) return { s: wartetText, f: "b" };
  const woranPaket = (woran || "").match(/^A(\d+)\b/), wp = woranPaket && P["A" + woranPaket[1]] ? "A" + woranPaket[1] : null;   /* A2385 (P1214): nennt er ein Paket, dann mit Bezug */
  if (a.ereignis === "arbeitet" || a.aktiv_arbeitet) return paket ? { s: t("lt_s_programmiert"), f: "g", paket, tip: woran } : woran ? { s: t("lt_s_programmiert"), f: "g", paket: wp, tip: woran } : { s: t("lt_s_frei"), f: "" };
  if (paket && P[paket]?.status === "laeuft") return { s: t("lt_s_frei_offen", { a: paket }), f: "", paket };
  if (a.arbeitsweise === "chat") return { s: t("lt_s_chat"), f: "" };
  return { s: t("lt_s_frei"), f: "", paket: P[paket] ? paket : null };          /* A2381: ein geparktes Paket ist kein Bezug */
}
const LT_HINTEN = { unklar: "lt_h_fragt", wartet_interaktiv: "lt_h_fragt", abgegeben: "lt_h_pruefung", abnahme: "lt_h_pruefung", merge_reihe: "lt_h_merge" };
function lsTeamZeilen(x) {
  const P = x.team.pakete || {}, kurzSatz = (s, n = 60) => !s ? "" : s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s;
  const zeile = (k, name, st, bz, neben, kl, klick) => el(klick ? "button" : "div", { type: klick ? "button" : null, class: "ls-ag" + (klick ? " ls-agent" : "") + (kl ? " " + kl : ""),
      "data-k": klick ? k : null, "data-platz": klick ? null : k,
      onclick: klick || null },
    el("span", { class: "p " + (st.f || "") }), el("b", {}, name), el("span", { class: "st" + (st.f === "b" || st.f === "r" ? " " + st.f : ""), title: st.tip || null }, st.s),
    el("span", { class: "bz" + (bz ? "" : " leer"), title: bz || "" }, bz || ""),       /* P1246: ohne Pfad rückt „Gedächtnis“ hoch */ el("span", { class: "neben", title: neben || "" }, neben || " "));
  /* A2381 (Punkt 3, Mockup v5): Name | Fakten-Status, darunter Bezug | Gedächtnis – keine Rollentexte, kein Satz zum Paket */
  /* A2433 Punkt 2 (B2992): je Agent eine Zeile – Tätigkeit; darunter M › TH › A; darunter der Pakettitel einzeilig mit „…“ (ohne Paket:
     worauf er wartet bzw. das Gedächtnis) */
  const ag = a => { const st = lsTeamStatus(a, x), p = st.paket ? P[st.paket] : null;
    const neben = [st.neben, a.zustand === "aktiv" && a.kontext_prozent != null ? t("lt_gedaechtnis", { n: Math.round(a.kontext_prozent) }) : null].filter(Boolean).join(" · ");
    const r = zeile(a.kennung, rufname(a.kennung), st, p ? p.bezug || st.paket : st.paket, p?.titel || neben, "", () => agentDialog(a.kennung));
    if (p?.titel && neben) r.querySelector(".neben").title = `${p.titel} · ${neben}`;
    return r; };
  /* A2389 (B2967 Punkt 4, Marcel 20:08–20:14): „Agenten“ = alle mit eigener Sitzung (auch CCamwSDK, nach Arbeitsweise, nicht nach dem
     Namen) und der TL im Chat; „Im Hintergrund · n von m“ (m = eingerichtete Plätze) – je laufendem Arbeiter „Auftrag A… · baut“ bzw.
     mit Motor sdk „Sitzung A… · fragt nach“ und Bezug, dazu die Arbeiter der AMW (Gegenlesen, Planer, Prüfung C); ohne Arbeit keine
     Zeile, gesperrt als Wert am Kopf. Gesamtlauf und Sprachprüfung stehen in der AMW-Karte. */
  const gruppen = [[t("lt_agenten"), x.agenten.map(ag)]];
  const PL = [...(x.plaetze || [])].sort((p, q) => p.nr - q.nr), belegt = PL.filter(p => p.belegt), sperre = PL.find(p => !p.belegt && p.grund);
  /* A2571 (Marcel 19:27): eigene Zahl – was im Hintergrund läuft (Headless-Aufträge, Prüfungen, Planer); die belegten Plätze dahinter;
     die Kostenzeilen (Planer heute, Gegenleser heute) zählen nicht */
  const laeuft = belegt.length + (x.team.kurz || []).length;
  const kopf = t("lt_hintergrund", { n: laeuft }) + (PL.length ? " · " + t("lt_plaetze_belegt", { n: belegt.length, m: PL.length }) : "")
    + (sperre ? " · " + (sperre.frei_ab_utc ? t("lt_s_gesperrt_bis", { x: lsUhr(sperre.frei_ab_utc) }) : t("lt_s_gesperrt")) : "");
  const hinten = [...belegt.map(p => { const pk = P[p.nummer] || {}, st = LT_HINTEN[p.zustand] || "lt_h_baut";
      return zeile("platz" + p.nr, t(pk.motor === "sdk" ? "lt_sitzung" : "lt_auftrag", { a: p.nummer }), { s: t(st), f: st === "lt_h_fragt" ? "b" : "g" },
        pk.bezug || p.nummer, ""); }),
    ...(x.team.kurz || []).map(k => zeile("L" + k.id, k.was.split(" ")[0], { s: t("lt_s_laeuft_seit", { x: lsUhr(k.start_utc) }), f: "g" }, k.bezug, kurzSatz(k.was), "kurz")),
  ];                                                                       /* A2678: Planer-/Gegenleser-Kosten stehen unter den Schlagzahlen */
  if (PL.length || hinten.length) gruppen.push([kopf, hinten, sperre ? t("lt_grund_" + (sperre.art || sperre.grund)) : ""]);
  return gruppen;
}
const lsUsd = (n, k) => n == null ? "–" : n.toLocaleString(sprache === "en" ? "en" : "de", { minimumFractionDigits: k, maximumFractionDigits: 2 });
function lsTeamHoehe(gruppen) {
  return LS_TEAM_KOPF + gruppen.reduce((s, [, z]) => s + LS_TEAM_GRUPPE + z.reduce((h, e) => h + (e.classList.contains("kurz") ? LS_TEAM_KURZ : LS_TEAM_ZEILE), 0), 0);
}
function lsTeam(x, hoehe) {
  if (!x) return el("section", { class: "karte ls-team platz" });
  const gruppen = lsTeamZeilen(x), n = gruppen[0][1].length, handy = matchMedia("(max-width: 760px)").matches;   /* A2571: nur die Agenten */
  return el("section", { class: "karte ls-team ls-innen", style: handy ? null : `height:${Math.max(484, hoehe || 0)}px` }, el("div", { class: "ls-team-kopf" }, el("span", { class: "ls-lbl" }, t("lt_titel"), el("b", {}, String(n)))),
    el("div", { id: "team", class: "ls-agenten" }, ...gruppen.flatMap(([g, z, tip]) => [el("div", { class: "ls-grp", title: tip || null }, g), ...z])));
}
/* A2374 (D2646 F6, B2954): Pakete – „Als Nächstes“ und „Heute fertig“ (ohne „In Arbeit“: das steht im Team). Je Paket der Satz für den
   Menschen (hinweis), fehlt er: der Titel gekürzt mit Lücken-Marke; rechts der Zustand als Wert. Daten: l.als_naechstes, l.zuletzt, l.amw. */
function lsPaketZustand(p, a) {
  const nr = +String(p.nummer).slice(1), T = a?.team || {}, lf = (T.laeufe || []).find(x => x.aufgabe === nr && !x.gesamt);
  const imTest = a?.offen && (a.kette || []).some(s => s.schritt === "zusammengesetzt" && (s.aufgaben || []).includes(nr));
  if (imTest) return t("lp_im_gesamttest");
  if (lf) return t(lf.status === "laeuft" ? "lt_s_testlauf" : "lt_s_wartet_test");          /* A2433 Punkt 3: ohne L-Nummer */
  if (p.wartet_mensch) return p.wartet_frage ? el("a", { class: "verweis", onclick: () => lsFrageOeffnen(p.wartet_frage) }, t("lp_wartet_dich"))   /* A2420 */
    : t("lp_wartet_dich");
  if (p.beim_lead) return t(p.beim_lead.selbst ? "lp_selbst_lead" : "lp_beim_lead", { a: p.beim_lead.a, x: zeit(p.beim_lead.seit) });   /* A2671: es selbst oder sein Vorgänger liegt beim Lead */
  if (p.gesperrt) return p.gesperrt.bis ? t("lp_gesperrt_bis", { n: p.gesperrt.regel, x: lsUhr(p.gesperrt.bis) }) : t("lp_gesperrt", { n: p.gesperrt.regel });   /* A2217: Wächter */
  if (p.wartet_grund) return /^A\d+$/.test(p.wartet_grund) ? t("lp_nach", { a: p.wartet_grund }) : t("lst_wartet_auf", { x: lsWorauf([p.wartet_grund]) });
  return p.wer && p.wer !== "Headless" ? t("lst_wartet_auf", { x: p.wer }) : t("lp_naechster");   /* sein Agent ist noch beschäftigt */
}
/* A2420 (B29): „wartet auf dich“ öffnet die offene Frage (z. B. die Mockup-Abnahme) mit ihren Knöpfen; fehlt sie, die Seite Für dich. */
async function lsFrageOeffnen(nr) {
  let liste; try { liste = await holen("/api/fragen"); } catch (x) { toast(fehlerSatz(x), true); return; }
  const f = (liste || []).find(x => x.id === nr);
  if (!f) return zeige("fragen");
  dialog(f.kurz, frageKarte(f));
}
function lsPaketSatz(nummer, titel, a, n) {
  const satz = a?.saetze?.[nummer];
  if (satz) return [satz.length > n ? satz.slice(0, n - 1).trimEnd() + "…" : satz];
  const k = (titel || nummer).length > 48 ? (titel || nummer).slice(0, 47).trimEnd() + "…" : (titel || nummer);
  return [k, " ", el("span", { class: "ls-luecke-marke", title: t("lp_luecke") }, "◌")];
}
/* A2433 Punkt 3 (CCamwTL #40858): die Test-Schlange = die Lauf-Schlange – je Paket mit eigenem Testlauf, der laufende zuerst („Test als 1.“),
   dann die angemeldeten in der Reihenfolge der Schlange (rechner.eigene_wartend); ein Paket mit mehreren Läufen steht einmal. */
function lsTestSchlange(a, wartend) {
  const platz = new Map((wartend || []).map(w => [w.id, w.platz]));
  const rang = x => x.status === "laeuft" ? 0 : (platz.get(x.id) ?? 1e6);
  const L = (a?.team?.laeufe || []).filter(x => x.aufgabe && !x.gesamt).sort((p, q) => rang(p) - rang(q) || p.id - q.id);
  const aus = [];
  for (const x of L) if (!aus.some(y => y.nummer === "A" + x.aufgabe))      /* A2571: ein p-Paket baut headless – seine Prüfung C startet die AMW unter dem Lead */
    aus.push({ nummer: "A" + x.aufgabe, agent: a?.team?.pakete?.["A" + x.aufgabe]?.p ? "Headless" : x.agent });
  return aus;
}
const LS_HEUTE_ZEILEN = 10;                     /* A2522: die Zahl zählt alles von heute, die Liste zeigt die jüngsten 10 (Höhe wie bisher) */
function lsPakete(l, wartend) {
  if (!l) return el("section", { class: "karte ls-pakete platz" });
  const a = l.amw, P = a?.team?.pakete || {};
  /* A2433 Punkt 3 (B2992, D2931): Agent vor Nummer und Titel – der Satz für Menschen wie bisher (B2954), einzeilig mit „…“; rechts der
     Stand in Klartext. Zuerst die Test-Schlange mit „Test als n.“, danach die übrigen. */
  const alle = (l.als_naechstes || []).flatMap(g => g.pakete), je = new Map(alle.map(p => [p.nummer, p]));
  const test = lsTestSchlange(a, wartend).map(x => ({ ...(je.get(x.nummer) || { nummer: x.nummer, titel: P[x.nummer]?.titel }), wer: je.get(x.nummer)?.wer || x.agent }));
  const zeile = (p, rechts) => el("div", { class: "ls-pk", "data-nr": p.nummer },
    el("div", { class: "ls-pk-z", title: p.titel || "" }, el("span", { class: "wer" }, p.wer || "–"), el("span", { class: "ref" }, p.nummer), " ",
      ...lsPaketSatz(p.nummer, p.titel, a, 90)),
    el("span", { class: "r" }, rechts));
  const naechst = [...test.map((p, i) => zeile(p, t("lp_test_als", { n: i + 1 }))),
    ...alle.filter(p => !test.some(x => x.nummer === p.nummer)).slice(0, 5).map(p => zeile(p, lsPaketZustand(p, a)))];
  const fertig = l.heute?.fertig || [];                                        /* A2522: nicht mehr aus zuletzt (Pause/Wartung verdrängten Pakete) */
  return el("section", { class: "karte ls-pakete" }, el("span", { class: "ls-lbl" }, t("lp_titel")),
    el("div", { class: "ls-grp" }, t("lp_naechstes")), naechst.length ? naechst : el("div", { class: "sehrleise" }, t("lp_nichts")),
    el("div", { class: "ls-grp" }, t("lp_heute", { n: fertig.length })),
    el("ul", { class: "ls-heute" }, ...fertig.slice(-LS_HEUTE_ZEILEN).map(z => el("li", {}, z.art === "version" ? t("lp_version", { v: z.nummer })      /* A2381: je Zeile Satz + A-Nr. */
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
  /* TH179 Endzustand (Mockup D2646 F6, F5430 A): Kopf · Warnungen · Zahlen · AMW | Team · Pakete – feste Plätze, beim Nachladen
     springt nichts (A2217). Die früheren Blöcke (Ressourcen, Systemkacheln, Ablauf, Protokoll, Warten, Plätze, Lead-Aufgaben, Zeitplan,
     Entscheidungen) stehen als Wert in den Warnungen, sobald gestört, oder anderswo (Steuerung, Projektweg, Betrieb, Maschinenraum). */
  const pz = el("div"), luecke = el("div");
  const warn = el("div", { class: "ls-warn-platz" }, lsWarnungen(d, null) || ""), fuer = el("div", { class: "ls-fuer-platz" }, lsFuerZeile(d) || ""), zahlen = el("div", { class: "ls-zahlen-platz" }, lsZahlen(d, null, null));
  const amw = el("div", { class: "ls-amw-platz" }, lsAmw(d, null, null));            /* A2372: AMW-Karte neben dem Team */
  const team = el("div", { class: "ls-team-platz" }, lsTeam(null));                    /* A2373: das Team in einem Rahmen */
  const pakete = el("div", { class: "ls-pakete-platz" }, lsPakete(null));            /* A2374: Als Nächstes · Heute fertig */
  m.append(pz, warn, fuer, zahlen, el("div", { class: "ls-amw-reihe" }, amw, team), pakete, luecke);   /* A2677: „Für dich“ wieder als eine Zeile */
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
  pakete.replaceChildren(lsPakete(l, d.rechner?.eigene_wartend));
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
/* A2519: auch die Fenster des Projektwegs – sie tauscht pwFensterZeichnen/pwUeberZeichnen selbst, nur wenn sie sich geändert haben */
const LS_BLEIBT = ["ls-fenster", "pjw-fenster", "pjw-ueber"];
function lsAbgleich(alt, neu, tiefe = 0) {
  const bleibt = [...alt.children].filter(x => LS_BLEIBT.includes(x.id));       /* offenes Seitenfenster gehört nicht zum Neubau */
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
