const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const code = ['describe.js', 'player.js'].map((file) =>
    readFileSync(join(__dirname, '../../extension', file), 'utf8')
);

function pageWith(media) {
    const ports = [];
    const page = {
        navigator: {},
        document: { title: 'A film', querySelectorAll: () => [media], documentElement: { dataset: {} } },
        setInterval: (tick) => (page.tick = tick) && 1,
        clearInterval: () => (page.tick = null),
        addEventListener: (name, listener) => (page[name] = listener),
        chrome: {
            runtime: {
                connect: () => {
                    const port = { sent: [], open: true };
                    port.postMessage = (message) => port.sent.push(message);
                    port.disconnect = () => (port.open = false);
                    port.onDisconnect = { addListener: (listener) => (port.drop = listener) };
                    ports.push(port);
                    return port;
                }
            }
        }
    };
    page.window = page;
    vm.createContext(page);
    code.forEach((script) => vm.runInContext(script, page));

    return { page, ports };
}

const film = () => ({ paused: false, readyState: 4, currentTime: 0, duration: 100 });

test('a page tells once that it plays, and once that it stopped', () => {
    const media = film();
    const { page, ports } = pageWith(media);
    page.tick();
    media.paused = true;
    page.tick();
    page.tick();

    assert.deepEqual(ports[0].sent.map((sent) => sent?.details), ['A film', undefined]);
});

test('a change of the loop is sent without a change of the video', () => {
    const { page, ports } = pageWith(film());
    page.document.documentElement.dataset.dpsNext = 'loop-one';
    page.tick();

    assert.deepEqual(ports[0].sent.map((sent) => sent.small_image?.text), [undefined, 'Looping this video']);
});

test('a page that plays connects again after the browser ended background.js', () => {
    const { page, ports } = pageWith(film());
    ports[0].drop();
    page.tick();

    assert.equal(ports[1].sent[0].details, 'A film');
});

test('a page that is left closes its port, and opens one when it comes back', () => {
    const { page, ports } = pageWith(film());
    page.pagehide();
    assert.ok(!ports[0].open);

    page.tick();
    assert.equal(ports[1].sent[0].details, 'A film');
});

test('a page of a removed extension stops looking', () => {
    const media = film();
    const { page } = pageWith(media);
    page.chrome.runtime.connect = () => {
        throw new Error('Extension context invalidated.');
    };
    page.pagehide();
    page.tick();

    assert.equal(page.tick, null);
});
