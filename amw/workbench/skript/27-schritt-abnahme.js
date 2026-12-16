/* A2942 (TH200 H und I, Muster D3911/A2935): Projektweg › 5 Abnahme – auf dem Rahmen aus 23-projektweg-rahmen.js, nur die Ebene
   wechselt (Meilenstein). Die Daten kommen aus amw/schritt_abnahme.py (d.abnahme_schritt).
   Karte je Meilenstein, der auf seine Abnahme wartet: „TH › M Titel“, eine Zeile „geprüft“ (Gesamttest, Abgleich mit dem Konzept – H7),
   die Prüfanleitung je Punkt (Was, Wo, Klickweg – H5), hängt etwas: Punkt, Grund, wer, Frist (H2), sonst die Lage in einem Satz.
   Knöpfe nur, wenn der Mensch dran ist (A13): „Meilenstein abnehmen (fertig)“ mit Rückfrage, „Nachbessern …“ und „Zurückrollen …“
   (H8). Kein „Trotzdem selbst entscheiden“ (H3), kein „Ansehen“ (H6: A3012).
   Darunter eingeklappt „Abgenommen (n)“: TH › M · Titel · wann · von bzw. „ohne Abnahme“ (I1, I2). Seitenfenster je Meilenstein: Ziel,
   „Endet mit“, Prüfanleitung, Abnahme, Verlauf, Besprechen; „Abnahme zurücknehmen“ nur hier, unter ⋯ (H13).
   A3012 (H6): „Ansehen“ neben den Knöpfen, wenn das Projekt es eingestellt hat – eine Adresse öffnet ein neues Fenster (auch online),
   ein Befehl startet am PC im Projektordner (online kein Knopf). */
const saDarf = () => !API || darfFreigeben();                             /* online nur System-Admins (A2224), wie die Freigaben */
const saBezug = (themen, m) => [themen?.length ? kennung("TH", themen[0].id) + (themen.length > 1 ? ` +${themen.length - 1}` : "") : null, m].filter(Boolean).join(" › ");
const saJaNein = x => x === true ? "✓" : x === false ? "✕" : x === "nicht_pruefbar" ? t("sa_nicht_pruefbar") : "–";
function saGeprueft(g, ohneTitel) {                                       /* H7: eine Zeile (im Seitenfenster steht der Titel am Feld) */
  return el("div", { class: "sa-geprueft leise" }, ohneTitel ? null : el("span", {}, t("sa_geprueft")),
    el("span", { class: "sa-gp" + (g.test === false ? " nein" : "") }, `${t("sa_gesamttest")} ${saJaNein(g.test)}`),
    el("span", { class: "sa-gp" + (g.konzept === false || g.konzept === "nicht_pruefbar" ? " nein" : "") }, `${t("sa_konzept")} ${saJaNein(g.konzept)}`));
}
const SA_WO = 3;                                                          /* je Punkt so viele Bilder/Dokumente, der Rest als Zahl */
function saAnleitung(punkte) {                                            /* H5: je Punkt was, wo, Klickweg – fehlt ein Wert, bleibt er leer */
  if (!punkte?.length) return null;
  return el("ol", { class: "sa-anleitung" }, punkte.map(p => el("li", { "data-paket": p.aid },
    el("div", { class: "sa-was" }, el("a", { class: "pjw-nr verweis", href: "#", onclick: e => { e.preventDefault(); aufgabeDialog(p.aid); } }, kennung("A", p.aid)), el("span", {}, p.was)),
    p.wo?.length ? el("div", { class: "sa-wo" }, p.wo.slice(0, SA_WO).map(w => el("a", { class: "verweis", href: "#", onclick: e => { e.preventDefault(); dokumentDialog(w.id); } }, w.text)),
      p.wo.length > SA_WO ? el("span", { class: "sehrleise" }, t("sa_wo_mehr", { n: p.wo.length - SA_WO })) : null) : null,   /* die übrigen im Paket (Klick auf A…) */
    p.klickweg ? el("div", { class: "sa-klickweg sehrleise" }, p.klickweg) : null)));
}
const saHaengt = h => el("ul", { class: "sa-haengt" }, h.map(p => el("li", {}, t("sa_haengt_punkt", { p: p.punkt, g: p.grund || "", wer: p.verantwortlich || "", bis: p.frist_utc ? zeit(p.frist_utc) : "" }))));
/* A2088: Vorbehalte der Prüfung und der Hinweis auf eine alte Prüfung bleiben sichtbar – an der Karte und in der Rückfrage vor dem Abnehmen
   (kein eigener „Trotzdem“-Weg mehr, H3) */
