"""Walkie PTT - offline push-to-talk between phones on the same Wi-Fi/hotspot."""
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
        height: dp(120)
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
        self.mic_ok = platform != "android"
        Window.allow_screensaver = False      # keep the screen on
        return Builder.load_string(KV)

    def on_start(self):
        audio = None
        addrs = None
        if platform == "android":
            from android.permissions import Permission, request_permissions
            import androidaudio
            request_permissions([Permission.RECORD_AUDIO], self._on_permissions)
            androidaudio.acquire_wifi_lock()
            audio = androidaudio.AndroidAudio()
            addrs = androidaudio.broadcast_addrs
        self.core = Core(audio=audio, broadcast_addrs=addrs)
        try:
            self.core.start()
        except OSError as exc:
            self.status = "Network error: %s" % exc
        Clock.schedule_interval(self._refresh, 0.2)

    def _on_permissions(self, permissions, grants):
        self.mic_ok = bool(grants) and all(grants)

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
        if core.error:
            self.hint = core.error
        elif not self.mic_ok:
            self.hint = ("Microphone permission is needed to talk.\n"
                         "Allow it in Settings > Apps > Walkie PTT.")
        elif n == 0:
            self.hint = HELP
        else:
            self.hint = "Hold the button while you speak, release to listen."

    def on_pause(self):
        if self.core:
            self.core.stop_talking()
        return True

    def on_stop(self):
        if self.core:
            self.core.stop()
        if platform == "android":
            import androidaudio
            androidaudio.release_wifi_lock()


if __name__ == "__main__":
    WalkieApp().run()
