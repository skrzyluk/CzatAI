"use strict";
/* CzatAI - głos: dyktowanie (mikrofon → Parakeet w audio.cpp, D84), czytanie odpowiedzi głosem z emocjami (Chatterbox, D56)
   także w trakcie pisania i rozmowa głosowa ciągła (D52).
   Korzysta z app.js (api, el, stan, pokazBaner, autoRozmiar, policzTokeny, renderuj, wyslij, zatrzymaj) oraz
   ustawienia.js (zapiszUstawienie, statusUstawien, zaznacz). */

const eg = {
  mikrofon: $("mikrofon"), nagrywanie: $("nagrywanie"), poziom: $("poziom-dzwieku"), tekst: $("nagrywanie-tekst"),
  podpowiedz: $("podpowiedz-pola"),
  // Ustawienia → Głos
  rozpStan: $("rozpoznawanie-stan"), rozpInstaluj: $("rozpoznawanie-instaluj"), rozpUsun: $("rozpoznawanie-usun"),
  rozpUrzadzenie: $("rozpoznawanie-urzadzenie"), jezyk: $("glos-jezyk"), info: $("glos-info"),
  tempo: $("glos-tempo"), tempoWartosc: $("glos-tempo-wartosc"), czytajAuto: $("glos-czytaj-auto"),
  naBiezaco: $("glos-na-biezaco"), ukryjTekst: $("glos-ukryj-tekst"), pauza: $("glos-pauza"), pauzaWartosc: $("glos-pauza-wartosc"),
  instalacja: $("glos-instalacja"), rozmowa: $("rozmowa-glosowa"),
  mowaStan: $("mowa-model-stan"), mowaInstaluj: $("mowa-model-instaluj"), mowaUsun: $("mowa-model-usun"),
  model: $("glos-model"), modelOpis: $("glos-model-opis"),  // D103: model czytania do wyboru
};

// ============ dyktowanie ============

const dyktowanie = { stan: "bezczynne", rejestrator: null, strumien: null, kawalki: [], analiza: null, anulowane: false };

function ustawDyktowanie(stanDyktowania, tekst = "") {
  dyktowanie.stan = stanDyktowania;
  const aktywne = stanDyktowania !== "bezczynne";
  eg.nagrywanie.hidden = !aktywne && !tekst;
  eg.podpowiedz.hidden = aktywne || Boolean(tekst);
  eg.nagrywanie.classList.toggle("rozpoznaje", stanDyktowania === "rozpoznaje");
  eg.tekst.textContent = tekst || (stanDyktowania === "nagrywa" ? "Słucham… kliknij mikrofon albo Ctrl+M, żeby zakończyć (Esc anuluje)"
    : stanDyktowania === "rozpoznaje" ? "Rozpoznaję mowę…" : "");
  eg.mikrofon.setAttribute("aria-pressed", String(stanDyktowania === "nagrywa"));
  eg.mikrofon.classList.toggle("nagrywa", stanDyktowania === "nagrywa");
  eg.mikrofon.disabled = stanDyktowania === "rozpoznaje";
  eg.mikrofon.setAttribute("aria-label", stanDyktowania === "nagrywa" ? "Zakończ dyktowanie (Ctrl+M)" : "Dyktuj (Ctrl+M)");
}

let komunikatDyktowania = null;
function pokazKomunikatDyktowania(tekst) {
  ustawDyktowanie("bezczynne", tekst);
  clearTimeout(komunikatDyktowania);
  komunikatDyktowania = setTimeout(() => { if (dyktowanie.stan === "bezczynne") ustawDyktowanie("bezczynne"); }, 6000);
}

async function zacznijDyktowanie() {
  if (el.pole.disabled) {
    pokazBaner("Najpierw załaduj model - dyktowany tekst trafia do pola wiadomości.", true);
    return;
  }
  try {
    dyktowanie.strumien = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    pokazBaner(opisBleduMikrofonu(e));
    return;
  }
  const typ = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  dyktowanie.rejestrator = new MediaRecorder(dyktowanie.strumien, typ ? { mimeType: typ } : {});
  dyktowanie.kawalki = [];
  dyktowanie.anulowane = false;
  dyktowanie.rejestrator.addEventListener("dataavailable", (e) => { if (e.data.size) dyktowanie.kawalki.push(e.data); });
  dyktowanie.rejestrator.addEventListener("stop", wyslijNagranie);
  dyktowanie.rejestrator.start(250);
  pokazPoziom(dyktowanie.strumien);
  ustawDyktowanie("nagrywa");
}

