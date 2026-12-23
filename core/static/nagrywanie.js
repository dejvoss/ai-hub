/* Nagrywanie z mikrofonu albo z kamery, wprost do pola pliku w formularzu.
 *
 * Po co: transkryptor przyjmował wyłącznie gotowy plik, więc żeby nagrać
 * dwa zdania, trzeba było sięgnąć po osobny program, zapisać plik i wgrać go
 * ręcznie. Przeglądarka umie to sama.
 *
 * Nagranie NIE jest wysyłane osobno - ląduje w tym samym polu `file`, przez
 * które idzie zwykły upload. Dzięki temu serwer nie ma o nim pojęcia i nie
 * trzeba było dokładać ani jednej trasy: apka dostaje ścieżkę do pliku
 * dokładnie tak samo jak przy wgraniu z dysku.
 */
(function () {
    "use strict";

    // Kolejność ma znaczenie: pierwszy obsługiwany wygrywa. webm/opus jest
    // najlepiej wspierany w Chrome i Firefoksie, mp4 to furtka dla Safari.
    const FORMATY_AUDIO = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", ""];
    const FORMATY_WIDEO = ["video/webm;codecs=vp9,opus", "video/webm", "video/mp4", ""];

    function wybierzFormat(lista) {
        for (const typ of lista) {
            if (!typ || (window.MediaRecorder && MediaRecorder.isTypeSupported(typ))) {
                return typ;
            }
        }
        return "";
    }

    function rozszerzenie(mime) {
        if (mime.indexOf("mp4") !== -1) return ".mp4";
        if (mime.indexOf("ogg") !== -1) return ".ogg";
        return ".webm";
    }

    function czas(sekundy) {
        const m = Math.floor(sekundy / 60), s = sekundy % 60;
        return m + ":" + String(s).padStart(2, "0");
    }

    function podepnij(panel) {
        const pole = document.getElementById(panel.dataset.pole);
        if (!pole) return;

        const przyciski = panel.querySelectorAll("button[data-zrodlo]");
        const stop = panel.querySelector("[data-stop]");
        const stan = panel.querySelector("[data-stan]");
        const podglad = panel.querySelector("[data-podglad]");

        // Bez bezpiecznego kontekstu (HTTPS albo localhost) przeglądarka nie da
        // dostępu do mikrofonu. Lepiej powiedzieć to od razu, niż pozwolić
        // klikać przycisk, który zawsze kończy się odmową.
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia ||
            !window.MediaRecorder) {
            stan.textContent = "Ta przeglądarka nie pozwala nagrywać " +
                "(potrzebne jest połączenie HTTPS albo localhost). Wgraj plik z dysku.";
            przyciski.forEach(function (b) { b.disabled = true; });
            return;
        }

        let recorder = null, strumien = null, kawalki = [], licznik = null, sekundy = 0;

        function sprzataj() {
            if (licznik) { clearInterval(licznik); licznik = null; }
            // Zwolnienie ścieżek gasi diodę kamery. Bez tego kamera świeci się
            // po zakończeniu nagrania i wygląda to jak podglądanie.
            if (strumien) { strumien.getTracks().forEach(function (t) { t.stop(); }); }
            strumien = null;
            stop.hidden = true;
            przyciski.forEach(function (b) { b.disabled = false; });
        }

        function start(zZrodla) {
            const wideo = zZrodla === "kamera";
            const format = wybierzFormat(wideo ? FORMATY_WIDEO : FORMATY_AUDIO);

            navigator.mediaDevices.getUserMedia({audio: true, video: wideo})
                .then(function (s) {
                    strumien = s;
                    kawalki = [];
                    sekundy = 0;
                    recorder = new MediaRecorder(s, format ? {mimeType: format} : undefined);

                    recorder.ondataavailable = function (e) {
                        if (e.data && e.data.size) kawalki.push(e.data);
                    };
                    recorder.onstop = function () {
                        const mime = recorder.mimeType || format || "audio/webm";
                        const blob = new Blob(kawalki, {type: mime});
                        const nazwa = "nagranie-" + Date.now() + rozszerzenie(mime);
                        const plik = new File([blob], nazwa, {type: mime});

                        // Tą jedną linią nagranie staje się zwykłym uploadem.
                        const dt = new DataTransfer();
                        dt.items.add(plik);
                        pole.files = dt.files;
                        pole.dispatchEvent(new Event("change", {bubbles: true}));

                        const mb = (blob.size / 1048576).toFixed(1);
                        stan.textContent = "Nagrano " + czas(sekundy) + " (" + mb + " MB) — " +
                            "gotowe do uruchomienia. Możesz nagrać jeszcze raz.";
                        podglad.src = URL.createObjectURL(blob);
                        podglad.hidden = false;
                        sprzataj();
                    };

                    recorder.start();
                    przyciski.forEach(function (b) { b.disabled = true; });
                    stop.hidden = false;
                    podglad.hidden = true;
                    stan.textContent = "Nagrywam… 0:00";
                    licznik = setInterval(function () {
                        sekundy += 1;
                        stan.textContent = "Nagrywam… " + czas(sekundy) +
                            (sekundy > 600 ? " — długie nagranie, uważaj na limit rozmiaru" : "");
                    }, 1000);
                })
                .catch(function (e) {
                    // Najczęstszy powód to odmowa dostępu - i wtedy komunikat
                    // przeglądarki nic nie mówi, bo widać go tylko w konsoli.
                    stan.textContent = "Nie udało się włączyć " +
                        (wideo ? "kamery" : "mikrofonu") + ": " + (e && e.name === "NotAllowedError"
                        ? "brak zgody. Zezwól na dostęp w pasku adresu."
                        : (e && e.message) || e);
                    sprzataj();
                });
        }

        przyciski.forEach(function (b) {
            b.addEventListener("click", function () { start(b.dataset.zrodlo); });
        });
        stop.addEventListener("click", function () {
            if (recorder && recorder.state !== "inactive") recorder.stop();
        });
    }

    document.querySelectorAll("[data-nagrywanie]").forEach(podepnij);
})();
