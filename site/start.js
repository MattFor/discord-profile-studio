// The recording of the window, the day of automatic switching, and the window in each language
export default function start() {
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    const EASE = "cubic-bezier(.22, 1, .36, 1)";

    const film = document.getElementById("film");
    const toggle = document.getElementById("film-toggle");
    const parts = [...document.querySelectorAll("#film-parts button")];
    const starts = parts.map((part) => Number(part.dataset.start));
    // Stopped by hand: the recording stays still when it comes back into view
    let stopped = calm.matches, chapter = -1;

    if (matchMedia("(prefers-color-scheme: light)").matches) {
        film.poster = "/images/window-light.webp";
    }

    function follow() {
        const now = film.currentTime;
        const open = starts.findLastIndex((start) => start <= now + 0.05);

        if (open !== chapter) {
            parts.forEach((part, i) => {
                part.setAttribute("aria-pressed", i === open);
                part.style.setProperty("--done", i < open ? 1 : 0);
            });
            chapter = open;
        }

        const end = starts[open + 1] ?? film.duration;
        parts[open].style.setProperty("--done", Math.min((now - starts[open]) / (end - starts[open]), 1));

        if (!film.paused) {
            requestAnimationFrame(follow);
        }
    }

    function play() {
        stopped = false;
        film.play().catch(() => {});
    }

    toggle.addEventListener("click", () => {
        if (film.paused) {
            play();
        } else {
            stopped = true;
            film.pause();
        }
    });
    film.addEventListener("click", () => toggle.click());
    film.addEventListener("play", () => {
        toggle.textContent = "Pause";
        requestAnimationFrame(follow);
    });
    film.addEventListener("pause", () => (toggle.textContent = "Play"));
    film.addEventListener("seeked", follow);
    parts.forEach((part, i) =>
        part.addEventListener("click", () => {
            const jump = () => (film.currentTime = starts[i]);

            // A jump before the recording has loaded would be lost
            if (film.readyState) {
                jump();
            } else {
                film.addEventListener("loadedmetadata", jump, { once: true });
            }

            play();
        }),
    );
    new IntersectionObserver(
        ([seen]) => {
            if (!seen.isIntersecting) {
                film.pause();
            } else if (!stopped) {
                play();
            }
        },
        { threshold: 0.35 },
    ).observe(film);

    const gifs = document.getElementById("gifs");
    gifs.poster = matchMedia("(prefers-color-scheme: light)").matches ? "/images/gifs-light.webp" : gifs.poster;
    gifs.controls = calm.matches;
    new IntersectionObserver(([seen]) =>
        seen.isIntersecting && !calm.matches ? gifs.play().catch(() => {}) : gifs.pause(),
    ).observe(gifs);

    const hour = document.getElementById("hour");
    const turns = [...document.getElementById("turns").children];
    const nothing = turns.at(-1);

    for (const { dataset, firstElementChild: shown } of turns.slice(0, -1)) {
        const span = document.createElement("span");
        span.style.left = `${dataset.from / 14.4}%`;
        span.style.width = `${(dataset.until - dataset.from) / 14.4}%`;
        span.append(shown.querySelector("img").cloneNode());
        document.getElementById("spans").append(span);
    }

    function show() {
        const now = Number(hour.value);
        const inside = ({ dataset }) => now >= Number(dataset.from) && now < Number(dataset.until);
        const open = turns.find(inside) ?? nothing;
        turns.forEach((turn) => turn.classList.toggle("open", turn === open));
        const two = (number) => String(number).padStart(2, "0");
        document.getElementById("clock").textContent = `${two(Math.floor(now / 60))}:${two(now % 60)}`;
    }

    hour.addEventListener("input", show);
    show();

    const words = [...document.querySelectorAll("#words [data-word]")];
    const choices = [...document.querySelectorAll("#languages button")];
    let wanted = "en";

    // The old word leaves upwards, the new one comes from below, one after the other
    function say(texts, code) {
        const places = words.map((word) => word.parentElement.getBoundingClientRect().left);

        words.forEach((word) => {
            word.textContent = texts[word.dataset.word] ?? word.dataset.word;
            word.lang = code;
        });

        if (calm.matches) {
            return;
        }

        words.forEach((word, i) => {
            const timing = { duration: 420, delay: i * 22, easing: EASE, fill: "backwards" };
            const moved = places[i] - word.parentElement.getBoundingClientRect().left;
            word.animate([{ translate: "0 110%", opacity: 0 }, { translate: "0 0", opacity: 1 }], timing);
            word.parentElement.animate([{ translate: `${moved}px 0` }, { translate: "0 0" }], timing);
        });
    }

    async function speak(code) {
        wanted = code;
        choices.forEach((choice) => choice.setAttribute("aria-pressed", choice.dataset.code === code));

        try {
            const texts = code === "en" ? {} : (await (await fetch(`/languages/${code}.json`)).json()).texts;

            // A later click wins
            if (wanted === code) {
                say(texts, code);
            }
        } catch {
            speak("en");
        }
    }

    choices.forEach((choice) => choice.addEventListener("click", () => speak(choice.dataset.code)));

    // As the program does at its first start: the language of the system, or the same one from another country
    function own() {
        const codes = choices.map((choice) => choice.dataset.code);
        const others = { nb: "no", nn: "no", "zh-TW": "zh-Hant", "zh-HK": "zh-Hant" };

        for (const tag of navigator.languages) {
            const [language] = tag.split("-");
            const near = [others[tag] ?? others[language], tag, language].find((code) => codes.includes(code));
            const found = near ?? codes.find((code) => code.startsWith(`${language}-`));

            if (found) {
                return found;
            }
        }

        return "en";
    }

    const seen = new IntersectionObserver(
        ([entry]) => {
            if (entry.isIntersecting) {
                seen.disconnect();

                if (wanted === "en" && own() !== "en") {
                    speak(own());
                }
            }
        },
        { threshold: 0.4 },
    );
    seen.observe(document.getElementById("words"));
}