function pokazPoziom(strumien) {
  try {
    const kontekst = new AudioContext();
    const analizator = kontekst.createAnalyser();
    analizator.fftSize = 512;
    kontekst.createMediaStreamSource(strumien).connect(analizator);
    const dane = new Uint8Array(analizator.fftSize);
    dyktowanie.analiza = { kontekst };
    const krok = () => {
      if (dyktowanie.stan !== "nagrywa") return;
      analizator.getByteTimeDomainData(dane);
      let suma = 0;
      for (const v of dane) suma += ((v - 128) / 128) ** 2;
      eg.poziom.style.width = `${Math.min(100, Math.sqrt(suma / dane.length) * 400)}%`;
      requestAnimationFrame(krok);
    };
    krok();
  } catch { /* wskaźnik poziomu jest tylko pomocniczy */ }
}

function zakonczNagrywanie(anuluj = false) {
  if (dyktowanie.stan !== "nagrywa") return;
  dyktowanie.anulowane = anuluj;
  dyktowanie.rejestrator.stop();
  for (const sciezka of dyktowanie.strumien.getTracks()) sciezka.stop();
  dyktowanie.analiza?.kontekst.close();
  eg.poziom.style.width = "0";
  if (anuluj) ustawDyktowanie("bezczynne");
}

async function wyslijNagranie() {
  if (dyktowanie.anulowane) return;
  const nagranie = new Blob(dyktowanie.kawalki, { type: dyktowanie.rejestrator.mimeType || "audio/webm" });
  ustawDyktowanie("rozpoznaje");
  try {
    const odp = await fetch("/api/glos/rozpoznaj", { method: "POST", headers: { "Content-Type": nagranie.type, ...NAGLOWEK_CZATAI }, body: nagranie });
    let dane = null;
    try { dane = await odp.json(); } catch { /* brak treści */ }
    if (!odp.ok) throw new Error(opisBledu(dane, odp.status));
    if (dane.tekst) wstawDoPola(dane.tekst);
    const urz = dane.urzadzenie === "cuda" ? "karta" : "procesor";
    pokazKomunikatDyktowania(dane.uwaga ? dane.uwaga
      : dane.tekst ? `Rozpoznano w ${String(dane.czas).replace(".", ",")} s (${dane.model}, ${urz}).` : "Nie rozpoznano mowy - spróbuj mówić bliżej mikrofonu.");
  } catch (e) {
    ustawDyktowanie("bezczynne");
    pokazBaner(e.message);
  }
}

function wstawDoPola(tekst) {
  const pole = el.pole;
  const [a, b] = [pole.selectionStart ?? pole.value.length, pole.selectionEnd ?? pole.value.length];
  const przed = pole.value.slice(0, a);
  const odstep = przed && !/\s$/.test(przed) ? " " : "";
  pole.value = przed + odstep + tekst + pole.value.slice(b);
  const kursor = (przed + odstep + tekst).length;
  pole.setSelectionRange(kursor, kursor);
  autoRozmiar();
  policzTokeny();
  pole.focus();
}

function przelaczDyktowanie() {
  if (typeof wiadomoscGlosowa !== "undefined" && wiadomoscGlosowa.rejestrator) return;  // D94: mikrofon zajęty nagraniem
  if (dyktowanie.stan === "nagrywa") zakonczNagrywanie();
  else if (dyktowanie.stan === "bezczynne") zacznijDyktowanie();
}

eg.mikrofon.addEventListener("click", przelaczDyktowanie);
document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && !e.altKey && (e.key === "m" || e.key === "M")) {
    if ($("widok-czat").hidden) return;
    e.preventDefault();
    przelaczDyktowanie();
  } else if (e.key === "Escape" && dyktowanie.stan === "nagrywa") {
    e.preventDefault();
    e.stopImmediatePropagation();
    zakonczNagrywanie(true);
  } else if (e.key === "Escape" && czytnik.wiadomosc && !stan.generuje && !document.querySelector("dialog[open]")) {
    zatrzymajCzytanie();
  }
}, true);

// ============ czytanie odpowiedzi (D56: tylko głos z emocjami) ============

const czytnik = { wiadomosc: null, lektor: null, zdania: null };

const IKONA_GLOSNIK = '<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>';
const IKONA_STOP = '<svg class="i wypelniona" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>';

