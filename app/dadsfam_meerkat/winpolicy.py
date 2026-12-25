# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""DadsFam's policies on Windows. The engine reads policies from the registry; in Meerkat's engines the place it reads
is DadsFam's own key, HKEY_CURRENT_USER\\SOFTWARE\\DadsFam\\Meerkat\\P (see brand.PATHS), which a person can write to
without being the administrator and which no other browser reads. The policies themselves are the same JSON files as
on Linux, written in the registry the way the engine expects them:

  true/false and whole numbers   REG_DWORD
  text                           REG_SZ
  lists                          a key with the values "1", "2", ... (REG_SZ, or REG_DWORD for numbers)
  dictionaries                   REG_SZ holding the JSON text
  uBlock Origin's own policies   P\\3rdparty\\extensions\\<id>\\policy, the same way
  recommended policies           P\\Recommended
"""
import json
import os

KEY = "SOFTWARE\\DadsFam\\Meerkat\\P"
TOP = "SOFTWARE\\DadsFam\\Meerkat"


def _values(policies):
    """(subkey, name, kind, value) for every registry value, kind being 'dword' or 'sz'."""
    out = []

    def put(sub, name, v):
        if isinstance(v, bool):
            out.append((sub, name, "dword", int(v)))
        elif isinstance(v, int):
            out.append((sub, name, "dword", v))
        elif isinstance(v, str):
            out.append((sub, name, "sz", v))
        elif isinstance(v, list):
            for i, item in enumerate(v, 1):
                if isinstance(item, (dict, list)):
                    out.append((sub + "\\" + name, str(i), "sz", json.dumps(item, separators=(",", ":"))))
                else:
                    put(sub + "\\" + name, str(i), item)
        elif isinstance(v, dict):
            out.append((sub, name, "sz", json.dumps(v, separators=(",", ":"))))
        else:
            raise ValueError(f"policy {name} has a value the registry can't hold")

    for name, v in policies.items():
        if name == "3rdparty":
            for ext_id, pol in (v.get("extensions") or {}).items():
                for pname, pv in pol.items():
                    put(f"3rdparty\\extensions\\{ext_id}\\policy", pname, pv)
            continue
        put("", name, v)
    return out


# Only on Windows, on top of the layer's policies:
WINDOWS_ONLY = {
    # The installer registers DadsFam Meerkat with Windows through the starter, which brings DadsFam's layer. The
    # engine's own "Make default" button would register chrome.exe without it, so the button is turned off; the
    # Start menu's "Make DadsFam Meerkat my default browser" opens Windows Settings instead.
    "DefaultBrowserSettingEnabled": False,
    # One profile per Windows account: the starter, its update watcher and the taskbar's window ID all go with the first
    # (Default) profile, and DuckDuckGo for the address bar reaches only that one on a home PC (through the engine's
    # first start; the search policies are left out there). A profile added from the profile menu would get the
    # engine's "No Search" and a taskbar button of its own that starts the bare engine. Guest windows are off on every
    # system (the managed policies): they run no extensions, so no uBlock Origin and no Shield. Neither policy is
    # "sensitive", so a home PC applies both.
    "BrowserAddPersonEnabled": False,
    # No UserDataDir here: that policy wins over --user-data-dir, so the start test of a new engine (selftest.py and the
    # layer check, each with a throwaway profile) would open the person's own profile instead, and if the browser is
    # open, hand its test page to that window. The starter always gives the profile with --user-data-dir.
}


# Chromium leaves these out on a Windows PC that isn't joined to a domain or managed by an organisation (MDM, Entra),
# which is nearly every home PC: they are "sensitive" (sensitive: true in Chromium's policy definitions; the policy
# loader blocks them, components/policy/core/common/policy_loader_common.cc FilterSensitivePolicies). They are never
# written here, so that the engine reads on every PC exactly what DadsFam writes. What DadsFam's would have done is done
# another way on Windows (layer.py writes it into the engine's initial_preferences, which a new profile starts with),
# or isn't needed: see notes.md, "Windows home PCs".
# The 21 marked sensitive in Chromium 159's policy definitions (components/policy/resources/templates/
# policy_definitions/*/*.yaml), all of them, so that a later change to DadsFam's policies can't slip one in.
HOME_PC_REFUSED = frozenset({
    "AutoOpenFileTypes", "CommandLineFlagSecurityWarningsEnabled", "DefaultSearchProviderEnabled",
    "EnterpriseCustomLabelForBrowser", "EnterpriseLogoUrlForBrowser", "EnterpriseSearchAggregatorSettings",
    "FirstPartySetsOverrides", "HomepageIsNewTabPage", "HomepageLocation", "MetricsReportingEnabled",
    "NewTabPageLocation", "NTPFooterManagementNoticeEnabled", "PasswordProtectionChangePasswordURL",
    "PasswordProtectionLoginURLs", "RestoreOnStartup", "RestoreOnStartupURLs", "SafeBrowsingAllowlistDomains",
    "SafeBrowsingEnabled", "SafeBrowsingForTrustedSourcesEnabled", "SiteSearchSettings",
    "WebAuthenticationRemoteDesktopAllowedOrigins",
})


def refused_at_home(name):
    """Would Chromium leave this policy out on a home PC? (Every DefaultSearchProvider* policy depends on
    DefaultSearchProviderEnabled, which is one of them.)"""
    return name in HOME_PC_REFUSED or name.startswith("DefaultSearchProvider")


def home_pc(policies):
    """The policies as the engine applies them on a Windows PC: without the ones it leaves out there."""
    return {k: v for k, v in policies.items() if not refused_at_home(k)}


def plan(layer_folder):
    """Every registry value to write, for both levels."""
    out = []
    for level, sub in (("managed", ""), ("recommended", "Recommended")):
        path = os.path.join(layer_folder, "policies", level, "dadsfam-meerkat.json")
        with open(path, encoding="utf-8") as f:
            policies = home_pc(json.load(f))
        if level == "managed":
            policies = {**WINDOWS_ONLY, **policies}
        for s, name, kind, value in _values(policies):
            out.append(("\\".join(x for x in (sub, s) if x), name, kind, value))
    return out


def ensure(layer_folder):
    """Puts DadsFam's policy key back the way the layer has it, when anything in it was changed, added or taken away
    since (the key is the person's own, so any program they run may change it). Returns True when it was rewritten."""
    want = sorted((sub, name, value) for sub, name, _, value in plan(layer_folder))
    have = sorted((sub, name, value) for sub, name, value in read_back())
    if want == have:
        return False
    write(layer_folder)
    return True


def write(layer_folder):
    """Replaces DadsFam's policy key with the layer's policies. Returns the number of values written."""
    import winreg
    values = plan(layer_folder)
    remove()
    for sub, name, kind, value in values:
        path = KEY + ("\\" + sub if sub else "")
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as k:
            if kind == "dword":
                winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value & 0xFFFFFFFF)
            else:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    return len(values)


def remove():
    """Takes DadsFam Meerkat's whole key away (the uninstaller does the same)."""
    import winreg

    def drop(root, path):
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
                while True:
                    try:
                        child = winreg.EnumKey(k, 0)
                    except OSError:
                        break
                    drop(root, path + "\\" + child)
            winreg.DeleteKey(root, path)
        except FileNotFoundError:
            pass
    drop(winreg.HKEY_CURRENT_USER, KEY)


def read_back():
    """What is in the key now, as (subkey, name, value), for the tests."""
    import winreg
    out = []

    def walk(path, sub):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                i = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    out.append((sub, name, value))
                    i += 1
                i = 0
                children = []
                while True:
                    try:
                        children.append(winreg.EnumKey(k, i))
                    except OSError:
                        break
                    i += 1
            for c in children:
                walk(path + "\\" + c, (sub + "\\" if sub else "") + c)
        except FileNotFoundError:
            pass
    walk(KEY, "")
    return out
