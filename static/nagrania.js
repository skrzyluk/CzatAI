"use strict";
/* CzatAI - nagrania w wiadomościach (D94): pliki dźwiękowe (spinacz, przeciąganie) i wiadomość głosowa z mikrofonu
   dla modelu, który słyszy dźwięk (projektor z koderem dźwięku, np. Gemma-4). Każde nagranie przeglądarka zamienia
   na WAV 16 kHz mono 16 bit - jedyny format przyjmowany przez API; zapis z rozmową w meta.nagrania.
   Korzysta z app.js (stan, el, nowy, pokazBaner, modelGotowy) i obrazy.js (renderujZalaczniki). */

const MAKS_NAGRAN = 3;
const MAKS_SEKUND_NAGRAN = 300;  // razem w jednej wiadomości (decyzja użytkownika: do 3 nagrań, razem 5 minut)
const CZESTOTLIWOSC = 16000;
const jestNagraniem = (p) => p.type.startsWith("audio/") || p.type === "video/webm" || /\.(wav|mp3|m4a|ogg|oga|opus|flac|webm|aac)$/i.test(p.name || "");
stan.nagrania = [];  // [{dane: data URL WAV, nazwa, czas_s}] czekające na wysłanie

function fmtCzasNagrania(s) {
  const c = Math.round(s || 0);
  return `${Math.floor(c / 60)}:${String(c % 60).padStart(2, "0")}`;
}

const sekundyNagran = () => stan.nagrania.reduce((suma, n) => suma + n.czas_s, 0);

function naDataUrl(blob) {
  return new Promise((ok, blad) => {
    const r = new FileReader();
    r.onload = () => ok(r.result);
    r.onerror = () => blad(r.error);
    r.readAsDataURL(blob);
  });
}

/** Dowolny dźwięk, który przeglądarka zdekoduje -> WAV 16 kHz mono 16 bit (kanały uśrednione). */
async function naWav(blob) {
  // OfflineAudioContext dekoduje i od razu przelicza na swoją częstotliwość
  const audio = await new OfflineAudioContext(1, 1, CZESTOTLIWOSC).decodeAudioData(await blob.arrayBuffer());
  const kanaly = [...Array(audio.numberOfChannels)].map((_, k) => audio.getChannelData(k));
  const pcm = new Int16Array(audio.length);
  for (let i = 0; i < pcm.length; i++) {
    let s = 0;
    for (const k of kanaly) s += k[i];
    pcm[i] = Math.max(-1, Math.min(1, s / kanaly.length)) * 0x7fff;
  }
  const wav = new DataView(new ArrayBuffer(44 + pcm.byteLength));
  const napis = (od, tekst) => [...tekst].forEach((c, i) => wav.setUint8(od + i, c.charCodeAt(0)));
  napis(0, "RIFF"); wav.setUint32(4, 36 + pcm.byteLength, true); napis(8, "WAVEfmt "); wav.setUint32(16, 16, true);
  wav.setUint16(20, 1, true); wav.setUint16(22, 1, true); wav.setUint32(24, CZESTOTLIWOSC, true);
  wav.setUint32(28, CZESTOTLIWOSC * 2, true); wav.setUint16(32, 2, true); wav.setUint16(34, 16, true);
  napis(36, "data"); wav.setUint32(40, pcm.byteLength, true);
  new Int16Array(wav.buffer, 44).set(pcm);
  return { dane: await naDataUrl(new Blob([wav], { type: "audio/wav" })), czas_s: pcm.length / CZESTOTLIWOSC };
}

/** Dodaje nagranie do wiadomości, jeśli mieści się w limitach; zwraca true po dodaniu. */
function dodajNagranie(n) {
  if (stan.nagrania.length >= MAKS_NAGRAN) {
    pokazBaner(`Najwyżej ${MAKS_NAGRAN} nagrania w jednej wiadomości.`);
    return false;
  }
  if (sekundyNagran() + n.czas_s > MAKS_SEKUND_NAGRAN + 1) {
    pokazBaner(`Nagrania w jednej wiadomości mogą trwać razem najwyżej ${MAKS_SEKUND_NAGRAN / 60} minut `
      + `(zostało ${fmtCzasNagrania(Math.max(0, MAKS_SEKUND_NAGRAN - sekundyNagran()))}). Skróć nagranie albo wyślij je osobno.`);
    return false;
  }
  stan.nagrania.push(n);
  return true;
}

