// The gears turn with the page and with each key in the card, as one train: a gear with fewer teeth is faster
const still = matchMedia("(prefers-reduced-motion: reduce)");
const gears = [...document.querySelectorAll("[data-teeth]")];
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
