"""Where Roblox's camera is, from the car's motion alone: a copy of Roblox's own vehicle camera.

Lumber Tycoon 2 has no camera scripts of its own, and its cars are driven from a VehicleSeat, so the player sees
Roblox's standard VehicleCamera (PlayerModule/CameraModule/VehicleCamera, shipped with the Roblox app):

- heading: follows the car's own heading through a stiff spring (2.5 Hz). An angle the player drags in is pulled back
  behind the car within a couple of seconds once it drives faster than 16 studs/s;
- pitch: 18 degrees below the car's own pitch, which it follows through a slow spring (0.5 Hz);
- focus: the centre of the car's bounding sphere, raised by a third of its radius;
- distance: 3 x the car's radius when you get in, then the scroll-wheel zoom; anything between the focus and the camera
  pulls it in (Poppercam).

The car's heading comes from its positions (the debug stats): the direction it moves in, turned round while it
reverses. A car doesn't turn round on the spot, so when it pulls away (or its direction of travel flips) it is
going forward if that keeps it facing the way it last faced, else reversing; a brief jump in direction while it keeps
moving is a bad reading. The only thing the picture can't tell us
cheaply is the zoom, so it's a setting. No image analysis: nothing to mis-match.
"""
import math

import numpy as np

from .camera import R_from_yaw_pitch

PITCH_BASE = math.radians(18)        # VehicleCameraConfig.pitchBaseAngle
PITCH_HZ = 0.5                       # VehicleCameraConfig.pitchStiffness
# starter trucks (UtilityTruck / UtilityTruck2, radius 10.6-11.5 studs): bounding-sphere centre relative to the
# driver's seat (x right, y up, z back), measured in the place; the reported position is the character's root,
# about 2 studs above the seat.
CAR_RADIUS = 11.0
FOCUS_OFFSET = np.array([1.8, 0.3 + CAR_RADIUS * 0.33 - 2.0, 3.5])
ZOOMS = {"close": 14.0, "normal": 20.0, "far": 3 * CAR_RADIUS}
JUMP_ANGLE = math.radians(100)       # direction change between readings while moving that we don't believe...
JUMP_HOLD = 0.3                      # ...until it has lasted this long (s)
REVERSE_KEY_GRACE = 1.0              # s: "reversing" with no S / down key held for this long is wrong (on foot, a spin)
REVERSE_MAX = 4.0                    # s: without key info, the longest we believe a reverse
MIN_SPEED = 3.0                      # studs/s: slower than this, the heading is held
STOP_SPEED = 1.5                     # studs/s: slower than this counts as stopped (may change forward / reverse)
WINDOW = 0.25                        # s of positions the travel direction is measured over


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _spring(dt, f, g, p, v):
    """Roblox's critically damped angular spring step (VehicleCameraCore.stepSpringAxis), f in rad/s."""
    off = _wrap(p - g)
    decay = math.exp(-f * dt)
    return _wrap((off * (1 + f * dt) + v * dt) * decay + g), (v * (1 - f * dt) - off * (f * f * dt)) * decay