const saVorbehaltText = v => v.art === "pruefer" ? v.text : t("pjw_vb_" + v.art + (v.n === 1 ? "1" : ""), { n: v.n, z: v.zweig || "main" });
const saVorbehalte = x => [...(x.pruefung?.vorbehalte || []).map(saVorbehaltText), x.pruefung?.alt ? t("pjw_a_alt_" + x.pruefung.alt) : null].filter(Boolean);
const saVorbehaltListe = x => { const v = saVorbehalte(x);
  return v.length ? el("div", { class: "sa-vorbehalte" + (x.bei_dir ? "" : " ruhig") }, el("span", { class: "pjw-lbl" }, t("pjw_vorbehalte")), el("ul", {}, v.map(z => el("li", {}, z)))) : null; };
const saAbnehmenFrage = (x, tun) => async () => { const v = saVorbehalte(x);
  if (await rueckfrage(t("pjw_abnehmen_frage", { m: pwM(x), x: x.titel }) + "\n" + t(x.veroeffentlichen ? "pjw_abnehmen_danach_ver" : "pjw_abnehmen_danach")
    + (v.length ? "\n\n" + v.map(z => "– " + z).join("\n") : ""), { ja: t("pjw_abnehmen") })) tun(); };
function saAnsehen() {
  const a = zustand.pwDaten?.abnahme_schritt?.ansehen;
  if (!a || (a.art === "befehl" && API)) return null;
  const tun = a.art === "adresse" ? () => window.open(a.wert, "_blank", "noopener")
    : async () => { try { await schicken("/api/projektweg/ansehen", {}); toast(t("sa_ansehen_ok")); } catch (e) { toast(t("fehler", { x: e.message || e }), true); } };
  return el("button", { class: "knopf sa-ansehen", type: "button", title: a.art === "adresse" ? a.wert : t("sa_ansehen_befehl_h"), onclick: tun }, t("sa_ansehen"));
}
function saKnoepfe(x, haupt) {
  if (!x.bei_dir) return null;                                            /* A13: wartet es auf den Lead, kein Knopf – nur der Satz */
  if (!saDarf()) return nurAdminOnline("div");
  const k = x.knoepfe;
  /* A2064/A2072: ohne Lead ist der Mensch auch für die Prüfung dran – sie nachholen bzw. nach einem Fehler neu (nur am PC) */
  const pruefen = !API && ["fehlt", "fehler"].includes(x.lage) && !x.pruefung_laeuft ? pwKnopf(t(x.pruefung ? "pjw_a_erneut" : "pjw_a_starten"),
    () => pwTun("/api/projektweg/pruefung-starten", { bogen: x.bogen }, t("pjw_ok_pruefung")), haupt) : null;
  return pwHandlungen(pruefen, saAnsehen(),
    k.includes("abnehmen") ? pwKnopf(t("pjw_abnehmen_m"), saAbnehmenFrage(x, () => pwTun("/api/meilenstein/freigeben", { bogen: x.bogen, art: "abschluss" }, t("pjw_ok_abgenommen"))), true) : null,   /* A2683, A3087: Abnehmen auf jeder Karte gefüllt */
    k.includes("nachbessern") ? el("button", { class: "knopf sa-nachbessern", type: "button", onclick: () => saNachbessern(x) }, t("sa_nachbessern")) : null,
    k.includes("zurueckrollen") && !API ? el("button", { class: "knopf still sa-zurueckrollen", type: "button", onclick: () => saZurueckrollen(x) }, t("sa_zurueckrollen")) : null);
}
function saKarte(x, haupt) {
  const lage = x.lage === "abnehmbar" ? null : x.lage === "haengt" ? saHaengt(x.haengt)
    : el("div", { class: "leise sa-lage" }, x.bei_dir ? pwLage(x) : t("pjw_lw_" + x.lage, { x: pwPaketListe(x) }));   /* „wartet auf …“ nur, wenn nicht du dran bist */
  return el("section", { class: "pjw-karte sa-karte", "data-bogen": x.bogen, "data-lage": x.lage },
    el("div", { class: "pjw-kopf sa-kopf" }, el("span", { class: "pjw-nr" }, saBezug(x.themen, pwM(x))),
      el("a", { class: "verweis sa-titel", onclick: () => pwOeffne({ art: "sa", id: x.bogen }) }, x.titel)),
    saGeprueft(x.geprueft), saVorbehaltListe(x), lage, saAnleitung(x.anleitung),
    x.bericht ? el("div", { class: "pjw-werte" }, el("a", { href: "#", onclick: e => { e.preventDefault(); dokumentDialog(x.bericht); } }, t("pjw_bericht"))) : null,   /* A2721 */
    x.nachbessern ? el("div", { class: "leise sa-nb-laeuft" }, t("sa_nb_laeuft", { an: x.nachbessern.an || "Lead", n: x.nachbessern.n })) : null,   /* H10, A17 */
    saKnoepfe(x, haupt));
}
function pwAbschluss(d) {
  const a = d.abnahme_schritt, teile = [];
  pwKopfZusatz = el("span");                                              /* Lead #49764 (3): keine Zahl im Kopf – die Karten sagen es */
  const karten = [...a.karten].sort((x, y) => (y.bei_dir - x.bei_dir) || (y.bogen - x.bogen));   /* zuerst, was der Mensch tun kann */
  const erste = karten.find(x => x.bei_dir && (x.knoepfe.includes("abnehmen") || ["fehlt", "fehler"].includes(x.lage)));
  teile.push(...karten.map(x => saKarte(x, x === erste)));               /* eine Hauptaktion je Ansicht */
  if (a.n) teile.push(el("details", { class: "pjw-wartet sa-archiv" }, el("summary", {}, t("sa_abgenommen_n", { n: a.n })),
    pwListe(a.archiv.map(m => ({ nr: saBezug(m.themen, pwM(m)), titel: m.titel, rk: "sehrleise",
      attr: { "data-bogen": m.bogen, role: "button", tabindex: "0", class: "pjw-zeile sa-zeile" + (zustand.pwFenster?.art === "sa" && zustand.pwFenster.id === m.bogen ? " gewaehlt" : "") },
      rechts: [[m.ohne_abnahme ? t("sa_ohne_abnahme") : null, m.wann ? datumKurz(m.wann.slice(0, 10)) : null, m.von].filter(Boolean).join(" · ")],
      klick: () => pwOeffne({ art: "sa", id: m.bogen }) })), "sa-liste")));
  return teile;
}
/* Seitenfenster eines Meilensteins in Schritt 5 */
function pwAbnahmeFenster(d, w) {
  const a = d.abnahme_schritt, f = a.fenster[String(w.id)]; if (!f) return null;
  const k = a.karten.find(x => x.bogen === w.id), ar = a.archiv.find(x => x.bogen === w.id);
  const wert = (titel, x) => x ? pwFeld(titel, el("div", {}, x)) : null;  /* fehlt ein Wert, bleibt die Stelle leer */
  const ver = (d.abschluss || []).find(x => x.bogen === w.id)?.veroeffentlicht;
  const verText = ver && !ver.ohne_ziel ? (ver.version ? t("pjw_veroeffentlicht", { v: ver.version }) : ver.fehler ? t("pjw_veroeffentlicht_fehler") : t("pjw_veroeffentlicht_gleich")) : null;
  const zurueck = f.zuruecknehmen && !API ? { text: t("pjw_zuruecknehmen"), gefahr: true, tun: async () => {
    const grund = await rueckfrage(t("pjw_zuruecknehmen_frage", { m: pwM(f), x: f.titel }), { ja: t("pjw_zuruecknehmen"), eingabe: t("pjw_zuruecknehmen_ph") });
    if (grund) pwTun("/api/projektweg/abnahme-zuruecknehmen", { bogen: f.bogen, grund }, t("pjw_ok_zurueckgenommen")); } } : null;
  const abgenommen = f.abgenommen ? [datumKurz(f.abgenommen.wann.slice(0, 10)), f.abgenommen.von].filter(Boolean).join(" · ") : ar?.ohne_abnahme ? t("sa_ohne_abnahme") : null;
  return pwSeitenfenster({ nr: saBezug(f.themen, pwM(f)), titel: f.titel,
    meta: f.themen.map(x => `${kennung("TH", x.id)} ${x.name}`).join(" · ") || null,
    knoepfe: k ? [k.bei_dir && k.knoepfe.includes("abnehmen") && saDarf() ? pwKnopf(t("pjw_abnehmen_m"),
      saAbnehmenFrage(k, () => pwTun("/api/meilenstein/freigeben", { bogen: k.bogen, art: "abschluss" }, t("pjw_ok_abgenommen"))), true) : null,
      k.bei_dir && saDarf() ? saAnsehen() : null] : [],
    mehr: [zurueck],
    hinweis: k && !k.bei_dir && k.lage !== "abnehmbar" ? (k.lage === "haengt" ? t("pjw_l_haengt") : t("pjw_lw_" + k.lage, { x: pwPaketListe(k) })) : null,
    inhalt: [wert(t("pjw_ziel"), f.ziel), wert(t("sa_endet_mit"), f.endet_mit),
      k ? pwFeld(t("sa_geprueft"), saGeprueft(k.geprueft, true)) : null,
      k?.haengt?.length ? pwFeld(t("pjw_l_haengt"), saHaengt(k.haengt)) : null,
      k?.anleitung?.length ? pwFeld(t("sa_anleitung"), saAnleitung(k.anleitung)) : null,
      wert(t("sa_abgenommen"), abgenommen), wert(t("sa_veroeffentlicht"), verText),
      f.verlauf.length ? pwFeld(t("pjw_verlauf"), el("ul", { class: "sa-verlauf" }, f.verlauf.map(v => el("li", {},
        [zeit(v.zeit_utc), v.von, t("sa_v_" + v.was) + (v.art ? ` (${t("sa_art_" + v.art)})` : ""), v.grund].filter(Boolean).join(" · ")))), { auf: false }) : null,
      bspFeld("M", f.bogen)],
    zu: saZu, attr: { "data-bogen": f.bogen } });
}
/* „Nachbessern …“ (H9, H10): je Punkt der Prüfanleitung, was nicht passt, dazu eigene Bilder/Dateien – sie gehen über den vorhandenen
   Hochlade-Weg als Dokument an das Paket des Punkts (sonst an den Meilenstein); dann ein Auftrag an den Lead, er ordnet ein. */
