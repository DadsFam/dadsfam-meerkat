# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was not
# distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""A stand-in for the desktop's secret portal (org.freedesktop.portal.Secret), which a Flatpak asks for its secret. It
keeps the made-up secret in the keyring under the same name as gnome-keyring does. For run.py, kind "portal"."""
import os
import subprocess

from gi.repository import Gio, GLib

APP, SECRET = "com.microsoft.Edge", b"made-up-portal-secret-" + b"k" * 42
XML = """<node><interface name="org.freedesktop.portal.Secret"><method name="RetrieveSecret"><arg type="h" direction="in"/>
<arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method><property name="version" type="u" access="read"/></interface></node>"""


def call(bus, sender, path, face, name, args, answer):
    fd = answer.get_message().get_unix_fd_list().get(args.get_child_value(0).get_handle())
    handle = f"/org/freedesktop/portal/desktop/request/{sender[1:].replace('.', '_')}/{args.unpack()[1].get('handle_token', 't')}"
    answer.return_value(GLib.Variant("(o)", (handle,)))
    os.write(fd, SECRET)
    os.close(fd)
    bus.emit_signal(sender, handle, "org.freedesktop.portal.Request", "Response", GLib.Variant("(ua{sv})", (0, {})))


subprocess.run(["secret-tool", "store", "--label", f"Application key for {APP}", "app_id", APP], input=SECRET, check=True)
face = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
Gio.bus_own_name(Gio.BusType.SESSION, "org.freedesktop.portal.Desktop", Gio.BusNameOwnerFlags.NONE,
                 lambda bus, name: bus.register_object("/org/freedesktop/portal/desktop", face, call, lambda *a: GLib.Variant("u", 1), None), None, None)
GLib.MainLoop().run()