/** Przycisk przy odpowiedzi modelu (wywoływany z app.js przy renderowaniu). */
function przyciskCzytaj(w) {
  const czyta = czytnik.wiadomosc === w;
  const b = document.createElement("button");
  b.type = "button";
  b.className = "btn btn-g btn-male";
  b.innerHTML = (czyta ? IKONA_STOP : IKONA_GLOSNIK) + `<span>${czyta ? "Zatrzymaj" : "Przeczytaj"}</span>`;
  b.addEventListener("click", () => (czytnik.wiadomosc === w ? zatrzymajCzytanie() : czytaj(w)));
  return b;
}

/** Czytanie jest potrzebne, więc karta należy do głosu (D56). */
const glosPotrzebny = () => Boolean(stan.ustawienia?.glos_czytaj_auto || rozmowa.aktywna);

/** Karta dla głosu: serwer przenosi model czatu na procesor, gdy trzeba; czekamy, aż model znów będzie gotowy. */
async function przygotujGlos() {
  // D123: w trakcie pracy Studio głos czeka na kartę (bez drugiego procesu na karcie)
  const s = await czekajNaKarte(() => api("/api/glos/miejsce", { method: "POST", body: JSON.stringify({ potrzebne: true }) }));
  if (!s.przenosi) return;
  pokazBaner("Przenoszę model czatu na procesor - karta będzie dla głosu z emocjami…", true);
  for (let i = 0; i < 600; i++) {
    await new Promise((r) => setTimeout(r, 500));
    const st = await api("/api/silnik/status");
    if (st.stan !== "laduje") { pokazBaner(st.stan === "blad" ? st.blad : ""); return; }
  }
}

async function zwolnijGlosGdyNiepotrzebny() {
  if (glosPotrzebny()) return;
  try { await api("/api/glos/miejsce", { method: "POST", body: JSON.stringify({ potrzebne: false }) }); } catch { /* następnym razem */ }
}

/** Tekst → adres WAV; null, gdy po usunięciu Markdownu nie ma czego czytać (204). */
async function syntezuj(tekst) {
  const odp = await fetch("/api/glos/mow", { method: "POST", headers: { "Content-Type": "application/json", ...NAGLOWEK_CZATAI },
    body: JSON.stringify({ tekst, rodzaj: stan.rodzaj }) }); // głos i emocje rodzaju rozmowy
  if (odp.status === 204) return null;
  if (!odp.ok) throw new Error(opisBledu(await odp.json().catch(() => null), odp.status));
  return URL.createObjectURL(await odp.blob());
}

/** Kolejka czytania: następny fragment syntezuje się w trakcie odtwarzania bieżącego; fragmenty można dokładać. */
class Lektor {
  constructor() {
    this.kolejka = [];
    this.zamkniety = false;
    this.przerwany = false;
    this.audio = null;
    this._budz = null;
    this.koniec = new Promise((r) => { this._zakoncz = r; });
    this._petla();
  }

  dodaj(tekst) { if (tekst.trim()) { this.kolejka.push(tekst); this._budz?.(); } }
  zamknij() { this.zamkniety = true; this._budz?.(); }
  przerwij() { this.przerwany = true; this.audio?.pause(); this._budz?.(); }

  /** Promise adresu WAV (null - nic do czytania) albo undefined - koniec kolejki. */
  async _pobierzNastepny() {
    while (!this.kolejka.length && !this.zamkniety && !this.przerwany) await new Promise((r) => { this._budz = r; });
    if (this.przerwany || !this.kolejka.length) return undefined;
    return syntezuj(this.kolejka.shift());
  }

  async _petla() {
    try {
      let wav = this._pobierzNastepny();
      for (;;) {
        const adres = await wav;
        if (adres === undefined || this.przerwany) break;
        wav = this._pobierzNastepny();
        wav.catch(() => {}); // błąd zobaczymy przy await; po przerwaniu - bez ostrzeżeń w konsoli
        if (adres) await this._odtworz(adres);
      }
    } catch (e) {
      if (!this.przerwany) pokazBaner(e.message);
    } finally {
      this._zakoncz();
    }
  }

  _odtworz(adres) {
    return new Promise((rozwiaz) => {
      const audio = new Audio(adres);
      audio.playbackRate = Number(stan.ustawienia?.glos_tempo) || 1; // przeglądarka zachowuje wysokość głosu
      this.audio = audio;
      const koniec = () => { URL.revokeObjectURL(adres); rozwiaz(); };
      audio.addEventListener("ended", koniec);
      audio.addEventListener("pause", koniec);
      audio.addEventListener("error", koniec);
      audio.addEventListener("playing", () => { if (rozmowa.aktywna && rozmowa.stan === "mysli") ustawRozmowe("mowi"); });
      if (this.przerwany) { koniec(); return; }
      audio.play().catch((e) => { pokazBaner(`Nie udało się odtworzyć dźwięku: ${e.message}`); koniec(); });
    });
  }
}

