const HOST = 'discord_profile_studio';
// A seek, a short pause or the next page does not stop the studio
const GRACE = 10_000;
const RETRY = 15_000;

// Site -> the favourite that gives its presence the look, for the sites the browser lets us read
let sites = {};
// Site -> what went wrong there last
let problems = {};
let registered = [];
let host = null;
let timer = null;
// Port of a page -> what it plays; the page that started last is shown
const pages = new Map();

const origins = (site) => ({ origins: [`https://${site}/*`] });
const siteOf = (port) => new URL(port.sender.url).hostname;

// The studio ends with its input, and the presence with it
function stop() {
    host?.disconnect();
    host = null;
}

function start() {
    const started = browser.runtime.connectNative(HOST);
    // The studio answers in order
    started.asked = [];
    started.onMessage.addListener((reply) => {
        problems[started.asked.shift()] = reply.error ?? reply.warning ?? '';
    });
    started.onDisconnect.addListener(() => {
        if (host !== started) {
            return;
        }

        host = null;
        const [port] = shown();

        if (port) {
            problems[siteOf(port)] = started.error?.message ?? 'The studio stopped';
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

browser.runtime.onConnect.addListener((port) => {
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
    const saved = (await browser.storage.local.get('sites')).sites ?? {};
    const allowed = {};
    await Promise.all(registered.map((script) => script.unregister()));
    registered = [];

    for (const site of Object.keys(saved)) {
        if (!(await browser.permissions.contains(origins(site)))) {
            continue;
        }

        allowed[site] = saved[site];
        const js = [{ file: '/describe.js' }, { file: '/player.js' }];
        const matches = origins(site).origins;
        registered.push(await browser.contentScripts.register({ matches, js }));

        // Pages that are open already; one that has the scripts refuses them
        for (const tab of await browser.tabs.query({ url: matches })) {
            for (const script of js) {
                await browser.tabs.executeScript(tab.id, script).catch(() => {});
            }
        }
    }

    sites = allowed;
    problems = {};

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

browser.runtime.onMessage.addListener((site) => Promise.resolve(problems[site] ?? ''));
browser.storage.onChanged.addListener(resync);
browser.permissions.onAdded.addListener(resync);
browser.permissions.onRemoved.addListener(resync);
resync();
