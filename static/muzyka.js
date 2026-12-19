// Studio → Dźwięk (M3, D90): muzyka w audio.cpp; urządzenie (karta/procesor) z profilu sprzętu, czas z pomiaru.
const emz = {
  form: $("muzyka-form"), model: $("muzyka-model"), opis: $("muzyka-opis"), tekst: $("muzyka-tekst"), tekstEtykieta: $("muzyka-tekst-etykieta"),
  dlugosc: $("muzyka-dlugosc"), ziarno: $("muzyka-ziarno"), generuj: $("muzyka-generuj"), stan: $("muzyka-stan"),
  lista: $("muzyka-lista"), pusto: $("muzyka-pusto"), brak: $("muzyka-brak"),
};
const stanMuzyki = { modele: [], utwory: [], timer: null, naKarcie: null };

const rodzajStudia = () => document.querySelector('input[name="studio-rodzaj"]:checked')?.value || "obraz";
const fmtCzasMuzyki = (s) => (s >= 60 ? `${Math.floor(s / 60)} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`);
const adresUtworu = (id, pobierz = false) => `/api/studio/dzwiek/${encodeURIComponent(id)}${pobierz ? "?pobierz=1" : ""}`;

function pokazRodzajStudia() {
  const dzwiek = rodzajStudia() === "dzwiek";
  $("studio-obraz").hidden = dzwiek;
  $("studio-dzwiek").hidden = !dzwiek;
  if (dzwiek && !$("widok-studio").hidden) wejdzMuzyka();
}
for (const r of document.querySelectorAll('input[name="studio-rodzaj"]')) r.addEventListener("change", pokazRodzajStudia);

async function wejdzMuzyka() {
  try {
    const [m, g] = await Promise.all([api("/api/muzyka/modele"), api("/api/studio/dzwieki")]);
    stanMuzyki.modele = m.modele.filter((x) => x.zainstalowany);
    stanMuzyki.utwory = g.dzwieki;
    stanMuzyki.naKarcie = m.na_karcie;
    const poprzedni = emz.model.value;
    emz.model.replaceChildren(...stanMuzyki.modele.map((x) => Object.assign(wezel("option", null,
      `${x.nazwa}${x.sprawdzone === false ? " (niesprawdzony)" : ""}`), { value: x.id })));
    if (stanMuzyki.modele.some((x) => x.id === poprzedni)) emz.model.value = poprzedni;
    emz.brak.hidden = stanMuzyki.modele.length > 0;
    emz.generuj.disabled = !stanMuzyki.modele.length;
    pokazModelMuzyki();
    renderujUtwory();
    const p = await api("/api/studio/muzyka/postep");
    if (p.status === "generating") sledzMuzyke(p);
  } catch (e) { emz.stan.textContent = e.message; }
}

function biezacyModelMuzyki() {
  return stanMuzyki.modele.find((x) => x.id === emz.model.value);
}

/** Tekst piosenki tylko dla modelu z wokalem; szacowany czas dla wybranej długości na tym komputerze. */
function pokazModelMuzyki() {
  const m = biezacyModelMuzyki();
  emz.tekstEtykieta.hidden = !m?.wokal;
  // D96: MiniMax wymaga tekstu piosenki
  emz.tekstEtykieta.querySelector(".dopisek").textContent = m?.tekst_wymagany ? "(wymagany)" : "(puste – instrumentalny)";
  if (!m) { emz.stan.textContent = ""; return; }
  const szacunek = m.czas_30s ? (m.czas_30s / 30) * Number(emz.dlugosc.value) : null;
  emz.stan.textContent = !m.urzadzenie ? "Za mało pamięci na ten model na tym komputerze."
    : `${m.urzadzenie === "karta" ? "Na karcie graficznej" : "Na procesorze (karta jest za mała)"}`
      + `${szacunek ? `: ok. ${fmtCzasMuzyki(szacunek)} na ${fmtCzasMuzyki(Number(emz.dlugosc.value))} utworu` : ""}`
      + `${m.sprawdzone === false && !m.czas_30s ? " – model niesprawdzony, czas poznasz po pierwszym utworze" : ""}`
      + `${m.urzadzenie === "karta" ? ". Model czatu odda kartę na czas pracy w Studio." : "."}`;
}
emz.model.addEventListener("change", pokazModelMuzyki);
emz.dlugosc.addEventListener("change", pokazModelMuzyki);