/** Dzieli strumień odpowiedzi na zdania do czytania; bloki kodu pomija. Pierwsze zdanie tnie już na przecinku. */
class Zdania {
  constructor(naZdanie) {
    this.naZdanie = naZdanie;
    this.bufor = "";
    this.wKodzie = false;
    this.pierwsze = true;
  }

  dodaj(tekst) { this.bufor += tekst; this._tnij(false); }
  zakoncz() { this._tnij(true); }

  _wyslij(tekst) {
    if (!tekst.trim()) return;
    this.naZdanie(tekst.trim());
    this.pierwsze = false;
  }

  _tnij(koniec) {
    for (;;) {
      if (this.wKodzie) {
        const z = this.bufor.indexOf("```");
        if (z < 0) { this.bufor = this.bufor.slice(-2); return; } // zostaw ogon - znacznik może przyjść w częściach
        this.bufor = this.bufor.slice(z + 3);
        this.wKodzie = false;
        continue;
      }
      const kod = this.bufor.indexOf("```");
      const tekst = kod >= 0 ? this.bufor.slice(0, kod) : this.bufor;
      const zdanie = /[.!?…](?=\s)|\n/.exec(tekst); // (?=\s): „3.5” i koniec, który jeszcze nie przyszedł, nie tną
      let ciecie = zdanie ? zdanie.index + zdanie[0].length : -1;
      if (this.pierwsze) { // pierwszy dźwięk szybciej: już po przecinku, gdy jest dość tekstu
        const przecinek = /[,;:](?=\s)/g;
        przecinek.lastIndex = 20;
        const m = przecinek.exec(tekst);
        if (m && (ciecie < 0 || m.index + 1 < ciecie)) ciecie = m.index + 1;
      }
      if (ciecie < 0 && tekst.length > 150) { const spacja = tekst.lastIndexOf(" ", 150); ciecie = spacja > 50 ? spacja : 150; }
      if (ciecie < 0) {
        if (kod >= 0) {
          this._wyslij(tekst);
          this.naZdanie("Fragment kodu pominięty.");
          this.bufor = this.bufor.slice(kod + 3);
          this.wKodzie = true;
          continue;
        }
        if (koniec) { this._wyslij(this.bufor); this.bufor = ""; }
        return;
      }
      this._wyslij(tekst.slice(0, ciecie));
      this.bufor = this.bufor.slice(ciecie);
    }
  }
}

function zatrzymajCzytanie() {
  const lektor = czytnik.lektor;
  czytnik.lektor = null; // przed przerwaniem: koniecCzytania nie wznowi wtedy słuchania
  czytnik.zdania = null;
  lektor?.przerwij();
  const byla = czytnik.wiadomosc;
  czytnik.wiadomosc = null;
  if (byla) renderuj();
}

function zacznijCzytanie(w) {
  zatrzymajCzytanie();
  const lektor = new Lektor();
  czytnik.wiadomosc = w;
  czytnik.lektor = lektor;
  lektor.koniec.then(() => {
    if (czytnik.lektor !== lektor) return; // przerwane albo zastąpione
    czytnik.lektor = null;
    czytnik.wiadomosc = null;
    renderuj();
    if (rozmowa.aktywna) rozmowaSluchaj();
  });
  return lektor;
}

async function czytaj(w) {
  if (!w.content) return;
  const lektor = zacznijCzytanie(w);
  renderuj();
  try {
    await przygotujGlos();
    const { fragmenty } = await api("/api/glos/przygotuj", { method: "POST", body: JSON.stringify({ tekst: w.content }) });
    for (const f of fragmenty) lektor.dodaj(f);
  } catch (e) {
    pokazBaner(e.message);
  }
  lektor.zamknij();
}

// shortcut: z dostępem do internetu czytamy po napisaniu - w strumieniu bywają wywołania narzędzi
const czytacNaBiezaco = () => !stan.ustawienia?.internet
  && (rozmowa.aktywna || Boolean(stan.ustawienia?.glos_czytaj_auto && stan.ustawienia?.glos_na_biezaco));

/** Wywoływane przez app.js: przed wysłaniem (karta dla głosu), na początku, przy każdym tokenie i po odpowiedzi. */
async function przedOdpowiedzia() {
  zatrzymajCzytanie();
  if (glosPotrzebny()) {
    try { await przygotujGlos(); } catch (e) { pokazBaner(e.message); }
  }
}

