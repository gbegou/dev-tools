"""Fake 6-DOF reentry of a spinning cone, to exercise the trajectory views.

Nothing here is a model to trust: flat Earth, constant gravity, exponential atmosphere
switched on at one altitude, constant aerodynamic coefficients. Above that altitude the motion
is torque-free (Poinsot), below it the static moment and the damping act.

Frames: inertial x downrange, y right, z down (altitude is -z). Body x forward, y right,
z down, origin at the centre of gravity. The quaternion (w, x, y, z) takes body components
to inertial ones.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

type Vector = NDArray[np.float64]


@dataclass(frozen=True)
class Body:
    mass: float = 100.0  # kg
    length: float = 1.5  # m, reference length
    radius: float = 0.25  # m
    axial_inertia: float = 1.875  # kg m2
    transverse_inertia: float = 9.375  # kg m2, about the centre of gravity
    c_a: float = 0.15
    c_n_alpha: float = 2.0  # C_N' = c_n_alpha sin(alpha_T)
    static_margin: float = 0.08  # (x_cp - x_cg) / length, positive aft
    c_m_q: float = -2.0
    c_l_p: float = -0.01

    @property
    def area(self) -> float:
        return float(np.pi * self.radius**2)

    @property
    def inertia(self) -> Vector:
        return np.array([self.axial_inertia, self.transverse_inertia, self.transverse_inertia])


@dataclass(frozen=True)
class Atmosphere:
    z_aero: float = 120e3  # m, no aerodynamics above
    density_0: float = 1.225  # kg/m3
    scale_height: float = 7.2e3  # m
    gravity: float = 9.81  # m/s2

    def density(self, altitude: float) -> float:
        if altitude > self.z_aero:
            return 0.0
        return self.density_0 * float(np.exp(-altitude / self.scale_height))


@dataclass(frozen=True)
class Entry:
    altitude: float = 200e3  # m
    speed: float = 6000.0  # m/s
    flight_path_angle: float = np.radians(30.0)  # below the horizontal
    incidence: float = np.radians(4.0)  # nose above the velocity
    spin: float = 2.0  # rad/s
    transverse_rate: float = 0.1  # rad/s, about body y


@dataclass(frozen=True)
class Trajectory:
    time: Vector  # (n,)
    position: Vector  # (n, 3) inertial
    velocity: Vector  # (n, 3) inertial
    quaternion: Vector  # (n, 4) body to inertial
    rate: Vector  # (n, 3) body

    def save(self, path: Path) -> None:
        np.savez(
            path,
            time=self.time,
            position=self.position,
            velocity=self.velocity,
            quaternion=self.quaternion,
            rate=self.rate,
        )

    @staticmethod
    def load(path: Path) -> "Trajectory":
        with np.load(path) as f:
            return Trajectory(f["time"], f["position"], f["velocity"], f["quaternion"], f["rate"])


def rotation_matrix(q: Vector) -> Vector:
    """Matrix taking body components to inertial ones."""
    w, x, y, z = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)],
            [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)],
            [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)],
        ]
    )


def _quaternion_rate(q: Vector, rate: Vector) -> Vector:
    w, v = q[0], q[1:]
    return 0.5 * np.concatenate([[-v @ rate], w * rate + np.cross(v, rate)])


def flight_angles(velocity_body: Vector) -> tuple[float, float]:
    """Total incidence and roll angle of the wind, from the air-relative velocity in body
    axes. The roll angle is 0 when the incidence is 0."""
    u, v, w = velocity_body
    cross = float(np.hypot(v, w))
    return float(np.arctan2(cross, u)), float(np.arctan2(v, w)) if cross > 0.0 else 0.0


def _aerodynamics(body: Body, density: float, velocity_body: Vector, rate: Vector) -> tuple[Vector, Vector]:
    """Force and moment about the centre of gravity, in body axes."""
    speed = float(np.linalg.norm(velocity_body))
    if density == 0.0 or speed == 0.0:
        return np.zeros(3), np.zeros(3)
    pressure = 0.5 * density * speed**2
    cross = float(np.hypot(velocity_body[1], velocity_body[2]))
    # (sin phi, cos phi): the windward meridian's direction in the body's (y, z)
    sin_phi, cos_phi = (velocity_body[1] / cross, velocity_body[2] / cross) if cross > 0.0 else (0.0, 0.0)
    c_n = body.c_n_alpha * cross / speed
    c_m = -c_n * body.static_margin
    reduced = rate * body.length / (2.0 * speed)
    reduced_spin = rate[0] * 2.0 * body.radius / (2.0 * speed)
    force = pressure * body.area * np.array([-body.c_a, -c_n * sin_phi, -c_n * cos_phi])
    moment = (
        pressure
        * body.area
        * body.length
        * np.array(
            [
                body.c_l_p * reduced_spin,
                c_m * cos_phi + body.c_m_q * reduced[1],
                -c_m * sin_phi + body.c_m_q * reduced[2],
            ]
        )
    )
    return force, moment


def _derivative(body: Body, atmosphere: Atmosphere, state: Vector) -> Vector:
    position, velocity, q, rate = state[0:3], state[3:6], state[6:10], state[10:13]
    matrix = rotation_matrix(q)
    force, moment = _aerodynamics(body, atmosphere.density(-position[2]), matrix.T @ velocity, rate)
    acceleration = matrix @ force / body.mass + np.array([0.0, 0.0, atmosphere.gravity])
    inertia = body.inertia
    rate_dot = (moment - np.cross(rate, inertia * rate)) / inertia
    return np.concatenate([velocity, acceleration, _quaternion_rate(q, rate), rate_dot])


def initial_state(entry: Entry) -> Vector:
    gamma = entry.flight_path_angle
    velocity = entry.speed * np.array([np.cos(gamma), 0.0, np.sin(gamma)])
    pitch = -gamma + entry.incidence  # rotation about inertial y, nose up positive
    q = np.array([np.cos(pitch / 2), 0.0, np.sin(pitch / 2), 0.0])
    rate = np.array([entry.spin, entry.transverse_rate, 0.0])
    return np.concatenate([[0.0, 0.0, -entry.altitude], velocity, q, rate])


def integrate(
    body: Body,
    atmosphere: Atmosphere,
    entry: Entry,
    *,
    end_altitude: float = 30e3,
    end_time: float = np.inf,
    step: float = 2e-3,
    output_every: int = 10,
) -> Trajectory:
    """Fourth-order Runge-Kutta with a fixed step, down to an altitude or a time."""
    state = initial_state(entry)
    time = 0.0
    times: list[float] = []
    states: list[Vector] = []
    i = 0
    while -state[2] > end_altitude and time <= end_time:
        if i % output_every == 0:
            times.append(time)
            states.append(state)
        k1 = _derivative(body, atmosphere, state)
        k2 = _derivative(body, atmosphere, state + 0.5 * step * k1)
        k3 = _derivative(body, atmosphere, state + 0.5 * step * k2)
        k4 = _derivative(body, atmosphere, state + step * k3)
        state = state + step / 6.0 * (k1 + 2 * k2 + 2 * k3 + k4)
        state[6:10] /= np.linalg.norm(state[6:10])
        time += step
        i += 1
    s = np.array(states)
    return Trajectory(np.array(times), s[:, 0:3], s[:, 3:6], s[:, 6:10], s[:, 10:13])


if __name__ == "__main__":
    out = Path(__file__).parent / "out"
    out.mkdir(exist_ok=True)
    trajectory = integrate(Body(), Atmosphere(), Entry())
    trajectory.save(out / "fake_trajectory.npz")
    print(f"{len(trajectory.time)} samples, {trajectory.time[-1]:.1f} s -> {out / 'fake_trajectory.npz'}")
