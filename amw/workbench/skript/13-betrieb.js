/* --- Betrieb ------------------------------------------------------------------------------- */
/* Betrieb › „Wofür das Geld geht“ (A1642): Verbrauch nach Anlass, teuerster zuerst, mit Anteil und „vermeidbar“ */
function anlassTeil(m) {
  /* A2355 (Regel 10): die Wahl der Tage steht in zustand (sonst setzte jeder Takt sie auf 7 zurück); ein Knopf lädt in den Teil, in dem
     er beim Klick steht – nach einem stillen Tausch kann er aus einem anderen Neubau stammen als der sichtbare Teil. */
  const ziel = el("div", { class: "anl-teil" }, el("div", { class: "sehrleise" }, "…"));
  const name = r => { const k = "anl_" + r.kennung; const x = t(k); return x && x !== k ? x : r.anlass; };
  const laden = async (ziel) => {
    const tage = [1, 7, 30].includes(zustand.anlTage) ? zustand.anlTage : 7;
    let d; try { d = await holen("/api/verbrauch/anlass?tage=" + tage); } catch (e) { ziel.replaceChildren(el("div", { class: "leer" }, String(e.message || e))); return; }
    const wahl = el("div", { class: "reiter anl-tage" }, [1, 7, 30].map(n => el("button", { type: "button", class: n === tage ? "an" : "", "data-tage": n,
      onclick: ev => { zustand.anlTage = n; laden(ev.currentTarget.closest(".anl-teil")); } }, n === 1 ? t("anl_tag") : t("anl_tage", { n }))));
    if (!d.zeilen.length) { ziel.replaceChildren(wahl, el("div", { class: "leer" }, t("anl_leer"))); return; }
    ziel.replaceChildren(wahl,
      el("p", { class: "leise" }, t(d.tage === 1 ? "anl_summe_1" : "anl_summe", { g: d.gesamt.toFixed(2), n: d.tage, v: d.vermeidbar_usd.toFixed(2), w: d.vermeidbar_weckrufe, a: d.weckrufe })),
      tabelle(["k_anlass", "k_kosten_spalte", "k_anteil", "k_weckrufe", "k_je_weckruf"], d.zeilen.map(r => [
        el("span", {}, name(r), r.vermeidbar ? el("span", { class: "etikett anl-vermeidbar", style: "margin-left:6px" }, t("anl_vermeidbar")) : null),
        r.usd.toFixed(2) + " $",
        el("span", { class: "anl-anteil" }, el("i", { style: `width:${Math.max(1, Math.round(r.anteil))}%` }), ` ${r.anteil} %`),
        r.weckrufe || "–", r.je_weckruf == null ? "–" : r.je_weckruf.toFixed(2) + " $"]), "bt-anlass"),
      nlZeile(d.nachlesen),
      el("p", { class: "sehrleise", style: "font-size:12px" }, t("anl_h")));
  };
  /* A1757: lesen Agenten nach einem Weckruf noch nach? Und was kostet ein Weckruf vor/nach der Version mit Inhalt? */
  const nlZeile = n => !n ? null : el("p", { class: "leise", id: "anl-nachlesen" },
    n.weckrufe ? t("anl_nachlesen", { n: n.nachgelesen, w: n.weckrufe, p: zahlKurz(n.anteil) }) : t("anl_nachlesen_leer"),
    n.vorher != null && n.nachher != null ? " · " + t(n.tage === 1 ? "anl_je_weckruf_1" : "anl_je_weckruf", { v: n.version, a: n.vorher.toFixed(2), b: n.nachher.toFixed(2), n: n.tage }) : null);
  m.append(el("h2", {}, t("anl_titel")), ziel);
  laden(ziel);
}
function gesundheitTeil(m, g) {
  if (!g || !g.teile) return;
  const farbe = { gruen: "gruen", gelb: "bernstein", rot: "rot", aus: "" };
  const zeilen = g.teile.filter(x => x.zustand !== "aus" || x.runden);
  m.append(...[el("h2", {}, t("gs_titel"), hilfeKnopf("dienst")), g.quelle === "alt" ? el("div", { class: "leer" }, t("gs_alt")) : null,
    zeilen.length ? tabelle(["k_teil", "k_zustand", "k_letzte_runde", "k_dauer", "k_neustarts", "k_fehler"], zeilen.map(x => [
      t("gs_" + x.teil),
      el("span", { class: "gs-zustand" }, el("span", { class: "punkt " + farbe[x.zustand] }), t("gs_" + x.zustand)),
      x.alter_s == null ? "–" : t("gs_vor", { n: x.alter_s }),
      x.dauer_s == null ? "–" : (x.dauer_s < 10 ? x.dauer_s.toFixed(2) : Math.round(x.dauer_s)) + " s",
      x.neustarts || "–",
      x.fehler || x.hing ? el("span", { class: "mono sehrleise", style: "overflow-wrap:anywhere" },
        [x.fehler, x.hing ? t("gs_hing", { x: x.hing }) : null].filter(Boolean).join(" · ")) : "–"]), "bt-teile")
      : el("div", { class: "leer" }, t("gs_aus")),
    el("p", { class: "sehrleise", style: "font-size:12px" }, t("gs_h"))].filter(Boolean));   /* m.append schriebe null als Text */
}
/* A2013 (TH156 F10, Kleinprobe A2009 D1902 v2): Betrieb in Reitern – Auslieferungen · Verbrauch · Rechner · Gesundheit, dazu
   Termine (eigene Sicht in derselben Reihe). Läufe, Sitzungen und Sperren zeigt die Steuerung im Leitstand; hier nicht doppelt.
   Farbe nur in drei Fällen: Platte knapp, Woche reicht nicht, Dienst steht – alles andere grau. */
