const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const code = readFileSync(join(__dirname, '../../extension/youtube.js'), 'utf8');

// The page as YouTube builds it: the buttons have their icons in data
function nextOn({ pathname = '/watch', video = {}, loop, toggles = [], playlist = true }) {
    const list = {
        querySelector: () => loop && { data: { icon: { iconType: loop } } },
        querySelectorAll: () => toggles.map(([icon, isToggled]) => ({ data: { defaultIcon: { iconType: icon }, isToggled } }))
    };
    const documentElement = { dataset: {} };
    const page = {
        location: { pathname },
        document: { documentElement, querySelector: (css) => (css.startsWith('#movie') ? video : playlist ? list : null) },
        setInterval: (look) => (page.look = look) && 1
    };
    vm.createContext(page);
    vm.runInContext(code, page);
    page.look();

    return documentElement.dataset.dpsNext;
}

test('each state of the two buttons has its name', () => {
    assert.equal(nextOn({ loop: 'LOOP', toggles: [['SHUFFLE', false]] }), '');
    assert.equal(nextOn({ loop: 'LOOP_ACTIVE' }), 'loop');
    assert.equal(nextOn({ loop: 'LOOP_ONE_ACTIVE', video: { loop: true } }), 'loop-one');
    assert.equal(nextOn({ loop: 'LOOP_ACTIVE', toggles: [['SHUFFLE', true]] }), 'shuffle loop');
    assert.equal(nextOn({ loop: 'LOOP', toggles: [['LIKE', true]] }), '');
});

test('a video without a playlist can loop, a short always does', () => {
    assert.equal(nextOn({ video: { loop: true }, playlist: false }), 'loop-one');
    assert.equal(nextOn({ video: { loop: true }, playlist: false, pathname: '/shorts/1' }), '');
    assert.equal(nextOn({ video: null, playlist: false }), '');
});
