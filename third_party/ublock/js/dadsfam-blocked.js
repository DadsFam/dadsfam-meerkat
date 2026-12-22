/*******************************************************************************

    DadsFam Meerkat: the look and the words of uBlock Origin's "page blocked"
    notice. uBlock Origin's own js/document-blocked.js does all the work (the
    address, the rule, the list, going back, opening the page anyway); this
    script only reads what it wrote and:

      - makes the notice red and serious when the rule comes from a scam or
        malware list, and DadsFam navy when it is an advert or tracking
        address (a link in an advert, for example);
      - opens and closes the details under the buttons.

    Copyright (C) 2026 DadsFam. uBlock Origin is Copyright (C) Raymond Hill and
    contributors. This file comes under the GNU General Public License version 3
    or later, like the rest of uBlock Origin (see DADSFAM-CHANGES.txt).

*******************************************************************************/

// uBlock Origin's lists for scam, phishing and malware sites (its "malware" group and its own badware list)
const DANGER_LISTS = new Set([ 'ublock-badware', 'urlhaus-1', 'curben-phishing' ]);
const DANGER_WORDS = /badware|malware|malicious|phishing|scam/i;

const $ = id => document.getElementById(id);

const details = (( ) => {
    try {
        const m = /details=([^&]+)/.exec(window.location.search);
        const d = m ? JSON.parse(decodeURIComponent(m[1])) : {};
        return d instanceof Object ? d : {};
    } catch {
        return {};
    }
})();

const host = (( ) => {
    try {
        return new URL(details.url).hostname;
    } catch {
        return typeof details.hn === 'string' ? details.hn : '';
    }
})();

const lead = (...parts) => {
    const p = $('lead');
    p.textContent = '';
    for ( const part of parts ) {
        if ( typeof part === 'string' ) {
            p.append(part);
        } else {
            const b = document.createElement('b');
            b.textContent = part.b;
            p.append(b);
        }
    }
};

const choose = (danger) => {
    if ( document.body.dataset.look ) { return; }
    const name = host !== '' ? { b: host } : 'This page';
    if ( danger ) {
        document.title = 'Dangerous page stopped';
        $('title').textContent = 'Dangerous page stopped';
        lead(name, ' is on a list of scam and malware sites. It may try to trick you into giving away a password ' +
            "or money, or put harmful software on your computer. DadsFam Meerkat didn't open it.");
    } else {
        document.title = 'Page stopped';
        $('title').textContent = 'Shield stopped this page';
        lead(name, " is on Shield's lists of adverts and trackers, so DadsFam Meerkat didn't open it. Links in " +
            'adverts and emails often pass through addresses like this one.');
        $('back').textContent = 'Go back';
        $('anyway').querySelector('summary').textContent = 'Open it anyway';
        $('anyway-words').textContent = 'Open it if you need this page, for example to follow a link you trust.';
    }
    document.body.dataset.look = danger ? 'danger' : 'notice';
};

const dangerous = list => DANGER_LISTS.has(list.assetKey) || DANGER_WORDS.test(list.title || '');
const listsOnPage = ( ) => Array.from(document.querySelectorAll('#why .filterListSource')).map(a => {
    let assetKey = '';
    try {
        assetKey = new URL(a.href).searchParams.get('url') || '';
    } catch {
    }
    return { assetKey, title: a.textContent || '' };
});
// The same question uBlock Origin's own script asks: which lists have this rule
const askLists = async ( ) => {
    try {
        const response = await vAPI.messaging.send('documentBlocked', { what: 'listsFromNetFilter', rawFilter: details.fs });
        const lists = response instanceof Object ? Object.values(response)[0] : undefined;
        return Array.isArray(lists) ? lists : [];
    } catch {
        return [];
    }
};
const pause = ms => new Promise(ok => setTimeout(ok, ms));
const decide = async ( ) => {
    let lists = listsOnPage();
    // Just after the browser starts (a page brought back from the last session), uBlock Origin may not know its lists
    // yet: it is asked again for a few seconds. If it still can't say, the page is treated as dangerous.
    for ( let i = 0; lists.length === 0 && i < 6 && typeof details.fs === 'string'; i++ ) {
        await pause(500);
        lists = await askLists();
    }
    choose(lists.length === 0 || lists.some(dangerous));
};
// uBlock Origin writes the rule, and the lists when it knows them, in one go: the look is chosen from them
const watch = new MutationObserver(( ) => {
    if ( $('why').childElementCount === 0 ) { return; }
    watch.disconnect();
    decide();
});
watch.observe($('why'), { childList: true, subtree: true });
// if uBlock Origin doesn't answer at all, the page is treated as dangerous
setTimeout(( ) => {
    watch.disconnect();
    choose(true);
}, 5000);
$('more-toggle').addEventListener('click', ( ) => {
    const open = $('more').hidden;
    $('more').hidden = !open;
    $('more-toggle').setAttribute('aria-expanded', String(open));
    $('more-toggle').textContent = open ? 'Hide details' : 'See details';
});
