"""Animation of a 6-DOF trajectory: the body's attitude, its nose trace and time strips.

Views:
- the body in inertial axes (drawn with z up), with its axis, the angular momentum, the
  rotation vector and the air-relative velocity, and the trail of its nose;
- the whole trajectory in Earth axes (downrange, crossrange, altitude), with the body's
  position and the direction of its axis;
- the nose trace in the plane normal to the velocity, in a frame that does not roll: a circle
  while no torque acts (Poinsot), then a rosette that tightens;
- strips: altitude, total incidence, spin rate against pitch frequency.

Usage: python animate_trajectory.py [trajectory.npz] [cone.cgns] [output.mp4 or .png]
A .png output draws one frame (the middle of the torque-free phase).
"""

import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FFMpegWriter, FuncAnimation
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

from cone_cgns import PolygonMesh, cone_mesh, read_cgns, write_cgns
from fake_trajectory import (
    Atmosphere,
    Body,
    Entry,
    Trajectory,
    Vector,
    flight_angles,
    integrate,
    rotation_matrix,
)

# inertial axes have z down; the 3D view has z up: half a turn about x
DISPLAY = np.diag([1.0, -1.0, -1.0])
COLORS = {"axis": "black", "momentum": "tab:red", "rate": "tab:blue", "velocity": "tab:green"}


class Derived:
    """Quantities of the views, for every sample of a trajectory."""

    def __init__(self, trajectory: Trajectory, body: Body, atmosphere: Atmosphere) -> None:
        n = len(trajectory.time)
        self.matrix = np.array([rotation_matrix(q) for q in trajectory.quaternion])
        self.altitude = -trajectory.position[:, 2]
        speed = np.linalg.norm(trajectory.velocity, axis=1)
        self.velocity_dir = trajectory.velocity / speed[:, None]
        self.axis = self.matrix[:, :, 0]
        momentum = np.einsum("nij,nj->ni", self.matrix, body.inertia * trajectory.rate)
        self.momentum_dir = momentum / np.linalg.norm(momentum, axis=1)[:, None]
        rate = np.einsum("nij,nj->ni", self.matrix, trajectory.rate)
        self.rate_dir = rate / np.linalg.norm(rate, axis=1)[:, None]
        self.alpha = np.empty(n)
        self.nose = np.empty((n, 2))  # degrees, in the plane normal to the velocity
        for i in range(n):
            v = self.velocity_dir[i]
            self.alpha[i] = flight_angles(self.matrix[i].T @ v)[0]
            right = np.cross([0.0, 0.0, 1.0], v)
            right /= np.linalg.norm(right)
            down = np.cross(v, right)
            projection = np.array([self.axis[i] @ right, -(self.axis[i] @ down)])
            norm = float(np.linalg.norm(projection))
            self.nose[i] = np.degrees(self.alpha[i]) * projection / norm if norm > 0.0 else 0.0
        density = np.array([atmosphere.density(z) for z in self.altitude])
        stiffness = 0.5 * density * speed**2 * body.area * body.length * body.c_n_alpha * body.static_margin
        self.pitch_frequency = np.sqrt(stiffness / body.transverse_inertia)
        self.spin = trajectory.rate[:, 0]
        self.torque_free = density == 0.0


def _body_polygons(mesh: PolygonMesh, matrix: Vector) -> list[Vector]:
    points = mesh.points @ (DISPLAY @ matrix).T
    return [points[mesh.polygon(i)] for i in range(mesh.n_polygons)]