async function dodajNagrania(pliki) {
  if (!stan.silnik.dzwiek) {
    pokazBaner("Załadowany model nie słyszy dźwięku. Wybierz model z obsługą dźwięku (Modele → plakietka „dźwięk”, np. Gemma-4).");
    return;
  }
  for (const p of pliki) {
    try {
      if (!dodajNagranie({ ...(await naWav(p)), nazwa: p.name || "nagranie" })) break;
    } catch {
      pokazBaner(`Nie udało się odczytać nagrania ${p.name || ""} – przeglądarka nie zna tego formatu.`.replace("  ", " "));
    }
  }
  renderujZalaczniki();
  el.pole.focus();
}

let odsluch = null;  // odtwarzanie kafelka przed wysłaniem
function kafelkiNagran() {
  return stan.nagrania.map((n, i) => {
    const kafel = nowy("div", "zalacznik zalacznik-nagranie");
    const graj = nowy("button", "graj-nagranie", "▶");
    graj.type = "button";
    graj.setAttribute("aria-label", `Odsłuchaj: ${n.nazwa}`);
    graj.addEventListener("click", () => {
      if (odsluch?.src === n.dane && !odsluch.paused) { odsluch.pause(); graj.textContent = "▶"; return; }
      odsluch?.pause();
      odsluch = new Audio(n.dane);
      odsluch.addEventListener("ended", () => { graj.textContent = "▶"; });
      odsluch.play().catch(() => {});
      graj.textContent = "❚❚";
    });
    const usun = nowy("button", "usun-zalacznik", "×");
    usun.type = "button";
    usun.setAttribute("aria-label", `Usuń nagranie ${n.nazwa}`);
    usun.addEventListener("click", () => { odsluch?.pause(); stan.nagrania.splice(i, 1); renderujZalaczniki(); el.pole.focus(); });
    kafel.append(graj, nowy("span", "opis-nagrania", `♪ ${n.nazwa} ${fmtCzasNagrania(n.czas_s)}`), usun);
    return kafel;
  });
}

/** Nagrania do nowej wiadomości (i wyczyszczenie pola załączników). */
function pobierzNagrania() {
  const nagrania = stan.nagrania;
  stan.nagrania = [];
  odsluch?.pause();
  renderujZalaczniki();
  return nagrania;
}

/** Odtwarzacze w dymku wiadomości. */
function widokNagran(nagrania) {
  const ramka = nowy("div", "nagrania-wiadomosci");
  for (const n of nagrania) {
    const wiersz = nowy("div", "nagranie-wiadomosci");
    const audio = nowy("audio");
    audio.controls = true;
    audio.preload = "none";
    audio.src = n.dane;
    audio.setAttribute("aria-label", `Odtwórz: ${n.nazwa}`);
    wiersz.append(nowy("span", "opis-nagrania", `♪ ${n.nazwa} ${fmtCzasNagrania(n.czas_s)}`), audio);
    ramka.append(wiersz);
  }
  return ramka;
}

// --- wiadomość głosowa z mikrofonu ---

const en = { przycisk: $("nagraj-wiadomosc"), pasek: $("nagrywanie"), tekst: $("nagrywanie-tekst"), poziom: $("poziom-dzwieku"),
  podpowiedz: $("podpowiedz-pola") };
const wiadomoscGlosowa = { rejestrator: null, strumien: null, kawalki: [], start: 0, zegar: null, kontekst: null, odrzuc: false };

function odswiezNagrywanie() {
  const slyszy = Boolean(stan.silnik.dzwiek) && modelGotowy();
  en.przycisk.hidden = !slyszy && !wiadomoscGlosowa.rejestrator;
  en.przycisk.disabled = stan.generuje && !wiadomoscGlosowa.rejestrator;
}

function pokazPasekNagrania() {
  const uplynelo = (performance.now() - wiadomoscGlosowa.start) / 1000;
  const limit = MAKS_SEKUND_NAGRAN - sekundyNagran();
  en.tekst.textContent = `Nagrywam wiadomość… ${fmtCzasNagrania(uplynelo)} / ${fmtCzasNagrania(limit)} – kliknij ◉, żeby zakończyć (Esc odrzuca)`;
  if (uplynelo >= limit) zakonczWiadomoscGlosowa();
}