function naPoczatekOdpowiedzi(w) {
  if (!czytacNaBiezaco()) return;
  const lektor = zacznijCzytanie(w);
  czytnik.zdania = new Zdania((t) => lektor.dodaj(t));
}

function naTokenie(tekst) { czytnik.zdania?.dodaj(tekst); }

function poOdpowiedzi(w) {
  if (czytnik.zdania && czytnik.wiadomosc === w) {
    if (w.blad) czytnik.lektor.przerwij();
    else { czytnik.zdania.zakoncz(); czytnik.lektor.zamknij(); }
    czytnik.zdania = null;
    return;
  }
  if (glosPotrzebny() && w.content && !w.blad) czytaj(w);
  else if (rozmowa.aktywna) rozmowaSluchaj();
}

// ============ rozmowa głosowa (D52): mówisz, pauza wysyła, odpowiedź czytana, potem znowu słucha ============

const rozmowa = { aktywna: false, stan: "", strumien: null, kontekst: null, analizator: null, dane: null,
  rejestrator: null, timer: null, szum: 0.01, mowaOd: 0, ciszaOd: 0, startNagrania: 0 };

const OPIS_ROZMOWY = { przygotowanie: "Przygotowuję rozmowę głosową…", slucha: "Słucham…",
  nagrywa: "Słucham… pauza wyśle wypowiedź", mysli: "Myślę…", mowi: "Mówię… zacznij mówić, żeby przerwać" };

function ustawRozmowe(stanRozmowy) {
  rozmowa.stan = stanRozmowy;
  const a = rozmowa.aktywna;
  eg.rozmowa.classList.toggle("nagrywa", a);
  eg.rozmowa.setAttribute("aria-pressed", String(a));
  eg.rozmowa.setAttribute("aria-label", a ? "Zakończ rozmowę głosową" : "Rozmowa głosowa");
  eg.rozmowa.title = a ? "Zakończ rozmowę głosową" : "Rozmowa głosowa: mówisz, pauza wysyła wypowiedź, odpowiedź jest czytana na głos";
  eg.mikrofon.disabled = a;
  eg.nagrywanie.hidden = !a;
  eg.podpowiedz.hidden = a;
  eg.nagrywanie.classList.toggle("rozpoznaje", stanRozmowy === "mysli");
  eg.tekst.textContent = a ? OPIS_ROZMOWY[stanRozmowy] || "" : "";
  const ukryj = a && Boolean(stan.ustawienia?.glos_ukryj_tekst);
  if (document.body.classList.contains("ukryj-odpowiedzi") !== ukryj) document.body.classList.toggle("ukryj-odpowiedzi", ukryj);
}

function opisBleduMikrofonu(e) {
  return e.name === "NotAllowedError"
    ? "Przeglądarka nie ma dostępu do mikrofonu. Kliknij ikonę kłódki w pasku adresu, zezwól na mikrofon i spróbuj ponownie."
    : e.name === "NotFoundError" ? "Nie wykryto mikrofonu. Podłącz go albo włącz w ustawieniach Windows."
      : `Nie udało się włączyć mikrofonu: ${e.message}`;
}

async function zacznijRozmowe() {
  if (stan.silnik.stan !== "gotowy") {
    pokazBaner("Najpierw załaduj model - rozmowa głosowa potrzebuje modelu czatu.", true);
    return;
  }
  if (dyktowanie.stan === "nagrywa") zakonczNagrywanie(true);
  try {
    rozmowa.strumien = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true,
      noiseSuppression: true, autoGainControl: true } }); // tłumienie echa: głos z głośników nie przerywa sam siebie
  } catch (e) {
    pokazBaner(opisBleduMikrofonu(e));
    return;
  }
  rozmowa.aktywna = true;
  ustawRozmowe("przygotowanie");
  renderuj();
  try { await przygotujGlos(); } catch (e) { pokazBaner(e.message); }
  if (!rozmowa.aktywna) return;
  try {
    rozmowa.kontekst = new AudioContext();
    rozmowa.analizator = rozmowa.kontekst.createAnalyser();
    rozmowa.analizator.fftSize = 1024;
    rozmowa.kontekst.createMediaStreamSource(rozmowa.strumien).connect(rozmowa.analizator);
    rozmowa.dane = new Uint8Array(rozmowa.analizator.fftSize);
  } catch (e) {
    pokazBaner(`Nie udało się uruchomić analizy dźwięku: ${e.message}`);
    zakonczRozmowe();
    return;
  }
  rozmowa.timer = setInterval(krokRozmowy, 50);
  rozmowaSluchaj();
}