def build_figure(
    trajectory: Trajectory, mesh: PolygonMesh, body: Body, atmosphere: Atmosphere
) -> tuple[Any, Any]:
    """The figure and a function drawing sample i."""
    d = Derived(trajectory, body, atmosphere)
    t = trajectory.time
    reach = float(np.abs(mesh.points).max())
    arrow = 1.6 * reach
    nose_body = mesh.points[np.argmax(mesh.points[:, 0])]
    nose_trail = np.einsum("nij,j->ni", d.matrix, nose_body) @ DISPLAY.T

    fig = plt.figure(figsize=(16, 9))
    grid = fig.add_gridspec(
        2,
        3,
        width_ratios=[1.35, 1.15, 1],
        hspace=0.25,
        wspace=0.2,
        left=0.0,
        right=0.97,
        top=0.93,
        bottom=0.08,
    )
    strip_grid = grid[:, 2].subgridspec(3, 1, hspace=0.3)

    ax3: Any = fig.add_subplot(grid[:, 0], projection="3d")  # body
    ax3.set(xlim=(-reach, reach), ylim=(-reach, reach), zlim=(-reach, reach))
    ax3.set_box_aspect((1, 1, 1), zoom=1.35)
    ax3.set_xlabel("downrange", labelpad=-10), ax3.set_ylabel("left", labelpad=-10)
    ax3.set_zlabel("up", labelpad=-10)
    ax3.set_xticklabels([]), ax3.set_yticklabels([]), ax3.set_zticklabels([])
    ax3.view_init(elev=18, azim=-60)
    surface = Poly3DCollection(
        _body_polygons(mesh, d.matrix[0]),
        facecolor="lightsteelblue",
        edgecolor="slategray",
        linewidth=0.2,
        alpha=0.9,
    )
    ax3.add_collection3d(surface)
    directions = {"axis": d.axis, "momentum": d.momentum_dir, "rate": d.rate_dir, "velocity": d.velocity_dir}
    labels = {
        "axis": "body axis",
        "momentum": "angular momentum",
        "rate": "rotation vector",
        "velocity": "air-relative velocity",
    }
    lines = {
        key: ax3.plot([], [], [], color=COLORS[key], linewidth=2, label=labels[key])[0] for key in directions
    }
    (trail,) = ax3.plot([], [], [], color="black", linewidth=0.8, alpha=0.6)
    ax3.legend(loc="lower left", fontsize=8)
    title = ax3.set_title("")

    # whole trajectory, Earth axes drawn with the altitude up
    path = trajectory.position @ DISPLAY.T / 1e3
    ax_path: Any = fig.add_subplot(grid[0, 1], projection="3d")
    span = float(max(np.ptp(path[:, 0]), np.ptp(path[:, 2])))
    ax_path.set(xlim=(path[:, 0].min(), path[:, 0].min() + span), ylim=(-span / 4, span / 4), zlim=(0, span))
    ax_path.set_box_aspect((1, 0.5, 1), zoom=1.1)
    ax_path.set(xlabel="downrange (km)", ylabel="left (km)", zlabel="altitude (km)")
    ax_path.view_init(elev=15, azim=-70)
    ax_path.set_yticks([-round(span / 5, -1), 0, round(span / 5, -1)])
    ax_path.set_title("Trajectory, Earth axes")
    free = d.torque_free
    ax_path.plot(*path[free].T, color="tab:orange", linewidth=1.5, label="no torque")
    ax_path.plot(*path[~free].T, color="tab:purple", linewidth=1.5, label="aerodynamic moments")
    ax_path.plot(path[:, 0], path[:, 1], 0 * path[:, 2], color="gray", linewidth=0.8, linestyle=":")
    ax_path.legend(loc="upper right", fontsize=8)
    (path_point,) = ax_path.plot([], [], [], "o", color="tab:red")
    (path_drop,) = ax_path.plot([], [], [], color="gray", linewidth=0.6)
    (path_axis,) = ax_path.plot([], [], [], color="black", linewidth=2)
    axis_length = 0.12 * span  # km, the body's axis drawn far larger than the body

    ax_nose = fig.add_subplot(grid[1, 1])
    limit = 1.1 * float(np.abs(d.nose).max())
    ax_nose.set(xlim=(-limit, limit), ylim=(-limit, limit), aspect="equal")
    ax_nose.set(xlabel="nose right of the velocity (deg)", ylabel="nose above the velocity (deg)")
    ax_nose.set_title("Nose trace, plane normal to the velocity")
    ax_nose.axhline(0, color="gray", linewidth=0.5), ax_nose.axvline(0, color="gray", linewidth=0.5)
    ax_nose.plot(d.nose[:, 0], d.nose[:, 1], color="lightgray", linewidth=0.6)
    (nose_line,) = ax_nose.plot([], [], color="black", linewidth=1.0)
    (nose_point,) = ax_nose.plot([], [], "o", color="tab:red")

    strips = [fig.add_subplot(strip_grid[k]) for k in range(3)]
    strips[0].plot(t, d.altitude / 1e3, color="black")
    strips[0].axhline(atmosphere.z_aero / 1e3, color="tab:orange", linestyle="--", label="$Z_{aero}$")
    strips[0].set_ylabel("altitude (km)"), strips[0].legend(fontsize=8)
    strips[1].plot(t, np.degrees(d.alpha), color="black")
    strips[1].set_ylabel(r"$\alpha_T$ (deg)")
    strips[2].semilogy(t, np.abs(d.spin), color="tab:blue", label="spin rate")
    aero = ~d.torque_free
    strips[2].semilogy(t[aero], d.pitch_frequency[aero], color="tab:purple", label="pitch frequency")
    strips[2].set_ylabel("rad/s"), strips[2].set_xlabel("time (s)"), strips[2].legend(fontsize=8)
    cursors = [ax.axvline(t[0], color="tab:red", linewidth=1) for ax in strips]

    time_step = float(t[1] - t[0])
    trail_length = max(1, round(8.0 / time_step))  # seconds of nose trail

    def draw(i: int) -> None:
        surface.set_verts(_body_polygons(mesh, d.matrix[i]))
        for key, line in lines.items():
            tip = arrow * (DISPLAY @ directions[key][i])
            line.set_data_3d([0, tip[0]], [0, tip[1]], [0, tip[2]])
        start = max(0, i - trail_length)
        trail.set_data_3d(*nose_trail[start : i + 1].T)
        here = path[i]
        tip = here + axis_length * (DISPLAY @ d.axis[i])
        path_point.set_data_3d([here[0]], [here[1]], [here[2]])
        path_drop.set_data_3d([here[0], here[0]], [here[1], here[1]], [0, here[2]])
        path_axis.set_data_3d([here[0], tip[0]], [here[1], tip[1]], [here[2], tip[2]])
        nose_line.set_data(d.nose[start : i + 1, 0], d.nose[start : i + 1, 1])
        nose_point.set_data([d.nose[i, 0]], [d.nose[i, 1]])
        for cursor in cursors:
            cursor.set_xdata([t[i], t[i]])
        phase = "no torque (Poinsot)" if d.torque_free[i] else "aerodynamic moments"
        title.set_text(f"t = {t[i]:5.1f} s   Z = {d.altitude[i] / 1e3:5.1f} km   {phase}")

    return fig, draw