async function zacznijWiadomoscGlosowa() {
  if (typeof dyktowanie !== "undefined" && dyktowanie.stan !== "bezczynne") return;
  if (typeof rozmowa !== "undefined" && rozmowa.aktywna) {
    pokazBaner("Najpierw zakończ rozmowę głosową.");
    return;
  }
  if (stan.nagrania.length >= MAKS_NAGRAN || sekundyNagran() >= MAKS_SEKUND_NAGRAN) {
    pokazBaner(`W tej wiadomości nie ma już miejsca na nagranie (najwyżej ${MAKS_NAGRAN}, razem ${MAKS_SEKUND_NAGRAN / 60} minut).`);
    return;
  }
  const w = wiadomoscGlosowa;
  try {
    w.strumien = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    pokazBaner(typeof opisBleduMikrofonu === "function" ? opisBleduMikrofonu(e) : "Brak dostępu do mikrofonu.");
    return;
  }
  const typ = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  w.rejestrator = new MediaRecorder(w.strumien, typ ? { mimeType: typ } : {});
  w.kawalki = [];
  w.odrzuc = false;
  w.rejestrator.addEventListener("dataavailable", (e) => { if (e.data.size) w.kawalki.push(e.data); });
  w.rejestrator.addEventListener("stop", zapiszWiadomoscGlosowa);
  w.rejestrator.start(250);
  w.start = performance.now();
  en.pasek.hidden = false;
  en.podpowiedz.hidden = true;
  en.przycisk.classList.add("nagrywa");
  en.przycisk.setAttribute("aria-pressed", "true");
  en.przycisk.setAttribute("aria-label", "Zakończ nagrywanie wiadomości głosowej");
  pokazPasekNagrania();
  w.zegar = setInterval(pokazPasekNagrania, 250);
  try {  // wskaźnik poziomu jest tylko pomocniczy
    w.kontekst = new AudioContext();
    const analizator = w.kontekst.createAnalyser();
    analizator.fftSize = 512;
    w.kontekst.createMediaStreamSource(w.strumien).connect(analizator);
    const dane = new Uint8Array(analizator.fftSize);
    const krok = () => {
      if (!w.rejestrator) return;
      analizator.getByteTimeDomainData(dane);
      let suma = 0;
      for (const v of dane) suma += ((v - 128) / 128) ** 2;
      en.poziom.style.width = `${Math.min(100, Math.sqrt(suma / dane.length) * 400)}%`;
      requestAnimationFrame(krok);
    };
    krok();
  } catch { /* bez wskaźnika */ }
}

function zakonczWiadomoscGlosowa(odrzuc = false) {
  const w = wiadomoscGlosowa;
  if (!w.rejestrator) return;
  w.odrzuc = odrzuc;
  clearInterval(w.zegar);
  w.rejestrator.stop();
  for (const s of w.strumien.getTracks()) s.stop();
  w.kontekst?.close();
  en.poziom.style.width = "0";
  en.pasek.hidden = true;
  en.podpowiedz.hidden = false;
  en.przycisk.classList.remove("nagrywa");
  en.przycisk.setAttribute("aria-pressed", "false");
  en.przycisk.setAttribute("aria-label", "Nagraj wiadomość głosową");
}

async function zapiszWiadomoscGlosowa() {
  const w = wiadomoscGlosowa;
  const blob = new Blob(w.kawalki, { type: w.rejestrator.mimeType || "audio/webm" });
  w.rejestrator = null;
  odswiezNagrywanie();
  if (w.odrzuc || !blob.size) return;
  try {
    const n = await naWav(blob);
    if (n.czas_s < 0.5) return;  // przypadkowe kliknięcie
    dodajNagranie({ ...n, nazwa: "nagranie" });
  } catch {
    pokazBaner("Nie udało się zapisać nagrania. Spróbuj ponownie.");
  }
  renderujZalaczniki();
  el.pole.focus();
}

en.przycisk.addEventListener("click", () => (wiadomoscGlosowa.rejestrator ? zakonczWiadomoscGlosowa() : zacznijWiadomoscGlosowa()));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && wiadomoscGlosowa.rejestrator) {
    e.preventDefault();
    e.stopImmediatePropagation();
    zakonczWiadomoscGlosowa(true);
  }
}, true);
odswiezNagrywanie();
