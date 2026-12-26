# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The DadsFam look on the engine's own pages: settings, history, bookmarks, downloads, passwords, extensions, the side
panel's pages, print preview and the error pages. They live in the engine's resources.pak.

Only styles are added, never code: these pages may change every setting, so nothing that runs is put into them, and the
styles are checked (style_text) so that they can't end the text they are put into. The engine's own styles stay; ours
come after them. (The toolbar has a page of its own, which can't change settings; top.py dresses that one, and puts a
few lines of code in it so that its menu button opens DadsFam's menu.)

A page's number in resources.pak and the short names inside it change with every engine, so nothing is found by those:

  everywhere.css  goes in at the end of every copy of the style sheet with the engine's shared variables;
  parts.css       has pieces for one part of a page each, found by the part's own name ("/*@ part cr-button */") or by
                  a text that its styles contain ("/*@ with .md-select{ */"), or for a style file of its own by a text
                  in that ("/*@ sheet #logo */");
  errors.css      goes in at the end of the styles of the pages for a site that can't be opened or isn't safe.

What isn't found is left as the engine has it, and said in the log. The start test then opens the main pages (see
layercheck.check_pages); an engine whose pages don't work with this look gets its own pages back (level "words")."""
import gzip
import os
import re

from .pak import Pak

PACK = "resources.pak"
FOLDER = "pages"
MARK = "--dadsfam-pages"              # a variable in everywhere.css: how the start test sees that our look is there
_SHARED_START = "html{--google-blue-50-rgb:"
_COLOURS_FILE = "--md-background-color:"
_PIECE = re.compile(r"/\*@ (part|with|sheet) (.+?) \*/")
_CSS = re.compile(r"\bcss`((?:[^`\\]|\\.)*)`")
_IS = re.compile(r'static get is\(\)\{return\s*"([a-z][\w-]*)"\}')
_STYLES = re.compile(r"static get styles\(\)\{return (getCss[$\w]*)\(\)\}")
_TEMPLATE = re.compile(r"static get template\(\)\{return (getTemplate[$\w]*)\(\)\}")
ERROR_PAGES = ('id="main-frame-error"', "interstitial-wrapper")


def style_text(css, where):
    """css without comments and needless blanks, or ValueError when it could end the text it is put into (a script's
    template, or a <style> element) or be taken for one of the engine's own placeholders ($i18n{...})."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"\s+", " ", css).strip()
    css = re.sub(r"\s*([{};,])\s*", r"\1", css)
    for bad in ("`", "\\", "$", "<", "@import"):
        if bad in css:
            raise ValueError(f"{where}: {bad} can't be used in a page style")
    if css.count("{") != css.count("}"):
        raise ValueError(f"{where}: a bracket is missing")
    return css


def pieces(text, where):
    """The pieces of a file like parts.css: ({part name: css}, {text in the styles: css}, {text in a style file: css})."""
    parts, texts, sheets = {}, {}, {}
    found = _PIECE.split(text)
    for i in range(1, len(found), 3):
        kind, names, css = found[i:i + 3]
        css = style_text(css, f"{where}: {kind} {names}")
        if kind == "part":
            for name in names.split():
                parts[name] = parts.get(name, "") + css
        else:
            to = texts if kind == "with" else sheets
            to[names] = to.get(names, "") + css
    return parts, texts, sheets


class Look:
    def __init__(self, folder):
        def read(name):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                return f.read()
        self.everywhere = style_text(read("everywhere.css"), "everywhere.css")
        self.errors = style_text(read("errors.css"), "errors.css")
        if MARK not in self.everywhere:
            raise ValueError(f"everywhere.css has no {MARK}")
        self.parts, self.texts, self.sheets = pieces(read("parts.css"), "parts.css")


def _function_css(text, name):
    """Where the styles in the script function called name end: (start, end) of its last css`...`, or None."""
    m = re.search(r"function " + re.escape(name) + r"\(\)\{", text)
    if not m:
        return None
    stop = re.compile(r"function getHtml|function getCss|class [A-Z]").search(text, m.end())
    found = None
    for c in _CSS.finditer(text, m.end(), stop.start() if stop else len(text)):
        found = c.span(1)
    return found


def _template_style(text, name):
    """The same for a part made the older way, where the styles are in a <style> of its page text: their end."""
    m = re.search(r"function " + re.escape(name) + r"\(\)\{return html`", text)
    if not m:
        return None
    stop = text.find("<!--_html_template_end_-->", m.end())
    end = text.rfind("</style>", m.end(), stop if stop > 0 else m.end())
    return (end, end) if end > 0 else None


def dress_script(text, look, found, known):
    """A page's script with our styles in. found: the names from parts.css that were met. known: the engine's styles
    met so far -> what we add to them (the same part can also be there on its own, without its name next to it)."""
    adds = {}                                             # end of a style text -> what comes after it

    def add(span, css, key):
        found.add(key)
        if css not in adds.setdefault(span[1], []):
            adds[span[1]].append(css)
        if span[0] != span[1]:
            known.setdefault(text[span[0]:span[1]], [])
            if css not in known[text[span[0]:span[1]]]:
                known[text[span[0]:span[1]]].append(css)

    marks = list(_IS.finditer(text))
    for i, m in enumerate(marks):
        css = look.parts.get(m.group(1))
        if not css:
            continue
        stop = min(m.end() + 1500, marks[i + 1].start() if i + 1 < len(marks) else len(text))
        s, t = _STYLES.search(text, m.end(), stop), _TEMPLATE.search(text, m.end(), stop)
        span = _function_css(text, s.group(1)) if s else _template_style(text, t.group(1)) if t else None
        if span:
            add(span, css, m.group(1))
    if look.texts:
        spans = [c.span(1) for c in _CSS.finditer(text)]
        spans += [(m.start(1), m.end(1)) for m in re.finditer(r"<style[^>]*>([^<]*)</style>", text)]
        for a, b in spans:
            for what, css in look.texts.items():
                if text.find(what, a, b) >= 0:
                    add((a, b), css, what)
    at = 0
    while True:                                           # the shared variables, in every copy there is
        at = text.find(_SHARED_START, at)
        if at < 0:
            break
        end = text.find("`", at)
        if end < 0:
            break
        found.add(MARK)
        adds.setdefault(end, []).append(look.everywhere)
        at = end
    if not adds:
        return text
    out, last = [], 0
    for end in sorted(adds):
        out += [text[last:end], *adds[end]]
        last = end
    return "".join(out) + text[last:]


def part_names(text):
    """The parts (custom elements) that a script defines."""
    return {m.group(1) for m in _IS.finditer(text)}


def open_text(blob):
    """(text, was it packed) or None for what isn't text."""
    packed = blob[:2] == b"\x1f\x8b"
    if not packed and (blob[:4] in (b"\x89PNG", b"RIFF", b"GIF8") or blob[:2] == b"\x1e\x9b"):
        return None
    try:
        return (gzip.decompress(blob) if packed else blob).decode("utf-8"), packed
    except (OSError, EOFError, ValueError):
        return None


