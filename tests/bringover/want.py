# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""What the made-up profiles of make_old.py must look like in Meerkat, and how to ask Meerkat's own pages for it
(shared by run.py here and tests/wine/run.py)."""
import hashlib
import os

MINE = "Meerkat-Own-1"          # the person has another password in Meerkat already, for a name and site of the old one
ADD = ("new Promise(r => chrome.passwordsPrivate.addPassword({url: %s, username: %s, password: %s, note: '', useAccountStore: false},"
       " () => r(chrome.runtime.lastError?.message || 'ok')))")
KEYS = "chrome.passwordsPrivate.getCredentialGroups().then(gs => gs.flatMap(g => g.entries.map(e => [e.affiliatedDomains[0].signonRealm + ' ' + e.username, e.id])))"
TREE = "chrome.bookmarks.getTree().then(t => { const f = n => n.children ? [n.title, n.children.map(f)] : [n.title, n.url]; return t[0].children.map(f); })"
HISTORY_ROWS = "document.querySelector('history-app').shadowRoot.querySelector('#history').shadowRoot.querySelectorAll('history-item').length"
BAR = [["Mine", "https://mine.example/"], ["DadsFam", "https://www.dadsfam.example/"],
       ["School", [["Maths <homework> & more", "https://school.example/maths?a=1&b=2"], ["Grade 7", [["Bibliotéka 漢字", "https://library.example/%C3%A9"]]]]],
       ["", "https://notitle.example/"]]
OTHER = [["Recipes", "https://food.example/braai"], ["Same as on the toolbar", "https://www.dadsfam.example/"], ["Later", "https://later.example/"],
         ["Tidy the page", "javascript:void(document.title='tidy')"]]


def sums(folder):
    out = {}
    for top, _, files in os.walk(folder):
        out[top] = os.lstat(top).st_mtime_ns
        for f in files:
            p = os.path.join(top, f)
            s = os.lstat(p)
            if os.path.islink(p):
                what = os.readlink(p)
            else:
                with open(p, "rb") as g:
                    what = hashlib.sha256(g.read()).hexdigest()
            out[p] = (what, s.st_mtime_ns, s.st_size)
    return out
