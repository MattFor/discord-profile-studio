// The recording of the window, the day of automatic switching, and the window in each language
export default function start() {
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    const EASE = "cubic-bezier(.22, 1, .36, 1)";

    const film = document.getElementById("film");
    const toggle = document.getElementById("film-toggle");
    const parts = [...document.querySelectorAll("#film-parts button")];
    const starts = parts.map((part) => Number(part.dataset.start));
    const brush = document.getElementById("brush");
    const hair = brush.querySelector(".hair");
    // Stopped by hand: the recording stays still when it comes back into view
    let stopped = calm.matches, chapter = -1, frame = 0, last = 0;
    // The brush is pulled to the end of the paint. It works back and forth while the recording plays
    const at = { x: null, y: 0, fast: 0, down: 0, stroke: 0, work: 0 };
    const PULL = 150, SLOW = 21, STROKES = 1.25, REACH = 13;

    function paint(now) {
        const passed = Math.min((now - last) / 1000, 0.032);
        const part = parts[chapter];
        const done = Number(part.style.getPropertyValue("--done"));
        const x = part.offsetLeft + 68 + done * (part.offsetWidth - 72), y = part.offsetTop + 40;
        last = now;

        if (at.x === null || calm.matches) {
            Object.assign(at, { x, y, fast: 0, down: 0 });
        }

        at.fast += ((x - at.x) * PULL - at.fast * SLOW) * passed;
        at.down += ((y - at.y) * PULL - at.down * SLOW) * passed;
        at.x += at.fast * passed;
        at.y += at.down * passed;
        at.work += ((film.paused ? 0 : 1) - at.work) * Math.min(passed * 7, 1);
        at.stroke += passed * STROKES * 2 * Math.PI;

        // Off the paper on the way to the next line, and a little on each way back
        const far = Math.hypot(x - at.x, y - at.y);
        const work = calm.matches ? 0 : at.work * Math.max(1 - far / 40, 0);
        const along = Math.sin(at.stroke), way = Math.cos(at.stroke);
        const lift = Math.min(far * 0.3, 44) + Math.max(-way, 0) * 3 * work;
        const lean = Math.max(Math.min(at.fast * 0.035, 24), -24) + way * 15 * work;
        brush.style.translate = `${at.x + (along - 1) * REACH * work}px ${at.y - lift}px`;
        brush.style.rotate = `${lean}deg`;
        // The bristles stay behind the hand
        hair.style.transform = `rotate(${-way * 34 * work - lean * 0.4}deg) scale(${1 + Math.max(way, 0) * 0.16 * work})`;
        return far + Math.abs(at.fast) + at.work > 0.4;
    }

    function follow(time = performance.now()) {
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
        parts[open].style.setProperty("--done", Math.min((now - starts[open]) / (end - starts[open]), 1) || 0);
        frame = (paint(time) || !film.paused) && film.isConnected ? requestAnimationFrame(follow) : 0;
    }

    function run() {
        last = performance.now();
        frame ||= requestAnimationFrame(follow);
    }

    run();
    new ResizeObserver(() => {
        at.x = null;
        run();
    }).observe(document.getElementById("film-parts"));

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
        run();
    });
    film.addEventListener("pause", () => (toggle.textContent = "Play"));
    film.addEventListener("seeked", run);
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