const BT_REITER = ["auslieferungen", "verbrauch", "rechner", "gesundheit"];
const btReiter = () => BT_REITER.includes(zustand.betriebReiter) ? zustand.betriebReiter : "auslieferungen";
function zumBetrieb(reiter) { zustand.betriebReiter = reiter; zeige("betrieb", zustand.sicht === "betrieb"); }
function btKarte(titel, wert, unter, { farbe = "", balken = null, schluessel = "", nach = null } = {}) {
  return el("div", { class: "karte bt-karte" + (farbe ? " bt-" + farbe : ""), "data-k": schluessel },
    el("div", { class: "leise" }, titel), el("div", { class: "wert" }, wert),
    unter ? el("div", { class: "sehrleise" }, unter) : null,
    balken == null ? null : el("div", { class: "balken" }, el("i", { style: `width:${Math.max(0, Math.min(100, Math.round(balken)))}%` })), nach);
}
const btUhr = utc => utc ? new Date(utc).toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit" }) : "–";
const btTag = utc => utc ? new Date(utc).toLocaleDateString(gebiet(), { weekday: "long" }) : "–";
async function sichtBetrieb() {
  try { await kopfAktualisieren(); } catch (e) {}                         /* A2381: Rechner, Sitzungen, Dienst, Wochenlimit kommen aus /api/start */
  let d; try { d = await holen("/api/betrieb"); } catch (e) { rahmen(t("betrieb")).append(el("div", { class: "leer" }, String(e))); return; }
  const m = rahmen(t("betrieb"));     /* erst laden, dann ersetzen – sonst steht kurz eine leere Seite da */
  const s = d.seite || {};
  ({ auslieferungen: btAuslieferungen, verbrauch: btVerbrauch, rechner: btRechner, gesundheit: btGesundheit }[btReiter()])(m, d, s);
}
function btAuslieferungen(m, d, s) {
  const a = s.auslieferungen || {}, l = a.letzte, n = a.naechste, ab = a.ablauf;
  m.append(el("div", { class: "messer zeile-reveal" },
    btKarte(t("bt2_letzte"), l ? l.version : "–", l ? [seit(l.zeit_utc), l.pakete ? t("bt2_pakete", { n: l.pakete }) : null,
      l.amw ? t("bt2_gesamtlauf_gruen") : null].filter(Boolean).join(" · ") : t("bt2_noch_keine"),
      { schluessel: "letzte", nach: l && l.amw ? btLetzteMehr(l) : null }),
    ab ? btAblaufKarte(ab) : btKarte(t("bt2_naechste"), n && n.version ? n.version : "–", !n ? "" : n.automatisch
      ? t("bt2_naechste_auto", { b: n.bereit, n: n.n, x: btUhr(n.spaetestens_utc) }) : t("bt2_naechste_hand", { b: n.bereit }),
      { schluessel: "naechste", nach: n && n.kommt && n.kommt.length ? el("div", { class: "sehrleise" }, n.kommt.map(k => t("bt2_kommt_" + k.art, { a: kennung("A", k.id) })).join(" · ")) : null })));
  if (ab) btAblaufHinweise(m, ab);
  const w = a.wartend || [];
  m.append(el("h2", {}, t("bt2_wartend", { n: w.length })), w.length
    ? el("div", { class: "bt-warte" }, tabelle(["k_paket", "bt2_k_gebaut", "bt2_k_bereit", "bt2_k_stand"],   /* Handy: Zeilenliste (P953) */
        w.map(p => [`${kennung("A", p.id)} ${p.titel}`, btGebaut(p), zeit(p.abgenommen), btStand(p)])))
    : el("div", { class: "leer" }, t("bt2_keine_wartend")));
}
/* A2127 (Kleinprobe D1898 v3): Auslieferung im Gang – Stufen, wer draußen bleibt und wer es löst; der Mensch muss nichts tun. */
function btGebaut(p) {
  const g = p.gebaut_von || {};
  return g.art === "headless" ? [t("bt2_headless"), g.modell].filter(Boolean).join(" · ") : `${g.wer || p.agent || "–"} · ${t("bt2_fenster")}`;
}
function btStand(p) {
  if (p.stand === "konflikt") return t("bt2_stand_konflikt", { x: p.an || t("bt2_der_bauer") });
  if (p.stand === "rot") return t("bt2_stand_rot");
  return t(p.stand === "im_buendel" ? "bt2_stand_im_buendel" : "bt2_stand_bereit");
}
function btLetzteMehr(l) {
  const z = [l.gesamtlauf_min ? t("bt2_gesamtlauf_min", { n: l.gesamtlauf_min }) : null, l.gesamtlaeufe > 1 ? t("bt2_gesamtlaeufe", { n: l.gesamtlaeufe }) : null,
    ...(l.draussen || []).map(b => t("bt2_draussen_" + b.art, { a: kennung("A", b.aufgabe) }))].filter(Boolean);
  return z.length ? el("details", { class: "bt-mehr" }, el("summary", {}, t("bt2_details")), el("div", { class: "sehrleise" }, z.join(" · "))) : null;
}
function btStufeText(s, ab) {
  if (s.name === "zusammensetzen") return s.zustand !== "fertig" ? t("bt2_setzt_zusammen")
    : ab.drin.length < ab.alle ? t("bt2_von_paketen", { n: ab.drin.length, g: ab.alle }) : t("bt2_pakete", { n: ab.drin.length });
  if (s.name === "gesamtlauf") {
    if (s.zustand === "rot") return t("bt2_rot_ohne_pakete");
    if (s.zustand !== "jetzt") return t(s.zustand === "fertig" ? "bt2_gruen" : "bt2_danach");
    const min = s.lauf && s.lauf.minuten != null ? (s.etwa_min ? t("bt2_min_von", { n: s.lauf.minuten, g: s.etwa_min }) : t("bt2_min", { n: s.lauf.minuten }))
      : t("bt2_wartet_auf_platz");
    return s.noch_einmal ? t("bt2_noch_einmal", { x: min }) : min;
  }
  return s.zustand === "jetzt" ? t("bt2_liefert_aus") : ab.zustand === "angehalten" ? t("bt2_erst_gruen") : t("bt2_danach");
}
function btAblaufKarte(ab) {
  const halt = ab.zustand === "angehalten";
  const unter = halt ? t("bt2_lead_klaert") : ab.befunde.length ? t("bt2_rest_geht_weiter", { n: ab.drin.length })
    : t("bt2_begonnen", { x: btUhr(ab.beginn), n: ab.drin.length });
  return btKarte(t(halt ? "bt2_angehalten" : "bt2_laeuft_gerade"), ab.version || "–", unter, { schluessel: "ablauf", farbe: halt ? "bernstein" : "",
    nach: el("div", { class: "bt-stufen" }, ab.stufen.map(s => el("div", { class: "bt-stufe " + s.zustand, "data-stufe": s.name },
      el("b", {}, t("bt2_stufe_" + s.name)), el("span", {}, btStufeText(s, ab))))) });
}
function btAblaufHinweise(m, ab) {
  const k = [];
  if (ab.zustand === "angehalten") k.push(el("div", { class: "bt-hinweis" }, el("b", {}, t("bt2_nicht_ausgeliefert")), " ", t("bt2_nicht_ausgeliefert_h")));
  for (const b of ab.befunde) k.push(el("div", { class: "bt-hinweis", "data-a": b.aufgabe },
    el("b", {}, t("bt2_bleibt_draussen", { a: kennung("A", b.aufgabe), x: b.titel })), " ",
    b.art === "konflikt" ? t(b.mit.length === 1 ? "bt2_konflikt_mit_h" : "bt2_konflikt_h", { a: kennung("A", b.mit[0]), x: b.an || t("bt2_der_bauer") })
      : t("bt2_rot_h", { n: ab.drin.length })));
  if (k.length) m.append(el("div", { class: "bt-hinweise" }, k));
}
/* A2004: Anteil Headless (7 Tage), Ziel ≥ 50 %, unter dem Ziel Bernstein. A2240: dieselbe Karte, jetzt nur unter Verbrauch. */
function btQuote(q) {
  return q ? btKarte(t("bt_p"), q.n ? `${Math.round(q.anteil * 100)} %` : "–", q.n ? t("bt_p_h", { p: q.p, n: q.n, z: Math.round(q.ziel * 100) })
    : t("bt_p_leer", { z: Math.round(q.ziel * 100) }), { schluessel: "p-quote", farbe: q.n && q.anteil < q.ziel ? "bernstein" : "" }) : null;
}
function btVerbrauch(m, d, s) {
  const tk = btSteuerung(["token"], "bt-token");                        /* A2381: Wochenlimit hier statt im Leitstand */
  if (tk) m.append(tk);
  const w = s.woche, ms = s.meilenstein;
  const v = d.verbrauch || { tage: [], agenten: {} }, namen = Object.keys(v.agenten);
  const jeTag = v.tage.map(x => namen.reduce((a, k) => a + (v.agenten[k][x] || 0), 0));
  const heute = jeTag.length ? jeTag[jeTag.length - 1] : 0;
  m.append(el("div", { class: "messer zeile-reveal" },
    btKarte(t("bt2_woche"), w ? `${Math.round(w.wert)} %` : "–", !w ? t("bt2_woche_leer") : w.knapp ? t("bt2_woche_knapp", { x: tmZeit(w.leer_utc), y: tmZeit(w.reset_utc) })   /* A2213: neu am <Reset> */
      : t("bt2_woche_reicht", { x: btTag(w.reset_utc) }), { farbe: w && w.knapp ? "bernstein" : "", balken: w ? w.wert : null, schluessel: "woche" }),
    btKarte(t("bt2_heute"), `${heute.toFixed(0)} $`, t("bt2_listenpreis"), { schluessel: "heute" }),
    ms ? btKarte(t("bt2_meilenstein", { n: ms.nr }), `${ms.bisher.toFixed(0)} $`, t("bt2_prognose", { x: ms.prognose.toFixed(0) }), { schluessel: "meilenstein" }) : null,
    btQuote(d.p_quote)));
  const hoch = Math.max(1, ...jeTag);
  m.append(el("h2", {}, t("bt2_je_tag")), jeTag.length ? el("div", { class: "bt-tage", role: "img", "aria-label": t("bt2_je_tag") },
    v.tage.map((x, i) => el("div", { class: "bt-tag" + (i === v.tage.length - 1 ? " heute" : ""), title: `${jeTag[i].toFixed(2)} $` },
      el("i", { style: `height:${Math.max(2, Math.round(jeTag[i] / hoch * 100))}%` }),
      el("span", {}, i === v.tage.length - 1 ? t("bt2_heute_kurz") : new Date(x + "T12:00:00").toLocaleDateString(gebiet(), { weekday: "short" })))))
    : el("div", { class: "leer" }, t("verbrauch_leer")));
  if (!API) anlassTeil(m);                           /* Wofür das Geld geht (A1642) – nur am PC */
  else if (namen.length) m.append(el("h2", {}, t("verbrauch")), tabelle(["k_agent", "k_summe"],
    namen.sort().map(k => [k, Object.values(v.agenten[k]).reduce((a, b) => a + b, 0).toFixed(2) + " $"])));
  vtTeil(m);                                         /* A2240: Tokens gehen hier auf – kein eigener Reiter */
}
/* A2240 (Kleinprobe A2239 D2230 v2, Variante A, TH168): alles Messbare unter Verbrauch – Kosten je Paket und Agent mit Rohwerten,
   Wartezeit je Grund, Limit-Ereignisse der freigeschalteten Projekte und die gemessene Eignung. Was fehlt, heißt „Lücke“, nie 0. */
