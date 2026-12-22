/*******************************************************************************

    DadsFam Meerkat bridge for uBlock Origin
    Copyright (C) 2026 DadsFam, uBlock Origin is Copyright (C) Raymond Hill and contributors

    This program is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    This program is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with this program.  If not, see {http://www.gnu.org/licenses/}.

    What DadsFam Meerkat adds to uBlock Origin: its Shield panel may ask
    whether blocking is off for a site, and switch it off or on again, exactly
    as uBlock's own big power button does; and DadsFam Meerkat's layer test
    may ask whether uBlock is ready to filter, which lists are on and whether
    a few addresses are on its trusted list. Only the Meerkat extension itself
    may ask; every other sender is ignored.

    uBlock runs a separate copy of itself for private windows, and Meerkat's
    messages only reach the copy for normal windows. So the copy for private
    windows calls Meerkat itself and keeps that line open while private
    windows are open; Meerkat asks it about private tabs over that line. A
    site switched off there is off in private windows only, and only until
    they are all closed: this copy never saves uBlock's trusted list.

    It also makes sure uBlock Origin uses DadsFam's policy for it (its lists,
    filters and trusted sites). uBlock reads that policy at the very start of
    its background page, from a copy it keeps, and then writes the copy again
    from the browser; but at every start the browser hasn't got the policy
    ready yet at that moment, so the copy is emptied and the next start would
    go without the policy. As soon as the browser has it, the copy is brought
    up to date here, for the next start. Only when the policy is new to uBlock
    (the very first start, or DadsFam changed it) is uBlock's background page
    started again, once, so that uBlock's own start applies it the way it
    always does.

    And it loads again, once, the pages that were open before uBlock was
    ready to filter: those opened together with the browser, those brought
    back from the last session, and any page open while uBlock was switched
    off. Chromium can't hold a page's requests while an extension starts, so
    their first load wasn't filtered; loaded again, what the person sees is.
    The same goes for the pages that were loading while uBlock reloaded its
    lists after an update, when it empties its filters for a moment.

*******************************************************************************/

import µb from './background.js';

const FRIEND = 'gcoddafgjllbchdobjffmkpfhhnkmolf';

const webURL = url =>
    typeof url === 'string' && /^https?:\/\/[^/]/.test(url) && url.length < 8192 ? url : '';

const PRIVATE = chrome.extension.inIncognitoContext === true;

if ( PRIVATE ) {
    // A private window's choices last only as long as its private windows: its copy never saves its trusted list (the
    // two copies share one storage, so a saved entry would reach normal windows and the next private window). uBlock's
    // own modules may still be loading when this runs (one of them waits at its top level), so their later
    // "µb.saveWhitelist = ..." must not undo this: the property ignores that.
    const keepInMemory = ( ) => { };
    Object.defineProperty(µb, 'saveWhitelist', { get: ( ) => keepInMemory, set: ( ) => { }, configurable: true });
}

// The tab is one of this copy's own: Meerkat sends a private tab's questions to the private copy, and a normal tab's to
// the other one. Never a switch for the whole of uBlock instead (that would let the site through in the other windows).
const ownTab = async tabId => {
    if ( Number.isInteger(tabId) === false || tabId < 0 ) { return false; }
    try {
        const tab = await chrome.tabs.get(tabId);
        return tab instanceof Object && tab.incognito === PRIVATE;
    } catch {
        return false;
    }
};

const answer = async msg => {
    const url = webURL(msg.url);
    switch ( msg.what ) {
    case 'hello': {
        // also whether it may work in private windows (on Windows the engine can take that away from a new profile)
        // and whether it is ready to filter with DadsFam's settings (Meerkat's hold page waits for that before it
        // opens a link)
        const incognito = await new Promise(ok => { chrome.extension.isAllowedIncognitoAccess(ok); });
        return { ok: true, version: chrome.runtime.getManifest().version, incognito: incognito === true,
                 ready: µb.readyToFilter === true && settling === false };
    }
    case 'siteState':
        return { ok: true, off: url !== '' && µb.isTrustedSite(url) === true };
    case 'setSite': {
        if ( url === '' ) { return { ok: false }; }
        const off = msg.off === true;
        const pageStore = Number.isInteger(msg.tabId) ? µb.pageStoreFromTabId(msg.tabId) : null;
        if ( pageStore ) {
            pageStore.toggleTrustedStatus(url, '', off);
            µb.updateToolbarIcon(msg.tabId, 0b111);
        } else if ( await ownTab(msg.tabId) ) {
            µb.toggleTrustedStatus(url, '', off);
        } else {
            return { ok: false };
        }
        return { ok: true, off: µb.isTrustedSite(url) === true, private: PRIVATE };
    }
    case 'selftest': {
        // DadsFam Meerkat's layer test, when a new engine or layer is tried: is uBlock Origin ready to filter, which
        // lists are on, and are the given addresses on its trusted list?
        const urls = Array.isArray(msg.urls) ? msg.urls.slice(0, 10).map(webURL) : [];
        return {
            ok: true,
            version: chrome.runtime.getManifest().version,
            ready: µb.readyToFilter === true,
            lists: Array.isArray(µb.selectedFilterLists) ? µb.selectedFilterLists.slice() : [],
            trusted: urls.map(u => u !== '' && µb.isTrustedSite(u) === true),
        };
    }
    default:
        return { ok: false };
    }
};

