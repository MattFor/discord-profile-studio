// On every page: the change to another page, the gears, the clocks of the cards, and the choice between entries
const still = matchMedia("(prefers-reduced-motion: reduce)");
const root = document.documentElement;

// The site has a dark theme of its own. Dark Reader would only change its colours, after they are on the screen
if (matchMedia("(prefers-color-scheme: dark)").matches) {
    const lock = document.createElement("meta");
    lock.name = "darkreader-lock";
    document.head.append(lock);
}

// One train: a gear with fewer teeth is faster. It turns with the page and with each key in the card
const PAGE = 0.012, STIFF = 90, DAMP = 17;
let gears = [], teeth = scrollY * PAGE, speed = 0, keys = 0, last = 0, frame = 0;
const foot = document.querySelector("footer");

function draw() {
    for (const gear of gears) {
        gear.style.rotate = `${(teeth * 360) / gear.dataset.teeth}deg`;
    }

    // The gear on the footer rolls on its upper edge
    foot.style.setProperty("--teeth", teeth % 1);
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

addEventListener("scroll", turn, { passive: true });
document.addEventListener("input", (event) => {
    if (event.target.closest("#card-form")) {
        keys += 1;
        turn();
    }
});

let opened = Date.now();
setInterval(() => {
    const passed = Math.floor((Date.now() - opened) / 1000);
    const text = `${Math.floor(passed / 60)}:${String(passed % 60).padStart(2, "0")}`;
    document.querySelectorAll("[data-clock]").forEach((clock) => (clock.textContent = text));
}, 1000);

// The entries of a kind with the words of the search. Those that stay move over to their new places
function choose(kind) {
    const entries = [...document.querySelectorAll("[data-kinds]")];
    const places = entries.map((entry) => entry.getBoundingClientRect());
    const box = document.querySelector("[data-search]");
    const words = (box?.value ?? "").toLowerCase().split(/\s+/).filter(Boolean);
    document
        .querySelectorAll("[data-kind]")
        .forEach((choice) => choice.setAttribute("aria-pressed", choice.dataset.kind === kind));

    for (const entry of entries) {
        const text = entry.textContent.toLowerCase();
        const fits = kind === "" || entry.dataset.kinds.split(" ").includes(kind);
        entry.hidden = !fits || !words.every((word) => text.includes(word));
    }

    if (box) {
        const count = entries.filter((entry) => !entry.hidden).length;
        document.getElementById("found").textContent = words.length ? `${count} found` : "";
        document.getElementById("none").hidden = count > 0;
    }

    if (still.matches) {
        return;
    }

    entries.forEach((entry, i) => {
        const [old, now] = [places[i], entry.getBoundingClientRect()];

        if (now.width) {
            const from = old.width
                ? { translate: `${old.left - now.left}px ${old.top - now.top}px` }
                : { translate: "0 24px", opacity: 0 };
            entry.animate([from, { translate: "0 0", opacity: 1 }], {
                duration: 520,
                easing: "cubic-bezier(.22, 1, .36, 1)",
            });
        }
    });
}

document.addEventListener("click", (event) => {
    const choice = event.target.closest("[data-kind]");

    if (choice) {
        choose(choice.dataset.kind);
    }
});

document.addEventListener("input", (event) => {
    if (event.target.matches("[data-search]")) {
        choose(document.querySelector("[data-kind][aria-pressed=true]").dataset.kind);
    }
});

async function arrive() {
    gears = [...document.querySelectorAll("[data-teeth]")];
    opened = Date.now();
    draw();

    for (const script of document.getElementById("main").dataset.scripts.split(" ").filter(Boolean)) {
        (await import(script)).default();
    }
}

// A link changes the content and leaves the rest, because a browser draws an empty page between two whole ones
const texts = new Map();
const inside = (to) => to.origin === location.origin && /(\/|\.html)$/.test(to.pathname);

function read({ pathname }) {
    if (!texts.has(pathname)) {
        const text = fetch(pathname).then((answer) => (answer.ok ? answer.text() : Promise.reject(answer.status)));
        texts.set(pathname, text);
        text.catch(() => texts.delete(pathname));
    }

    return texts.get(pathname);
}

async function change(event, to) {
    let next;

    try {
        next = new DOMParser().parseFromString(await read(to), "text/html");
    } catch {
        // The browser has a page of its own for an error
        location.reload();
        return;
    }

    if (event.signal.aborted) {
        return;
    }

    // The site is newer than this page
    if (next.documentElement.dataset.build !== root.dataset.build) {
        location.reload();
        return;
    }

    const swap = () => {
        document.title = next.title;
        document.querySelector("link[rel=canonical]").href = next.querySelector("link[rel=canonical]").href;
        document.querySelector("header nav").replaceWith(next.querySelector("header nav"));
        document.getElementById("main").replaceWith(next.getElementById("main"));
        root.style.scrollBehavior = "auto";
        event.scroll();
        root.style.scrollBehavior = "";
        document.getElementById("main").focus({ preventScroll: true });
        arrive();
    };

    if (still.matches || !document.startViewTransition) {
        swap();
    } else {
        await document.startViewTransition(swap).updateCallbackDone;
    }
}

window.navigation?.addEventListener("navigate", (event) => {
    const to = new URL(event.destination.url);
    const whole = event.hashChange || event.downloadRequest != null || event.formData || event.navigationType === "reload";

    if (event.canIntercept && !whole && inside(to)) {
        event.intercept({ focusReset: "manual", scroll: "manual", handler: () => change(event, to) });
    }
});

for (const kind of ["pointerover", "focusin"]) {
    document.addEventListener(kind, (event) => {
        const link = event.target.closest?.("a[href]");

        if (link && window.navigation && inside(link) && link.pathname !== location.pathname) {
            read(link).catch(() => {});
        }
    });
}

arrive();