const VT_TEILE = ["pakete", "agenten", "warten", "limits", "eignung"];
const vtGeld = x => x == null ? "–" : x.toLocaleString(gebiet(), { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " $";
const vtZahl = x => x == null ? "–" : x.toLocaleString(gebiet());
const vtProzent = x => x == null ? null : `${Math.round(x * 100)} %`;
function vtDauer(s) {
  if (s == null) return "–";
  const min = Math.round(s / 60);
  return min >= 60 ? t("vt_dauer_h", { h: Math.floor(min / 60), m: String(min % 60).padStart(2, "0") }) : t("vt_dauer_min", { m: min });
}
const vtLuecke = () => el("span", { class: "etikett vt-luecke" }, t("vt_luecke"));
function vtModell(m) {                                 /* „opus/medium“ → „Opus · medium“, „haiku,opus“ → „Haiku, Opus“ */
  if (!m) return "–";
  return m.split(",").map(x => { const [n, s] = x.split("/"); const g = n ? n[0].toUpperCase() + n.slice(1) : "?"; return s ? `${g} · ${s}` : g; }).join(", ");
}
function vtLimitArt(z) {
  const f = String(z.fenster || "").toLowerCase();
  if (z.art === "rate_limit") return t("vt_l_rate");
  return t(f.includes("five") || f === "5h" ? "vt_l_fuenf" : f.includes("seven") || f === "7t" ? "vt_l_woche" : "vt_l_limit");
}
const vtZeit = utc => utc ? new Date(utc).toLocaleString(gebiet(), { weekday: "short", day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" }) : "–";
const vtFuss = (...x) => el("p", { class: "sehrleise vt-luecken" }, x.filter(Boolean).join(" · "));
function vtTeil(m) {
  const tage = zustand.vtTage === 30 ? 30 : 7;
  const ziel = el("div", { class: "vt", id: "vt" }, el("div", { class: "sehrleise" }, "…"));
  const wahl = el("div", { class: "reiter anl-tage vt-tage" }, [7, 30].map(n => el("button", { type: "button", class: n === tage ? "an" : "", "data-tage": n,
    onclick: () => { zustand.vtTage = n; zeige("betrieb", true); } }, t("anl_tage", { n }))));
  m.append(el("h2", {}, t("vt_titel"), hilfeKnopf("verbrauch")), wahl, ziel);
  holen("/api/verbrauch/tokens?tage=" + tage).then(d => vtZeichnen(ziel, d))
    .catch(e => ziel.replaceChildren(el("div", { class: "leer" }, String(e.message || e))));
}
function vtZeichnen(ziel, d) {
  zustand.vtDaten = d;                                   /* A2355: der jüngste Stand – auch für Knöpfe aus einem älteren Neubau */
  const k = d.kosten || {}, w = d.warten, l = d.limits;
  const karte = (art) => { const x = k[art] || {}; return btKarte(t("vt_k_" + art), x.n ? vtGeld(x.median) : "–",
    x.n ? t("vt_k_median_n", { n: x.n }) : t("vt_k_keine"), { schluessel: "vt-" + art }); };
  const lz = l ? l.zeilen : [];
  ziel.replaceChildren(el("div", { class: "messer zeile-reveal" }, karte("headless"), karte("fenster"),
    btKarte(t("vt_k_warten"), w && w.pakete ? vtDauer(w.median_s) : "–", w && w.pakete
      ? t("vt_k_warten_u", { n: w.pakete, a: vtDauer(w.phasen.vor_start), b: vtDauer(w.phasen.nach_abgabe) }) : t("vt_k_keine"), { schluessel: "vt-warten" }),
    btKarte(t("vt_k_limits"), l ? String(lz.length) : "–", lz.length ? t("vt_k_limits_u", { x: vtZeit(lz[0].zeit_utc) }) : t("vt_k_limits_keine"),
      { schluessel: "vt-limits" })));
  const teil = VT_TEILE.includes(zustand.vtTeil) ? zustand.vtTeil : "pakete";
  const inhalt = el("div", { class: "vt-inhalt" });
  const reiter = el("div", { class: "reiter vt-teile" }, VT_TEILE.map(x => el("button", { type: "button", class: x === teil ? "an" : "", "data-teil": x,
    onclick: ev => {                                     /* A2355: Behälter beim Klick suchen (stiller Tausch, Regel 10) */
      const vt = ev.currentTarget.closest(".vt");
      zustand.vtTeil = x; vt.querySelectorAll(".vt-teile button").forEach(b => b.classList.toggle("an", b.dataset.teil === x));
      vtInhalt(vt.querySelector(".vt-inhalt"), zustand.vtDaten || d, x); } },
    t("vt_t_" + x))));
  ziel.append(reiter, inhalt);
  vtInhalt(inhalt, d, teil);
}
function vtInhalt(ziel, d, teil) {
  const fehlt = d[teil === "agenten" ? "agenten" : teil] == null;
  if (fehlt) { ziel.replaceChildren(el("div", { class: "leer" }, t("vt_fehlt"))); return; }
  ({ pakete: vtPakete, agenten: vtAgenten, warten: vtWarten, limits: vtLimits, eignung: vtEignung }[teil])(ziel, d);
}
function vtRoh(z) {
  const roh = ["eingabe", "cache_schreiben", "cache_lesen", "ausgabe", "denken"];
  if (!z.headless && roh.every(r => z[r] == null)) return el("div", { class: "sehrleise vt-roh" }, t("vt_roh_luecke"));
  return el("div", { class: "vt-roh" }, roh.map(r => el("span", {}, el("span", { class: "sehrleise" }, t("vt_roh_" + r)), " ",
    z[r] == null ? vtLuecke() : el("b", {}, vtZahl(z[r])))));
}
function vtPakete(ziel, d) {
  const alle = d.pakete;
  if (!alle.length) { ziel.replaceChildren(el("div", { class: "leer" }, t("vt_leer"))); return; }
  const wer = z => z.headless ? t("vt_headless") : (z.agent || "–");
  const namen = [...new Set(alle.map(wer))].sort();
  const auswahl = el("select", { class: "vt-wahl", "aria-label": t("vt_s_agent") }, el("option", { value: "" }, t("vt_alle_agenten")),
    namen.map(n => el("option", { value: n }, n)));
  auswahl.value = namen.includes(zustand.vtAgent) ? zustand.vtAgent : "";
  const tab = el("div", { class: "vt-paket-liste" });
  /* A2355: die Auswahl füllt die Liste, die beim Wechsel neben ihr steht (stiller Tausch, Regel 10) */
  const fuellen = (tab, wert) => {
    const zs = alle.filter(z => !wert || wer(z) === wert);
    tab.replaceChildren(tabelle(["vt_s_paket", "vt_s_agent", "vt_s_modell", "vt_s_kosten", "vt_s_runden", "vt_s_cache"], zs.map(z => [
      el("details", { class: "vt-paket" }, el("summary", {}, el("span", { class: "ref" }, kennung("A", z.aufgabe_id)), " ", z.titel), vtRoh(z)),
      wer(z), vtModell(z.modell), vtGeld(z.usd), z.runden == null ? vtLuecke() : vtZahl(z.runden),
      z.cache_anteil == null ? vtLuecke() : vtProzent(z.cache_anteil)]), "vt-tab vt-pakete"));
  };
  auswahl.onchange = ev => { const a = ev.currentTarget; zustand.vtAgent = a.value; fuellen(a.closest(".vt-inhalt")?.querySelector(".vt-paket-liste") || tab, a.value); };
  fuellen(tab, auswahl.value);
  ziel.replaceChildren(el("div", { class: "vt-filter" }, auswahl), tab, vtFuss(t("vt_lk_pakete")));
}
function vtAgenten(ziel, d) {
  if (!d.agenten.length) { ziel.replaceChildren(el("div", { class: "leer" }, t("vt_leer"))); return; }
  ziel.replaceChildren(tabelle(["vt_s_agent", "vt_s_art", "vt_s_pakete", "vt_s_median", "vt_s_summe", "vt_s_cache"], d.agenten.map(a => [
    a.art === "headless" ? t("vt_headless") : a.agent, t("vt_art_" + a.art), vtZahl(a.pakete), vtGeld(a.median), vtGeld(a.summe),
    a.cache_anteil == null ? vtLuecke() : vtProzent(a.cache_anteil)]), "vt-tab vt-agenten"), vtFuss(t("vt_lk_agenten")));
}
function vtWarten(ziel, d) {
  const w = d.warten;
  if (!w.gruende.length) { ziel.replaceChildren(el("div", { class: "leer" }, t("vt_leer_warten"))); return; }
  const ges = w.summe_s || 1;
  ziel.replaceChildren(
    el("p", { class: "leise" }, t("vt_warten_summe", { x: vtDauer(w.summe_s), n: w.pakete, a: vtDauer(w.phasen.vor_start), b: vtDauer(w.phasen.nach_abgabe) })),
    tabelle(["vt_s_grund", "vt_s_summe", "vt_s_anteil"], w.gruende.map(g => [t("vt_g_" + g.grund), vtDauer(g.s),
      el("span", { class: "anl-anteil" }, el("i", { style: `width:${Math.max(1, Math.round(g.s / ges * 100))}%` }), ` ${Math.round(g.s / ges * 100)} %`)]), "vt-tab vt-warten"),
    vtFuss(t("vt_lk_warten")));
}
function vtLimits(ziel, d) {
  const l = d.limits, aus = l.nicht_freigeschaltet;
  const gesperrt = typeof aus === "number" ? (aus ? t("vt_lk_limits_n", { n: aus }) : null)
    : aus.length ? t("vt_lk_limits_namen", { x: aus.join(", ") }) : null;
  ziel.replaceChildren(l.zeilen.length
    ? tabelle(["vt_s_zeit", "vt_s_projekt", "vt_s_agent", "vt_s_was", "vt_s_fehler"], l.zeilen.map(z => [vtZeit(z.zeit_utc),
        z.projekt || t("vt_anderes_projekt"), z.agent || "–", vtLimitArt(z), z.fehler ? el("span", { class: "mono sehrleise vt-fehler" }, z.fehler) : "–"]), "vt-tab vt-limits")
    : el("div", { class: "leer" }, t("vt_leer_limits")),
    vtFuss(gesperrt, t("vt_lk_limits")));
}
function vtEignung(ziel, d) {
  const e = d.eignung;
  if (!e.zeilen.length) { ziel.replaceChildren(el("div", { class: "leer" }, t("vt_leer"))); return; }
  const typ = x => { const k = "vt_typ_" + String(x).replace(/-/g, "_"); const s = t(k); return s === k ? x : s; };
  ziel.replaceChildren(tabelle(["vt_s_modell", "vt_s_typ", "vt_s_n", "vt_s_ohne", "vt_s_kosten_med", "vt_s_dauer_med"], e.zeilen.map(z => [
    vtModell(z.modell), typ(z.pakettyp), vtZahl(z.n), z.genug ? (vtProzent(z.ohne_anteil) || "–") : el("span", { class: "sehrleise" }, t("vt_zu_wenige")),
    vtGeld(z.kosten_median), vtDauer(z.dauer_median_s)]), "vt-tab vt-eignung"), vtFuss(t("vt_lk_eignung", { n: e.min_n })));
}
/* A2381 (Punkt 1): was früher unten im Leitstand stand – Rechner/Warteschlange/Vorziehen und Sitzungen hier, Dienst unter Gesundheit,
   Wochenlimit unter Verbrauch. Die Werte kommen aus /api/start (zustand.start), wie vorher im Leitstand. */
function btSteuerung(teile, id) {
  const d = zustand.start; if (!d) return null;
  const f = steuerungTeil(d, teile);
  return f.length ? el("section", { class: "steuerung bt-steuerung", id }, ...f) : null;
}
function btRechner(m, d, s) {
  const st = btSteuerung(["rechner", "sitz"], "bt-steuerung");
  if (st) m.append(st);
  const r = s.rechner || {};
  const lw = (r.laufwerke || []).length ? r.laufwerke : [{ laufwerk: "", frei_gb: d.speicher.frei, gesamt_gb: d.speicher.gesamt,
    frei_prozent: d.speicher.frei && d.speicher.gesamt ? d.speicher.frei / d.speicher.gesamt * 100 : null, stufe: d.speicher.frei != null && d.speicher.frei < 8 ? "gelb" : null }];
  m.append(el("div", { class: "messer zeile-reveal" }, lw.map(x => btKarte(x.laufwerk ? t("bt2_laufwerk", { x: x.laufwerk }) : t("speicher_frei"),
    x.frei_gb == null ? "?" : t("bt2_frei", { n: zahlKurz(x.frei_gb) }), x.gesamt_gb ? t("bt2_von", { n: zahlKurz(x.gesamt_gb) }) : "",   /* A2213: Komma auf Deutsch */
    { farbe: x.stufe === "rot" ? "rot" : x.stufe === "gelb" ? "bernstein" : "", balken: x.frei_prozent == null ? null : 100 - x.frei_prozent, schluessel: "laufwerk" }))));
  if (!API) m.append(el("div", { style: "margin:4px 0 8px" }, el("button", { class: "knopf" + (lw.some(x => x.stufe) ? " haupt" : ""), type: "button", id: "bt-aufraeumen",
    onclick: async () => { zustand.einstGruppe = "pc"; zustand.einstOffen = true; await zeige("einstellungen");   /* „Dieser PC“ (Gruppen ab A2166) */ const x = $("#e-aufraeumen"); if (x) { x.open = true; x.scrollIntoView({ block: "center" }); } } }, t("bt2_aufraeumen"))));
  const tr = r.temp_reste;                            /* A2370: nur der Wert – die AMW räumt selbst (B2955) */
  if (tr && !API) m.append(el("div", { class: "bt-temp", id: "bt-temp", title: tr.ordner || "", style: "margin:4px 0 8px;display:flex;flex-wrap:wrap;gap:6px 10px;align-items:baseline" },
    el("span", { class: "leise" }, t("bt2_temp")), el("b", {}, `${zahlKurz(tr.bytes / 2 ** 30)} GB`)));
  const si = r.sicherungen || [];
  /* A2369 (B2951): Tagessicherung im Dienst – „zuletzt heute 03:00 · nächste morgen 03:00 · 7 Tage behalten“ (A2460: Tage nach B3002) */
  const ts = r.tagessicherung;
  const tagUhr = z => { const x = new Date(z), h = new Date(); h.setHours(0, 0, 0, 0);
    const d = Math.round((new Date(x).setHours(0, 0, 0, 0) - h) / 864e5);
    const uhr = x.toLocaleTimeString(gebiet(), { hour: "2-digit", minute: "2-digit" });
    return d === 0 ? t("bt2_ts_heute", { x: uhr }) : d === 1 ? t("bt2_ts_morgen", { x: uhr }) : d === -1 ? t("bt2_ts_gestern", { x: uhr })
      : x.toLocaleString(gebiet(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }); };
  const tsZeile = ts ? el("p", { class: "leise", id: "bt-tagessicherung" }, [ts.zuletzt ? t("bt2_ts_zuletzt", { x: tagUhr(ts.zuletzt) }) : t("bt2_ts_noch_keine"),
    t("bt2_ts_naechste", { x: tagUhr(ts.naechste) }), t("bt2_ts_behalten", { n: ts.behalten })].join(" · ")) : null;
  /* A2460 (KR14): letzte Aufräum-Runde – wann, wie viele, wie groß; vor der Freigabe nur, dass sie wartet */
  const au = r.aufraeumen;
  const auZeile = au && !API ? el("p", { class: "leise", id: "bt-aufraeumen-stand" }, !au.frei ? t("bt2_aufr_frei")
    : au.zeit_utc ? t("bt2_aufr", { x: tagUhr(au.zeit_utc), n: au.anzahl, g: zahlKurz(au.bytes / 2 ** 30) }) : t("bt2_aufr_noch")) : null;
  m.append(...[el("h2", {}, t("bt2_sicherungen")), tsZeile, auZeile, si.length
    ? tabelle(["bt2_k_sicherung", "bt2_k_groesse", "bt2_k_alter"], si.map(x => [new Date(x.zeit).toLocaleString(gebiet(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }),
      `${zahlKurz(x.bytes / 2 ** 20)} MB`, seit(new Date(x.zeit).toISOString())]))
    : ts ? null : el("div", { class: "leer" }, t("bt2_keine_sicherung"))].filter(Boolean));   /* A2369 (P1161): mit Tagessicherungs-Zeile kein „keine Sicherung“ darunter */
  const punkt = z => el("span", {}, el("span", { class: "punkt " + (z === "laeuft" ? "gruen" : z === "aus" ? "rot" : "") }), " ", t("sz_" + z));
  m.append(el("h2", {}, t("server"), hilfeKnopf("server")), (d.server || []).length
    ? tabelle(["k_name", "k_port", "k_zustand", "k_seit", "k_zustaendig", "k_neustart", "k_ausfaelle"],
        d.server.map(x => [x.name, x.port, punkt(x.zustand), seit(x.seit_utc), x.zustaendig, x.neustart ? t("ja") : t("nein"), x.ausfaelle]))
    : el("div", { class: "leer" }, t("keine_server")));
  kiTeil(m, d.ki || { kis: [] });                      /* Lokale KI – hierher aus dem alten Betrieb (TL #34210) */
}
function btGesundheit(m, d, s) {
  const teile = (d.gesundheit?.teile || []);
  const steht = !teile.length || teile.every(x => x.zustand === "aus" || x.zustand === "rot");
  const haengt = teile.filter(x => x.zustand === "rot" || x.zustand === "gelb").length;
  const db_ = s.datenbank, ah = s.ausser_haus;
  m.append(el("div", { class: "messer zeile-reveal" },
    btKarte(t("bt2_dienst"), steht ? t("bt2_steht") : haengt ? t(haengt === 1 ? "bt2_haengt1" : "bt2_haengt", { n: haengt }) : t("bt2_laeuft"),
      steht ? t("bt2_steht_h") : haengt ? teile.filter(x => x.zustand === "rot" || x.zustand === "gelb").map(x => t("gs_" + x.teil)).join(", ") : t("bt2_laeuft_h"),
      { farbe: steht ? "rot" : "", schluessel: "dienst" }),
    btKarte(t("bt2_datenbank"), !db_ || db_.ok == null ? "–" : db_.ok ? t("bt2_db_ok") : t("bt2_db_fehler"),
      db_ ? t("bt2_geprueft", { x: btUhr(db_.geprueft_utc) }) : "", { schluessel: "datenbank" }),
    btKarte(t("bt2_ausser_haus"), ah && ah.eingerichtet ? (ah.zeit_utc ? zeit(ah.zeit_utc) : "–") : t("bt2_nicht_eingerichtet"),
      ah && ah.eingerichtet ? "" : t("bt2_ausser_haus_h"), { schluessel: "ausser-haus" })));
  const dienst = btSteuerung(["wacht"], "bt-dienst-feld");             /* A2381: „Dienst neu starten“ hier statt im Leitstand */
  if (dienst) m.append(dienst);
  gesundheitTeil(m, d.gesundheit);                    /* Teile des Dienstes: Herzschlag je Teil (A1655) */
  m.append(el("details", { class: "bt-protokoll" }, el("summary", {}, t("protokoll")),   /* zugeklappt (TL #34210) */
    el("pre", { class: "log" }, (d.log || []).join("\n") || t("leer"))));
}
/* Lokale KI: Kachel je KI, Modelle mit Freigabe, Vorlagen, Aufträge (eine Ansicht der gemeinsamen Lauf-Schlange) */
function kiTeil(m, k) {
  m.append(el("h2", {}, t("ki"), pcMarke(), hilfeKnopf("lokale-ki")), el("p", { class: "sehrleise", style: "font-size:12px;margin:-4px 0 10px" }, t("ki_erkl")));
  if (!k.kis.length) { m.append(el("div", { class: "leer" }, t("ki_keine"))); return; }
  m.append(el("div", { class: "messer" }, k.kis.map(x => el("div", { class: "karte" },
    el("div", { class: "leise" }, `${x.name} · ${x.art}`),
    el("div", { class: "wert", style: "font-size:22px" }, el("span", { class: "punkt " + ({ an: "gruen", belegt: "bernstein", aus: "rot", gestoert: "rot" }[x.zustand] || "") }), " ", t("kiz_" + x.zustand)),
    el("div", { class: "sehrleise" }, [x.schnittstelle + (x.version ? " " + x.version : ""), x.geladen.length ? t("ki_geladen", { x: x.geladen.join(", ") }) : null,
      x.wartend ? t("ki_wartend", { n: x.wartend }) : null].filter(Boolean).join(" · ")),
    x.betrieb ? el("div", { class: "sehrleise", title: x.betrieb === "bedarf" ? t("ki_bedarf_h") : "" },
      [t(x.betrieb === "immer" ? "ki_immer" : "ki_bedarf"), x.von_amw && x.betrieb === "bedarf" ? t("ki_von_amw", { n: x.leerlauf_min }) : null].filter(Boolean).join(" · ")) : null,
    el("div", { class: "sehrleise" }, t("ki_darf", { x: x.darf.length ? ", " + x.darf.join(", ") : "" }))))));
  const frei = x => el("span", {}, el("span", { class: "etikett " + ({ frei: "gruen", gesperrt: "rot", offen: "bernstein" }[x.freigabe] || "") }, t("kif_" + x.freigabe)),
    x.freigabe_grund ? el("span", { class: "sehrleise" }, " " + x.freigabe_grund) : null);
  if (k.modelle.length) m.append(el("h3", { class: "ki-kopf" }, t("ki_modelle")), tabelle(["k_ki", "k_modell", "k_lizenz", "k_kommerziell", "k_freigabe"],
    k.modelle.map(x => [x.ki, el("span", {}, x.name, x.datei && x.datei !== x.name ? el("div", { class: "sehrleise mono" }, x.datei) : null),
      (x.lizenz || "?") + (x.nutzungsregeln ? " · " + t("ki_regeln") : ""), x.kommerziell, frei(x)])));
  if (k.vorlagen.length) m.append(el("h3", { class: "ki-kopf" }, t("ki_vorlagen"),
    el("span", { class: "sehrleise", style: "font-size:12px;font-weight:400;margin-left:8px" }, t("ki_vorlagen_h"))), tabelle(["k_ki", "k_name", "k_text", "k_von"],
    k.vorlagen.map(v => [v.ki, v.name, v.beschreibung || "", v.von])));
  const zustandEt = x => el("span", { class: "etikett " + ({ fertig: "gruen", fehler: "rot", laeuft: "bernstein" }[x.zustand] || ""), title: x.fehler || x.fortschritt || "" }, t("kia_" + x.zustand));
  m.append(el("h3", { class: "ki-kopf" }, t("ki_auftraege")), k.auftraege.length
    ? tabelle(["k_lauf", "k_ki", "k_auftraggeber", "k_auftrag", "k_zustand", "k_ergebnis"], k.auftraege.map(x => [`L${x.lauf_id}`,
        `${x.ki} · ${x.modell || x.vorlage || ""}`, x.auftraggeber, x.titel || x.prompt, zustandEt(x),
        x.dokumente.length ? el("span", {}, x.dokumente.map(n => el("a", { class: "verweis", style: "margin-right:6px", onclick: () => dokumentDialog(n) }, kennung("D", n))))
          : el("span", { class: "sehrleise" }, x.fehler || x.fortschritt || "")]))
    : el("div", { class: "leer" }, t("ki_keine_auftraege")));
}
function tabelle(kopf, zeilen, art = "") {
  const namen = kopf.map(k => k.startsWith("#") ? k.slice(1) : t(k));                  /* A2306: data-k – Handy-Zeilenliste nennt die Spalte */
  return el("div", { class: "tab-huelle" + (art ? " " + art : "") }, el("table", { class: "tab" }, el("thead", {}, el("tr", {}, namen.map(n => el("th", {}, n)))),
    el("tbody", {}, zeilen.map(z => el("tr", {}, z.map((w, i) => el("td", { "data-k": namen[i] || "" }, w ?? "")))))));
}