chrome.runtime.onMessageExternal.addListener((msg, sender, reply) => {
    if ( sender.id !== FRIEND || msg instanceof Object === false ) { return; }
    answer(msg).then(reply, ( ) => { reply({ ok: false }); });
    return true;
});

// The copy for private windows calls Meerkat, and calls again if the line drops (Meerkat's background rests when
// nothing happens, or was restarted); a small sign of life every 20 seconds keeps it open.
const callMeerkat = ( ) => {
    let wait = 2000;
    const call = ( ) => {
        let port;
        try {
            port = chrome.runtime.connect(FRIEND, { name: 'dadsfam-private' });
        } catch {
            setTimeout(call, wait = Math.min(wait * 2, 60000));
            return;
        }
        const opened = Date.now();
        const alive = setInterval(( ) => {
            try { port.postMessage({ what: 'alive' }); } catch { }
        }, 20000);
        port.onMessage.addListener(msg => {
            if ( msg instanceof Object === false || Number.isInteger(msg.id) === false ) { return; }
            answer(msg).then(r => r, ( ) => ({ ok: false })).then(r => {
                try { port.postMessage(Object.assign(r, { id: msg.id })); } catch { }
            });
        });
        port.onDisconnect.addListener(( ) => {
            void chrome.runtime.lastError;
            clearInterval(alive);
            // a line that held for a while is called again at once; one that drops straight away, ever more slowly
            wait = Date.now() - opened > 30000 ? 2000 : Math.min(wait * 2, 60000);
            setTimeout(call, wait);
        });
    };
    call();
};

/******************************************************************************/

const canonical = value => JSON.stringify(value, (k, v) =>
    v instanceof Object && Array.isArray(v) === false
        ? Object.fromEntries(Object.entries(v).sort(([ a ], [ b ]) => a < b ? -1 : a > b ? 1 : 0))
        : v
);

let syncing = false;

// Until uBlock has applied DadsFam's policy once (a new profile), the bridge restarts uBlock's page once the policy is
// there, a few seconds after the start. Meanwhile uBlock isn't "ready" for Meerkat's hold page, so a link isn't opened
// just before that restart. Once the policy was applied, it is ready as soon as uBlock itself is.
let settling = true;
chrome.storage.local.get('dadsfamApplied').then(bin => {
    if ( typeof bin.dadsfamApplied === 'string' ) { settling = false; }
}, ( ) => { settling = false; });

const syncAdminSettings = async ( ) => {
    if ( syncing ) { return; }
    syncing = true;
    try {
        let live;
        for ( let i = 0; i < 60; i++ ) {
            try {
                live = await chrome.storage.managed.get();
            } catch {
                live = undefined;
            }
            if ( live instanceof Object && Object.keys(live).length !== 0 ) { break; }
            live = undefined;
            await new Promise(ok => { setTimeout(ok, 500); });
        }
        if ( live === undefined ) { settling = false; return; }
        const want = canonical(live);
        const bin = await chrome.storage.local.get([ 'cachedManagedStorage', 'dadsfamApplied', 'dadsfamRestartedAt' ]);
        if ( canonical(bin.cachedManagedStorage || {}) !== want ) {
            await chrome.storage.local.set({ cachedManagedStorage: live });
        }
        // uBlock already started with this policy once: what it applied is kept in its own settings
        if ( bin.dadsfamApplied === want ) { settling = false; return; }
        // At most one restart a minute, so that uBlock can never be restarted again and again.
        if ( Date.now() - (bin.dadsfamRestartedAt || 0) < 60000 ) { settling = false; return; }
        await chrome.storage.local.set({ dadsfamRestartedAt: Date.now(), dadsfamApplied: want });
        // a mark that lives through this reload of the page, but not through a new start of the browser
        try {
            self.sessionStorage.setItem('dadsfamRestart', '1');
        } catch {
        }
        self.location.reload();
    } finally {
        syncing = false;
    }
};

