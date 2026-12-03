"use strict";
/* CzatAI - własne głosy (6.5a.15, D117): Ustawienia → Głos → Własne głosy. Próbka z mikrofonu (MediaRecorder,
   do 20 s) albo z pliku audio; przy pliku tekst próbki podpowiada rozpoznawanie mowy (Parakeet). Korzysta z app.js
   (api, nowy, NAGLOWEK_CZATAI, opisBledu, poZmianieUstawien), ustawienia.js (statusUstawien, wypelnijUstawienia),
   glos.js (opisBleduMikrofonu) i modele.js (potwierdz). */

const MAKS_NAGRANIA_S = 20;
const nowyGlos = { probka: null, rejestrator: null, start: 0, zegar: null, odtwarzacz: null };

function czasNagrania(s) { return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`; }

function odtworz(zrodlo) {
  nowyGlos.odtwarzacz?.pause();
  nowyGlos.odtwarzacz = new Audio(zrodlo);
  nowyGlos.odtwarzacz.play().catch(() => statusUstawien("Nie udało się odtworzyć próbki.", true));
}

function wypelnijWlasneGlosy(u) {
  $("lista-wlasnych-glosow").replaceChildren(...(u.glosy_wlasne || []).map((g) => {
    const li = nowy("li", "zadanie-cykliczne");
    const naglowek = nowy("div", "naglowek-zadania");
    naglowek.append(nowy("span", "nazwa-zadania", g.nazwa), nowy("span", "termin-zadania", `${String(g.sekundy).replace(".", ",")} s`));
    const przyciski = nowy("span", "grupa-przyciskow");
    const przycisk = (tekst, akcja) => {
      const b = nowy("button", "btn btn-male", tekst);
      b.type = "button";
      b.setAttribute("aria-label", `${tekst}: ${g.nazwa}`);
      b.addEventListener("click", akcja);
      return b;
    };
    przyciski.append(
      przycisk("Odsłuchaj", () => odtworz(`/api/wlasne-glosy/${g.id}/probka`)),
      przycisk("Usuń", async () => {
        if (!await potwierdz({ tytul: "Usunąć głos?", tekst: `Próbka „${g.nazwa}” zostanie usunięta. Postacie z tym głosem będą mówić domyślnym głosem swojej płci.`, tak: "Usuń", niebezpieczne: true })) return;
        try {
          const nowe = await api(`/api/wlasne-glosy/${g.id}`, { method: "DELETE" });
          poZmianieUstawien(nowe);
          wypelnijUstawienia(nowe);
          statusUstawien("Usunięto głos");
        } catch (e) { statusUstawien(e.message, true); }
      }));
    li.append(naglowek, przyciski);
    return li;
  }));
}

function zrodloGlosu() { return document.querySelector('input[name="zrodlo-glosu"]:checked').value; }

function pokazZrodloGlosu() {
  const nagranie = zrodloGlosu() === "nagranie";
  $("glos-zrodlo-nagranie").hidden = !nagranie;
  $("glos-zrodlo-plik").hidden = nagranie;
  nowyGlos.probka = nagranie ? nowyGlos.nagranie : nowyGlos.plik;
  if (nagranie && !$("glos-tekst").value.trim()) $("glos-tekst").value = $("glos-do-przeczytania").textContent;
}

function zamknijFormularzGlosu(otworz) {
  zakonczNagranieGlosu();
  $("formularz-glosu").hidden = !otworz;
  $("dodaj-glos").hidden = otworz;
  if (!otworz) return;
  Object.assign(nowyGlos, { nagranie: null, plik: null, probka: null });
  $("glos-nazwa").value = "";
  $("glos-tekst").value = $("glos-do-przeczytania").textContent;
  $("glos-zgoda").checked = false;
  $("glos-plik").value = "";
  $("glos-czas").textContent = `0:00 / ${czasNagrania(MAKS_NAGRANIA_S)}`;
  $("glos-odsluchaj").disabled = $("glos-odsluchaj-plik").disabled = true;
  document.querySelector('input[name="zrodlo-glosu"][value="nagranie"]').checked = true;
  pokazZrodloGlosu();
  $("glos-nazwa").focus();
}

function zakonczNagranieGlosu() {
  if (nowyGlos.rejestrator?.state === "recording") nowyGlos.rejestrator.stop();
}

async function nagrajGlos() {
  if (nowyGlos.rejestrator?.state === "recording") { zakonczNagranieGlosu(); return; }
  let strumien;
  try {
    // bez tłumienia szumu i echa: próbka ma oddać naturalną barwę głosu
    strumien = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false } });
  } catch (e) { statusUstawien(opisBleduMikrofonu(e), true); return; }
  const typ = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
  const rejestrator = new MediaRecorder(strumien, typ ? { mimeType: typ } : {});
  const kawalki = [];
  rejestrator.addEventListener("dataavailable", (e) => { if (e.data.size) kawalki.push(e.data); });
  rejestrator.addEventListener("stop", () => {
    clearInterval(nowyGlos.zegar);
    for (const s of strumien.getTracks()) s.stop();
    nowyGlos.nagranie = nowyGlos.probka = new Blob(kawalki, { type: rejestrator.mimeType || "audio/webm" });
    $("glos-nagraj").textContent = "● Nagraj ponownie";
    $("glos-odsluchaj").disabled = false;
  });
  nowyGlos.rejestrator = rejestrator;
  nowyGlos.start = Date.now();
  rejestrator.start(250);
  $("glos-nagraj").textContent = "■ Zatrzymaj";
  $("glos-odsluchaj").disabled = true;
  nowyGlos.zegar = setInterval(() => {
    const s = (Date.now() - nowyGlos.start) / 1000;
    $("glos-czas").textContent = `${czasNagrania(Math.min(s, MAKS_NAGRANIA_S))} / ${czasNagrania(MAKS_NAGRANIA_S)}`;
    if (s >= MAKS_NAGRANIA_S) zakonczNagranieGlosu();
  }, 200);
}

async function wybranoPlikGlosu() {
  const plik = $("glos-plik").files[0];
  nowyGlos.plik = nowyGlos.probka = plik || null;
  $("glos-odsluchaj-plik").disabled = !plik;
  if (!plik) return;
  $("glos-tekst").value = "";
  statusUstawien("Rozpoznaję tekst próbki…");
  try {
    const odp = await fetch("/api/glos/rozpoznaj", { method: "POST", headers: { "Content-Type": plik.type || "application/octet-stream", ...NAGLOWEK_CZATAI }, body: plik });
    const dane = await odp.json().catch(() => null);
    if (!odp.ok) throw new Error(opisBledu(dane, odp.status));
    $("glos-tekst").value = dane.tekst || "";
    statusUstawien(dane.tekst ? "Sprawdź rozpoznany tekst próbki" : "Nie rozpoznano mowy - wpisz, co mówi nagranie.", !dane.tekst);
  } catch (e) {
    statusUstawien(`Wpisz, co mówi nagranie (rozpoznawanie mowy: ${e.message})`, true);
  }
}

async function zapiszGlos() {
  const nazwa = $("glos-nazwa").value.trim(), tekst = $("glos-tekst").value.trim();
  const brak = !nazwa ? "Podaj nazwę głosu." : !nowyGlos.probka ? (zrodloGlosu() === "nagranie" ? "Najpierw nagraj próbkę." : "Wybierz plik z nagraniem.")
    : !tekst ? "Wpisz tekst próbki." : !$("glos-zgoda").checked ? "Potwierdź, że to Twój głos albo osoby, która się zgodziła." : "";
  if (brak) { statusUstawien(brak, true); return; }
  $("zapisz-glos").disabled = true;
  try {
    const parametry = new URLSearchParams({ nazwa, tekst, zgoda: "true" });
    const odp = await fetch(`/api/wlasne-glosy?${parametry}`, { method: "POST", headers: { "Content-Type": nowyGlos.probka.type || "application/octet-stream", ...NAGLOWEK_CZATAI }, body: nowyGlos.probka });
    const u = await odp.json().catch(() => null);
    if (!odp.ok) throw new Error(opisBledu(u, odp.status));
    poZmianieUstawien(u);
    wypelnijUstawienia(u);
    zamknijFormularzGlosu(false);
    statusUstawien("Dodano głos - wybierzesz go w Rodzajach rozmowy");
  } catch (e) { statusUstawien(e.message, true); }
  $("zapisz-glos").disabled = false;
}

$("dodaj-glos").addEventListener("click", () => zamknijFormularzGlosu(true));
$("anuluj-glos").addEventListener("click", () => zamknijFormularzGlosu(false));
for (const p of document.querySelectorAll('input[name="zrodlo-glosu"]')) p.addEventListener("change", pokazZrodloGlosu);
$("glos-nagraj").addEventListener("click", nagrajGlos);
$("glos-odsluchaj").addEventListener("click", () => nowyGlos.nagranie && odtworz(URL.createObjectURL(nowyGlos.nagranie)));
$("glos-plik").addEventListener("change", wybranoPlikGlosu);
$("glos-odsluchaj-plik").addEventListener("click", () => nowyGlos.plik && odtworz(URL.createObjectURL(nowyGlos.plik)));
$("zapisz-glos").addEventListener("click", zapiszGlos);