function zakonczRozmowe() {
  rozmowa.aktywna = false;
  clearInterval(rozmowa.timer);
  rozmowa.rejestrator?.state === "recording" && rozmowa.rejestrator.stop();
  rozmowa.rejestrator = null;
  for (const sciezka of rozmowa.strumien?.getTracks() || []) sciezka.stop();
  rozmowa.kontekst?.close();
  Object.assign(rozmowa, { strumien: null, kontekst: null, analizator: null });
  zatrzymajCzytanie();
  eg.poziom.style.width = "0";
  ustawRozmowe("");
  renderuj();
  zwolnijGlosGdyNiepotrzebny();
}

function nowyRejestrator() {
  if (rozmowa.rejestrator?.state === "recording") rozmowa.rejestrator.stop(); // poprzednie nagranie (cisza) - do kosza
  const typ = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  const rejestrator = new MediaRecorder(rozmowa.strumien, typ ? { mimeType: typ } : {});
  rejestrator.kawalki = [];
  rejestrator.addEventListener("dataavailable", (e) => { if (e.data.size) rejestrator.kawalki.push(e.data); });
  rejestrator.start(250);
  rozmowa.rejestrator = rejestrator;
  rozmowa.startNagrania = performance.now();
}

function rozmowaSluchaj() {
  if (!rozmowa.aktywna) return;
  nowyRejestrator();
  rozmowa.mowaOd = 0;
  rozmowa.ciszaOd = 0;
  ustawRozmowe("slucha");
}

function krokRozmowy() {
  const r = rozmowa;
  if (!r.aktywna || !r.analizator) return;
  r.analizator.getByteTimeDomainData(r.dane);
  let suma = 0;
  for (const v of r.dane) suma += ((v - 128) / 128) ** 2;
  const rms = Math.sqrt(suma / r.dane.length);
  eg.poziom.style.width = `${Math.min(100, rms * 400)}%`;
  const teraz = performance.now();
  // próg nad poziomem szumu; w trakcie czytania wyższy - resztki echa z głośników nie mogą przerwać odpowiedzi
  const prog = Math.max(0.015, r.szum * 3) * (czytnik.lektor ? 2.5 : 1);
  if (r.stan === "slucha" && rms < prog) r.szum = r.szum * 0.98 + rms * 0.02;
  const glosno = rms > prog;
  if (r.stan === "slucha") {
    r.mowaOd = glosno ? r.mowaOd || teraz : 0;
    if (r.mowaOd && teraz - r.mowaOd > 200) { r.ciszaOd = 0; ustawRozmowe("nagrywa"); }
    else if (teraz - r.startNagrania > 30_000) nowyRejestrator(); // nie trzymaj długiej ciszy w nagraniu
  } else if (r.stan === "nagrywa") {
    r.ciszaOd = glosno ? 0 : r.ciszaOd || teraz;
    const pauza = (Number(stan.ustawienia?.glos_pauza) || 1.2) * 1000;
    if ((r.ciszaOd && teraz - r.ciszaOd > pauza) || teraz - r.startNagrania > 60_000) wyslijWypowiedz();
  } else if (r.stan === "mowi" || (r.stan === "mysli" && stan.generuje)) {
    r.mowaOd = glosno ? r.mowaOd || teraz : 0;
    if (r.mowaOd && teraz - r.mowaOd > 300) przerwijGlosem();
  }
}

function zatrzymajRejestrator(rejestrator) {
  return new Promise((rozwiaz) => {
    rejestrator.addEventListener("stop", () => rozwiaz(new Blob(rejestrator.kawalki, { type: rejestrator.mimeType || "audio/webm" })));
    rejestrator.stop();
  });
}

async function wyslijWypowiedz() {
  const rejestrator = rozmowa.rejestrator;
  rozmowa.rejestrator = null;
  ustawRozmowe("mysli");
  const nagranie = await zatrzymajRejestrator(rejestrator);
  try {
    const odp = await fetch("/api/glos/rozpoznaj", { method: "POST",
      headers: { "Content-Type": nagranie.type, ...NAGLOWEK_CZATAI }, body: nagranie });
    const dane = await odp.json().catch(() => null);
    if (!odp.ok) throw new Error(opisBledu(dane, odp.status));
    if (!rozmowa.aktywna) return;
    if (!dane.tekst?.trim() || stan.generuje || !modelGotowy()) { rozmowaSluchaj(); return; }
    el.pole.value = dane.tekst;
    await wyslij(); // dalej: czytanie w trakcie pisania, a po nim znowu słuchanie (zacznijCzytanie)
  } catch (e) {
    pokazBaner(e.message);
    rozmowaSluchaj();
  }
}