class VehicleCam:
    def __init__(self, zoom=ZOOMS["normal"], cast=None):
        self.zoom = zoom
        self.cast = cast                     # cast(origin, dirs (N,3), max_d) -> distances (inf = clear), or None
        self.reset()

    def reset(self):
        self.hist = []                       # (t, position)
        self.yaw = None                      # the car's heading (yaw convention: forward = (-sin, -cos))
        self.yaw_rate = 0.0
        self.car_pitch = 0.0
        self.pitch_p, self.pitch_v = 0.0, 0.0
        self.reversing = False
        self.stopped = True
        self.t_jump = None                   # since when the direction has disagreed with the heading by a jump
        self.t_brake = -1e9                  # last time S / down was held
        self.t_rev = None                    # since when reversing
        self.t = None
        self.speed = 0.0

    @property
    def ready(self):
        return self.yaw is not None

    def update(self, fix, t, thr=None):
        """thr: throttle key (-1 S/down .. 1 W/up) if known."""
        fix = np.asarray(fix, float)
        self.hist.append((t, fix))
        while len(self.hist) > 2 and t - self.hist[0][0] > 1.0:
            self.hist.pop(0)
        if thr is not None and thr < -0.1:
            self.t_brake = t
        old = [(tt, p) for tt, p in self.hist if t - tt >= WINDOW]
        dt = 0.0 if self.t is None else max(0.0, min(t - self.t, 0.5))
        self.t = t
        if not old:
            return
        t0, p0 = old[-1]
        v = (fix - p0) / max(t - t0, 1e-3)
        sp = float(math.hypot(v[0], v[2]))
        self.speed = sp
        if sp < STOP_SPEED:
            self.stopped = True
        if sp >= MIN_SPEED:
            move = math.atan2(-v[0], -v[2])
            if self.stopped:                                 # pulling away: forward or reverse?
                self.reversing = self._reverse_from(move, thr)
                self.stopped = False
            if self.reversing:
                if self.t_rev is None:
                    self.t_rev = t
                no_key = thr is not None and t - self.t_brake > REVERSE_KEY_GRACE
                if no_key or (thr is None and t - self.t_rev > REVERSE_MAX):
                    self.reversing = False                   # it was facing the way it moves after all
                    self.yaw = None
            if not self.reversing:
                self.t_rev = None
            new = _wrap(move + math.pi) if self.reversing else move
            if self.yaw is not None and abs(_wrap(new - self.yaw)) > JUMP_ANGLE:
                # a bad reading keeps the heading; a jump that lasts is real: a change between forward and reverse
                # too quick to see the car stop (or the car turned round while we weren't looking)
                if self.t_jump is None:
                    self.t_jump = t
                if t - self.t_jump < JUMP_HOLD:
                    return
                self.reversing = self._reverse_from(move, thr)
                new = _wrap(move + math.pi) if self.reversing else move
                self.yaw = None                              # no turn rate from the jump
            self.t_jump = None
            slope = math.atan2(v[1], sp) * (-1 if self.reversing else 1)
            if self.yaw is not None and dt > 0:
                rate = _wrap(new - self.yaw) / dt
                # Dampen yaw jitter at low speed (idle bob / small read noise).
                blend = 0.25 if sp < 8.0 else 0.45
                target = _wrap(self.yaw + _wrap(new - self.yaw) * blend)
                rate2 = _wrap(target - self.yaw) / dt
                self.yaw_rate = 0.7 * self.yaw_rate + 0.3 * rate2
                self.yaw = target
            else:
                self.yaw = new
            self.car_pitch = 0.8 * self.car_pitch + 0.2 * slope
        else:
            self.yaw_rate *= 0.35
            if abs(self.yaw_rate) < 0.01:
                self.yaw_rate = 0.0
            # settle pitch when stopped to avoid idle bob
            self.pitch_p = 0.92 * self.pitch_p + 0.08 * self.car_pitch
            self.pitch_v *= 0.4
        if dt > 0:
            self.pitch_p, self.pitch_v = _spring(dt, 2 * math.pi * PITCH_HZ, self.car_pitch, self.pitch_p, self.pitch_v)

    def _reverse_from(self, move, thr):
        """Moving along `move`: reversing? A car doesn't turn round on the spot, so whichever keeps it facing the way
        it last faced. The throttle key only decides when there's no heading yet."""
        if self.yaw is not None:
            return abs(_wrap(move - self.yaw)) > math.pi / 2
        return thr is not None and thr < -0.1

    def pose(self, fix):
        """(yaw, pitch, camera position) for the car at `fix` (the newest position)."""
        yaw = self.yaw
        pitch = self.pitch_p - PITCH_BASE
        focus = np.asarray(fix, float) + R_from_yaw_pitch(yaw, 0.0) @ FOCUS_OFFSET
        R = R_from_yaw_pitch(yaw, pitch)
        back = R[:, 2]
        d = self.zoom
        if self.cast is not None:
            hit = float(self.cast(focus, back[None], max_d=d + 2.0)[0])
            if math.isfinite(hit):
                d = max(1.0, min(d, hit - 0.8))
        return yaw, pitch, focus + back * d


