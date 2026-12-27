// Runs on the sites the user picked, and tells background.js what plays there
if (!globalThis.watching) {
    let port = null;
    let sent = null;

    const playing = () => {
        const metadata = navigator.mediaSession?.metadata ?? null;
        const media = [...document.querySelectorAll('video, audio')]
            .filter((item) => !item.paused && !item.ended && (item.seeking || item.readyState > 2))
            // Muted without a title is a preview or a background loop
            .filter((item) => metadata || !item.muted)
            .sort((a, b) => a.muted - b.muted)[0];

        if (!media && !(metadata && navigator.mediaSession.playbackState === 'playing')) {
            return null;
        }

        const next = document.documentElement.dataset.dpsNext;
        return describe(media ?? null, metadata, document.title, Date.now() / 1000, next);
    };

    const forget = () => {
        port = null;
        sent = null;
    };

    const tick = () => {
        const now = playing();

        if (same(now, sent)) {
            return;
        }

        try {
            if (!port) {
                port = chrome.runtime.connect();
                // The browser ended background.js, the next tick starts it again
                port.onDisconnect.addListener(forget);
            }

            port.postMessage(now);
            sent = now;
        } catch {
            // The extension was removed or updated
            clearInterval(globalThis.watching);
        }
    };

    // Firefox leaves the port open while it keeps the page for the back button
    window.addEventListener('pagehide', () => {
        port?.disconnect();
        forget();
    });

    globalThis.watching = setInterval(tick, 2000);
    tick();
}
