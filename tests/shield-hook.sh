#!/bin/bash
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
# The Shield test's questions to the running browser (see tests/shield-run.sh), over its debugging port 9333.
#   tests/shield-hook.sh NAME[:LABEL] OUT
here="$(dirname "$0")" name="${1%%:*}" label="${1#*:}" out="$2" port=9333
# Meerkat's ID is fixed by its public key (packaging/keys/meerkat.pub.der); a test tree also says it in meerkat.json
id="$(python3 -I -c "import json;print(json.load(open('/opt/dadsfam-meerkat/meerkat.json'))['extensions']['meerkat'])" 2>/dev/null)"
id="${MEERKAT_ID:-${id:-gcoddafgjllbchdobjffmkpfhhnkmolf}}"
ubo=fkgkibajhfbepljeaefdnfnegdcjomkh
ask() { python3 -I "$here/cdp.py" $port "$1" "$2" > "$out/$3.json" 2>&1; }
case "$name" in
  panel) ask "$id/shield.html" "(async () => { await new Promise(ok => setTimeout(ok, 1500)); return {
      state: document.getElementById('top').dataset.state, title: document.getElementById('state-title').textContent,
      text: document.getElementById('state-text').textContent,
      kinds: Object.fromEntries([...document.querySelectorAll('#kinds li')].map(li =>
        [li.dataset.kind, Number(li.querySelector('.n').textContent.replace(/[^0-9]/g, ''))])),
      other: document.getElementById('other').hidden ? '' : document.getElementById('other').textContent,
      live: [...document.querySelectorAll('#list li')].map(li => li.dataset.kind + ' ' + li.querySelector('.words b, .words strong, b')?.textContent),
      toggle: document.getElementById('toggle').getAttribute('aria-checked'),
      site: document.getElementById('site-title').textContent,
      status: document.getElementById('status-title').textContent,
      checks: [...document.querySelectorAll('#checks p[id]')].filter(p => !p.hidden).map(p => p.id + ': ' + p.dataset.state + ': ' + p.textContent.replace(/\s+/g, ' ').trim()) }; })()" "panel-$label" ;;
  toggle) ask "$id/shield.html" "(document.getElementById('toggle').click(), true)" "toggle-$label" ;;
  page) ask "127.0.0.1:8099" "document.title" "page-$label" ;;
  storage) ask "$id/background.js" "chrome.storage.local.get('days').then(v => { const d = v.days || {}; const k = Object.keys(d).sort().pop();
      return {day: k, counts: d[k] || {}}; })" "storage-$label" ;;
  start) ask "chrome://newtab" "(async () => { await new Promise(ok => setTimeout(ok, 2000));
      return {today: document.getElementById('shield-count').textContent, title: document.getElementById('shield-title').textContent}; })()" "start-$label"
    grep -q "^no page" "$out/start-$label.json" && ask "$id/start.html" "(async () => { await new Promise(ok => setTimeout(ok, 2000));
      return {today: document.getElementById('shield-count').textContent, title: document.getElementById('shield-title').textContent}; })()" "start-$label" ;;
  ubo-off) ask "chrome://extensions" "new Promise(ok => chrome.management.setEnabled('$ubo', false, () => ok(chrome.runtime.lastError ? String(chrome.runtime.lastError.message) : 'off')))" "ubo-off-$label" ;;
  # removing another extension always asks first, in the browser's own window: shield-run.sh answers it with Enter
  ubo-remove) ask "chrome://extensions" "(chrome.management.uninstall('$ubo', {showConfirmDialog: true}, () => void chrome.runtime.lastError), 'asked')" "ubo-remove-$label" ;;
  ubo-state) ask "chrome://extensions" "new Promise(ok => chrome.management.getAll(all => { const u = all.find(e => e.id == '$ubo'); ok(u ? (u.enabled ? 'on' : 'off: ' + u.disabledReason) : 'missing'); }))" "ubo-state-$label" ;;
  seed) python3 -I "$here/cdp.py" $port "chrome-extension://$id/" "$(cat "$here/report-data.js")" > "$out/seed-$label.json" 2>&1 ;;
  report) ask "$id/report.html" "(async () => {
      const KINDS = ['advert', 'tracker', 'social', 'fingerprinter', 'cryptominer', 'scam'];
      const days = (await chrome.storage.local.get('days')).days || {}, now = new Date();
      const key = d => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
      const want = n => { const c = Object.fromEntries([...KINDS, 'other'].map(k => [k, 0]));
        for (let i = 0; i < n; i++) for (const [k, v] of Object.entries(days[key(new Date(now.getFullYear(), now.getMonth(), now.getDate() - i, 12))] || {})) c[k] += v;
        return c; };
      const num = el => Number(el.textContent.replace(/[^0-9]/g, ''));
      document.getElementById('table-view').open = true;
      await new Promise(ok => setTimeout(ok, 500));
      const out = { stored_days: Object.keys(days).length, kpi: { week: num(document.getElementById('k-week')),
        month: num(document.getElementById('k-month')), ever: num(document.getElementById('k-ever')) }, spans: {} };
      for (const n of [7, 30, 90]) {
        document.querySelector('#range button[data-days=\"' + n + '\"]').click();
        await new Promise(ok => setTimeout(ok, 500));
        out.spans[n] = { want: want(n), title: document.getElementById('kinds-title').textContent,
          shown: Object.fromEntries([...document.querySelectorAll('#kinds li[data-kind]')].map(li => [li.dataset.kind, num(li.querySelector('.count'))])),
          other: document.getElementById('other-line').hidden ? '' : document.getElementById('other-line').textContent,
          rows: document.querySelectorAll('#table-box tbody tr').length, slots: document.querySelectorAll('#chart .slot').length };
      }
      return out; })()" "report-$label" ;;
esac
exit 0