# ---------------------------------------------------------------------- on foot
# On foot Roblox uses its standard (Classic) camera, not the vehicle one: it stays where the player put it, and W A S D
# move the character relative to it (W away from the camera, A to its left...); the left / right arrow keys turn it.
# So the camera's heading is the direction of travel minus the direction of the keys held, not the direction of travel.
FOOT_PITCH = math.radians(20)        # looking down at the character (the player can change it: not visible to us)
FOOT_FOCUS = np.array([0.0, 1.5, 0.0])   # the camera looks at the head, 1.5 studs above the root
FOOT_TURN = math.radians(120)        # rad/s the left / right arrow keys turn the camera
MOUSE_TURN = math.radians(0.36)      # rad per point of right-button drag at Camera Sensitivity 1 (measured in the
                                     # game: 180 points turned it 64.8 degrees, whatever the drag speed)...
MOUSE_TILT = 0.77                    # ...and up / down a little slower; times the sensitivity (FootCam.gain)
PITCH_RANGE = (math.radians(0), math.radians(75))     # looking down at the character, as far as we follow it
KEYS_STEADY = WINDOW + 0.08          # s the keys must stay the same before the travel direction tells the camera heading
WALK_SPEED = 16.0                    # studs/s: a character reaches it at once, a car takes a while
CAR_SPEED = 21.0                     # studs/s across the ground: faster than anyone walks -> in a car
PULL_AWAY = 0.6                      # s from setting off to walking speed that only a character manages


def _keys_dir(keys):
    """Movement keys as (forward, right) in {-1, 0, 1}, or None if they aren't cleanly held / released this frame."""
    out = []
    for v in (keys.get("thr", 0.0), keys.get("strafe", 0.0)):
        r = round(v)
        if abs(v - r) > 0.15:
            return None
        out.append(int(r))
    return tuple(out)


class FootCam:
    """Roblox's Classic camera following a character on foot: heading from the travel direction and the keys."""

    def __init__(self, zoom=ZOOMS["normal"], cast=None):
        self.zoom = zoom
        self.cast = cast
        self.reset()

    def reset(self):
        self.hist = []
        self.yaw = None
        self.yaw_rate = 0.0
        self.t = None
        self.keys = None                     # (forward, right) held now
        self.t_keys = None                   # since when
        self.pitch = FOOT_PITCH              # looking down this much
        self.gain = getattr(self, "gain", 1.0)   # Roblox's Camera Sensitivity setting (the player enters it)

    @property
    def ready(self):
        return self.yaw is not None

    def update(self, fix, t, keys=None):
        fix = np.asarray(fix, float)
        self.hist.append((t, fix))
        while len(self.hist) > 2 and t - self.hist[0][0] > 1.0:
            self.hist.pop(0)
        dt = 0.0 if self.t is None else max(0.0, min(t - self.t, 0.5))
        self.t = t
        prev = self.yaw
        if keys is not None and self.yaw is not None and dt > 0:
            turn = keys.get("turn", 0.0) * FOOT_TURN * dt
            mx = keys.get("mdx", 0.0) * MOUSE_TURN
            my = keys.get("mdy", 0.0) * MOUSE_TURN * MOUSE_TILT
            # right arrow / dragging right turn the camera right (yaw down); dragging down tilts it down
            self.yaw = _wrap(self.yaw - turn - self.gain * mx)
            self.pitch = min(max(self.pitch + self.gain * my, PITCH_RANGE[0]), PITCH_RANGE[1])
        kd = _keys_dir(keys) if keys is not None else None
        if kd != self.keys:
            self.keys, self.t_keys = kd, t
        old = [(tt, p) for tt, p in self.hist if t - tt >= WINDOW]
        if old:
            t0, p0 = old[-1]
            v = (fix - p0) / max(t - t0, 1e-3)
            if math.hypot(v[0], v[2]) >= MIN_SPEED:
                move = math.atan2(-v[0], -v[2])
                if keys is None:
                    new = move                       # no key information: assume walking forward
                elif kd is not None and kd != (0, 0) and t - self.t_keys >= KEYS_STEADY:
                    new = _wrap(move + math.atan2(kd[1], kd[0]))
                else:
                    new = None                       # keys changing (or released: coasting): travel says nothing
                if new is not None:
                    if self.yaw is None or abs(_wrap(new - self.yaw)) > math.radians(60):
                        self.yaw = new               # first estimate, or the camera was dragged round: take it
                    else:
                        self.yaw = _wrap(self.yaw + 0.5 * _wrap(new - self.yaw))
        if prev is not None and self.yaw is not None and dt > 0:
            self.yaw_rate = 0.6 * self.yaw_rate + 0.4 * _wrap(self.yaw - prev) / dt
        else:
            self.yaw_rate = 0.0

    def pose(self, fix):
        focus = np.asarray(fix, float) + FOOT_FOCUS
        pitch = -self.pitch
        R = R_from_yaw_pitch(self.yaw, pitch)
        back = R[:, 2]
        d = self.zoom
        if self.cast is not None:
            hit = float(self.cast(focus, back[None], max_d=d + 2.0)[0])
            if math.isfinite(hit):
                d = max(1.0, min(d, hit - 0.8))
        return self.yaw, pitch, focus + back * d


