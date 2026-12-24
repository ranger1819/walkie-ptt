"""Walkie PTT - offline push-to-talk between phones on the same Wi-Fi/hotspot."""
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.properties import ListProperty, StringProperty
from kivy.utils import platform

from pttcore import Core

IDLE = [0.20, 0.23, 0.28, 1]
TALK = [0.86, 0.22, 0.22, 1]
LISTEN = [0.16, 0.62, 0.38, 1]

KV = """
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp

<TalkButton@ButtonBehavior+Label>:
    bg: [0.2, 0.23, 0.28, 1]
    bold: True
    font_size: sp(26)
    halign: 'center'
    canvas.before:
        Color:
            rgba: self.bg
        Ellipse:
            pos: self.center_x - min(self.size) / 2, self.center_y - min(self.size) / 2
            size: min(self.size), min(self.size)

BoxLayout:
    orientation: 'vertical'
    padding: dp(24)
    spacing: dp(16)
    canvas.before:
        Color:
            rgba: 0.07, 0.08, 0.10, 1
        Rectangle:
            pos: self.pos
            size: self.size
    Label:
        text: 'Walkie PTT'
        font_size: sp(30)
        bold: True
        size_hint_y: None
        height: dp(56)
    Label:
        text: app.status
        font_size: sp(18)
        color: 0.75, 0.85, 1, 1
        size_hint_y: None
        height: dp(34)
    TalkButton:
        text: app.button_text
        bg: app.button_color
        on_press: app.talk(True)
        on_release: app.talk(False)
    Label:
        text: app.hint
        font_size: sp(15)
        color: 0.7, 0.7, 0.72, 1
        halign: 'center'
        valign: 'middle'
        text_size: self.width, None
        size_hint_y: None
        height: dp(110)
    TalkButton:
        text: 'Turn off'
        font_size: sp(15)
        bold: False
        color: 0.95, 0.6, 0.6, 1
        bg: [0, 0, 0, 0]
        size_hint_y: None
        height: dp(40)
        on_release: app.turn_off()
"""

HELP = ("No other phone found yet.\n"
        "1. Turn on the Wi-Fi hotspot on one phone\n"
        "2. Join that hotspot from the other phone\n"
        "3. Open this app on both phones")


class WalkieApp(App):
    status = StringProperty("Starting...")
    hint = StringProperty(HELP)
    button_text = StringProperty("HOLD\nTO TALK")
    button_color = ListProperty(IDLE)

    def build(self):
        self.title = "Walkie PTT"
        self.core = None
        self.service_error = ""
        self.started_at = None
        self.mic_ok = platform != "android"
        Window.allow_screensaver = False      # keep the screen on
        return Builder.load_string(KV)

    def on_start(self):
        if platform == "android":
            from android.permissions import Permission, request_permissions
            import androidaudio
            from pttservice import Remote
            request_permissions(
                [Permission.RECORD_AUDIO, "android.permission.POST_NOTIFICATIONS"],
                self._on_permissions)
            self._start_service()
            self.core = Remote(androidaudio.AndroidAudio())
        else:
            self.core = Core()
            try:
                self.core.start()
            except OSError as exc:
                self.status = "Network error: %s" % exc
        Clock.schedule_interval(self._refresh, 0.2)

    def _start_service(self):
        try:
            from jnius import autoclass
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            service = autoclass("org.ranger1819.walkieptt.ServiceWalkie")
            service.start(activity, "", "Walkie PTT", "Listening for messages", "")
            self.service_error = ""
        except Exception as exc:
            self.service_error = "Could not start background service: %s" % exc

    def _on_permissions(self, permissions, grants):
        from android.permissions import Permission, check_permission
        self.mic_ok = check_permission(Permission.RECORD_AUDIO)

    def talk(self, down):
        if not self.core:
            return
        if down:
            if not self.mic_ok and platform == "android":
                from android.permissions import Permission, check_permission
                self.mic_ok = check_permission(Permission.RECORD_AUDIO)
            if self.mic_ok:
                self.core.start_talking()
        else:
            self.core.stop_talking()

    def _refresh(self, _dt):
        core = self.core
        if hasattr(core, "poll"):
            core.poll()                 # also tells the service we are on screen
        n = core.peer_count()
        if core.talking:
            self.button_color, self.button_text = TALK, "TALKING"
        elif core.receiving():
            self.button_color, self.button_text = LISTEN, "RECEIVING"
        else:
            self.button_color, self.button_text = IDLE, "HOLD\nTO TALK"
        if n == 0:
            self.status = "Searching for phones..."
        elif n == 1:
            self.status = "Connected to 1 phone"
        else:
            self.status = "Connected to %d phones" % n
        error = core.error or getattr(core, "service_error", "") or self.service_error
        if not error and hasattr(core, "service_alive"):
            if core.service_alive():
                self.started_at = None
            elif self.started_at is None:
                self.started_at = time.time()
            elif time.time() - self.started_at > 6:
                error = "Background service is not responding. Close and reopen the app."
        if error:
            self.hint = error
        elif not self.mic_ok:
            self.hint = ("Microphone permission is needed to talk.\n"
                         "Allow it in Settings > Apps > Walkie PTT.")
        elif n == 0:
            self.hint = HELP
        else:
            self.hint = ("Hold the button while you speak, release to listen.\n"
                         "You can leave this app: the phone rings when a "
                         "message comes in.")

    def on_pause(self):
        if self.core:
            self.core.stop_talking()
        return True

    def turn_off(self):
        """Stop listening in the background and close the app."""
        if self.core:
            self.core.stop_talking()
        if platform == "android":
            from jnius import autoclass
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            autoclass("org.ranger1819.walkieptt.ServiceWalkie").stop(activity)
        self.stop()

    def on_resume(self):
        if platform == "android":
            self._start_service()       # in case Android stopped it

    def on_stop(self):
        # the background service keeps running on purpose
        if self.core:
            if hasattr(self.core, "close"):
                self.core.close()
            else:
                self.core.stop()


if __name__ == "__main__":
    WalkieApp().run()