def main() -> None:
    here = Path(__file__).parent
    out = here / "out"
    out.mkdir(exist_ok=True)
    body, atmosphere = Body(), Atmosphere()
    trajectory_path = Path(sys.argv[1]) if len(sys.argv) > 1 else out / "fake_trajectory.npz"
    cone_path = Path(sys.argv[2]) if len(sys.argv) > 2 else out / "cone.cgns"
    output = Path(sys.argv[3]) if len(sys.argv) > 3 else out / "fake_trajectory.mp4"
    if not trajectory_path.exists():
        integrate(body, atmosphere, Entry()).save(trajectory_path)
    if not cone_path.exists():
        write_cgns(cone_mesh(body.length, body.radius), cone_path)
    trajectory = Trajectory.load(trajectory_path)
    mesh = read_cgns(cone_path)

    fig, draw = build_figure(trajectory, mesh, body, atmosphere)
    if output.suffix == ".png":
        draw(len(trajectory.time) // 4)
        fig.savefig(output, dpi=110)
    else:
        frames = range(0, len(trajectory.time), 4)
        animation = FuncAnimation(fig, draw, frames=frames)
        animation.save(output, writer=FFMpegWriter(fps=25, bitrate=2500), dpi=100)
    print(output)


if __name__ == "__main__":
    main()
