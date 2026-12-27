// The documents: the open section in the list, and on the page of the commands their folds and the search
export default function book() {
    const nav = document.querySelector(".book nav");
    const links = new Map([...nav.querySelectorAll("a")].map((link) => [link.hash.slice(1), link]));
    const heads = [...document.querySelectorAll(".book article [id]")].filter((head) => links.has(head.id));
    let open = null, waits = 0;

    function follow() {
        waits = 0;
        const head = heads.findLast((one) => one.offsetParent && one.getBoundingClientRect().top < 140);
        const link = links.get((head ?? heads[0]).id);

        if (link !== open) {
            open?.removeAttribute("aria-current");
            link.setAttribute("aria-current", "true");
            open = link;
            const above = link.offsetTop - nav.scrollTop;

            if (above < 0 || above > nav.clientHeight - 40) {
                nav.scrollTo({ top: link.offsetTop - nav.clientHeight / 2 });
            }
        }
    }

    function scrolled() {
        if (!nav.isConnected) {
            removeEventListener("scroll", scrolled);
            removeEventListener("hashchange", reveal);
            removeEventListener("keydown", pressed);
        } else {
            waits ||= requestAnimationFrame(follow);
        }
    }

    // The address of a command opens it
    function reveal() {
        const fold = document.getElementById(location.hash.slice(1));

        if (fold?.matches("details")) {
            fold.open = true;
        }
    }

    const box = document.getElementById("find");

    function pressed(event) {
        if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.target.closest("input, textarea, select")) {
            event.preventDefault();
            box?.focus();
        }
    }

    addEventListener("scroll", scrolled, { passive: true });
    addEventListener("hashchange", reveal);
    addEventListener("keydown", pressed);
    follow();
    reveal();

    if (!box) {
        return;
    }

    // What the search shows or hides as a whole: a command, or a part of a section
    const units = [...document.querySelectorAll(".fold, .part")].map((unit) => ({
        unit,
        text: unit.textContent.toLowerCase(),
        head: unit.querySelector("summary, h2, h3").textContent.toLowerCase(),
        link: links.get(unit.id || unit.querySelector("h2")?.id),
        lines: [...unit.querySelectorAll("tr, article p, .fold-body p, li, pre")],
        hit: unit.querySelector(".hit"),
    }));
    const groups = [...document.querySelectorAll(".group")];
    const marks = window.Highlight && new Highlight();

    if (marks) {
        CSS.highlights.set("found", marks);
    }

    function mark(unit, words) {
        const walker = document.createTreeWalker(unit, NodeFilter.SHOW_TEXT);

        while (walker.nextNode()) {
            const text = walker.currentNode.data.toLowerCase();

            for (const word of words) {
                for (let at = text.indexOf(word); at >= 0; at = text.indexOf(word, at + word.length)) {
                    const range = new Range();
                    range.setStart(walker.currentNode, at);
                    range.setEnd(walker.currentNode, at + word.length);
                    marks.add(range);
                }
            }
        }
    }

    // An option stays in the letters of a terminal
    function piece(cell, i) {
        const part = document.createElement(i || !cell.matches("td") ? "span" : "code");
        part.textContent = cell.textContent.trim();
        return i ? [" ", part] : [part];
    }

    function find() {
        const words = box.value.toLowerCase().split(/\s+/).filter(Boolean);
        const has = (text) => words.every((word) => text.includes(word));
        marks?.clear();
        let count = 0;

        for (const { unit, text, head, lines, hit, link } of units) {
            unit.hidden = !has(text);
            count += !unit.hidden;

            if (link) {
                link.parentElement.hidden = unit.hidden;
            }

            // A line from the inside says why a closed command is in the list
            if (hit) {
                const line = !unit.hidden && !has(head) && lines.find((one) => has(one.textContent.toLowerCase()));
                hit.hidden = !line;
                hit.replaceChildren(...(line ? [...(line.cells ?? [line])].flatMap(piece) : []));
            }

            if (marks && words.length && !unit.hidden) {
                mark(unit, words);
            }
        }

        for (const group of groups) {
            group.hidden = !units.some(({ unit }) => !unit.hidden && group.contains(unit));
            const [lead] = group.children;

            // A section keeps its title above the parts that were found
            if (lead.matches(".part")) {
                lead.classList.toggle("bare", lead.hidden);
                lead.hidden = false;
            }
        }

        document.getElementById("found").textContent = words.length ? `${count} found` : "";
        document.getElementById("none").hidden = count > 0;
        document.querySelector(".book").classList.toggle("searching", words.length > 0);
        follow();
    }

    box.addEventListener("input", find);
    box.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            box.value = "";
            find();
        } else if (event.key === "Enter") {
            const first = units.find(({ unit }) => !unit.hidden && !unit.matches(".bare"))?.unit;

            if (first?.matches("details")) {
                first.open = true;
                first.querySelector("summary").focus();
            } else {
                first?.querySelector("h2").scrollIntoView();
            }
        }
    });
}
