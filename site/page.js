// On every page: the gears, the clocks of the cards, and the choice between the designs
const still = matchMedia("(prefers-reduced-motion: reduce)");
const gears = [...document.querySelectorAll("[data-teeth]")];
// One train: a gear with fewer teeth is faster. It turns with the page and with each key in the card
const PAGE = 0.012, STIFF = 90, DAMP = 17;
let teeth = 0, speed = 0, keys = 0, last = 0, frame = 0;

function draw() {
    for (const gear of gears) {
        gear.style.rotate = `${(teeth * 360) / gear.dataset.teeth}deg`;
    }
}

function step(now) {
    const passed = Math.min((now - last) / 1000, 0.032);
    const left = scrollY * PAGE + keys - teeth;
    speed += (left * STIFF - speed * DAMP) * passed;
    teeth += speed * passed;
    last = now;
    draw();
    frame = Math.abs(left) + Math.abs(speed) > 0.002 ? requestAnimationFrame(step) : 0;
}

function turn() {
    if (!frame && !still.matches) {
        last = performance.now();
        frame = requestAnimationFrame(step);
    }
}

teeth = scrollY * PAGE;
addEventListener("scroll", turn, { passive: true });
document.getElementById("card-form")?.addEventListener("input", () => {
    keys += 1;
    turn();
});

const clocks = document.querySelectorAll("[data-clock]");
const opened = Date.now();
if (clocks.length) {
    setInterval(() => {
        const passed = Math.floor((Date.now() - opened) / 1000);
        const text = `${Math.floor(passed / 60)}:${String(passed % 60).padStart(2, "0")}`;
        clocks.forEach((clock) => (clock.textContent = text));
    }, 1000);
}

const choices = [...document.querySelectorAll("[data-kind]")];
const designs = [...document.querySelectorAll("[data-kinds]")];

// The designs that stay move over to their new places
function choose(kind) {
    const places = designs.map((design) => design.getBoundingClientRect());
    choices.forEach((choice) => choice.setAttribute("aria-pressed", choice.dataset.kind === kind));
    designs.forEach((design) => (design.hidden = !design.dataset.kinds.split(" ").includes(kind) && kind !== ""));

    if (still.matches) {
        return;
    }

    designs.forEach((design, i) => {
        const [old, now] = [places[i], design.getBoundingClientRect()];

        if (now.width) {
            const from = old.width
                ? { translate: `${old.left - now.left}px ${old.top - now.top}px` }
                : { translate: "0 24px", opacity: 0 };
            design.animate([from, { translate: "0 0", opacity: 1 }], {
                duration: 520,
                easing: "cubic-bezier(.22, 1, .36, 1)",
            });
        }
    });
}

choices.forEach((choice) => choice.addEventListener("click", () => choose(choice.dataset.kind)));
