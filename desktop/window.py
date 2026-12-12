#!/usr/bin/python3
import sys
import subprocess
from urllib.request import urlopen
from urllib.error import URLError
from time import monotonic, sleep
from urllib.parse import urlsplit

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gtk, WebKit2

STUDIO = "http://127.0.0.1:8034/"


class StudioApp(Gtk.Application):
    def do_activate(self):
        window = self.get_active_window()
        if window:
            window.present()
            return

        window = Gtk.ApplicationWindow(application=self, title="Jcheng")
        window.set_icon_name("jcheng")
        window.set_default_size(1280, 850)
        view = WebKit2.WebView()
        view.connect("decide-policy", self.navigation_policy)
        view.connect("load-failed", self.load_failed)
        window.add(view)
        view.load_uri(STUDIO)
        window.show_all()

    def navigation_policy(self, view, decision, kind):
        if kind != WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            return False
        uri = decision.get_navigation_action().get_request().get_uri()
        address = urlsplit(uri)
        if address.scheme == "http" and address.netloc == "127.0.0.1:8034":
            return False
        if address.scheme in {"http", "https"}:
            Gtk.show_uri_on_window(self.get_active_window(), uri, 0)
        decision.ignore()
        return True

    def load_failed(self, view, event, uri, error):
        dialog = Gtk.MessageDialog(
            transient_for=self.get_active_window(),
            modal=True,
            message_type=Gtk.MessageType.ERROR,
            text="Studio 本机服务暂时不可用",
        )
        dialog.format_secondary_text("可以重试连接 Studio 本机服务。")
        dialog.add_buttons("关闭", Gtk.ResponseType.CLOSE, "重试", Gtk.ResponseType.OK)
        response = dialog.run()
        dialog.destroy()
        if response == Gtk.ResponseType.OK:
            view.load_uri(STUDIO)
        else:
            self.quit()
        return True


if __name__ == "__main__":
    subprocess.run(["systemctl", "--user", "start", "dex-piper-studio-workspace.service"], check=False)
    deadline = monotonic() + 8
    while monotonic() < deadline:
        try:
            with urlopen(STUDIO, timeout=0.5):
                break
        except (OSError, URLError):
            sleep(0.2)
    Gtk.Window.set_default_icon_name("jcheng")
    sys.exit(StudioApp(application_id="com.jcheng.Desktop").run(sys.argv))