async function generujMuzyke(p = null) {
  p = p || { model: emz.model.value, opis: emz.opis.value.trim(), tekst: emz.tekst.value.trim(), dlugosc: Number(emz.dlugosc.value),
    ziarno: emz.ziarno.value === "" ? null : Number(emz.ziarno.value) };
  if (!p.opis) { emz.opis.focus(); return; }
  emz.generuj.disabled = true;
  try {
    sledzMuzyke(await czekajNaKarte(() => api("/api/studio/muzyka", { method: "POST", body: JSON.stringify(p) }), {
      przycisk: emz.generuj, wlasna: "muzyka",  // D123: karta zajęta - utwór rusza sam
      pokaz: (t, e) => { emz.stan.textContent = e?.czekaNa === "czat" ? "Czekam, aż model czatu skończy odpowiedź – utwór ruszy sam." : t; } }));
  } catch (e) {
    emz.generuj.disabled = false;
    emz.stan.textContent = e.anulowano ? "" : e.message;
  }
}
emz.form.addEventListener("submit", (e) => { e.preventDefault(); generujMuzyke(); });

function kafelekMuzyki() {
  let li = $("muzyka-trwa");
  if (!li) {
    li = wezel("li", "muzyka-trwa");
    li.id = "muzyka-trwa";
    const pasek = wezel("div", "postep postep-maly");
    pasek.setAttribute("role", "progressbar");
    pasek.setAttribute("aria-label", "Postęp tworzenia utworu");
    pasek.append(wezel("span"));
    const anuluj = przyciskM("Anuluj", "btn-male", () => api("/api/studio/muzyka/anuluj", { method: "POST" }).catch(() => {}));
    li.append(wezel("span", "tytul-utworu", "Tworzę utwór…"), pasek, anuluj);
    emz.lista.prepend(li);
    emz.pusto.hidden = true;
  }
  return li;
}

function sledzMuzyke(p) {
  clearTimeout(stanMuzyki.timer);
  const li = kafelekMuzyki();
  if (p.status === "generating") {
    emz.generuj.disabled = true;
    const ile = p.szacunek_s ? Math.min(95, Math.round((100 * p.uplynelo_s) / p.szacunek_s)) : 0;  // audio.cpp nie podaje postępu - szacunek z pomiaru
    li.querySelector(".tytul-utworu").textContent = `Tworzę utwór… ${fmtCzasMuzyki(p.uplynelo_s)}`
      + (p.szacunek_s ? ` z ok. ${fmtCzasMuzyki(p.szacunek_s)}` : "") + (p.gdzie === "procesor" ? " (procesor)" : "");
    li.querySelector(".postep span").style.width = `${ile}%`;
    li.querySelector(".postep").setAttribute("aria-valuenow", String(ile));
    stanMuzyki.timer = setTimeout(async () => {
      try { sledzMuzyke(await api("/api/studio/muzyka/postep")); } catch { stanMuzyki.timer = setTimeout(() => sledzMuzyke(p), 2000); }
    }, 1000);
    return;
  }
  li.remove();
  emz.generuj.disabled = !stanMuzyki.modele.length;
  if (p.status === "failed") emz.stan.textContent = p.blad || "Tworzenie utworu nie powiodło się.";
  else if (p.status === "cancelled") emz.stan.textContent = "Anulowano.";
  else if (p.status === "completed") {
    emz.stan.textContent = `Gotowe${p.czas_s ? ` w ${fmtCzasMuzyki(p.czas_s)}` : ""}.`;
    api("/api/studio/dzwieki").then((g) => { stanMuzyki.utwory = g.dzwieki; renderujUtwory(); }).catch(() => {});
  }
}

function renderujUtwory() {
  const trwa = $("muzyka-trwa");
  emz.lista.replaceChildren(...(trwa ? [trwa] : []), ...stanMuzyki.utwory.map((u) => {
    const li = wezel("li");
    const p = u.parametry;
    li.append(wezel("span", "tytul-utworu", p.opis),
      wezel("span", "meta-utworu", [u.nazwa_modelu, `${p.dlugosc} s`, p.tekst ? "z wokalem" : "instrumentalny", `ziarno ${p.ziarno}`,
        u.czas_s && `utworzono w ${fmtCzasMuzyki(u.czas_s)}`].filter(Boolean).join(" · ")));
    const audio = Object.assign(wezel("audio"), { controls: true, preload: "none", src: adresUtworu(u.id) });
    audio.setAttribute("aria-label", `Odtwórz: ${p.opis}`);
    const akcje = wezel("div", "akcje-utworu");
    const zapisz = Object.assign(wezel("a", "btn btn-male", "Zapisz"), { href: adresUtworu(u.id, true), download: `czatai-${u.id}.wav` });
    akcje.append(zapisz,
      przyciskM("Powtórz z innym ziarnem", "btn-male", () => {
        if (stanMuzyki.modele.some((x) => x.id === u.model)) emz.model.value = u.model;
        emz.opis.value = p.opis; emz.tekst.value = p.tekst || ""; emz.ziarno.value = "";
        pokazModelMuzyki();
        generujMuzyke({ model: u.model, opis: p.opis, tekst: p.tekst || "", dlugosc: p.dlugosc, ziarno: null });
      }),
      przyciskM("Usuń", "btn-male btn-odinstaluj", async () => {
        const tak = await potwierdz({ tytul: "Usunąć utwór?", tekst: "Plik utworu i jego opis zostaną usunięte z dysku.", tak: "Usuń", niebezpieczne: true });
        if (!tak) return;
        try { stanMuzyki.utwory = (await api(adresUtworu(u.id), { method: "DELETE" })).dzwieki; renderujUtwory(); }
        catch (e) { emz.stan.textContent = e.message; }
      }));
    li.append(audio, akcje);
    return li;
  }));
  emz.pusto.hidden = Boolean(stanMuzyki.utwory.length || trwa);
}

