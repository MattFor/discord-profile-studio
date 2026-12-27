// Limits of Discord Profile Studio, in characters
// var, because an open page can get this file again
var MAX_TEXT = 128;
var MIN_TEXT = 2;
var MAX_URL = 256;
// What plays next, the most exact first: the small picture shows the first one, its text all of them
var NEXT = { 'loop-one': 'Looping this video', shuffle: 'Playlist shuffled', loop: 'Looping the playlist' };

function clip(text) {
    const kept = [...(text ?? '').trim()].slice(0, MAX_TEXT).join('').trim();
    return [...kept].length < MIN_TEXT ? '' : kept;
}

// What is playing, as the presence fields to replace. media is null for a player outside the page, and next
// has names of NEXT
function describe(media, metadata, title, now, next = '') {
    const presence = { details: clip(metadata?.title) || clip(title) };
    const artist = clip(metadata?.artist);
    const cover = metadata?.artwork
        ?.map((image) => image.src)
        .findLast((src) => src.startsWith('https://') && src.length <= MAX_URL);

    if (artist) {
        presence.state = artist;
    }

    if (cover) {
        presence.large_image = { key: cover, text: clip(metadata.album) };
    }

    const modes = Object.keys(NEXT).filter((name) => next.split(' ').includes(name));

    if (modes.length) {
        presence.small_image = {
            key: `https://dps.mattfor.com/images/${modes[0]}.png`,
            text: modes.map((name) => NEXT[name]).join(', ')
        };
    }

    if (media) {
        const speed = media.playbackRate || 1;
        const start = Math.round(now - media.currentTime / speed);
        presence.timestamps = { mode: 'custom', start };

        // A live stream has no end
        if (Number.isFinite(media.duration)) {
            presence.timestamps.end = Math.max(start + 1, Math.round(start + media.duration / speed));
        }
    }

    return presence;
}

// Rounding and buffering move the times by a second or two, a seek moves them by more
function same(a, b) {
    const near = (x, y) => x === y || Math.abs(x - y) <= 2;
    const { timestamps: s, ...left } = a ?? {};
    const { timestamps: t, ...right } = b ?? {};

    return (
        !a === !b && near(s?.start, t?.start) && near(s?.end, t?.end) && JSON.stringify(left) === JSON.stringify(right)
    );
}
