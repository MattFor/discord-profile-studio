const HOST = 'discord_profile_studio';
// A seek, a short pause or the next page does not stop the studio
const GRACE = 10_000;
const RETRY = 15_000;
const YOUTUBE = 'www.youtube.com';

// The browser ends this script while the studio is stopped, so the variables hold nothing that must last
// Site -> the favourite that gives its presence the look, for the sites the browser lets us read
let sites = {};
let host = null;
let timer = null;
// Port of a page -> what it plays; the page that started last is shown
const pages = new Map();

const origin = (site) => `https://${site}/*`;
const siteOf = (port) => new URL(port.sender.url).hostname;
// What went wrong last on a site, for the popup
const report = (site, problem) => chrome.storage.session.set({ [site]: problem });

// The studio ends with its input, and the presence with it
function stop() {
    host?.disconnect();
    host = null;
}

function start() {
    const started = chrome.runtime.connectNative(HOST);
    // The studio answers in order
    started.asked = [];
    started.onMessage.addListener((reply) => {
        report(started.asked.shift(), reply.error ?? reply.warning ?? '');
    });
    started.onDisconnect.addListener(() => {
        // Firefox has the reason on the port
        const error = started.error ?? chrome.runtime.lastError;

        if (host !== started) {
            return;
        }

        host = null;
        const [port] = shown();

        if (port) {
            report(siteOf(port), error?.message ?? 'The studio stopped');
            timer = setTimeout(show, RETRY);
        }
    });

    return started;
}

const shown = () => [...pages].findLast(([page]) => siteOf(page) in sites) ?? [];

function show() {
    clearTimeout(timer);
    const [port, presence] = shown();

    if (!port) {
        timer = setTimeout(stop, GRACE);
        return;
    }

    const site = siteOf(port);
    host ??= start();
    host.asked.push(site);
    host.postMessage({ cmd: 'show', favourite: sites[site], presence });
}

chrome.runtime.onConnect.addListener((port) => {
    port.onMessage.addListener((presence) => {
        if (presence) {
            pages.set(port, presence);
        } else {
            pages.delete(port);
        }

        show();
    });
    port.onDisconnect.addListener(() => {
        pages.delete(port);
        show();
    });
});

async function sync() {
    const { sites: saved = {} } = await chrome.storage.local.get('sites');
    const allowed = {};

    for (const site of Object.keys(saved)) {
        if (await chrome.permissions.contains({ origins: [origin(site)] })) {
            allowed[site] = saved[site];
        }
    }

    const matches = Object.keys(allowed).map(origin);
    const scripts = [
        { id: 'player', matches, js: ['describe.js', 'player.js'], world: 'ISOLATED' },
        { id: 'youtube', matches: matches.filter((m) => m === origin(YOUTUBE)), js: ['youtube.js'], world: 'MAIN' }
    ].filter((script) => script.matches.length);
    await chrome.scripting.unregisterContentScripts();

    if (scripts.length) {
        await chrome.scripting.registerContentScripts(scripts);
    }

    // Pages that are open already; not awaited, because a page that still loads answers late
    for (const { matches: url, js: files, world } of scripts) {
        for (const { id } of await chrome.tabs.query({ url })) {
            chrome.scripting.executeScript({ target: { tabId: id }, files, world }).catch(() => {});
        }
    }

    sites = allowed;

    // The user took the site away: no grace
    if (!shown().length) {
        stop();
    }

    show();
}

// One at a time: saving a site changes the storage and the permissions together
let syncing = Promise.resolve();
const resync = () => {
    syncing = syncing.then(sync, sync);
};
const changed = () => {
    chrome.storage.session.clear();
    resync();
};

chrome.storage.local.onChanged.addListener(changed);
chrome.permissions.onAdded.addListener(changed);
chrome.permissions.onRemoved.addListener(changed);
resync();