// --- instalacja z listy polecanych i z wyników wyszukiwarki (Modele → Szukaj → Muzyka i dźwięki) ---
const gdzieMuzyka = (p) => (p.urzadzenie === "karta" ? "na karcie graficznej" : p.urzadzenie === "procesor" ? "na procesorze (karta jest za mała)" : null);
const opisWariantu = (p) => `${p.opis} Na tym komputerze będzie działać ${gdzieMuzyka(p) || "za wolno albo wcale (za mało pamięci)"}`
  + (p.czas_30s ? ` – ok. ${fmtCzasMuzyki(p.czas_30s)} na 30 s utworu.` : p.sprawdzone === false
    ? ". Model niesprawdzony na tym komputerze – czas poznasz po pierwszym utworze." : ".")
  + ` Do pobrania: ok. ${fmtRozmiar(p.pamiec_gb * 1024 ** 3)}.`;

/** D96: wynik wyszukiwarki (oryginał albo paczka GGUF) - jeden albo kilka wariantów z katalogu muzyki. */
async function zainstalujMuzykeZWyniku(w) {
  let modele;
  try { modele = (await api("/api/muzyka/modele")).modele; } catch (e) { komunikat(e.message, true); return; }
  const warianty = w.muzyka.map((id) => modele.find((m) => m.id === id)).filter(Boolean);
  if (warianty.length) zainstalujMuzyke(warianty[0], warianty, w.nazwa);
}

async function zainstalujMuzyke(p, warianty = [p], tytul = p.nazwa) {
  let szczegoly = null, wybor = null;
  if (warianty.length > 1) {
    szczegoly = wezel("div");
    wybor = wezel("select", "pole-wyboru");
    wybor.setAttribute("aria-label", "Wariant");
    for (const x of warianty) {
      const gdzie = gdzieMuzyka(x);
      wybor.append(Object.assign(wezel("option", null, `${x.nazwa} · ${fmtRozmiar(x.pamiec_gb * 1024 ** 3)} · ${gdzie ? gdzie.split(" (")[0].replace("na ", "") : "za mało pamięci"}${x.zainstalowany ? " · zainstalowany" : ""}`), { value: x.id }));
    }
    const opis = wezel("p", "przypis", opisWariantu(p));
    wybor.addEventListener("change", () => { opis.textContent = opisWariantu(warianty.find((x) => x.id === wybor.value)); });
    const l = wezel("label", "etykieta-wyboru");
    l.append("Wariant", wybor);
    szczegoly.append(l, opis);
  }
  const tak = await potwierdz({ tytul: `Zainstalować ${tytul}?`,
    tak: "Zainstaluj", ikona: IK.pobierz, szczegoly, tekst: warianty.length > 1 ? "Wybierz wariant:" : opisWariantu(p) });
  if (!tak) return;
  if (wybor) p = warianty.find((x) => x.id === wybor.value);
  try { await api("/api/muzyka/instaluj", { method: "POST", body: JSON.stringify({ id: p.id }) }); }
  catch (e) { komunikat(e.message, true); return; }
  komunikat(`Instaluję ${p.nazwa}…`);
  const sprawdz = async () => {
    let s;
    try { s = await api("/api/muzyka/instalacja"); } catch { setTimeout(sprawdz, 3000); return; }
    if (s.trwa) { setTimeout(sprawdz, 1500); return; }
    komunikat(s.blad || `Zainstalowano ${p.nazwa}. Otwórz Studio → Dźwięk.`, Boolean(s.blad));
    if (stanModeli.szukano) szukajModeli();
  };
  setTimeout(sprawdz, 1500);
}
