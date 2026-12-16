/* A2936 (TH200 E Fassung 9, Kleinprobe D3930 Fassung 2, Marcel 13.12. F5667 A): Projektweg › 2 Grobplanung – schlicht wie Schritt 1,
   auf dem Rahmen aus 23-projektweg-rahmen.js. Die Daten kommen aus amw/schritt_grob.py (d.grob_schritt).
   Kopf: „n Themen → m Meilensteine“ · „Überarbeiten lassen“ · Hauptknopf „Meilensteine anlegen“ (gesperrt mit kurzem Grund, solange
   Fragen des Planers offen sind – beantwortet werden sie unter „Fragen“). EINE Liste: Thema vorne, darunter seine Meilensteine mit
   Platz, „nach M…“, Aufwand und Kosten; ab dem 2. Mal „(siehe oben)“. Ein geändertes Thema trägt in seiner Zeile „Fassung n geändert“
   und „Übernehmen“, die betroffenen Meilensteine stehen darunter mit ihrem Stand – kein eigener Block. Unten eingeklappt:
   Zurückgestellt (pwZurueck, der Weg aller Schritte) und Verworfen. Nach dem Anlegen zeigt der Schritt nur noch das Delta (E4/E5).
   Seitenfenster: Meilenstein des Vorschlags (Felder aus E3, Begründung des Planers, Verlauf) und Thema (seine Meilensteine im
   Vorschlag); Ergänzungen gehen als Hinweis an den Planer. A3092: beide mit „Besprechen“ unten (bspFeld) – am Meilenstein des Vorschlags
   heißt das Stück nach seinem Schlüssel („G“ + M…), „Ja, so“ wird ein Hinweis an den Planer. */
const sgDarf = () => !API || darfFreigeben();                             /* online nur System-Admins (A2224), wie die Freigaben */
const sgOffen = g => g.stand === "vorschlag" && sgDarf();
const sgWerte = m => [t("sg_platz", { n: m.platz }), (m.nach || []).length ? t("pjw_nach", { x: m.nach.join(", ") }) : null, m.aufwand || null,
  typeof m.usd === "number" ? `${m.usd.toFixed(2)} $` : null].filter(Boolean).join(" · ");