function saNachbessern(x) {
  const zeilen = [...(x.anleitung || []).map(p => ({ aid: p.aid, titel: `${kennung("A", p.aid)} ${p.was}` })), { aid: null, titel: t("sa_sonst") }]
    .map(z => ({ ...z, text: el("textarea", { rows: 2, class: "sa-nb-text", placeholder: t("sa_nb_ph"), "aria-label": z.titel }),
      /* online liefert der Hochlade-Weg keine D-Nummer (Briefkasten) – dort nur Text, Dateien am PC */
      dateien: API ? null : el("input", { type: "file", multiple: true, class: "sa-nb-dateien", accept: HOCH_ENDUNGEN.join(",") + ",image/*", "aria-label": t("sa_nb_dateien") }) }));
  const los = el("button", { class: "knopf haupt sa-nb-los", type: "button", onclick: senden }, t("sa_nb_senden"));
  const hg = dialog(t("sa_nb_titel", { m: pwM(x), x: x.titel }), el("p", { class: "leise" }, t(API ? "sa_nb_h_online" : "sa_nb_h")),
    ...zeilen.map(z => el("div", { class: "feld sa-nb-punkt", "data-paket": z.aid ?? "" }, el("label", {}, z.titel), el("div", {}, z.text, z.dateien))),
    el("div", { class: "dk-aktionen" }, el("button", { class: "knopf still", type: "button", onclick: () => hg.remove() }, t("abbrechen")), los));
  async function senden() {
    const punkte = [];
    los.disabled = true;
    try {
      for (const z of zeilen) {
        const text = z.text.value.trim(), dokumente = [];
        if (!text) continue;
        for (const f of z.dateien?.files || []) {
          const { blob, name } = await bildVorbereiten(f, true);
          const id = await hochladenTeile(blob, name, () => {});
          const r = await schicken("/api/dokument/neu", { hoch: id, titel: "", art: "", online: false, ...(z.aid ? { aufgabe: z.aid } : { bogen: x.bogen }) });
          if (r.dokument) dokumente.push(r.dokument);
        }
        punkte.push({ aid: z.aid, text, dokumente });
      }
    } catch (e) { los.disabled = false; toast(t("fehler", { x: e.message || e }), true); return; }
    if (!punkte.length) { los.disabled = false; toast(t("sa_nb_leer"), true); return; }
    hg.remove();
    pwTun("/api/projektweg/nachbessern", { bogen: x.bogen, punkte }, t("sa_nb_ok"));
  }
}
/* „Zurückrollen …“ (H8, H11 ganz weg): nur der Mensch am PC, Grund Pflicht */
async function saZurueckrollen(x) {
  const grund = await rueckfrage(t("sa_zr_frage", { m: pwM(x), x: x.titel }), { ja: t("sa_zurueckrollen_ja"), eingabe: t("pjw_zuruecknehmen_ph") });
  if (grund) pwTun("/api/projektweg/zurueckrollen", { bogen: x.bogen, grund }, t("sa_zr_ok"));
}
function saZeileWahl(w) {                                                 /* die offene Zeile ist markiert – sofort, wie Schritt 1 */
  document.querySelectorAll("#inhalt .sa-zeile").forEach(z => z.classList.toggle("gewaehlt", w?.art === "sa" && z.dataset.bogen === String(w.id)));
}
function saZu() { zustand.pwFenster = null; document.getElementById("pjw-fenster")?.remove(); saZeileWahl(null); }
document.addEventListener("keydown", e => {                               /* Zeile mit Enter/Leertaste öffnen (role=button), wie Schritt 1 */
  const z = e.target.closest?.(".sa-liste .pjw-zeile[role=button]");
  if (z && (e.key === "Enter" || e.key === " ") && e.target === z) { e.preventDefault(); z.click(); }
});
