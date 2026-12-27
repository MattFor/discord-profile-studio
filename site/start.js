// The recording of the window, the day of automatic switching, and the window in each language
export default function start() {
    const calm = matchMedia("(prefers-reduced-motion: reduce)");
    const EASE = "cubic-bezier(.22, 1, .36, 1)";

    const film = document.getElementById("film");
    const toggle = document.getElementById("film-toggle");
    const parts = [...document.querySelectorAll("#film-parts button")];
    const starts = parts.map((part) => Number(part.dataset.start));
    const brush = document.getElementById("brush");
    const track = brush.parentElement;
    const hair = [...brush.querySelectorAll(".hair")];
    const lines = [...brush.querySelectorAll(".lines")];
    const shine = brush.querySelector(".shine");
    // Stopped by hand: the recording stays still when it comes back into view
    let stopped = calm.matches, chapter = -1, frame = 0, last = 0;
    // The brush is pulled to the end of the paint. It works back and forth while the recording plays
    const at = { x: null, y: 0, fast: 0, down: 0, stroke: 0, work: 0, tip: 0, whip: 0, high: false, wet: 0 };
    const PULL = 150, SLOW = 21, STROKES = 1.1, REACH = 15, FALL = 520;
    const tip = { x: 0, y: 0 };
    let drops = [];

    // The hair from its metal to the tip. The tip can be elsewhere, and the belly follows it halfway
    function bend(x, y) {
        const go = (px, py, part) => `${(px + x * part).toFixed(1)} ${(py + y * part).toFixed(1)}`;
        const upper = `${go(15, -12, 0.35)} ${go(8, -4, 0.8)} ${go(0, 0, 1)}`;
        const lower = `${go(8, 4, 0.8)} ${go(15, 12, 0.35)}`;
        const outline = `M37-10.5C33-13.5 29-15 24-14C${upper}C${lower} 24 14C29 15 33 13.5 37 10.5Z`;
        const strands = [-1, 0, 1].map(
            (side) => `M36 ${side * 5.7}C28 ${side * 8} ${go(16, side * 6, 0.4)} ${go(5, side * 1.2, 0.9)}`,
        );
        hair.forEach((path) => path.setAttribute("d", outline));
        lines.forEach((path) => path.setAttribute("d", strands.join("")));
        shine.setAttribute("d", `M27-10C22-10.5 ${go(16, -8, 0.4)} ${go(11, -4.5, 0.7)}`);
    }

    // Paint that leaves the tip, thrown the way the brush goes
    function spill(count, way) {
        for (let i = 0; i < count; i += 1) {
            const dot = document.createElement("i");
            const size = 2.5 + Math.random() ** 2 * 4.5;
            dot.className = "drop";
            dot.style.width = dot.style.height = `${size}px`;
            track.append(dot);
            drops.push({
                dot,
                x: tip.x - size / 2,
                y: tip.y - size / 2,
                right: way * (30 + Math.random() * 90) + (Math.random() - 0.5) * 70,
                down: -50 - Math.random() * 130,
                left: 0.55 + Math.random() * 0.4,
            });
        }
    }

    function fall(passed) {
        drops = drops.filter((drop) => {
            drop.left -= passed;
            drop.down += FALL * passed;
            drop.x += drop.right * passed;
            drop.y += drop.down * passed;

            if (drop.left <= 0) {
                drop.dot.remove();
                return false;
            }

            // Longer the faster it is, and gone at the end
            const speed = Math.hypot(drop.right, drop.down), small = Math.min(drop.left * 5, 1);
            const turn = Math.atan2(drop.down, drop.right);
            const long = small * (1 + speed / 420);
            const place = `translate(${drop.x}px, ${drop.y}px)`;
            drop.dot.style.transform = `${place} rotate(${turn}rad) scale(${long}, ${small})`;
            return true;
        });
    }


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
        const lift = Math.min(far * 0.3, 44) + Math.max(-way, 0) ** 2 * 5 * work;
        const lean = Math.max(Math.min(at.fast * 0.03, 20), -20) + way * 9 * work;
        tip.x = at.x + (along - 1) * REACH * work;
        tip.y = at.y - lift;
        brush.style.translate = `${tip.x}px ${tip.y}px`;
        brush.style.rotate = `${lean}deg`;

        // The tip stays behind the hand, like a spring, and presses flat on the way forward
        const drag = calm.matches ? 0 : -way * 13 * work - Math.max(Math.min(at.fast * 0.05, 15), -15);
        at.whip += ((drag - at.tip) * 420 - at.whip * 22) * passed;
        at.tip += at.whip * passed;
        const flat = Math.max(way, 0) * 3 * work;
        bend(at.tip * 0.7 + flat, -at.tip * 0.7 + flat);

        // A few drops with each stroke, and a splash where the brush comes down
        at.wet += passed * work * Math.max(way, 0) * 16;

        if (at.wet > 1) {
            at.wet = 0;
            spill(1, 1);
        }

        if (far > 60) {
            at.high = true;
        } else if (at.high && far < 9) {
            at.high = false;
            spill(calm.matches ? 0 : 14, Math.sign(at.fast) * 0.4);
        }

        fall(passed);
        return far + Math.abs(at.fast) + at.work + drops.length > 0.4;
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

    // Install: the steps of one system, at first the one of this computer
    const systems = [...document.querySelectorAll("[data-on]")];

    function pick(system) {
        systems.forEach((button) => button.setAttribute("aria-pressed", button.dataset.on === system));
        document
            .querySelectorAll("[data-for]")
            .forEach((part) => (part.hidden = !part.dataset.for.split(" ").includes(system)));
    }

    const agent = navigator.userAgent.replace(/.*(Android|iPhone|iPad).*/, "");
    pick((systems.find(({ dataset }) => agent.includes(dataset.on)) ?? systems[0]).dataset.on);
    systems.forEach((button) => button.addEventListener("click", () => pick(button.dataset.on)));

    for (const lines of document.querySelectorAll(".line pre")) {
        const copy = document.createElement("button");
        copy.type = "button";
        copy.className = "button";
        copy.textContent = "Copy";
        lines.after(copy);
        copy.addEventListener("click", async () => {
            try {
                await navigator.clipboard.writeText(lines.textContent);
            } catch {
                getSelection().selectAllChildren(lines);
                return;
            }

            copy.textContent = "Copied";
            setTimeout(() => (copy.textContent = "Copy"), 2000);
            lines.closest("li")?.classList.add("done");
        });
    }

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
