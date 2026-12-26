#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Pictures of the engine's own pages and Meerkat's pages, in the test container, over the engine's private pipe.

    python3 -I tests/pages.py ENGINE OUT [light|dark] [NAME,NAME...] [--size 1280x860] [--scale 1]

ENGINE is an engine folder with the layer on it (such as /opt/dadsfam-meerkat). A throwaway profile gets a few made-up
bookmarks, passwords and visits first, so that the pages have something to show. OUT gets NAME-light.png or
NAME-dark.png, and pages-MODE.json: for each page its script errors and the texts with too little contrast.
"""
import argparse
import base64
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "app"))
from dadsfam_meerkat import layercheck  # noqa: E402

DEEP = """const all=[];const walk=r=>{for(const e of r.querySelectorAll('*')){all.push(e);if(e.shadowRoot)walk(e.shadowRoot)}};walk(document);"""
CLICK = "(sel, n=0) => {" + DEEP + "const f=all.filter(e=>e.matches(sel)&&e.getClientRects().length);if(f[n])f[n].click();return !!f[n]}"
# name -> (address, script to run before the picture)
PAGES = {
    "settings": ("chrome://settings/", ""),
    "settings-privacy": ("chrome://settings/privacy", ""),
    "settings-security": ("chrome://settings/security", ""),
    "settings-appearance": ("chrome://settings/appearance", ""),
    "settings-search": ("chrome://settings/search", ""),
    "settings-dropdown": ("chrome://settings/appearance", "FOCUS select"),
    "settings-content": ("chrome://settings/content", ""),
    "settings-dialog": ("chrome://settings/clearBrowserData", ""),
    "settings-about": ("chrome://settings/help", ""),
    "history": ("chrome://history/", ""),
    "history-menu": ("chrome://history/", f"({CLICK})('#menu-button')"),
    "bookmarks": ("chrome://bookmarks/", ""),
    "bookmarks-menu": ("chrome://bookmarks/", f"({CLICK})('#menuButton')"),
    "downloads": ("chrome://downloads/", ""),
    "extensions": ("chrome://extensions/", ""),
    "extensions-detail": ("chrome://extensions/?id=fkgkibajhfbepljeaefdnfnegdcjomkh", ""),
    "passwords": ("chrome://password-manager/passwords", ""),
    "passwords-settings": ("chrome://password-manager/settings", ""),
    "passwords-dialog": ("chrome://password-manager/passwords", f"({CLICK})('#addPasswordButton')"),
    "error-dns": ("https://no-such-site.invalid/", ""),
    "error-ssl": ("chrome://interstitials/ssl", ""),
    "error-https": ("chrome://interstitials/https_only", ""),
    "error-captive": ("chrome://interstitials/captiveportal", ""),
    "version": ("chrome://version/", ""),
    "policy": ("chrome://policy/", ""),
    "management": ("chrome://management/", ""),
    "flags": ("chrome://flags/", ""),
    "about": ("chrome://chrome-urls/", ""),
    "side-bookmarks": ("chrome://bookmarks-side-panel.top-chrome/", ""),
    "side-reading": ("chrome://read-later.top-chrome/", ""),
    "side-history": ("chrome://history-side-panel.top-chrome/", ""),
    "side-look": ("chrome://customize-chrome-side-panel.top-chrome/", ""),
    "tab-search": ("chrome://tab-search.top-chrome/", ""),
    "start": ("chrome://newtab/", ""),
}
# every visible text whose colour stands out less than 4.5:1 (3:1 when big) from the ground behind it
CONTRAST = "(() => {" + DEEP + r"""
const cv=document.createElement('canvas').getContext('2d',{willReadFrequently:true});cv.canvas.width=cv.canvas.height=1;
const rgba=c=>{cv.clearRect(0,0,1,1);cv.fillStyle=c;cv.fillRect(0,0,1,1);const d=cv.getImageData(0,0,1,1).data;return [d[0],d[1],d[2],d[3]/255]};
const over=(a,b)=>[0,1,2].map(i=>a[i]*a[3]+b[i]*(1-a[3])).concat(1);
const lum=c=>{const f=x=>{x/=255;return x<=.03928?x/12.92:((x+.055)/1.055)**2.4};return .2126*f(c[0])+.7152*f(c[1])+.0722*f(c[2])};
const up=e=>e.assignedSlot||e.parentElement||(e.getRootNode() instanceof ShadowRoot?e.getRootNode().host:null);
const out=[];
for(const e of all){const t=[...e.childNodes].filter(n=>n.nodeType==3).map(n=>n.data.trim()).join('');if(!t||/^(STYLE|SCRIPT|TEMPLATE|OPTION)$/.test(e.tagName))continue;
 const r=e.getBoundingClientRect();if(r.width<2||r.height<2||!e.checkVisibility({opacityProperty:true,visibilityProperty:true}))continue;
 let s=getComputedStyle(e),stack=[],p=e,img=false,dim=false;
 for(;p;p=up(p)){const c=getComputedStyle(p);if(+c.opacity<1||p.disabled||p.hasAttribute('disabled'))dim=true;if(c.backgroundImage!='none'&&/gradient/.test(c.backgroundImage)&&!img){img=c.backgroundImage;break}const b=rgba(c.backgroundColor);if(b[3]>0)stack.push(b);if(b[3]>=1)break}
 if(dim||img)continue;
 let g=matchMedia('(prefers-color-scheme: dark)').matches&&getComputedStyle(document.documentElement).colorScheme.includes('dark')?[18,18,18,1]:[255,255,255,1];
 for(const b of stack.reverse())g=over(b,g);
 const c=over(rgba(s.color),g),a=lum(c),b=lum(g),k=(Math.max(a,b)+.05)/(Math.min(a,b)+.05),big=parseFloat(s.fontSize)>=24||(parseFloat(s.fontSize)>=18.6&&+s.fontWeight>=700);
 if(k<(big?3:4.5))out.push([Math.round(k*100)/100,t.slice(0,50),e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+(e.getAttribute('class')||''),s.color,'rgb('+g.slice(0,3).map(Math.round)+')'])}
