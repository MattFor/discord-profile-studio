const $ = (id) => document.getElementById(id);
const say = (text) => {
    $("status").textContent = text;
};

async function open() {
    const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
    const url = new URL(tab.url ?? "about:blank");

    if (!url.protocol.startsWith("http")) {
        $("form").hidden = true;
        say("Open a site that plays something first.");
        return;
    }

    const site = url.hostname;
    const request = { origins: [`*://${site}/*`] };
    const { sites = {} } = await browser.storage.local.get("sites");
    const allowed = await browser.permissions.contains(request);
    $("site").textContent = site;

    if (sites[site] && allowed) {
        $("save").textContent = "Save";
        $("stop").hidden = false;
        say(await browser.runtime.sendMessage("problem"));
    }

    $("form").addEventListener("submit", async (event) => {
        event.preventDefault();
        // Not awaited: the browser asks only straight from the click, and may close this popup
        browser.storage.local.set({ sites: { ...sites, [site]: $("favourite").value } });

        if (await browser.permissions.request(request)) {
            window.close();
        }
    });

    $("stop").addEventListener("click", async () => {
        delete sites[site];
        await browser.storage.local.set({ sites });
        await browser.permissions.remove(request);
        window.close();
    });

    let reply;

    try {
        reply = await browser.runtime.sendNativeMessage("discord_profile_studio", {
            cmd: "favourites",
        });
    } catch {
        reply = { error: "Discord Profile Studio does not answer. Run: dps browser install" };
    }

    const names = reply.favourites ?? [];
    $("favourite").replaceChildren(
        ...names.map((name) => new Option(name, name, false, name === sites[site])),
    );
    $("save").disabled = !names.length;

    if (reply.error) {
        say(reply.error);
    } else if (!names.length) {
        say("Save a favourite with a client ID in the studio first.");
    }
}

open();
