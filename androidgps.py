"""Android-only: GPS position updates (works without internet)."""
import time

from jnius import PythonJavaClass, autoclass, cast, java_method


class _Listener(PythonJavaClass):
    __javainterfaces__ = ["android/location/LocationListener"]
    __javacontext__ = "app"

    def __init__(self, owner):
        self.owner = owner
        super().__init__()

    @java_method("(Landroid/location/Location;)V")
    def onLocationChanged(self, location):
        if location is not None:
            self.owner._fix(location.getLatitude(), location.getLongitude(),
                            location.getAccuracy())

    @java_method("(Ljava/util/List;)V", name="onLocationChanged")
    def onLocationsChanged(self, locations):       # Android 12+ batches
        try:
            n = locations.size()
            if n:
                loc = cast("android.location.Location", locations.get(n - 1))
                self.onLocationChanged(loc)
        except Exception:
            pass

    @java_method("(Ljava/lang/String;)V")
    def onProviderEnabled(self, provider):
        pass

    @java_method("(Ljava/lang/String;)V")
    def onProviderDisabled(self, provider):
        pass

    @java_method("(Ljava/lang/String;ILandroid/os/Bundle;)V")
    def onStatusChanged(self, provider, status, extras):
        pass

    @java_method("(I)V")
    def onFlushComplete(self, request_code):
        pass


class Gps:
    """Keeps the newest position in .fix = (lat, lon, accuracy_m, time)."""

    def __init__(self):
        self.fix = None
        self.running = False
        self._manager = None
        self._listener = None

    def _fix(self, lat, lon, acc):
        now = time.time()
        old = self.fix
        # keep a good fix from being replaced by a much rougher one
        if old is None or now - old[3] > 10 or acc <= old[2] * 1.5:
            self.fix = (float(lat), float(lon), float(acc), now)

    def start(self):
        if self.running:
            return True
        try:
            Context = autoclass("android.content.Context")
            Looper = autoclass("android.os.Looper")
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            if self._manager is None:
                self._manager = cast(
                    "android.location.LocationManager",
                    activity.getSystemService(Context.LOCATION_SERVICE))
                self._listener = _Listener(self)
            started = False
            for provider in self._manager.getProviders(False).toArray():
                try:
                    self._manager.requestLocationUpdates(
                        str(provider), 2000, 0.0, self._listener,
                        Looper.getMainLooper())
                    started = True
                except Exception:
                    pass
            self.running = started
        except Exception:
            self.running = False
        return self.running

    def stop(self):
        if self.running and self._manager is not None:
            try:
                self._manager.removeUpdates(self._listener)
            except Exception:
                pass
        self.running = False