class Camera:
    """Which camera the player sees, on foot (FootCam) or driving (VehicleCam), told apart by speed: a character is
    at walking speed almost at once after setting off (and can walk sideways), a car goes faster than anyone walks.
    Both are kept up to date; the vehicle one also gives the car's heading for the autopilot."""

    def __init__(self, zoom=ZOOMS["normal"], cast=None):
        self.car = VehicleCam(zoom, cast)
        self.foot = FootCam(zoom, cast)
        self.reset()

    def reset(self):
        self.car.reset()
        self.foot.reset()
        self.mode = "foot"                   # players spawn on foot
        self.hist = []
        self.t_go = None                     # when it set off (from standing)
        self.t = None

    @property
    def zoom(self):
        return self.car.zoom

    @zoom.setter
    def zoom(self, z):
        self.car.zoom = self.foot.zoom = z

    @property
    def cam(self):
        return self.foot if self.mode == "foot" else self.car

    # the active camera's state, as the engine reads it
    ready = property(lambda self: self.cam.ready)
    yaw = property(lambda self: self.cam.yaw)
    yaw_rate = property(lambda self: self.cam.yaw_rate)
    reversing = property(lambda self: self.mode == "car" and self.car.reversing)
    pitch_p = property(lambda self: self.car.pitch_p if self.mode == "car" else 0.0)

    def update(self, fix, t, keys=None):
        thr = None if not keys else keys.get("thr")
        self.car.update(fix, t, thr=thr)
        self.foot.update(fix, t, keys=keys or None)
        self._mode(np.asarray(fix, float), t, keys)

    def _mode(self, fix, t, keys):
        self.hist.append((t, fix))
        while len(self.hist) > 2 and t - self.hist[0][0] > 1.0:
            self.hist.pop(0)
        old = [(tt, p) for tt, p in self.hist if t - tt >= WINDOW]
        if not old:
            return
        t0, p0 = old[-1]
        v = (fix - p0) / max(t - t0, 1e-3)
        sp = float(math.hypot(v[0], v[2]))
        if sp < STOP_SPEED:
            self.t_go = None
            return
        if sp > CAR_SPEED and v[1] > -20:                   # (falling off a cliff on foot can't do this sideways)
            self.mode = "car"
            return
        if self.t_go is None:
            self.t_go = t
            # set off with only A / D held: a car doesn't move sideways
            kd = _keys_dir(keys) if keys else None
            if kd is not None and kd[0] == 0 and kd[1] != 0 and abs(keys.get("steer", 0.0)) > 0.5:
                self.mode = "foot"
        if t - self.t_go <= PULL_AWAY + WINDOW and sp >= 0.75 * WALK_SPEED:
            self.mode = "foot"
        # (a car pulling away slowly keeps the mode it had until it passes CAR_SPEED; not "slow -> car": walking
        # into a wall or up a slope is slow too)

    def pose(self, fix):
        return self.cam.pose(fix)
