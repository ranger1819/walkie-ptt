"""Walkie PTT - offline push-to-talk between phones on the same Wi-Fi/hotspot."""
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.properties import ListProperty, NumericProperty, StringProperty
from kivy.uix.widget import Widget
from kivy.utils import platform

import crashlog
import geo
from pttcore import Core

IDLE = [0.20, 0.23, 0.28, 1]
TALK = [0.86, 0.22, 0.22, 1]
LISTEN = [0.16, 0.62, 0.38, 1]
ONLINE = [0.13, 0.55, 0.33, 1]
OFFLINE = [0.62, 0.18, 0.18, 1]

class Arrow(Widget):
    """Filled pointer. angle is degrees clockwise from straight up."""
    angle = NumericProperty(0)
    shown = NumericProperty(0)


KV = """
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp

<Arrow>:
    size_hint: None, None
    size: (dp(46), dp(46)) if self.shown else (0, dp(46))
    opacity: 1 if self.shown else 0
    canvas:
        PushMatrix
        Rotate:
            angle: -self.angle
            origin: self.center
        Color:
            rgba: 0.98, 0.80, 0.25, 1
        Triangle:
            points: [self.center_x, self.top, self.x + self.width * 0.12, self.y + self.height * 0.06, self.center_x, self.y + self.height * 0.30]
        Triangle:
            points: [self.center_x, self.top, self.right - self.width * 0.12, self.y + self.height * 0.06, self.center_x, self.y + self.height * 0.30]
        PopMatrix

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
    padding: dp(24), dp(24) + app.pad_top, dp(24), dp(24) + app.pad_bottom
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
        text: app.badge_text
        bold: True
        font_size: sp(15)
        size_hint: None, None
        size: self.texture_size[0] + dp(32), dp(30)
        pos_hint: {'center_x': 0.5}
        canvas.before:
            Color:
                rgba: app.badge_color
            RoundedRectangle:
                pos: self.pos
                size: self.size
                radius: [dp(15)]
    Label:
        text: app.status
        font_size: sp(18)
        color: 0.75, 0.85, 1, 1
        size_hint_y: None
        height: dp(28)
    BoxLayout:
        size_hint_y: None
        height: dp(48)
        spacing: dp(10)
        Arrow:
            angle: app.arrow_angle
            shown: app.arrow_shown
            pos_hint: {'center_y': 0.5}
        Label:
            text: app.distance
            font_size: sp(15)
            color: 0.95, 0.85, 0.55, 1
            halign: 'center'
            valign: 'middle'
            text_size: self.width, None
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
        "Far apart: turn on Tailscale and internet on both phones.\n"
        "Nearby with no signal: turn on the hotspot on one phone and "
        "join it from the other.")


class WalkieApp(App):
    status = StringProperty("Starting...")
    distance = StringProperty("")
    arrow_angle = NumericProperty(0)
    arrow_shown = NumericProperty(0)
    pad_top = NumericProperty(0)        # room for the status bar
    pad_bottom = NumericProperty(0)     # room for the navigation bar
    badge_text = StringProperty("OFFLINE")
    badge_color = ListProperty(OFFLINE)
    hint = StringProperty(HELP)
    button_text = StringProperty("HOLD\nTO TALK")
    button_color = ListProperty(IDLE)

    def build(self):
        self.title = "Walkie PTT"
        self.core = None
        self.service_error = ""
        self.started_at = None
        self.gps = None
        self.compass = None
        self.bearing = None             # direction to the other phone
        self.last_problem = crashlog.take()
        self.insets_done = False
        self.sent_fix_time = 0.0
        self.ticks = 0
        self.mic_ok = platform != "android"
        Window.allow_screensaver = False      # keep the screen on
        return Builder.load_string(KV)

    def on_start(self):
        if platform == "android":
            from android.permissions import Permission, request_permissions
            import androidaudio
            from pttservice import Remote
            import androidgps
            request_permissions(
                [Permission.RECORD_AUDIO,
                 "android.permission.POST_NOTIFICATIONS",
                 Permission.ACCESS_FINE_LOCATION,
                 Permission.ACCESS_COARSE_LOCATION],
                self._on_permissions)
            import androidcompass
            self.gps = androidgps.Gps()
            self.compass = androidcompass.Compass()
            self.compass.start()
            self._start_service()
            self.core = Remote(androidaudio.AndroidAudio())
        else:
            self.core = Core()
            try:
                self.core.start()
            except OSError as exc:
                self.status = "Network error: %s" % exc
        Clock.schedule_interval(self._refresh, 0.2)
        Clock.schedule_interval(self._turn_arrow, 1 / 15.0)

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

    def my_fix(self):
        return self.gps.fix if self.gps else None

    def heading(self):
        return self.compass.heading if self.compass else None

    def _turn_arrow(self, _dt):
        heading = self.heading()
        if self.bearing is None or heading is None:
            self.arrow_shown = 0
            return
        self.arrow_angle = (self.bearing - heading) % 360
        self.arrow_shown = 1

    def _update_gps(self):
        gps = self.gps
        if gps is None:
            return
        if not gps.running and self.ticks % 10 == 0:
            from android.permissions import Permission, check_permission
            if check_permission(Permission.ACCESS_FINE_LOCATION) or \
                    check_permission(Permission.ACCESS_COARSE_LOCATION):
                gps.start()
        fix = gps.fix
        if fix and fix[3] != self.sent_fix_time:
            self.sent_fix_time = fix[3]
            self.core.set_position(fix[0], fix[1], fix[2], fix[3])

    def _housekeeping(self):
        if platform == "android" and not self.insets_done and self.ticks % 3 == 0:
            import androidaudio
            insets = androidaudio.system_bar_insets(Window.height)
            if insets is not None or self.ticks > 50:
                self.insets_done = True
                if insets:
                    self.pad_top, self.pad_bottom = insets
        if self.ticks % 25 == 0:
            self.last_problem = crashlog.take() or self.last_problem

    def _refresh(self, _dt):
        core = self.core
        self.ticks += 1
        self._housekeeping()
        if hasattr(core, "poll"):
            core.poll()                 # also tells the service we are on screen
        self._update_gps()
        n = core.peer_count()
        self.badge_text = "ONLINE" if n else "OFFLINE"
        self.badge_color = ONLINE if n else OFFLINE
        info = core.info()
        how = {"internet": " over the internet", "direct": " directly"}.get(
            info.get("link", ""), "")
        self.distance = geo.describe(self.my_fix(), info)
        self.bearing = geo.arrow_bearing(self.my_fix(), info)
        if core.talking:
            self.button_color, self.button_text = TALK, "TALKING"
        elif core.receiving():
            self.button_color, self.button_text = LISTEN, "RECEIVING"
        else:
            self.button_color, self.button_text = IDLE, "HOLD\nTO TALK"
        if n == 0:
            self.status = "Searching for the other phone..."
        elif n == 1:
            self.status = "Connected to 1 phone" + how
        else:
            self.status = ("Connected to %d phones" % n) + how
        error = core.error or getattr(core, "service_error", "") or self.service_error
        if not error and hasattr(core, "service_alive"):
            if core.service_alive():
                self.started_at = None
            elif self.started_at is None:
                self.started_at = time.time()
            elif time.time() - self.started_at > 6:
                error = "Background service is not responding. Close and reopen the app."
        if not error and self.last_problem:
            error = "Last problem: " + self.last_problem
        if error:
            self.hint = error
        elif not self.mic_ok:
            self.hint = ("Microphone permission is needed to talk.\n"
                         "Allow it in Settings > Apps > Walkie PTT.")
        elif n == 0 and core.info().get("last_heard_ago") is not None:
            self.hint = ("Lost contact with the other phone.\n"
                         "It reconnects by itself once both phones are online "
                         "with Tailscale on, or back on the same hotspot.")
            if self.arrow_shown:
                self.hint += "\nThe arrow points to its last known spot."
        elif n == 0:
            self.hint = HELP
        else:
            self.hint = ("Hold the button while you speak, release to listen.\n"
                         "You can leave this app: the phone rings like a "
                         "call when a message comes in. Open the app to "
                         "hear it.")
            if self.arrow_shown:
                self.hint += "\nHold the phone flat: the arrow points to the other phone."

    def on_pause(self):
        if self.core:
            self.core.stop_talking()
        if self.gps:
            self.gps.stop()             # restarted by _refresh on return
        if self.compass:
            self.compass.stop()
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
        if self.compass:
            self.compass.start()

    def on_stop(self):
        # the background service keeps running on purpose
        if self.core:
            if hasattr(self.core, "close"):
                self.core.close()
            else:
                self.core.stop()


if __name__ == "__main__":
    crashlog.install("app")
    try:
        WalkieApp().run()
    except Exception:
        crashlog.record("app")
        raise
