const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const code = readFileSync(join(__dirname, '../../extension/background.js'), 'utf8');
const event = () => {
    const listeners = [];
    return {
        addListener: (listener) => listeners.push(listener),
        fire: (...args) => listeners.map((listener) => listener(...args))
    };
};
const settle = () => new Promise((done) => setImmediate(done));

const song = { details: 'Song' };

async function browserWith(sites, { problems = {}, wokenBy } = {}) {
    const hosts = [];
    const timers = new Map();
    const allowed = new Set(Object.keys(sites).map((site) => `https://${site}/*`));
    const pages = { registered: [], injected: [] };
    const chrome = {
        runtime: {
            onConnect: event(),
            connectNative: () => {
                const host = { sent: [], open: true, onMessage: event(), onDisconnect: event() };
                host.postMessage = (message) => host.sent.push(message);
                host.disconnect = () => (host.open = false);
                hosts.push(host);
                return host;
            }
        },
        storage: {
            local: { get: async () => ({ sites }), onChanged: event() },
            session: {
                set: async (values) => Object.assign(problems, values),
                clear: async () => Object.keys(problems).forEach((site) => delete problems[site])
            }
        },
        permissions: {
            contains: async ({ origins }) => allowed.has(origins[0]),
            onAdded: event(),
            onRemoved: event()
        },
        scripting: {
            unregisterContentScripts: async () => (pages.registered = []),
            registerContentScripts: async (scripts) => pages.registered.push(...scripts),
            // A page that never finishes loading
            executeScript: (injection) => pages.injected.push(injection) && new Promise(() => {})
        },
        tabs: { query: async () => [{ id: 7 }] }
    };
    let last = 0;
    const context = {
        chrome,
        URL,
        setTimeout: (run, delay) => timers.set(++last, { run, delay }) && last,
        clearTimeout: (id) => timers.delete(id)
    };
    const open = (url) => {
        const port = { sender: { url }, onMessage: event(), onDisconnect: event() };
        chrome.runtime.onConnect.fire(port);
        return port;
    };
    vm.runInNewContext(code, context);

    if (wokenBy) {
        open(wokenBy).onMessage.fire(song);
    }

    await settle();

    return {
        hosts,
        pages,
        open,
        runtime: chrome.runtime,
        wait: () => {
            const [[id, { run, delay }]] = timers;
            timers.delete(id);
            run();
            return delay;
        },
        waiting: () => timers.size,
        revoke: async (site) => {
            allowed.delete(`https://${site}/*`);
            chrome.permissions.onRemoved.fire();
            await settle();
        },
        problem: (site) => problems[site]
    };
}

test('a page that plays is shown with the favourite of its site', async () => {
    const studio = await browserWith({ 'music.example': 'Listening' });
    studio.open('https://music.example/1').onMessage.fire(song);

    assert.equal(JSON.stringify(studio.hosts[0].sent), JSON.stringify([
        { cmd: 'show', favourite: 'Listening', presence: song }
    ]));
});

test('a short pause keeps the studio, a long one ends it', async () => {
    const studio = await browserWith({ 'music.example': 'Listening' });
    const page = studio.open('https://music.example/1');
    page.onMessage.fire(song);
    page.onMessage.fire(null);
    page.onMessage.fire(song);

    assert.equal(studio.hosts.length, 1);
    assert.equal(studio.waiting(), 0);

    page.onMessage.fire(null);
    assert.ok(studio.hosts[0].open);
    assert.equal(studio.wait(), 10_000);
    assert.ok(!studio.hosts[0].open);
});

test('a site without access any more is not shown', async () => {
    const studio = await browserWith({ 'music.example': 'Listening' });
    const page = studio.open('https://music.example/1');
    page.onMessage.fire(song);

    await studio.revoke('music.example');
    assert.ok(!studio.hosts[0].open);

    page.onMessage.fire({ details: 'Next' });
    assert.equal(studio.hosts.length, 1);
});

test('the scripts run on the allowed sites, also in a page that is open already', async () => {
    const studio = await browserWith({ 'music.example': 'Listening', 'film.example': 'Watching' });
    const js = ['describe.js', 'player.js'];
    const plain = (value) => JSON.parse(JSON.stringify(value));

    assert.deepEqual(plain(studio.pages), {
        registered: [
            { id: 'player', matches: ['https://music.example/*', 'https://film.example/*'], js, world: 'ISOLATED' }
        ],
        injected: [{ target: { tabId: 7 }, files: js, world: 'ISOLATED' }]
    });

    await studio.revoke('music.example');
    assert.deepEqual(plain(studio.pages.registered[0].matches), ['https://film.example/*']);

    await studio.revoke('film.example');
    assert.equal(studio.pages.registered.length, 0);
    assert.equal(studio.pages.injected.length, 2);
});

test('YouTube gets a script more, in the page itself', async () => {
    const studio = await browserWith({ 'music.example': 'Listening', 'www.youtube.com': 'Watching' });
    const [, youtube] = studio.pages.registered;

    assert.deepEqual([...youtube.matches], ['https://www.youtube.com/*']);
    assert.deepEqual(
        studio.pages.injected.map(({ files, world }) => [files.at(-1), world]),
        [
            ['player.js', 'ISOLATED'],
            ['youtube.js', 'MAIN']
        ]
    );
});

test('a page that wakes the script is shown once the sites are read', async () => {
    const wokenBy = 'https://music.example/1';
    const studio = await browserWith({ 'music.example': 'Listening' }, { wokenBy });

    assert.equal(studio.hosts[0].sent.length, 1);
    assert.equal(studio.hosts[0].sent[0].presence, song);
    assert.equal(studio.waiting(), 0);
});

test('a studio that stops is started again with what plays', async () => {
    const studio = await browserWith({ 'music.example': 'Listening' });
    studio.open('https://music.example/1').onMessage.fire(song);
    studio.hosts[0].onDisconnect.fire();

    assert.equal(studio.problem('music.example'), 'The studio stopped');
    assert.equal(studio.wait(), 15_000);
    assert.equal(studio.hosts[1].sent[0].presence, song);
});

test('the reason of a stop comes from the port in Firefox and from lastError in Chrome', async () => {
    const studio = await browserWith({ 'music.example': 'Listening' });
    studio.open('https://music.example/1').onMessage.fire(song);
    studio.hosts[0].error = { message: 'No such native application' };
    studio.hosts[0].onDisconnect.fire();
    assert.equal(studio.problem('music.example'), 'No such native application');

    studio.wait();
    studio.runtime.lastError = { message: 'Specified native messaging host not found.' };
    studio.hosts[1].onDisconnect.fire();
    assert.equal(studio.problem('music.example'), 'Specified native messaging host not found.');
});

test('each site has its own last problem', async () => {
    const studio = await browserWith({ 'music.example': 'Listening', 'film.example': 'Watching' });
    studio.open('https://music.example/1').onMessage.fire(song);
    studio.open('https://film.example/1').onMessage.fire({ details: 'Film' });
    studio.hosts[0].onMessage.fire({ error: 'no favourite' });
    studio.hosts[0].onMessage.fire({ shown: true });

    assert.equal(studio.problem('music.example'), 'no favourite');
    assert.equal(studio.problem('film.example'), '');
});

test('a problem outlasts the end of the script, but not a change of the sites', async () => {
    const problems = { 'music.example': 'old' };
    const studio = await browserWith({ 'music.example': 'Listening' }, { problems });
    assert.equal(studio.problem('music.example'), 'old');

    await studio.revoke('other.example');
    assert.equal(studio.problem('music.example'), undefined);
});
