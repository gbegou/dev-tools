"""Torque-free phase against the closed form of Poinsot's motion for an axisymmetric body."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))

from cone_cgns import cone_mesh, read_cgns, solid_cone_inertia, write_cgns
from fake_trajectory import Atmosphere, Body, Entry, flight_angles, integrate, rotation_matrix


def test_torque_free_motion_is_a_regular_precession() -> None:
    body, entry = Body(), Entry()
    no_air = Atmosphere(z_aero=-1.0)
    momentum_norm = np.hypot(body.axial_inertia * entry.spin, body.transverse_inertia * entry.transverse_rate)
    period = 2 * np.pi * body.transverse_inertia / momentum_norm
    trajectory = integrate(
        body, no_air, entry, end_altitude=-np.inf, end_time=period, step=1e-3, output_every=1
    )

    axis = np.array([rotation_matrix(q)[:, 0] for q in trajectory.quaternion])
    momentum = np.array(
        [rotation_matrix(q) @ (body.inertia * w) for q, w in zip(trajectory.quaternion, trajectory.rate)]
    )
    # the angular momentum is fixed in inertial space
    assert np.allclose(momentum, momentum[0], rtol=0, atol=1e-9 * momentum_norm)
    # the axis stays on a cone about it, of the closed-form half-angle
    cone = np.arccos(axis @ momentum[0] / momentum_norm)
    expected = np.arctan2(body.transverse_inertia * entry.transverse_rate, body.axial_inertia * entry.spin)
    assert np.allclose(cone, expected, atol=1e-9)
    # and comes back after one precession period, 2 pi I_t / H
    assert np.allclose(axis[-1], axis[0], atol=2e-3)
    assert not np.allclose(axis[len(axis) // 2], axis[0], atol=0.1)


def test_incidence_converges_once_the_air_acts() -> None:
    trajectory = integrate(Body(), Atmosphere(), Entry(), end_altitude=40e3)
    alpha = np.array(
        [
            flight_angles(rotation_matrix(q).T @ v)[0]
            for q, v in zip(trajectory.quaternion, trajectory.velocity)
        ]
    )
    assert alpha[-50:].max() < 0.2 * alpha[:50].max()


def test_cone_file_round_trip_and_closed_surface(tmp_path: Path) -> None:
    mesh = cone_mesh(1.5, 0.25, n_axial=5, n_azimuth=8)
    write_cgns(mesh, tmp_path / "cone.cgns")
    back = read_cgns(tmp_path / "cone.cgns")
    assert np.array_equal(back.connectivity, mesh.connectivity)
    assert np.array_equal(back.offsets, mesh.offsets)
    assert np.allclose(back.points, mesh.points)
    # closed surface: every edge is shared by two polygons, in opposite directions
    edges: set[tuple[int, int]] = set()
    for i in range(mesh.n_polygons):
        p = mesh.polygon(i)
        edges.update(zip(p.tolist(), np.roll(p, -1).tolist()))
    assert all((b, a) in edges for a, b in edges)
    # outward normals: the volume from the divergence theorem is the cone's
    volume = 0.0
    for i in range(mesh.n_polygons):
        p = mesh.points[mesh.polygon(i)]
        for j in range(1, len(p) - 1):
            volume += p[0] @ np.cross(p[j], p[j + 1]) / 6.0
    exact = np.pi * 0.25**2 * 1.5 / 3.0
    assert 0.9 * exact < volume < exact


def test_body_inertia_is_the_solid_cone() -> None:
    body = Body()
    axial, transverse = solid_cone_inertia(body.mass, body.length, body.radius)
    assert np.isclose(axial, body.axial_inertia)
    assert np.isclose(transverse, body.transverse_inertia)
