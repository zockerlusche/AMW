/* A2941 (TH200 F und G, Muster D3911/A2935): Projektweg › 3 Feinplanung und 4 Umsetzung – Liste + Seitenfenster wie Schritt 1 und 2,
   nur die Ebene wechselt (Arbeitsgang). Die Daten kommen aus amw/schritt_fein_umsetzung.py (d.fein_schritt, d.umsetzung_schritt).
   3: rollend nur der nächste Meilenstein (oder der, den „Für dich“, die Suche oder ein Klick unter „Weitere“ öffnet) – Kopf „TH › M Titel · n Arbeitsgänge“, die Summe (Anzahl · Headless-Anteil · Agentenzeit ·
      Kosten), die Arbeitsgänge in Stufen (nacheinander; innerhalb gleichzeitig), Knöpfe „Überarbeiten lassen“ und „Umsetzung starten“;
      weitere geplante eingeklappt darunter; ohne geplanten Meilenstein leer (TH156 Regel 4). Seitenfenster: alle Felder aus F3, Ergänzung → Hinweis an den Planer.
   4: nur laufende Meilensteine – TH › M · Titel · „x von y“ · ⚠ mit Grund; aufgeklappt (erst dann geladen, G9) die Arbeitsgänge in
      den Stufen der Feinplanung mit Nr · Titel · Zustand. Keine Knöpfe (G6), kein Agent in der Zeile (G5: im Seitenfenster).
      Zurückgestellte stehen eingeklappt unten mit „Fortsetzen“ (pwZurueck, der Weg aller Schritte). Laufende Pflege steht nicht hier,
      sondern neben dem Projektweg (pwPflege, A3025). */
const fuDarf = () => !API || darfFreigeben();                             /* online nur System-Admins (A2224), wie die Freigaben */
const fuBezug = (th, m) => [th ? kennung("TH", th.th) + (th.weitere ? ` +${th.weitere}` : "") : null, m].filter(Boolean).join(" › ");
const fuStunden = h => typeof h === "number" ? t("fu_h", { x: (Math.round(h * 10) / 10).toLocaleString(gebiet()) }) : null;
const fuUsd = x => typeof x === "number" ? `${x.toFixed(2)} $` : null;
const fuZustand = a => a.zustand ? el("span", { class: "fu-zustand " + a.zustand, title: a.grund || null, "data-zustand": a.zustand },
  t("fu_z_" + a.zustand) + (a.grund && a.zustand === "gesperrt" ? ` (${a.grund})` : "")) : null;
