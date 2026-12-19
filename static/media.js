// Obraz i muzyka w rozmowie (M5, D92): karta zgody z opisem do poprawienia, postęp i wynik w odpowiedzi.
const fmtSekund = (s) => (s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`);

function widokZgodyMediow(w) {
  const z = w.zgoda;
  const obraz = z.typ === "obraz";
  const karta = nowy("section", "zgoda zgoda-mediow");
  karta.setAttribute("aria-labelledby", `zgoda-${z.id}`);
  const tytul = nowy("h3", null, obraz ? "Utworzyć obraz?" : "Utworzyć utwór?");
  tytul.id = `zgoda-${z.id}`;
  karta.append(tytul);
  const pole = (etykieta, wartosc, wiersze, klucz, limit) => {
    const l = nowy("label", "pole-zgody");
    const t = nowy("textarea", "pole-tekstu");
    t.rows = wiersze;
    t.maxLength = limit;
    t.value = z[klucz] ?? wartosc;
    t.addEventListener("input", () => { z[klucz] = t.value; });
    l.append(nowy("span", null, etykieta), t);
    return l;
  };
  karta.append(pole(obraz ? "Opis (możesz poprawić)" : "Styl i opis", z.opis, obraz ? 3 : 2, "_opis", 2000));
  let dlugosc = null;
  if (!obraz) {
    if (z.wokal) karta.append(pole("Tekst piosenki (puste – instrumentalny)", z.tekst, 5, "_tekst", 4000));
    dlugosc = nowy("select", "pole-wyboru");
    dlugosc.setAttribute("aria-label", "Długość utworu");
    for (const d of z.dlugosci) dlugosc.append(Object.assign(nowy("option", null, fmtSekund(d)), { value: String(d), selected: d === (z._dlugosc ?? z.dlugosc) }));
    dlugosc.addEventListener("change", () => { z._dlugosc = Number(dlugosc.value); odswiezOpis(); });
    const l = nowy("label", "pole-zgody pole-dlugosci");
    l.append(nowy("span", null, "Długość"), dlugosc);
    karta.append(l);
  }
  const info = nowy("p", "zgoda-opis");
  const odswiezOpis = () => {
    if (obraz) {
      info.textContent = `Model: ${z.model}${z.szczegoly ? ` · ${z.szczegoly}` : ""}. Model czatu na chwilę zwolni kartę.`;
    } else {
      const d = z._dlugosc ?? z.dlugosc;
      const czas = z.czas_30s ? ` · ok. ${fmtSekund((z.czas_30s / 30) * d)}` : "";
      info.textContent = `Model: ${z.model} · ${z.gdzie === "karta" ? "karta graficzna (model czatu na chwilę ją zwolni)" : "procesor"}${czas}.`;
    }
  };
  odswiezOpis();
  karta.append(info);
  const odrzuc = nowy("button", "btn", "Odrzuć");
  odrzuc.type = "button";
  const utworz = nowy("button", "btn btn-p", "Utwórz");
  utworz.type = "button";
  odrzuc.addEventListener("click", () => zdecydujMedia(w, false));
  utworz.addEventListener("click", () => zdecydujMedia(w, true));
  const akcje = nowy("div", "akcje-zgody");
  akcje.append(odrzuc, utworz);
  karta.append(akcje);
  if (!z._pokazano) { z._pokazano = true; setTimeout(() => utworz.focus({ preventScroll: true })); }
  return karta;
}

async function zdecydujMedia(w, zezwol) {
  const z = w.zgoda;
  if (!z?.id) return;
  w.zgoda = null;
  if (zezwol) w.mediaPostep = { rodzaj: z.typ === "obraz" ? "obraz" : "muzyka" };  // od razu widać, że ruszyło
  renderuj();
  const edycja = { opis: (z._opis ?? z.opis).trim(), tekst: (z._tekst ?? z.tekst ?? "").trim(), dlugosc: z._dlugosc ?? z.dlugosc ?? null };
  try {
    await api("/api/czat/zgoda", { method: "POST", body: JSON.stringify({ id: z.id, zezwol, ...(zezwol ? { edycja } : {}) }) });
  } catch (e) {
    w.mediaPostep = null;
    pokazBaner(e.message);
    renderuj();
  }
}

function widokMediow(w) {
  const lista = w.media || w.meta?.media || [];
  if (!lista.length && !w.mediaPostep) return null;
  const kol = nowy("div", "media-odpowiedzi");
  for (const m of lista) {
    const fig = nowy("figure", "media-wynik");
    if (m.rodzaj === "obraz") {
      const img = nowy("img");
      img.src = `/api/studio/obraz/${encodeURIComponent(m.id)}`;
      img.alt = m.opis;
      img.loading = "lazy";
      fig.append(img);
    } else {
      const audio = nowy("audio");
      audio.controls = true;
      audio.preload = "none";
      audio.src = `/api/studio/dzwiek/${encodeURIComponent(m.id)}`;
      audio.setAttribute("aria-label", `Odtwórz utwór: ${m.opis}`);
      fig.append(audio);
    }
    const podpis = nowy("figcaption", null, m.rodzaj === "obraz" ? `${m.nazwa || (m.repo || "").split("/").pop()} · ` : `${m.dlugosc} s · `);
    const studio = nowy("a", null, "Otwórz w Studio");
    studio.href = "#studio";
    studio.addEventListener("click", (e) => {
      e.preventDefault();
      if (typeof otworzStudio === "function") otworzStudio(m.rodzaj === "obraz" ? m.repo : null, m.rodzaj === "obraz" ? "obraz" : "dzwiek");
    });
    podpis.append(studio);
    fig.append(podpis);
    kol.append(fig);
  }
  const p = w.mediaPostep;
  if (p) {
    const ile = p.rodzaj === "obraz" ? (p.krokow ? Math.round((100 * p.krok) / p.krokow) : 0)
      : (p.szacunek_s ? Math.min(95, Math.round((100 * p.uplynelo_s) / p.szacunek_s)) : 0);
    if (p.krok !== w.krokPostepu || !w.krokOd) Object.assign(w, { krokPostepu: p.krok, krokOd: Date.now() });  // D123: zawieszony obraz
    const opis = p.rodzaj === "obraz" && Date.now() - w.krokOd > 2 * 60_000 ? "Obraz nie robi postępu od 2 min. Możesz go anulować (Stop)."
      : p.rodzaj === "obraz"
      ? (p.krok ? `Tworzę obraz… krok ${p.krok} z ${p.krokow}` : "Tworzę obraz… (model czatu zwalnia kartę)")
      : `Tworzę utwór… ${p.uplynelo_s ? fmtSekund(p.uplynelo_s) : ""}${p.szacunek_s ? ` z ok. ${fmtSekund(p.szacunek_s)}` : ""}`;
    const wiersz = nowy("div", "media-postep");
    const pasek = nowy("div", "postep postep-maly");
    pasek.setAttribute("role", "progressbar");
    pasek.setAttribute("aria-label", opis);
    pasek.setAttribute("aria-valuenow", String(ile));
    const span = nowy("span");
    span.style.width = `${ile}%`;
    pasek.append(span);
    wiersz.append(nowy("span", null, opis), pasek);
    kol.append(wiersz);
  }
  return kol;
}