// uBlock's own start (js/start.js) may not even have begun when this file runs, because a module it loads waits at
// its top level: its "ready" promise is waited for first, then the start itself. A start that ends without uBlock
// ready to filter is uBlock restarting itself (its first start on Chromium): its next start does the work below.
const uBlockReady = (async ( ) => {
    for ( let i = 0; i < 1200 && µb.isReadyPromise instanceof Promise === false; i++ ) {
        await new Promise(ok => { setTimeout(ok, 50); });
    }
    try {
        await µb.isReadyPromise;
    } catch {
    }
    if ( µb.readyToFilter !== true ) { throw new Error('uBlock is restarting'); }
})();

uBlockReady.then(syncAdminSettings, ( ) => { });

if ( PRIVATE ) { uBlockReady.then(callMeerkat, callMeerkat); }

// the browser filled in or changed DadsFam's policy while uBlock runs
chrome.storage.onChanged.addListener((changes, area) => {
    if ( area === 'managed' ) { syncAdminSettings(); }
});

/******************************************************************************/

// Whether this start of uBlock's page is the bridge's own restart above: the pages open now were filtered before it
const ownRestart = (( ) => {
    try {
        const mark = self.sessionStorage.getItem('dadsfamRestart');
        self.sessionStorage.removeItem('dadsfamRestart');
        return mark !== null;
    } catch {
        return false;
    }
})();

// The web pages open now, before uBlock is ready (also those still on their way to their first address). Links
// from other programs don't get here: the starters send those through Meerkat's hold page, which only opens them
// once uBlock is ready, so a one-time link is never asked for twice.
const openBefore = ownRestart ? Promise.resolve([]) : chrome.tabs.query({}).then(tabs => tabs.filter(tab =>
    /^https?:/.test(tab.url || tab.pendingUrl || '') && tab.discarded !== true && tab.status !== 'unloaded'
), ( ) => []);

const reloadEarlyPages = async ( ) => {
    // the pages uBlock itself saw unfiltered (its "!" until they load again: uBlock 1.77 keeps them in
    // vAPI.net.unprocessedTabs, 1.78 and later mark their page store), and every page that was open before it started
    const tabIds = new Set(vAPI.net.unprocessedTabs instanceof Map ? vAPI.net.unprocessedTabs.keys() : []);
    if ( µb.pageStores instanceof Map ) {
        for ( const [ tabId, pageStore ] of µb.pageStores ) {
            if ( pageStore instanceof Object && pageStore.hasUnprocessedRequest === true ) { tabIds.add(tabId); }
        }
    }
    for ( const tab of await openBefore ) {
        tabIds.add(tab.id);
    }
    for ( const tabId of tabIds ) {
        if ( typeof tabId !== 'number' || tabId < 0 ) { continue; }
        chrome.tabs.reload(tabId).catch(( ) => { });
    }
};

uBlockReady.then(reloadEarlyPages, ( ) => { });

/******************************************************************************/

// uBlock reloads all its lists after an update: about 25 s after its first start, then whenever a list changes.
// Chromium can't hold requests back meanwhile, so for that moment (under a second) a page that is loading gets only
// part of the filtering, or none. Such pages are loaded again once the lists are back: the ones still loading when
// the reload began, and the ones opened during it. Pages that had finished loading aren't touched, and neither is a
// page sent by a form (loading it again would send the form again).

const lastNavigation = new Map();   // tab id → { method, at } of the page last asked for in it

chrome.webRequest.onBeforeRequest.addListener(details => {
    if ( details.tabId < 0 ) { return; }
    lastNavigation.set(details.tabId, { method: details.method, at: Date.now() });
}, { urls: [ 'http://*/*', 'https://*/*' ], types: [ 'main_frame' ] });

chrome.tabs.onRemoved.addListener(tabId => {
    lastNavigation.delete(tabId);
});

const watchListReloads = ( ) => {
    const loadFilterLists = µb.loadFilterLists;
    if ( typeof loadFilterLists !== 'function' ) { return; }
    let loadingTabs;   // while the lists reload: the tabs that were loading when it began
    µb.loadFilterLists = function(...args) {
        const done = loadFilterLists.apply(this, args);
        if ( loadingTabs !== undefined ) { return done; }
        const began = Date.now();
        loadingTabs = chrome.tabs.query({ status: 'loading' }).catch(( ) => []);
        const reloadPages = async ( ) => {
            const tabIds = new Set((await loadingTabs).map(tab => tab.id));
            loadingTabs = undefined;
            for ( const [ tabId, asked ] of lastNavigation ) {
                if ( asked.at >= began ) { tabIds.add(tabId); }
            }
            for ( const tabId of tabIds ) {
                if ( lastNavigation.get(tabId)?.method !== 'GET' ) { continue; }
                chrome.tabs.reload(tabId).catch(( ) => { });
            }
        };
        Promise.resolve(done).then(reloadPages, reloadPages);
        return done;
    };
};

uBlockReady.then(watchListReloads, ( ) => { });
