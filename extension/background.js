const HOST = 'discord_profile_studio';

// Site -> the favourite that gives its presence the look
let sites = {};
let registered = [];
let host = null;
let problem = '';
// Port of a page -> what it plays; the page that started last is shown
const pages = new Map();

const origins = (site) => ({ origins: [`*://${site}/*`] });
const siteOf = (port) => new URL(port.sender.url).hostname;

function show() {
    const [port, presence] = [...pages].findLast(([page]) => siteOf(page) in sites) ?? [];

    // The studio ends with its input, and the presence with it
    if (!port) {
        host?.disconnect();
        host = null;
        problem = '';
        return;
    }

    if (!host) {
        const started = browser.runtime.connectNative(HOST);
        host = started;
        started.onMessage.addListener((reply) => {
            problem = reply.error ?? reply.warning ?? '';
        });
        started.onDisconnect.addListener(() => {
            problem = started.error?.message ?? 'The studio stopped';

            if (host === started) {
                host = null;
            }
        });
    }

    host.postMessage({ cmd: 'show', favourite: sites[siteOf(port)], presence });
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
    ({ sites = {} } = await browser.storage.local.get('sites'));
    await Promise.all(registered.map((script) => script.unregister()));
    registered = [];

    for (const site of Object.keys(sites)) {
        if (!(await browser.permissions.contains(origins(site)))) {
            continue;
        }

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

    show();
}

// One at a time: saving a site changes the storage and the permissions together
let syncing = Promise.resolve();
const resync = () => {
    syncing = syncing.then(sync, sync);
};

browser.runtime.onMessage.addListener(() => Promise.resolve(problem));
browser.storage.onChanged.addListener(resync);
browser.permissions.onAdded.addListener(resync);
browser.permissions.onRemoved.addListener(resync);
resync();
