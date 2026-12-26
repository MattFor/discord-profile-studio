// The card of the start page: it follows the form, and becomes a file that the studio opens
const form = document.getElementById("card-form").elements;
const part = (name) => document.getElementById(`card-${name}`);
const PLAYING = "0", LISTENING = "2";
const HEADERS = { 0: "Playing", 2: "Listening to", 3: "Watching", 5: "Competing in" };
const ICONS = { 2: "listening", 3: "watching" };
const started = Date.now();
let picture = "";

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
    part("time").hidden = !form.time.checked;
    part("icon").setAttribute("href", `/images/icons.svg#${ICONS[type] || "playing"}`);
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
    part("picture").src = picture || "/images/cover.svg";
}

function favourite() {
    const now = new Date().toISOString();
    const [name, label, url] = ["name", "button", "link"].map((key) => form[key].value.trim());
    const none = { key: "", text: "", url: "" };
    return {
        version: 1,
        favourites: [{
            name: name || "New favourite",
            presence: {
                client_id: "",
                name,
                activity_type: Number(form.type.value),
                status_display: 0,
                details: form.details.value.trim(),
                details_url: "",
                state: form.state.value.trim(),
                state_url: "",
                large_image: none,
                small_image: none,
                party: { size: 0, maximum: 0 },
                timestamps: { mode: form.time.checked ? "since_start" : "none", start: null, end: null },
                buttons: label && url ? [{ label, url }] : [],
            },
            widgets: [],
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
document.getElementById("card-form").addEventListener("input", draw);
form.picture.addEventListener("change", show);
draw();
tick();
setInterval(tick, 1000);