function fuSumme(s) {
  return el("div", { class: "pjw-werte fu-summe" }, el("span", {}, pwN("fu_arbeitsgaenge", s.anzahl)),
    s.headless_anteil != null ? el("span", {}, t("fu_headless_anteil", { x: Math.round(s.headless_anteil * 100) })) : null,
    s.agentenzeit_h ? el("span", {}, t("fu_agentenzeit", { x: fuStunden(s.agentenzeit_h) })) : null, s.usd != null ? el("span", {}, fuUsd(s.usd)) : null);
}
/* die Stufen als eine Liste je Stufe – rechts in 3 Agent, Größe und Dauer, in 4 der Zustand */
function fuStufen(stufen, umsetzung, bogen) {
  const gew = zustand.pwFenster;
  return el("div", { class: "fu-stufen" }, stufen.map(s => el("div", { class: "fu-stufe", "data-stufe": s.stufe },
    el("div", { class: "fu-stufe-titel sehrleise" }, t("fu_stufe", { n: s.stufe })),
    pwListe(s.arbeitsgaenge.map(a => ({ nr: kennung("A", a.id), titel: a.titel,
      attr: { "data-paket": a.id, role: "button", tabindex: "0", class: "pjw-zeile fu-ag" + (gew?.art === "fuag" && gew.id === a.id ? " gewaehlt" : "") },
      rk: umsetzung ? null : "sehrleise",
      rechts: umsetzung ? [fuZustand(a)] : [[a.headless ? t("fu_headless") : t("fu_fenster"), a.groesse, fuStunden(a.agentenzeit_h)].filter(Boolean).join(" · ")],
      klick: () => pwOeffne({ art: "fuag", id: a.id, bogen })})), "fu-liste"))));
}
/* gezeigt: der aus „Für dich“, der Suche oder per Klick – sonst der nächste mit Plan, Planer oder Fehler, sonst der erste */
const fuGezeigt = d => { const ms = d.fein_schritt.meilensteine; return ms.find(m => m.bogen === zustand.pwMs) || ms.find(m => m.stand !== "leer") || ms[0]; };
function pwFein(d) {
  const n = fuGezeigt(d), teile = pwFeinDich().map(x => pwEntscheidung(d, x));   /* A2705: Entscheidungen mit Knopf */
  if (!n) return [...teile, el("div", { class: "leer fu-nichts" }, t("fu_nichts"))];   /* A3040 (TH200 F): leise „Nichts zu planen.“ */
  pwKopfZusatz = el("div", { class: "pjw-zaehler fu-kopf" }, el("span", { class: "pjw-pfad sehrleise" }, fuBezug(n.thema, pwM(n))),
    el("a", { class: "verweis fu-ms", "data-bogen": n.bogen, onclick: () => pwOeffne({ art: "bogen", id: n.bogen }) }, n.titel),
    n.stand === "entwurf" ? el("span", { class: "leise" }, "· " + pwN("fu_arbeitsgaenge", n.anzahl)) : null,
    pwZurueckN(d, "fein") ? el("span", { class: "leise" }, pwZurueckZahl(d, "fein")) : null);   /* A2731: die Zahl steht auch im Kopf */
  const k = n.knoepfe;
  if (k && fuDarf()) pwHaupt = el("span", { class: "sg-knoepfe fu-knoepfe", "data-bogen": n.bogen },   /* data-bogen: sonst behält der stille Tausch (isEqualNode) den Knopf des vorigen Meilensteins */
    el("button", { class: "knopf fu-ueberarbeiten", type: "button", "data-bogen": n.bogen, onclick: () => fuUeberarbeiten(n, t("fu_ueberarbeiten_frage", { m: pwM(n) }), "") }, t("pjw_ueberarbeiten")),
    k.starten ? el("button", { class: "knopf haupt fu-starten", type: "button", "data-bogen": k.starten.bogen,
      onclick: () => pwTun(k.starten.weg, { bogen: k.starten.bogen }, t("fu_ok_gestartet", { m: pwM(n) })) }, t("fu_starten")) : null);
  else if (k) pwHaupt = nurAdminOnline("span");                           /* A2224: online statt der Knöpfe der Satz */
  teile.push(...pwSpecFreigaben(d, n));                                    /* A2863: eine vorgelegte Spezifikation mit ihrem Knopf */
  if (n.stand === "laeuft") teile.push(el("div", { class: "leer" }, t("fu_f_laeuft", { m: pwM(n) })));
  if (n.stand === "fehler") teile.push(el("div", { class: "pjw-fehler" }, el("b", {}, t("pjw_f_fehler", { n: n.nr, f: n.fassung || 1 })),
    el("ul", {}, (n.fehler || []).slice(0, 8).map(g => el("li", {}, t("pjw_fx_" + g.art, g.x))))));
  if (n.anzahl && n.stand !== "laeuft") teile.push(fuSumme(n.summe), fuStufen(n.stufen, false, n.bogen));
  const weitere = d.fein_schritt.meilensteine.filter(m => m !== n);
  const specOffen = weitere.some(m => pwSpecFreigaben(d, m).length);     /* wartet dort eine Freigabe, steht ihr Knopf offen da */
  if (weitere.length) teile.push(el("details", { class: "pjw-wartet fu-weitere", open: specOffen || null }, el("summary", {}, t("fu_weitere", { n: weitere.length })),
    pwListe(weitere.map(m => ({ nr: pwM(m), titel: [m.titel, ...pwSpecFreigaben(d, m)], attr: { "data-bogen": m.bogen }, rk: "sehrleise",
      rechts: [m.stand === "laeuft" ? t("fu_planer_schreibt") : m.anzahl ? pwN("fu_arbeitsgaenge", m.anzahl) : null],
      klick: () => { zustand.pwMs = m.bogen; zustand.pwFenster = null; pwStand = null; zeige("projektweg", true); } })))));
  return teile;
}
async function fuUeberarbeiten(n, frage, vorne) {                        /* Hinweis an den Feinplaner – er legt eine neue Fassung vor */
  const x = await rueckfrage(frage, { ja: t("pjw_ueberarbeiten"), eingabe: t("pjw_ergaenzen_ph"), pflicht: true });
  if (x) pwTun("/api/meilenstein/fein-neu", { bogen: n.bogen, hinweis: vorne + x }, t("pjw_ok_ueberarbeiten"));
}
/* 4 Umsetzung: je laufendem Meilenstein eine Zeile; aufgeklappt lädt sie ihre Arbeitsgänge (G9) */
const fuAuf = () => (zustand.fuAuf ||= []);                              /* aufgeklappte Meilensteine (Nummern der Bögen) */
const fuGeladen = {};                                                    /* Meilenstein → zuletzt geladene Arbeitsgänge (für das Seitenfenster) */
function pwUmsetzung(d) {
  const u = d.umsetzung_schritt, teile = [];
  const ums = (zustand.start?.pw_dich_ms || {}).umsetzung || {};          /* A2705: was auf dich wartet, mit seinem Knopf */
  teile.push(...Object.values(ums).flat().map(x => pwEntscheidung(d, x)));
  if (!u.meilensteine.length) return [...teile, el("div", { class: "leer" }, t("pjw_u_leer"))];
  teile.push(el("div", { class: "pjw-liste fu-ums-liste" }, u.meilensteine.map(m => {
    const auf = fuAuf().includes(m.bogen), h = m.hinweis;
    const kopf = el("button", { type: "button", class: "pjw-zeile fu-ums-kopf", "aria-expanded": auf ? "true" : "false",
      onclick: () => { zustand.fuAuf = auf ? fuAuf().filter(b => b !== m.bogen) : [...fuAuf(), m.bogen]; pwStand = null; zeige("projektweg", true); } },
      el("span", { class: "pjw-nr fu-bezug" }, fuBezug(m.thema, pwM(m))), el("span", {}, m.titel),   /* G: TH › M Titel – ohne Thema nur M */
      el("span", { class: "pjw-rechts" }, h ? el("span", { class: "fu-warn", title: h.grund, "aria-label": h.grund }, h.zeichen) : null,
        el("span", { class: "sehrleise fu-fortschritt" }, t("fu_fortschritt", { x: m.fortschritt.x, y: m.fortschritt.y })), el("span", { class: "pjw-pfeil sehrleise" }, auf ? "▾" : "▸")));
    const platz = auf ? el("div", { class: "fu-ums-inhalt", "data-bogen": m.bogen }, h ? el("div", { class: "leise fu-warn-grund" }, `${h.zeichen} ${h.grund}`) : null,
      fuGeladen[m.bogen] ? fuStufen(fuGeladen[m.bogen].stufen, true, m.bogen) : el("div", { class: "sehrleise" }, t("pjw_laedt"))) : null;
    if (auf) fuLaden(u.weg, m.bogen);
    return el("section", { class: "fu-ums" + (auf ? " auf" : ""), "data-bogen": m.bogen }, kopf, platz);
  })));
  return teile;
}
/* A3025 (TH200 B5/K3): Laufende Pflege – eigener, eingeklappter Bereich neben dem Projektweg (unter dem gewählten Schritt, auf jeder
   Kachel). Kein Schritt, keine Knöpfe, keine Abnahme: je Meilenstein TH › M · Titel · „x von y“ · ⚠ mit Grund, wie in Schritt 4. */
