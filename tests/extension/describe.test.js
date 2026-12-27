const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const code = readFileSync(join(__dirname, '../../extension/describe.js'), 'utf8');
const page = vm.createContext({});
vm.runInContext(code, page);

const describe = (...args) => JSON.parse(JSON.stringify(page.describe(...args)));
const { same } = page;
const song = { currentTime: 30, duration: 200, playbackRate: 1 };

test('a song has its title, artist, cover and times', () => {
    const artwork = [
        { src: 'https://example.com/small.png' },
        { src: 'https://example.com/large.png' },
        { src: 'blob:https://example.com/1' }
    ];
    const metadata = { title: 'Song', artist: 'Band', album: 'Album', artwork };

    assert.deepEqual(describe(song, metadata, 'Tab', 1000), {
        details: 'Song',
        state: 'Band',
        large_image: { key: 'https://example.com/large.png', text: 'Album' },
        timestamps: { mode: 'custom', start: 970, end: 1170 }
    });
});

test('a page without metadata shows its title', () => {
    assert.equal(describe(song, null, 'A film', 1000).details, 'A film');
});

test('a live stream has no end, and a player outside the page no times', () => {
    const live = { ...song, duration: Infinity };
    assert.deepEqual(describe(live, null, 'Live', 1000).timestamps, { mode: 'custom', start: 970 });
    assert.equal(describe(null, null, 'Radio', 1000).timestamps, undefined);
});

test('double speed halves the time that is left', () => {
    const fast = { ...song, playbackRate: 2 };
    assert.deepEqual(describe(fast, null, 'Talk', 1000).timestamps, {
        mode: 'custom',
        start: 985,
        end: 1085
    });
});

test('a long title is cut between characters, a short one is left out', () => {
    assert.equal(describe(song, { title: '🎵'.repeat(200) }, 'Tab', 0).details, '🎵'.repeat(128));
    assert.equal(describe(song, { title: 'X' }, 'X - Site', 0).details, 'X - Site');
    assert.equal(describe(song, { title: '🎵' }, 'Radio', 0).details, 'Radio');
});

test('the small picture is the most exact word on what plays next', () => {
    const small = (next) => describe(song, null, 'Tab', 0, next).small_image;

    assert.deepEqual(small('loop shuffle'), {
        key: 'https://dps.mattfor.com/images/shuffle.png',
        text: 'Playlist shuffled, Looping the playlist'
    });
    assert.equal(small('loop-one').text, 'Looping this video');
    // The favourite keeps its own, also when a page writes words of its own
    assert.deepEqual([small(''), small(undefined), small('constructor x')], [undefined, undefined, undefined]);
});

test('an open page can get the file again', () => {
    assert.doesNotThrow(() => vm.runInContext(code, page));
});

test('only a real change is sent again', () => {
    const at = (time, now) => describe({ ...song, currentTime: time }, null, 'Tab', now);

    assert.ok(same(at(30, 1000), at(31.4, 1002)));
    assert.ok(!same(at(30, 1000), at(90, 1002)));
    assert.ok(!same(at(30, 1000), null));
    assert.ok(same(null, null));
    assert.ok(!same(at(30, 1000), { ...at(30, 1000), details: 'Next' }));
});
