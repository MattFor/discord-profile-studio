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

async function browserWith(sites) {
    const hosts = [];
    const timers = new Map();
    const allowed = new Set(Object.keys(sites).map((site) => `https://${site}/*`));
    const browser = {
        runtime: {
            onConnect: event(),
            onMessage: event(),
            connectNative: () => {
                const host = { sent: [], open: true, onMessage: event(), onDisconnect: event() };
                host.postMessage = (message) => host.sent.push(message);
                host.disconnect = () => (host.open = false);
                hosts.push(host);
                return host;
            }
        },
        storage: { local: { get: async () => ({ sites }) }, onChanged: event() },
        permissions: {
            contains: async ({ origins }) => allowed.has(origins[0]),
            onAdded: event(),
            onRemoved: event()
        },
        contentScripts: { register: async () => ({ unregister: async () => {} }) },
        tabs: { query: async () => [], executeScript: async () => {} }
    };
    let last = 0;
    const context = {
        browser,
        URL,
        setTimeout: (run, delay) => timers.set(++last, { run, delay }) && last,
        clearTimeout: (id) => timers.delete(id)
    };
    vm.runInNewContext(code, context);
    await settle();

    return {
        hosts,
        open: (url) => {
            const port = { sender: { url }, onMessage: event(), onDisconnect: event() };
            browser.runtime.onConnect.fire(port);
            return port;
        },
        wait: () => {
            const [[id, { run, delay }]] = timers;
            timers.delete(id);
            run();
            return delay;
        },
        waiting: () => timers.size,
        revoke: async (site) => {
            allowed.delete(`https://${site}/*`);
            browser.permissions.onRemoved.fire();
            await settle();
        },
        problem: (site) => browser.runtime.onMessage.fire(site)[0]
    };
}

const song = { details: 'Song' };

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

test('a studio that stops is started again with what plays', async () => {
    const studio = await browserWith({ 'music.example': 'Listening' });
    studio.open('https://music.example/1').onMessage.fire(song);
    studio.hosts[0].onDisconnect.fire();

    assert.equal(await studio.problem('music.example'), 'The studio stopped');
    assert.equal(studio.wait(), 15_000);
    assert.equal(studio.hosts[1].sent[0].presence, song);
});

test('each site has its own last problem', async () => {
    const studio = await browserWith({ 'music.example': 'Listening', 'film.example': 'Watching' });
    studio.open('https://music.example/1').onMessage.fire(song);
    studio.open('https://film.example/1').onMessage.fire({ details: 'Film' });
    studio.hosts[0].onMessage.fire({ error: 'no favourite' });
    studio.hosts[0].onMessage.fire({ shown: true });

    assert.equal(await studio.problem('music.example'), 'no favourite');
    assert.equal(await studio.problem('film.example'), '');
});
