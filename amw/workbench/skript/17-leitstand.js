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
function lsZeitplan(l) {
  const z = l?.zeitplan || [];
  if (!z.length) return null;
  const tag = x => Date.parse(x + "T12:00:00Z"), von = Math.min(...z.map(m => tag(m.start || m.p50))),
    bis = Math.max(...z.map(m => Math.max(tag(m.p85 || m.p50), m.ziel ? tag(m.ziel) : 0))), weit = Math.max(1, bis - von);
  const anteil = x => (tag(x) - von) / weit;          /* A2261: auf die Breite ohne Balken bzw. Strich – am rechten Rand bleibt beides in der Kachel */
  const pos = (x, rand) => `calc((100% - ${rand}px) * ${anteil(x).toFixed(4)})`;
  return el("section", { class: "ls-block" }, el("h2", { class: "ls-lbl" }, t("lst_zeitplan")),
    el("div", { class: "ls-zeitplan" }, z.map(m => el("div", { class: "ls-zp-zeile" },
      el("span", {}, `M${m.nr} ${m.titel}`),
      el("span", { class: "ls-zp-spur" },
        el("i", { class: m.verzug_tage > 0 ? "ueber" : "", style: `left:${pos(m.start || m.p50, 4)};width:calc((100% - 4px) * ${Math.max(0, anteil(m.p50) - anteil(m.start || m.p50)).toFixed(4)} + 4px)` }),
        m.ziel ? el("b", { title: t("lst_ziel", { x: datumKurz(m.ziel) }), style: `left:${pos(m.ziel, 2)}` }) : null),
      el("span", { class: "leise" }, m.bereit ? t("lst_bereit") : [datumKurz(m.p50), m.verzug_tage == null ? null : m.verzug_tage > 0
        ? t("lst_spaeter", { n: m.verzug_tage }) : m.verzug_tage < 0 ? t("lst_frueher", { n: -m.verzug_tage }) : t("lst_wie_geplant")].filter(Boolean).join(" · "))))));
}
/* A2170 (TH157 F7): die Lead-Aufgaben – was der Lead nacheinander abarbeitet; die zugeteilte vorn, gelesene warten auf den Lauf */
/* vorne nur die Nummer, die ein Mensch kennt: P… bzw. M…; der Planungs-Weckruf heißt „Planung“ (sein Schlüssel ist intern) */
function lsLeadRef(x) {
  return x.art === "planung" ? t("lst_la_planung") : x.art === "meilenstein" ? x.schluessel.split("-")[0] : x.schluessel;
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
  const termine = (l?.zeitplan || []).map(m => [`M${m.nr} ${m.titel}`, (m.ziel ? t("lst_ziel", { x: datumKurz(m.ziel) }) + " · " : "") + t("lst_fertig_vor", { x: datumKurz(m.p50) })]);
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
    const k = document.querySelector(`.ls-agent[data-k="${CSS.escape(a.kennung)}"]`);
    if (!k) continue;
    k.querySelector(".ls-pz")?.remove();
    k.append(el("span", { class: "ls-pz" + (a.zustand === "pausiert" ? " leise" : " bernstein-text") }, lsPauseText(a)));
  }
}
/* Bänder (Halt, Dienst, Bildschirm, nächster Test, nicht angemeldet, Achtung): nur bei Anlass – wie bisher, aus startBaender */
async function sichtLeitstand(d, m) {
  const fort = el("div", { class: "ls-fort-platz" }, lsFortschritt(null)), leer = el("div"), ress = el("div", {}, lsRessourcen(d, null));
  const ablauf = el("div", {}, lsAblauf(null)), rest = el("div"), pz = el("div");
  m.append(pz, fort, leer, uebersichtKarten(d), lsAgenten(d) || "", ress, ablauf, rest);
  if ((d.halt || []).length) holen("/api/pause").then(p => { if (zustand.sicht !== "start") return; pz.replaceChildren(...[lsPause(p)].filter(Boolean)); lsPauseKacheln(p); })
    .catch(() => {});                                /* A2190: nur bei Halt fragen – ohne Pause ändert sich nichts */
  let l = null;
  try { l = await lsDaten(d); } catch (e) { ablauf.replaceChildren(el("p", { class: "leise" }, t("fehler", { x: e.message || e }))); return; }
  if (zustand.sicht !== "start") return;
  let pw = null;                                    /* nur ohne Pakete: der Projektweg nennt die Themen (x von y) */
  if (!l.fortschritt?.gesamt) { try { pw = await holen("/api/projektweg"); } catch (e) {} }
  if (zustand.sicht !== "start") return;
  fort.replaceChildren(...(l.fortschritt?.gesamt ? [lsFortschritt(l.fortschritt)] : []));
  leer.replaceChildren(...[lsLeer(l, pw)].filter(Boolean));
  ress.replaceChildren(lsRessourcen(d, l));
  ablauf.replaceChildren(lsAblauf(l));
  rest.replaceChildren(...[lsLeadAufgaben(l), lsZeitplan(l), lsEntscheidungen(l)].filter(Boolean));
}
