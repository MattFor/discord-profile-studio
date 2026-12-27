// The widget that the start page of the website saves
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const source = readFileSync(join(__dirname, '../../site/card.js'), 'utf8');
const page = import(`data:text/javascript,${encodeURIComponent(source)}`);

const slot = (source, kind, value) => ({ source, kind, value, fallback: null });

function layout() {
    const slots = {};

    for (const i of [1, 2, 3]) {
        slots[`stat_${i}.value`] = slot('data', 1, `stat_${i}`);
        slots[`stat_${i}.label`] = slot('custom_string', 1, String(i));
    }

    return {
        widget_top: {
            layout: 'top',
            slots: { 'title.text': slot('data', 1, 'title'), 'hero.image': slot('data', 3, 'picture') }
        },
        widget_bottom: { layout: 'bottom', slots },
        mini_profile: { layout: 'mini', slots: { 'hero.image': slot('data', 3, 'picture') } }
    };
}

test('a place without a statistic leaves the layout, and each field has its value once', async () => {
    const { fill } = await page;
    const surfaces = layout();
    const fields = fill(surfaces, { title: 'Level 42', picture: 'a.png', goal: 'unused' }, [
        ['Songs', '318'],
        ['Days', '640']
    ]);

    assert.deepEqual(
        fields.map(({ name, kind, value }) => [name, kind, value]),
        [
            ['title', 1, 'Level 42'],
            ['picture', 3, 'a.png'],
            ['stat_1', 1, '318'],
            ['stat_2', 1, '640']
        ],
    );
    const { slots } = surfaces.widget_bottom;
    assert.deepEqual(Object.keys(slots).sort(), ['stat_1.label', 'stat_1.value', 'stat_2.label', 'stat_2.value']);
    assert.equal(slots['stat_2.label'].value, 'Days');
});