function pwGrob(d) {
  const g = d.grob_schritt, v = g.vorschlag;
  if (g.stand === "laeuft") return [el("div", { class: "leer" }, t("pjw_g_laeuft"))];
  if (g.stand === "fehler") return [el("div", { class: "leer" }, t("pjw_fehler_fassung", { n: g.fehler.fassung, x: g.fehler.funde.join("; ") || "–" }))];
  if (g.stand === "leer") return (d.grob.bestand || []).length ? [el("div", { class: "leise" }, pwN("pjw_g_bestand", d.grob.bestand.length)), pwMsAlle(d)] : [];   /* A2061 */
  if (v) {
    pwKopfZusatz = el("div", { class: "pjw-zaehler sg-kopf" }, el("span", {}, el("b", {}, String(v.kopf.themen)), " " + t("sg_themen")),
      el("span", {}, "→ ", el("b", {}, String(v.kopf.meilensteine)), " " + t("sg_meilensteine")));
    if (sgOffen(g)) {
      const a = v.knoepfe.anlegen;
      pwHaupt = el("span", { class: "sg-knoepfe" }, a.geht ? null : el("span", { class: "leise sg-grund" }, a.grund),
        el("button", { class: "knopf sg-ueberarbeiten", type: "button", onclick: () => sgUeberarbeiten(zustand.pwDaten?.grob_schritt?.vorschlag || v) }, t("pjw_ueberarbeiten")),   /* der jüngste Stand, nicht der beim Zeichnen */
        el("button", { class: "knopf haupt sg-anlegen", type: "button", disabled: a.geht ? null : true, title: a.grund || null,
          onclick: () => pwTun(a.weg, { fassung: a.fassung }, t("sg_ok_angelegt")) }, t("sg_anlegen")));
    }
  }
  const zeilen = sgZeilen(g), teile = zeilen.length ? [pwListe(zeilen, "sg-liste")] : [];   /* ohne Delta kein leerer Rahmen */
  if (g.stand === "angenommen" && (d.grob.aenderungen || []).length) teile.push(pwMsAlle(d, true));   /* A2861: eigene Änderungen an einem Meilenstein */
  if (g.verworfen.length) teile.push(el("details", { class: "pjw-wartet sg-verworfen" }, el("summary", {}, t("sg_verworfen", { n: g.verworfen.length })),
    pwListe(g.verworfen.map(b => ({ nr: `M${b.nr}`, titel: b.titel, attr: { "data-bogen": b.bogen }, klick: () => pwOeffne({ art: "bogen", id: b.bogen }) })))));
  return teile;
}
/* A3005 (TH200 D): „Nein“ zur Änderung eines Themas – die Karte verschwindet, an den Meilensteinen ändert sich nichts */
const sgNein = (th, ae) => pwTun("/api/projektweg/thema-nein", { thema: th.id, fassung: ae.fassung }, t("sg_ok_nein", { t: kennung("TH", th.id) }));
function sgZeilen(g) {
  const zeilen = [], gewaehlt = zustand.pwFenster;
  for (const th of g.themen) {
    const ae = th.aenderung;
    zeilen.push({ nr: kennung("TH", th.id), titel: ae ? [th.name, el("span", { class: "pjw-marke" }, t("sg_geaendert", { n: ae.fassung }))] : th.name,
      attr: { "data-th": th.id, role: "button", tabindex: "0", class: "pjw-zeile sg-thema" + (ae ? " geaendert" : "") + (gewaehlt?.art === "sgthema" && gewaehlt.id === th.id ? " gewaehlt" : "") },
      rechts: ae && sgDarf() ? [el("button", { class: "knopf haupt pjw-frei-knopf sg-uebernehmen", type: "button", onclick: e => { e.stopPropagation();
        pwTun("/api/projektweg/thema-uebernehmen", { thema: th.id, fassung: ae.fassung }, t("sg_ok_uebernommen", { t: kennung("TH", th.id) })); } }, t("sg_uebernehmen")),
        el("button", { class: "knopf sg-nein", type: "button", onclick: e => { e.stopPropagation(); sgNein(th, ae); } }, t("sg_nein"))] : [null],   /* A3005 (TH200 D) */
      klick: () => pwOeffne({ art: "sgthema", id: th.id }) });
    for (const m of th.meilensteine) zeilen.push({ nr: m.schluessel, titel: m.siehe_oben ? [m.titel, el("span", { class: "sehrleise" }, " " + t("sg_siehe_oben"))] : m.titel,
      attr: { "data-ms": m.schluessel, role: "button", tabindex: "0", class: "pjw-zeile sg-ms" + (gewaehlt?.art === "ms" && gewaehlt.id === m.schluessel ? " gewaehlt" : "") },
      rk: "sehrleise", rechts: [m.siehe_oben ? null : sgWerte(m)], klick: () => pwOeffne({ art: "ms", id: m.schluessel }) });
    for (const b of th.betroffen) zeilen.push({ nr: `M${b.nr}`, titel: [b.titel, el("div", { class: "sehrleise sg-stand" },
        t("sg_betroffen", { t: kennung("TH", th.id), n: ae.fassung, x: b.stand_text }))],
      attr: { "data-bogen": b.bogen, "data-stand": b.stand, class: "pjw-zeile sg-ms sg-betroffen" }, klick: () => pwOeffne({ art: "bogen", id: b.bogen }) });
  }
  return zeilen;
}
async function sgUeberarbeiten(v) {                                       /* E6: Änderung als Hinweis an den Planer – er schreibt eine neue Fassung */
  const offen = (v.hinweise || []).length;
  const x = await rueckfrage(t("sg_ueberarbeiten_frage") + (offen ? " " + pwN("sg_hinweise_offen", offen) : ""),   /* gemerkte Hinweise gehen mit */
    { ja: t("pjw_ueberarbeiten"), eingabe: t("pjw_hinweis_ph"), pflicht: !offen });
  if (x === null) return;
  pwTun(v.knoepfe.ueberarbeiten.weg, { plan: "grob", text: x }, t("pjw_ok_ueberarbeiten"));
}
async function sgHinweis(zu, frage) {                                     /* ⋯ Früher/Später/Herausnehmen und Ergänzen: ein Hinweis mit Bezug */
  const x = await rueckfrage(frage, { ja: t("pjw_als_hinweis"), eingabe: t("pjw_ergaenzen_ph") });
  if (x) pwTun("/api/projektweg/hinweis", { plan: "grob", zu, text: x }, t("pjw_ok_hinweis"));
}
function sgZeileWahl(w) {                                                 /* die offene Zeile ist markiert – sofort, wie Schritt 1 */
  document.querySelectorAll("#inhalt .sg-liste .pjw-zeile").forEach(z => z.classList.toggle("gewaehlt",
    w?.art === "ms" ? z.dataset.ms === w.id : w?.art === "sgthema" ? z.dataset.th === String(w.id) : false));
}
function sgZu() { zustand.pwFenster = null; document.getElementById("pjw-fenster")?.remove(); document.querySelectorAll("#inhalt .sg-liste .gewaehlt").forEach(z => z.classList.remove("gewaehlt")); }
/* Seitenfenster eines Meilensteins im Vorschlag: Felder aus E3, Begründung des Planers, Verlauf (die Fassung) */
function pwGrobFenster(d, w) {
  const g = d.grob_schritt, v = g.vorschlag, m = v?.meilensteine?.[w.id];
  if (!m) return null;
  const f = v.fassung, mark = feld => (m.geaendert || []).includes(feld) ? el("span", { class: "pjw-marke" }, t("pjw_geaendert")) : null;
  const wert = (titel, x, feld) => x ? pwFeld([titel, " ", mark(feld)], el("div", {}, x)) : null;   /* fehlt ein Wert, bleibt die Stelle leer */
  const reihe = [t("sg_platz_von", { n: m.platz, g: v.kopf.meilensteine }), (m.nach || []).length ? t("pjw_nach", { x: m.nach.join(", ") }) : t("pjw_ohne_vorgaenger"),
    (m.gleichzeitig || []).length ? t("pjw_gleichzeitig", { x: m.gleichzeitig.join(", ") }) : null].filter(Boolean).join(" · ");
  const aufwand = [m.aufwand, m.tage ? (m.tage === 1 ? t("pjw_tag1") : t("pjw_tage", { n: m.tage })) : null, typeof m.usd === "number" ? `${m.usd.toFixed(2)} $` : null].filter(Boolean).join(" · ");
  const themen = (m.themen || []).map(n => el("div", {}, el("a", { class: "verweis", onclick: () => pwOeffne({ art: "sgthema", id: n }) }, kennung("TH", n)), " " + pwThemaName(d, n)));
  const offen = sgOffen(g);
  return pwSeitenfenster({ nr: m.schluessel, titel: m.titel,
    meta: [t("sg_vorschlag_fassung", { n: f.nr }), m.endet_mit ? `${t("pm_endet")} ${t("sg_endet_" + m.endet_mit)}` : null, m.neu ? t("pjw_neu") : null].filter(Boolean).join(" · "),
    knoepfe: [offen ? pwKnopf(t("th2_h_bearbeiten"), () => sgHinweis(m.schluessel, t("sg_bearbeiten_frage", { m: m.schluessel }))) : null],
    mehr: offen ? [{ text: t("sg_frueher") + " …", tun: () => sgHinweis(m.schluessel, t("sg_frueher_frage", { m: m.schluessel })) },
      { text: t("sg_spaeter") + " …", tun: () => sgHinweis(m.schluessel, t("sg_spaeter_frage", { m: m.schluessel })) },
      { text: t("sg_heraus") + " …", tun: () => sgHinweis(m.schluessel, t("sg_heraus_frage", { m: m.schluessel })), gefahr: true }] : [],
    inhalt: [wert(t("pjw_ziel"), m.ziel, "ziel"), wert(t("pjw_fertig_wenn_k"), m.fertig_wenn, "fertig_wenn"),
      themen.length ? pwFeld(t("pjw_themen"), themen) : null, pwFeld([t("sg_reihe"), " ", mark("nach")], el("div", {}, reihe)),
      wert(t("sg_aufwand"), aufwand, (m.geaendert || []).find(x => ["aufwand", "tage", "usd"].includes(x))),
      v.begruendung ? pwFeld(t("sg_begruendung"), el("div", { class: "pjw-thementext" }, v.begruendung), { auf: false }) : null,
      pwFeld(t("pjw_verlauf"), el("ul", {}, el("li", {}, t("sg_v_fassung", { n: f.nr, x: [f.modell, zeit(f.zeit_utc), typeof f.usd === "number" ? `${f.usd.toFixed(2)} $` : null].filter(Boolean).join(" · ") }))), { auf: false }),
      offen ? bspFeld("G", m.schluessel) : null],                       /* A3092 (TH200 E, A17): Besprechen unten, wie am Thema; nur am offenen Vorschlag */
    zu: sgZu, attr: { "data-ms": m.schluessel } });
}
/* Seitenfenster eines Themas im Schritt 2: seine Meilensteine im Vorschlag bzw. die betroffenen nach einer Änderung */
function pwGrobThemaFenster(d, w) {
  const th = d.grob_schritt.themen.find(x => x.id === w.id);
  if (!th) return null;
  const ae = th.aenderung, liste = ms => el("ul", {}, ms.map(m => el("li", {}, el("a", { class: "verweis", onclick: m.klick }, m.text))));
  return pwSeitenfenster({ nr: kennung("TH", th.id), titel: th.name, meta: th.fassung ? t("pjw_k_frei_n", { n: th.fassung }) : null,
    knoepfe: [ae && sgDarf() ? pwKnopf(t("sg_uebernehmen"), () => pwTun("/api/projektweg/thema-uebernehmen", { thema: th.id, fassung: ae.fassung },
      t("sg_ok_uebernommen", { t: kennung("TH", th.id) })), true) : null,
      ae && sgDarf() ? pwKnopf(t("sg_nein"), () => sgNein(th, ae)) : null,
      sgOffen(d.grob_schritt) ? pwKnopf(t("th2_h_bearbeiten"), () => sgHinweis(kennung("TH", th.id), t("sg_bearbeiten_frage", { m: kennung("TH", th.id) }))) : null],
    mehr: sgOffen(d.grob_schritt) ? [{ text: t("sg_zuordnen") + " …", tun: () => sgHinweis(kennung("TH", th.id), t("sg_zuordnen_frage", { t: kennung("TH", th.id) })) }] : [],
    hinweis: ae ? t("sg_h_geaendert", { n: ae.fassung, x: th.betroffen.map(b => `M${b.nr}`).join(", ") || "–" }) : null, hinweisArt: ae ? "dran" : null,
    inhalt: [th.meilensteine.length ? pwFeld(t("sg_im_vorschlag"), liste(th.meilensteine.map(m => ({ text: `${m.schluessel} ${m.titel}`, klick: () => pwOeffne({ art: "ms", id: m.schluessel }) })))) : null,
      th.betroffen.length ? pwFeld(t("sg_betroffene"), liste(th.betroffen.map(b => ({ text: `M${b.nr} ${b.titel} · ${b.stand_text}`, klick: () => pwOeffne({ art: "bogen", id: b.bogen }) })))) : null,
      bspFeld("TH", th.id)],                                              /* A3023 (TH200 A17): Besprechen unten, wie in Schritt 1 */
    zu: sgZu, attr: { "data-th": th.id } });
}
document.addEventListener("keydown", e => {                               /* Zeile mit Enter/Leertaste öffnen (role=button), wie Schritt 1 */
  const z = e.target.closest?.(".sg-liste .pjw-zeile[role=button]");
  if (z && (e.key === "Enter" || e.key === " ") && e.target === z) { e.preventDefault(); z.click(); }
});