/** Mówienie w trakcie odpowiedzi: głos i pisanie stop, słuchamy użytkownika. */
function przerwijGlosem() {
  zatrzymajCzytanie();
  if (stan.generuje) zatrzymaj(); // app.js
  nowyRejestrator();
  rozmowa.ciszaOd = 0;
  ustawRozmowe("nagrywa");
}

eg.rozmowa.addEventListener("click", () => (rozmowa.aktywna ? zakonczRozmowe() : zacznijRozmowe()));

// ============ Ustawienia → Głos ============

let stanGlosu = null;

async function odswiezStanGlosu() {
  try { stanGlosu = await api("/api/glos/stan"); } catch { return; }
  pokazStanGlosu();
}

function pokazStanGlosu() {
  if (!stanGlosu) return;
  const instalacja = stanModeli?.instalacja || {};
  const trwa = ["przygotowanie", "pobiera", "weryfikacja"].includes(instalacja.stan);
  const czytanie = stanGlosu.czytanie || [];
  const wybrany = wybranyModelGlosu();
  if (czytanie.length && eg.model.options.length !== czytanie.length) {
    eg.model.replaceChildren(...czytanie.map((m) => new Option(`${m.nazwa} (${fmtRozmiar(m.rozmiar)})`, m.id)));
  }
  for (const o of eg.model.options) {
    const m = czytanie.find((x) => x.id === o.value);
    o.textContent = `${m.nazwa} (${fmtRozmiar(m.rozmiar)})${m.zainstalowany ? "" : " – nie zainstalowano"}`;
  }
  if (document.activeElement !== eg.model) eg.model.value = wybrany;
  const opisModelu = czytanie.find((m) => m.id === eg.model.value);
  eg.modelOpis.textContent = opisModelu?.info || "";
  for (const [stanEl, inst, usun, info] of [[eg.rozpStan, eg.rozpInstaluj, eg.rozpUsun, stanGlosu.mowa?.parakeet],
    [eg.mowaStan, eg.mowaInstaluj, eg.mowaUsun, stanGlosu.mowa?.[eg.model.value]]]) {
    stanEl.textContent = info?.zainstalowany ? "zainstalowany" : "nie zainstalowano";
    stanEl.classList.toggle("ok", Boolean(info?.zainstalowany));
    inst.hidden = Boolean(info?.zainstalowany);
    usun.hidden = !info?.zainstalowany;
    inst.disabled = trwa;
  }
  // D84: urządzenie wybiera aplikacja - karta zintegrowana albo procesor; karta osobna zostaje dla czatu
  const gdzie = stanGlosu.rozpoznawanie;
  eg.rozpUrzadzenie.textContent = !gdzie ? "–"
    : gdzie === "procesor" ? "procesor (ok. 2,7 s na 5 s mowy) – karta graficzna zostaje dla modelu czatu"
      : `${gdzie} – karta graficzna zostaje dla modelu czatu`;
  eg.info.textContent = gdzie ? "" : "Dyktowanie wymaga silnika mowy (audio.cpp) z sekcji poniżej.";
}

const opisSuwaka = (v, jednostka) => `${Number(v).toFixed(jednostka === "×" ? 2 : 1).replace(".", ",")}${jednostka}`;

function wypelnijGlos(u) {
  eg.jezyk.value = u.glos_jezyk;
  // nie nadpisuj suwaka w trakcie przesuwania (odpowiedź na wcześniejszy zapis cofnęłaby wartość)
  for (const [suwak, wartosc, pole, jednostka] of [[eg.tempo, u.glos_tempo, eg.tempoWartosc, "×"], [eg.pauza, u.glos_pauza, eg.pauzaWartosc, " s"]]) {
    if (zapisSuwaka === null && document.activeElement !== suwak) { suwak.value = wartosc; pole.textContent = opisSuwaka(wartosc, jednostka); }
  }
  eg.czytajAuto.checked = Boolean(u.glos_czytaj_auto);
  eg.naBiezaco.checked = Boolean(u.glos_na_biezaco);
  eg.ukryjTekst.checked = Boolean(u.glos_ukryj_tekst);
  pokazStanGlosu();
}