def _is_style_file(text):
    """A style file on its own: no page and no script."""
    return "{" in text and "<" not in text and "function" not in text and "import" not in text and "=>" not in text


def dress_pack(pak, look, out=print, skip=()):
    """Our look in every page of the pack but the ones in skip (the top bar's: top.py). Returns how many resources were
    changed."""
    found, known, new, texts = set(), {}, {}, {}
    for number, blob in pak.items.items():
        if len(blob) < 60 or number in skip:
            continue
        opened = open_text(blob)
        if not opened:
            continue
        text, packed = opened
        if "css`" in text or _SHARED_START in text or "<style" in text or _COLOURS_FILE in text \
                or any(s in text for s in look.sheets) and _is_style_file(text):
            texts[number] = (text, packed)
    for number, (text, packed) in texts.items():
        if any(p in text for p in ERROR_PAGES) and text.lstrip()[:9].lower() == "<!doctype":
            end = text.rfind("</style>")
            if end > 0:
                new[number] = text[:end] + look.errors + text[end:]
                found.add("errors")
        elif "css`" in text or _SHARED_START in text or "getTemplate" in text:
            changed = dress_script(text, look, found, known)
            if changed != text:
                new[number] = changed
        elif _is_style_file(text):
            css = [s for what, s in look.sheets.items() if what in text]
            found.update(what for what in look.sheets if what in text)
            if _COLOURS_FILE in text:
                css.append(look.everywhere)
                found.add("colours")
            if css:
                new[number] = "\n".join([text, *css, ""])
    for number, (text, packed) in texts.items():          # the same styles on their own, for pages not in one piece
        if number in new or "css`" not in text:
            continue
        changed = _CSS.sub(lambda c: "css`" + c.group(1) + "".join(known.get(c.group(1), ())) + "`", text)
        if changed != text:
            new[number] = changed
    if MARK not in found:
        raise ValueError("the engine's shared page colours weren't found")
    for number, text in new.items():
        data = text.encode("utf-8")
        pak.items[number] = gzip.compress(data, 9, mtime=0) if texts[number][1] else data
    missing = sorted((set(look.parts) | set(look.texts) | set(look.sheets) | {"errors", "colours"}) - found)
    out(f"pages: {len(new)} page files have DadsFam's look"
        + (f"; not found in this engine: {', '.join(missing)}" if missing else ""))
    return len(new)


def dress(engine, folder, out=print, before=None):
    """The look from folder (the layer's "pages") on the pages of an engine folder. before(pak), if given, changes the
    pack first and returns the numbers this look then leaves alone."""
    path = os.path.join(engine, PACK)
    pak = Pak.read(path)
    done = before(pak) if before else ()
    n = dress_pack(pak, Look(folder), out, done) + len(done)
    if n:
        pak.write(path)
    return n


def page_files(engine):
    return [PACK] if os.path.exists(os.path.join(engine, PACK)) else []
