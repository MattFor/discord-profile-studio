// Puts the statistics in the layout of the program, which has places for three. Returns the fields with their values
export function fill(surfaces, values, stats) {
    const { slots } = surfaces.widget_bottom;
    const all = { ...values };

    for (let i = 1; `stat_${i}.label` in slots; i += 1) {
        const [label, value] = stats[i - 1] ?? [];

        if (label) {
            slots[`stat_${i}.label`].value = label;
            all[`stat_${i}`] = value;
        } else {
            delete slots[`stat_${i}.label`];
            delete slots[`stat_${i}.value`];
        }
    }

    const shown = Object.values(surfaces).flatMap((surface) => Object.values(surface.slots));
    const kinds = Object.fromEntries(
        shown.filter(({ source }) => source === "data").map(({ value, kind }) => [value, kind]),
    );
    return Object.entries(kinds).map(([name, kind]) => ({ name, kind, value: all[name], optional: false }));
}

// The card and the widget of the start page: they follow the form, and become a file that the studio opens
export default function card() {
    const form = document.getElementById("card-form").elements;
    const part = (name) => document.getElementById(`card-${name}`);
    const PLAYING = "0", LISTENING = "2";
    const HEADERS = { 0: "Playing", 2: "Listening to", 3: "Watching", 5: "Competing in" };
    const ICONS = { 2: "listening", 3: "watching" };
    const started = Date.now();
    const card = document.getElementById("card");
    const widget = document.getElementById("widget");
    const layouts = document.getElementById("layouts").textContent;
    const quiet = matchMedia("(prefers-reduced-motion: reduce)");
    const MOVE = { duration: 380, easing: "cubic-bezier(.22, 1, .36, 1)" };
    let picture = "", shown = form.type.value, open = "card";

    function put(name, text) {
        part(name).textContent = text;
        part(name).hidden = !text;
    }

    // Discord has the name as the title for a game, and in the header for anything else
    function draw() {
        const [type, name, details, state] = ["type", "name", "details", "state"].map((key) => form[key].value.trim());
        const game = type === PLAYING;
        put("top", !game && details ? `${HEADERS[type]} ${name || "Application name"}` : HEADERS[type]);
        put("title", (game ? name : details || name) || "Application name");
        put("details", game ? details : "");
        put("state", state);
        put("button", form.button.value.trim());
        const link = form.link.value.trim();
        /^https?:/i.test(link) && URL.canParse(link) ? (part("button").href = link) : part("button").removeAttribute("href");
        part("time").hidden = !form.time.checked;
        part("icon").setAttribute("href", `/images/icons.svg#${ICONS[type] || "playing"}`);
    }

    const entry = (name) => form[name].value.trim();
    const stats = () =>
        [1, 2, 3]
            .map((i) => [entry(`label-${i}`), entry(`value-${i}`)])
            .filter(([label, value]) => label && value);

    function drawWidget() {
        const below = form["widget-below"].value;
        widget.querySelectorAll("[data-show]").forEach((line) => {
            line.textContent = entry(line.dataset.show);
        });
        document.querySelectorAll("[data-below]").forEach((rows) => {
            rows.hidden = rows.dataset.below !== below;
        });
        document.getElementById("widget-stats").hidden = below !== "stats";
        document.getElementById("widget-goal").hidden = below === "stats";
        document.getElementById("widget-stats").replaceChildren(
            ...stats().map(([label, value]) => {
                const [place, name, number] = ["div", "dt", "dd"].map((tag) => document.createElement(tag));
                name.textContent = label;
                number.textContent = value;
                place.append(name, number);
                return place;
            }),
        );
        const [done, most] = [entry("progress") || "0", entry("progress_max") || "1"];
        Object.assign(document.getElementById("widget-progress"), { max: Number(most) || 1, value: Number(done) });
        document.getElementById("widget-count").textContent = `${done}/${most}`;
    }

    // The form of the card or of the widget, with its preview
    function edit(kind) {
        open = kind;
        document.querySelectorAll("[data-form]").forEach((choice) => {
            choice.setAttribute("aria-pressed", choice.dataset.form === kind);
        });

        for (const [name, preview] of Object.entries({ card, widget })) {
            const fields = document.getElementById(`${name}-fields`);
            // A field that is out of sight must not stop the form
            fields.hidden = fields.disabled = preview.hidden = name !== kind;

            if (name === kind && !quiet.matches) {
                fields.animate([{ opacity: 0 }, { opacity: 1 }], MOVE);
                const below = { translate: "0 18px", scale: 0.96, opacity: 0 };
                preview.animate([below, { translate: "0 0", scale: 1, opacity: 1 }], MOVE);
            }
        }

        document.getElementById("tick").hidden = kind !== "card";
    }

    // A line that comes or goes moves the edges of the card, and a new type brings its lines in again
    function change() {
        const preview = open === "card" ? card : widget;
        const before = preview.offsetHeight;
        draw();
        drawWidget();
        const after = preview.offsetHeight;

        if (quiet.matches) {
            return;
        }

        if (before !== after) {
            preview.animate([{ height: `${before}px` }, { height: `${after}px` }], MOVE);
        }

        if (shown !== form.type.value) {
            shown = form.type.value;
            ["top", "title", "details", "state", "time"].forEach((name, i) =>
                part(name).animate([{ translate: "0 8px", opacity: 0 }, { translate: "0 0", opacity: 1 }], {
                    ...MOVE,
                    delay: i * 30,
                    fill: "backwards",
                }),
            );
        }
    }

    function tick() {
        const seconds = Math.floor((Date.now() - started) / 1000);
        const [hours, minutes, rest] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
        const two = (number) => String(number).padStart(2, "0");
        part("clock").textContent = hours ? `${hours}:${two(minutes)}:${two(rest)}` : `${minutes}:${two(rest)}`;
    }

    function show() {
        const [file] = form.picture.files;
        URL.revokeObjectURL(picture);
        picture = file ? URL.createObjectURL(file) : "";

        for (const image of [part("picture"), ...widget.querySelectorAll("img")]) {
            image.src = picture || "/images/relaxy.png";

            if (!quiet.matches) {
                image.animate([{ scale: 0.86, opacity: 0 }, { scale: 1, opacity: 1 }], MOVE);
            }
        }
    }

    function savedWidget(image) {
        const names = ["title", "subtitle", "goal", "goal_details", "progress", "progress_max"];
        const field = (name) => (name in form ? name : `widget-${name}`);
        const values = Object.fromEntries(names.map((name) => [name, entry(field(name))]));
        const surfaces = JSON.parse(layouts)[form["widget-below"].value];
        return {
            application_id: "",
            name: entry("widget-name"),
            fields: fill(surfaces, { ...values, picture: image }, stats()),
            icon: image,
            surfaces,
        };
    }

    function favourite() {
        const now = new Date().toISOString();
        const [label, url] = [entry("button"), entry("link")];
        const none = { key: "", text: "", url: "" };
        const image = picture ? "" : part("picture").src;
        const presence = {
            client_id: "",
            name: entry("name"),
            activity_type: Number(form.type.value),
            status_display: 0,
            details: entry("details"),
            details_url: "",
            state: entry("state"),
            state_url: "",
            large_image: { ...none, key: image },
            small_image: none,
            party: { size: 0, maximum: 0 },
            timestamps: { mode: form.time.checked ? "since_start" : "none", start: null, end: null },
            buttons: label && url ? [{ label, url }] : [],
        };
        return {
            version: 1,
            favourites: [{
                name: entry(open === "card" ? "name" : "widget-name") || "New favourite",
                ...(open === "card" ? { presence, widgets: [] } : { widgets: [savedWidget(image)] }),
                tags: [],
                created_at: now,
                updated_at: now,
            }],
        };
    }

    document.getElementById("card-form").addEventListener("submit", (event) => {
        event.preventDefault();
        const link = document.createElement("a");
        const data = favourite();
        link.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
        link.download = `${data.favourites[0].name.replace(/[^\p{L}\p{N} _-]/gu, "") || "favourite"}.json`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
    document.getElementById("card-form").addEventListener("input", change);
    form.picture.addEventListener("change", show);
    document.querySelectorAll("[data-form]").forEach((choice) => {
        choice.addEventListener("click", () => edit(choice.dataset.form));
    });
    draw();
    drawWidget();
    tick();
    const timer = setInterval(() => (card.isConnected ? tick() : clearInterval(timer)), 1000);
}
