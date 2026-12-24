"""Android-only: which way the top of the phone is pointing (compass)."""
import math

from jnius import PythonJavaClass, autoclass, cast, java_method

TYPE_ROTATION_VECTOR = 11
TYPE_GEOMAGNETIC_ROTATION_VECTOR = 20
SENSOR_DELAY_UI = 2


def heading_from_rotation_vector(values):
    """Degrees clockwise from north for the phone's top edge.
    Same maths as Android's getRotationMatrixFromVector + getOrientation."""
    x, y, z = values[0], values[1], values[2]
    if len(values) >= 4:
        w = values[3]
    else:
        w = math.sqrt(max(0.0, 1.0 - x * x - y * y - z * z))
    r1 = 2.0 * (x * y - z * w)
    r4 = 1.0 - 2.0 * (x * x + z * z)
    return math.degrees(math.atan2(r1, r4)) % 360.0


class _Listener(PythonJavaClass):
    __javainterfaces__ = ["android/hardware/SensorEventListener"]
    __javacontext__ = "app"

    def __init__(self, owner):
        self.owner = owner
        super().__init__()

    @java_method("(Landroid/hardware/SensorEvent;)V")
    def onSensorChanged(self, event):
        try:
            self.owner._update(heading_from_rotation_vector(list(event.values)))
        except Exception:
            pass

    @java_method("(Landroid/hardware/Sensor;I)V")
    def onAccuracyChanged(self, sensor, accuracy):
        pass


class Compass:
    """.heading is degrees clockwise from north, or None if unknown."""

    def __init__(self):
        self.heading = None
        self.running = False
        self._sin = 0.0
        self._cos = 0.0
        self._manager = None
        self._listener = None

    def _update(self, degrees):
        # smooth on the circle so 359 -> 1 does not swing the long way round
        rad = math.radians(degrees)
        if self.heading is None:
            self._sin, self._cos = math.sin(rad), math.cos(rad)
        else:
            self._sin += 0.25 * (math.sin(rad) - self._sin)
            self._cos += 0.25 * (math.cos(rad) - self._cos)
        self.heading = math.degrees(math.atan2(self._sin, self._cos)) % 360.0

    def start(self):
        if self.running:
            return True
        try:
            Context = autoclass("android.content.Context")
            activity = autoclass("org.kivy.android.PythonActivity").mActivity
            if self._manager is None:
                self._manager = cast(
                    "android.hardware.SensorManager",
                    activity.getSystemService(Context.SENSOR_SERVICE))
                self._listener = _Listener(self)
            sensor = (self._manager.getDefaultSensor(TYPE_ROTATION_VECTOR) or
                      self._manager.getDefaultSensor(TYPE_GEOMAGNETIC_ROTATION_VECTOR))
            if sensor is None:
                return False               # phone has no compass
            self.running = bool(self._manager.registerListener(
                self._listener, sensor, SENSOR_DELAY_UI))
        except Exception:
            self.running = False
        return self.running

    def stop(self):
        if self.running and self._manager is not None:
            try:
                self._manager.unregisterListener(self._listener)
            except Exception:
                pass
        self.running = False
        self.heading = None
