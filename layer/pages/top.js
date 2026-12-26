/* This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
 * distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* app/dadsfam_meerkat/top.py puts this at the end of the script of the engine's toolbar page: the only code DadsFam puts
 * into a page of the engine. Where the engine's parts aren't as they were, it does nothing.
 *
 * 1. The menu button opens DadsFam's main menu. It asks the engine for one thing, what a click on the menu extension's
 *    own button asks for. Where that extension isn't there (private windows, or switched off), and with a right click or
 *    Shift, the engine's own menu opens as before.
 * 2. The Shield's button has its number beside the shield. The engine paints an extension's number into its small picture,
 *    and in this bar it covered the shield. So on this bar the Shield says it only in its button's words
 *    (background.js), and the number is made from them here; top.css draws it.
 * 3. The address stays selected. Ctrl+L selects the whole address, so that typing replaces it. When a page came in at
 *    that moment, engine 159 put its address there without selecting it again, and what was typed ended up in front of
 *    it (3 times in 14; its old bar selects it again). And F6 or Tab into the address bar selects it, as in the old bar. */
{
  const MENU = "@MENU_ID@", SHIELD = "@MEERKAT_ID@";
  const SAYS = [                                // the words of the Shield's button: its number, and its colour
    [/^Shield: (\d+) things? stopped/, "on"],
    [/^Shield: a dangerous page was stopped/, "alert", "1"],
    [/^Shield: this page was stopped/, "on", "1"],
    [/^Shield: blocking is off/, "off", "off"],
    [/^Shield: uBlock Origin isn't on/, "down", "!"],
  ];
  const item = customElements.get("webui-toolbar-extension")?.prototype;
  const button = customElements.get("app-menu-button")?.prototype;
  if (typeof item?.updated === "function" && typeof button?.handleMenuClick_ === "function") {
    const itemUpdated = item.updated, buttonUpdated = button.updated, own = button.handleMenuClick_;
    item.updated = function (changed) {
      itemUpdated.call(this, changed);
      const id = this.state?.id;               // the extension's ID; from Chromium 159 on, something that has it
      const whose = id?.extensionId ?? id, ours = whose === MENU;
      this.toggleAttribute("dadsfam-menu", ours);
      this.inert = ours;
      let number = "", colour = "";
      if (whose === SHIELD) for (const [words, state, fixed] of SAYS) {
        const m = words.exec(this.state.tooltip || this.state.accessibleName || "");
        if (m) { number = fixed ?? (m[1].length > 3 ? "999+" : m[1]); colour = state; break; }
      }
      for (const [name, value] of [["dadsfam-number", number], ["dadsfam-colour", colour]])
        if (value) this.setAttribute(name, value); else this.removeAttribute(name);
    };
    button.updated = function (changed) {
      buttonUpdated.call(this, changed);
      if (this.dadsfamMenu_) return;
      this.dadsfamMenu_ = true;
      this.addEventListener("contextmenu", e => { e.preventDefault(); own.call(this, e); });
    };
    button.handleMenuClick_ = function (e) {
      const ours = this.getRootNode().querySelector?.("webui-toolbar-extensions")?.shadowRoot
        ?.querySelector("webui-toolbar-extension[dadsfam-menu]");
      if (!ours || e.shiftKey) return own.call(this, e);
      const shown = ours.highlightTracker;      // the press that just closed the menu doesn't open it again
      if (e.type === "pointerdown" && shown && (shown.highlighted || performance.now() - shown.lastUnhighlightedTime < 100)) return;
      this.browserProxy_.toolbarUIHandler.executeExtensionAction(ours.state.id);
    };
  }

  const box = customElements.get("readonly-omnibox")?.prototype;
  if (["updated", "onInputFocus", "isAllSelected", "selectAllBackwards"].every(n => typeof box?.[n] === "function")) {
    const boxUpdated = box.updated, boxFocus = box.onInputFocus;
    const untouched = b => !b.isComposing && !b.omniboxViewState?.userInputInProgress && !b.omniboxViewState?.hasTemporaryText;
    box.updated = function (changed) {
      const all = changed.has("omniboxViewState") && untouched(this) && this.shadowRoot.activeElement === this.$.textInput
        && this.isAllSelected();
      boxUpdated.call(this, changed);
      if (all && !this.isAllSelected()) this.selectAllBackwards();
    };
    box.onInputFocus = function () {
      boxFocus.call(this);
      const input = this.$.textInput.inputElement;
      if (!this.isHandlingFocusRequest_ && !this.mouseButtonDown_ && !this.activeTouchIds_?.size && untouched(this)
        && input?.selectionStart === input?.selectionEnd) this.selectAllBackwards();
    };
  }
}