function pwPflege(d) {
  const p = d.umsetzung_schritt?.pflege || [];
  if (!p.length) return null;
  return el("details", { class: "pjw-wartet pjw-pflege" }, el("summary", {}, t("pjw_pflege_titel", { n: p.length })),
    ...p.map(m => el("div", { class: "pjw-zg-zeile", "data-bogen": m.bogen },
      el("div", {}, el("span", { class: "pjw-pfad sehrleise" }, fuBezug(m.thema, pwM(m))), " ", el("span", {}, m.titel)),
      el("div", { class: "leise" }, [m.hinweis ? `${m.hinweis.zeichen} ${m.hinweis.grund}` : null,
        t("fu_fortschritt", { x: m.fortschritt.x, y: m.fortschritt.y })].filter(Boolean).join(" · ")))));
}
async function fuLaden(weg, bogen) {
  let x; try { x = await holen(`${weg}?bogen=${bogen}`); } catch (e) {
    document.querySelectorAll(`#inhalt .fu-ums-inhalt[data-bogen="${bogen}"]`).forEach(p => p.lastChild?.replaceWith(el("div", { class: "leer" }, t("fehler", { x: e.message || e }))));
    return; }
  const alt = JSON.stringify(fuGeladen[bogen] || null);
  fuGeladen[bogen] = x;
  if (alt === JSON.stringify(x)) return;
  document.querySelectorAll(`#inhalt .fu-ums-inhalt[data-bogen="${bogen}"]`).forEach(p => p.lastChild?.replaceWith(fuStufen(x.stufen, true, bogen)));
  pwGesuchtZeigen();
  if (zustand.pwFenster?.art === "fuag" && zustand.pwFenster.bogen === bogen) pwFensterZeichnen();
}
/* Seitenfenster eines Arbeitsgangs: in 3 die Felder aus F3 und „Bearbeiten“ (Hinweis an den Planer), in 4 dazu Zustand, Agent, Verlauf */
function pwArbeitsgangFenster(d, w) {
  const n = d.fein_schritt.meilensteine.find(m => m.stufen.some(s => s.arbeitsgaenge.some(a => a.id === w.id)));
  const ausFein = n?.stufen.flatMap(s => s.arbeitsgaenge).find(a => a.id === w.id);
  const a = ausFein || (fuGeladen[w.bogen]?.stufen || []).flatMap(s => s.arbeitsgaenge).find(x => x.id === w.id);
  if (!a) return null;
  const wert = (titel, x) => x ? pwFeld(titel, el("div", {}, x)) : null;  /* fehlt ein Wert, bleibt die Stelle leer */
  const agent = [a.headless ? t("fu_headless") : t("fu_fenster"), !ausFein && a.agent ? a.agent : null].filter(Boolean).join(" · ");
  const ziel = a.ziel ? (a.ziel_mehr ? pwAuftragMehr({ id: a.id, auftrag: a.ziel }) : a.ziel) : null;
  const verlauf = ausFein ? null : el("details", { class: "pjw-sf-feld fu-verlauf", ontoggle: e => e.target.open && fuVerlauf(e.target, a.id) },
    el("summary", {}, t("pjw_verlauf")), el("div", { class: "sehrleise" }, t("pjw_laedt")));
  return pwSeitenfenster({ nr: kennung("A", a.id), titel: a.titel,
    meta: [a.thema ? fuBezug(a.thema) + (a.thema.name ? " " + a.thema.name : "") : null, ausFein ? null : t("fu_z_" + a.zustand)].filter(Boolean).join(" · "),
    knoepfe: [ausFein && n.knoepfe && fuDarf() ? pwKnopf(t("th2_h_bearbeiten"),
      () => fuUeberarbeiten(n, t("fu_ergaenzen_frage", { a: kennung("A", a.id) }), kennung("A", a.id) + ": ")) : null],
    hinweis: !ausFein && a.grund ? `${a.zustand === "gesperrt" ? t("fu_z_gesperrt") : t("fu_z_nachbessern")}: ${a.grund}` : null,
    inhalt: [wert(t("pjw_ziel"), ziel), wert(t("fu_agent"), [agent, a.fenster_grund ? t("fu_fenster_grund", { x: a.fenster_grund }) : null].filter(Boolean).join(" – ")),
      wert(t("pjw_modell"), a.modell), wert(t("fu_denkstufe"), a.effort), wert(t("fu_skill"), a.skill), wert(t("pjw_groesse"), a.groesse),
      wert(t("fu_dauer"), fuStunden(a.agentenzeit_h)), wert(t("pjw_kosten"), fuUsd(a.usd)), wert(t("pjw_dateien"), a.dateien),
      a.nach.length ? pwFeld(t("fu_nach"), a.nach.map(x => el("div", {}, `${kennung("A", x.id)} ${x.titel}`))) : null,
      wert(t("fu_pruefbefehl"), a.pruefbefehl ? el("code", {}, a.pruefbefehl) : null),
      ausFein && n.warum ? pwFeld(t("fu_warum"), el("div", { class: "pjw-thementext" }, n.warum), { auf: false }) : null,
      verlauf, bspFeld("A", a.id)],
    zu: fuZu, attr: { "data-paket": a.id } });
}
async function fuVerlauf(platz, id) {
  try { const x = await holen(`/api/aufgabe?id=${id}`);
    const v = x.verlauf || [];
    platz.lastChild.replaceWith(v.length ? el("ul", {}, v.map(e => el("li", {}, [e.zeit_utc ? zeit(e.zeit_utc) : null, e.von, e.kurz].filter(Boolean).join(" · "))))
      : el("div", { class: "sehrleise" }, "–"));
  } catch (e) { platz.lastChild.replaceWith(el("div", { class: "leer" }, t("fehler", { x: e.message || e }))); }
}
function fuZeileWahl(w) {                                                 /* die offene Zeile ist markiert – sofort, wie Schritt 1 */
  document.querySelectorAll("#inhalt .fu-ag").forEach(z => z.classList.toggle("gewaehlt", w?.art === "fuag" && z.dataset.paket === String(w.id)));
}
function fuZu() { zustand.pwFenster = null; document.getElementById("pjw-fenster")?.remove(); fuZeileWahl(null); }
document.addEventListener("keydown", e => {                               /* Zeile mit Enter/Leertaste öffnen (role=button), wie Schritt 1 */
  const z = e.target.closest?.(".fu-liste .pjw-zeile[role=button]");
  if (z && (e.key === "Enter" || e.key === " ") && e.target === z) { e.preventDefault(); z.click(); }
});