return out.slice(0,40)})()"""


def fill(cdp):
    """Made-up things for the pages to show; and the engine's test pages switched on, for the warnings about a site."""
    _, s = cdp.open("chrome://chrome-urls/")
    time.sleep(1.5)
    cdp.evaluate(s, f"({CLICK})('#internal-debugging-pages ~ * cr-button, cr-button')")
    _, s = cdp.open("chrome://bookmarks/")
    time.sleep(1.5)
    cdp.evaluate(s, """(async()=>{const f=await chrome.bookmarks.create({parentId:'1',title:'School'});
      for(const [p,t,u] of [['1','DadsFam','https://www.dadsfam.co.za/'],['1','News','https://news.example/'],['1','Recipes for the braai','https://food.example/braai'],[f.id,'Maths homework','https://school.example/maths'],[f.id,'Library','https://library.example/']])
        await chrome.bookmarks.create({parentId:p,title:t,url:u});})()""")
    _, s = cdp.open("chrome://password-manager/passwords")
    time.sleep(1.5)
    cdp.evaluate(s, """(async()=>{for(const [u,n] of [['https://shop.example/','sam@family.example'],['https://school.example/','sam'],['https://bank.example/','sam@family.example']])
      await new Promise(ok=>chrome.passwordsPrivate.addPassword({url:u,username:n,password:'made-up-'+n,note:'',useAccountStore:false},ok))})()""")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("engine")
    ap.add_argument("out")
    ap.add_argument("mode", nargs="?", default="light", choices=("light", "dark"))
    ap.add_argument("names", nargs="?", default="")
    ap.add_argument("--size", default="1280x860")
    ap.add_argument("--scale", type=float, default=1)
    a = ap.parse_args(argv[1:])
    os.makedirs(a.out, exist_ok=True)
    names = [n for n in a.names.split(",") if n] or list(PAGES)
    w, h = (int(x) for x in a.size.split("x"))
    profile = tempfile.mkdtemp(prefix="meerkat-pages-")
    os.makedirs(os.path.join(profile, "Default"))
    first = os.path.join(a.engine, "first-preferences.json")
    if not os.path.exists(first):
        first = os.path.join(a.engine, "initial_preferences")
    shutil.copyfile(first, os.path.join(profile, "Default", "Preferences"))
    ext = ",".join(os.path.join(a.engine, "extensions", n) for n in ("meerkat", "look", "ublock"))
    cmd = [os.path.join(a.engine, "chrome"), "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
           f"--user-data-dir={profile}", f"--window-size={w},{h}", "--host-resolver-rules=MAP * ~NOTFOUND",
           f"--load-extension={ext}", *(["--force-dark-mode"] if a.mode == "dark" else []), "about:blank"]
    report, bad = {}, 0
    log = open(os.path.join(a.out, f"engine-{a.mode}.log"), "wb")
    proc, cdp = layercheck._start(cmd, log, dict(os.environ, CHROME_CONFIG_HOME=profile))
    try:
        cdp.call("Browser.getVersion", timeout=30)
        time.sleep(5)
        fill(cdp)
        for name in names:
            url, script = PAGES[name]
            target, s = cdp.open("about:blank")
            cdp.call("Runtime.enable", {}, s)
            cdp.call("Page.enable", {}, s)
            cdp.call("Emulation.setDeviceMetricsOverride", {"width": 420 if name.startswith("side-") or name == "tab-search" else w,
                                                           "height": h, "deviceScaleFactor": a.scale, "mobile": False}, s)
            cdp.post("Page.navigate", {"url": url}, s)
            cdp.pump(2.2)
            errors = []
            try:
                if script.startswith("FOCUS"):
                    pass
                elif script:
                    cdp.evaluate(s, script)
                    cdp.pump(0.8)
                low = cdp.evaluate(s, CONTRAST)
                shot = cdp.call("Page.captureScreenshot", {"format": "png"}, s, 30)["data"]
                with open(os.path.join(a.out, f"{name}-{a.mode}.png"), "wb") as f:
                    f.write(base64.b64decode(shot))
            except (RuntimeError, layercheck.Failed) as e:
                low = []
                errors.append(str(e)[:300])
            for e in cdp.take("Runtime.exceptionThrown", s):
                d = e["params"]["exceptionDetails"]
                errors.append(((d.get("exception") or {}).get("description") or d.get("text", ""))[:300])
            cdp.events = [e for e in cdp.events if e.get("sessionId") != s]
            report[name] = {"errors": errors, "low_contrast": low}
            bad += bool(errors)
            print(f"{name}: {len(errors)} errors, {len(low)} faint texts", flush=True)
            cdp.call("Target.closeTarget", {"targetId": target})
    finally:
        try:
            cdp.call("Browser.close", timeout=5)
        except (layercheck.Failed, RuntimeError):
            pass
        cdp.close()
        layercheck._stop(proc)
        shutil.rmtree(profile, ignore_errors=True)
    with open(os.path.join(a.out, f"pages-{a.mode}.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
