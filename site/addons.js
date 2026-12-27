// The page of the addons: the card follows the line of JSON beside it
export default function addons() {
    const line = document.getElementById("line");
    const state = document.getElementById("line-state");
    const card = document.querySelector("#make .card");
    const [title, ...rows] = card.querySelectorAll(".card-lines > p:not(.card-time)");
    const [details, second] = rows;
    const top = card.querySelector(".card-top");
    const NAMES = { 0: "Playing", 2: "Listening to", 3: "Watching", 5: "Competing in" };

    function show() {
        let request;

        try {
            request = JSON.parse(line.value);
        } catch {
            state.textContent = "This is not JSON yet, so the card stays as it is.";
            return;
        }

        const { cmd, favourite, presence } = Object(request);
        card.style.opacity = cmd === "clear" ? 0.25 : 1;
        state.textContent = cmd === "clear" ? "The studio takes the card away." : "The studio shows this card.";

        if (cmd !== "show") {
            state.textContent = cmd === "clear" ? state.textContent : "The studio knows show, clear and favourites.";
            return;
        }

        const { activity_type: kind = 0, name = favourite, details: one = "", state: two = "", party } = Object(presence);
        const game = !kind;
        const people = party?.maximum ? ` (${party.size ?? 0} of ${party.maximum})` : "";
        const texts = game ? [name, one, two] : [one, two, ""];
        texts[game ? 2 : 1] = `${texts[game ? 2 : 1] ?? ""}${people}`.trim();
        top.textContent = game ? NAMES[0] : `${NAMES[kind] ?? NAMES[0]} ${name ?? ""}`;
        [title, details, second].forEach((row, i) => {
            row.textContent = texts[i] ?? "";
            row.hidden = !row.textContent;
        });
    }

    line.addEventListener("input", show);
    show();
}
