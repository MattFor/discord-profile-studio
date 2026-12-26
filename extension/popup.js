const $ = (id) => document.getElementById(id);
const say = (text) => {
    $('status').textContent = text;
};

async function open() {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    const url = new URL(tab.url ?? 'about:blank');

    if (url.protocol !== 'https:') {
        $('form').hidden = true;
        say('Open an https site that plays something first.');
        return;
    }

    const site = url.hostname;
    const request = { origins: [`https://${site}/*`] };
    const { sites = {} } = await chrome.storage.local.get('sites');
    const allowed = await chrome.permissions.contains(request);
    $('site').textContent = site;

    if (sites[site] && allowed) {
        $('save').textContent = 'Save';
        $('stop').hidden = false;
        say((await chrome.storage.session.get(site))[site] ?? '');
    }

    $('form').addEventListener('submit', async (event) => {
        event.preventDefault();
        // Not awaited: the browser asks only straight from the click, and may close this popup
        chrome.storage.local.set({ sites: { ...sites, [site]: $('favourite').value } });

        if (await chrome.permissions.request(request)) {
            window.close();
        } else {
            say('The browser gave no access to this site, so it cannot be shown.');
        }
    });

    $('stop').addEventListener('click', async () => {
        delete sites[site];
        await chrome.storage.local.set({ sites });
        await chrome.permissions.remove(request);
        window.close();
    });

    let reply;

    try {
        reply = await chrome.runtime.sendNativeMessage('discord_profile_studio', {
            cmd: 'favourites'
        });
    } catch {
        reply = { error: 'Discord Profile Studio does not answer. Run: dps browser install' };
    }

    const names = reply.favourites ?? [];
    $('favourite').replaceChildren(...names.map((name) => new Option(name, name, false, name === sites[site])));
    $('save').disabled = !names.length;

    if (reply.error) {
        say(reply.error);
    } else if (!names.length) {
        say('Save a favourite with a client ID in the studio first.');
    }
}

open();