eg.jezyk.addEventListener("change", () => zapiszUstawienie({ glos_jezyk: eg.jezyk.value }));
for (const [pole, klucz] of [[eg.naBiezaco, "glos_na_biezaco"], [eg.ukryjTekst, "glos_ukryj_tekst"]]) {
  pole.addEventListener("change", () => zapiszUstawienie({ [klucz]: pole.checked }));
}
eg.czytajAuto.addEventListener("change", async () => {
  await zapiszUstawienie({ glos_czytaj_auto: eg.czytajAuto.checked });
  if (eg.czytajAuto.checked) przygotujGlos().catch((e) => statusUstawien(e.message, true)); // od razu, nie przy pierwszej odpowiedzi
  else zwolnijGlosGdyNiepotrzebny();
});
let zapisSuwaka = null;
for (const [suwak, pole, klucz, jednostka] of [[eg.tempo, eg.tempoWartosc, "glos_tempo", "×"], [eg.pauza, eg.pauzaWartosc, "glos_pauza", " s"]]) {
  suwak.addEventListener("input", () => {
    pole.textContent = opisSuwaka(suwak.value, jednostka);
    clearTimeout(zapisSuwaka);
    zapisSuwaka = setTimeout(async () => {
      await zapiszUstawienie({ [klucz]: Number(suwak.value) });
      zapisSuwaka = null;
    }, 400);
  });
}

async function zainstalujGlos(rodzaj, nazwa) {
  try {
    await api("/api/glos/zainstaluj", { method: "POST", body: JSON.stringify({ rodzaj, nazwa }) });
    eg.instalacja.textContent = "Rozpoczęto instalację…";
  } catch (e) {
    statusUstawien(e.message, true);
  }
  pokazStanGlosu();
}

async function odinstalujGlos(rodzaj, nazwa) {
  const tak = await potwierdz({ tytul: `Odinstalować „${nazwa}”?`, tekst: "Pliki zostaną usunięte z dysku. Możesz je zainstalować ponownie w każdej chwili.",
    tak: "Odinstaluj", niebezpieczne: true });
  if (!tak) return;
  try { await api(`/api/glos/${rodzaj}/${nazwa}`, { method: "DELETE" }); statusUstawien("Odinstalowano"); } catch (e) { statusUstawien(e.message, true); }
  odswiezStanGlosu();
}

eg.rozpInstaluj.addEventListener("click", () => zainstalujGlos("mowa", "parakeet"));
eg.rozpUsun.addEventListener("click", () => odinstalujGlos("mowa", "parakeet"));
eg.mowaInstaluj.addEventListener("click", () => zainstalujGlos("mowa", eg.model.value));
eg.mowaUsun.addEventListener("click", () => odinstalujGlos("mowa", eg.model.value));

/** D103: model czytania z Ustawień (po odinstalowaniu wybranego serwer czyta pierwszym zainstalowanym). */
function wybranyModelGlosu() {
  return stan.ustawienia?.glos_model || "chatterbox";
}
eg.model.addEventListener("change", async () => {
  const m = (stanGlosu?.czytanie || []).find((x) => x.id === eg.model.value);
  pokazStanGlosu();
  if (!m?.zainstalowany) {  // najpierw instalacja - wybór zapisuje się, gdy model jest na dysku
    statusUstawien(`${m?.nazwa || "Model"} nie jest zainstalowany – kliknij „Zainstaluj”.`);
    return;
  }
  await zapiszUstawienie({ glos_model: eg.model.value }, `Odpowiedzi czyta teraz ${m.nazwa}`);
});

// postęp instalacji modeli głosowych (ten sam strumień co instalacja modeli czatu - modele.js)
document.addEventListener("czatai:instalacja", (e) => {
  const s = e.detail;
  if (s.rodzaj !== "mowa") return;
  const nazwa = s.nazwa || "";
  eg.instalacja.textContent = {
    przygotowanie: `Instalowanie „${nazwa}”: przygotowanie…`,
    pobiera: `Instalowanie „${nazwa}”: ${fmtRozmiar(s.pobrane)} z ${fmtRozmiar(s.calkowite)}`,
    weryfikacja: `Instalowanie „${nazwa}”: sprawdzanie sumy kontrolnej…`,
    zakonczone: `Zainstalowano „${nazwa}”.`,
    blad: `Instalacja „${nazwa}” nie powiodła się: ${s.blad || ""}`,
    anulowano: `Anulowano instalację „${nazwa}”.`,
  }[s.stan] || "";
  if (s.stan === "zakonczone" && s.nazwa === eg.model.value && (stanGlosu?.czytanie || []).some((m) => m.id === s.nazwa)) {
    zapiszUstawienie({ glos_model: s.nazwa }, "Zainstalowano i wybrano model głosu");  // D103: zainstalowany = wybrany
  }
  if (!["przygotowanie", "pobiera", "weryfikacja"].includes(s.stan)) odswiezStanGlosu();
  else pokazStanGlosu();
});

odswiezStanGlosu();
