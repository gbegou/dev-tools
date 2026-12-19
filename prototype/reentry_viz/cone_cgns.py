"""Surface of a cone as a CGNS file with one NGON_n section (polygons by their vertices).

Body axes: x forward, y right, z down, origin at the centre of gravity of the homogeneous
solid cone (three quarters of the length from the apex).

The file is written with h5py alone, following the CGNS/HDF5 layout, so that it can be read
by maia, ParaView or cgnslib.
"""

from dataclasses import dataclass
from pathlib import Path

import h5py
import numpy as np
from numpy.typing import NDArray

NGON_N = 22  # CGNS ElementType_t


@dataclass(frozen=True)
class PolygonMesh:
    """Polygons by their vertices, as in a CGNS NGON_n section (0-based here)."""

    points: NDArray[np.float64]  # (n_points, 3)
    connectivity: NDArray[np.int32]  # vertices of all polygons, concatenated
    offsets: NDArray[np.int32]  # (n_polygons + 1,), start of each polygon in connectivity

    @property
    def n_polygons(self) -> int:
        return len(self.offsets) - 1

    def polygon(self, i: int) -> NDArray[np.int32]:
        return self.connectivity[self.offsets[i] : self.offsets[i + 1]]


def cone_mesh(length: float, radius: float, n_axial: int = 12, n_azimuth: int = 36) -> PolygonMesh:
    """Cone of given length and base radius: triangles at the apex, quadrangles along the
    wall, and the base as one polygon. Normals point outward."""
    x_apex = 0.75 * length
    theta = 2.0 * np.pi * np.arange(n_azimuth) / n_azimuth
    points = [np.array([[x_apex, 0.0, 0.0]])]
    for i in range(1, n_axial + 1):
        s = i / n_axial
        r = s * radius
        # theta from +z toward +y, as the wind's roll angle
        ring = np.column_stack(
            [np.full(n_azimuth, x_apex - s * length), r * np.sin(theta), r * np.cos(theta)]
        )
        points.append(ring)

    def vertex(i: int, j: int) -> int:
        return 1 + (i - 1) * n_azimuth + j % n_azimuth

    polygons: list[list[int]] = []
    polygons.extend([0, vertex(1, j + 1), vertex(1, j)] for j in range(n_azimuth))
    for i in range(1, n_axial):
        polygons.extend(
            [vertex(i, j), vertex(i, j + 1), vertex(i + 1, j + 1), vertex(i + 1, j)] for j in range(n_azimuth)
        )
    polygons.append([vertex(n_axial, j) for j in range(n_azimuth)])

    offsets = np.concatenate([[0], np.cumsum([len(p) for p in polygons])]).astype(np.int32)
    connectivity = np.concatenate(polygons).astype(np.int32)
    return PolygonMesh(np.vstack(points), connectivity, offsets)


def solid_cone_inertia(mass: float, length: float, radius: float) -> tuple[float, float]:
    """Axial and transverse (about the centre of gravity) inertia of a homogeneous cone."""
    axial = 0.3 * mass * radius**2
    transverse = 3.0 / 80.0 * mass * (4.0 * radius**2 + length**2)
    return axial, transverse


def _node(
    parent: h5py.Group, name: str, label: str, data: NDArray[np.generic] | str | None = None
) -> h5py.Group:
    group = parent.create_group(name, track_order=True)
    if data is None:
        kind, array = "MT", None
    elif isinstance(data, str):
        kind, array = "C1", np.frombuffer(data.encode(), dtype=np.int8)
    else:
        kind = {"int32": "I4", "int64": "I8", "float32": "R4", "float64": "R8"}[data.dtype.name]
        array = data.T  # CGNS/HDF5 stores arrays in Fortran index order
    group.attrs.create("name", np.bytes_(name), dtype="S33")
    group.attrs.create("label", np.bytes_(label), dtype="S33")
    group.attrs.create("type", np.bytes_(kind), dtype="S3")
    group.attrs.create("flags", np.array([1], dtype=np.int32))
    if array is not None:
        group.create_dataset(" data", data=array)
    return group


def write_cgns(mesh: PolygonMesh, path: Path, zone_name: str = "cone") -> None:
    """Write the mesh as one unstructured zone of a 2D-cell, 3D-space base."""
    with h5py.File(path, "w", track_order=True) as file:
        file.attrs.create("name", np.bytes_("HDF5 MotherNode"), dtype="S33")
        file.attrs.create("label", np.bytes_("Root Node of HDF5 File"), dtype="S33")
        file.attrs.create("type", np.bytes_("MT"), dtype="S3")
        file.create_dataset(" format", data=np.frombuffer(b"IEEE_LITTLE_32\0", dtype=np.int8))
        version = b"HDF5 Version 1.12.1".ljust(33, b"\0")
        file.create_dataset(" hdf5version", data=np.frombuffer(version, dtype=np.int8))

        _node(file, "CGNSLibraryVersion", "CGNSLibraryVersion_t", np.array([4.2], dtype=np.float32))
        base = _node(file, "Base", "CGNSBase_t", np.array([2, 3], dtype=np.int32))
        sizes = np.array([[len(mesh.points), mesh.n_polygons, 0]], dtype=np.int32)
        zone = _node(base, zone_name, "Zone_t", sizes)
        _node(zone, "ZoneType", "ZoneType_t", "Unstructured")
        coordinates = _node(zone, "GridCoordinates", "GridCoordinates_t")
        for axis, name in enumerate(["CoordinateX", "CoordinateY", "CoordinateZ"]):
            _node(coordinates, name, "DataArray_t", np.ascontiguousarray(mesh.points[:, axis]))
        elements = _node(zone, "NGON_n", "Elements_t", np.array([NGON_N, 0], dtype=np.int32))
        _node(elements, "ElementRange", "IndexRange_t", np.array([1, mesh.n_polygons], np.int32))
        _node(elements, "ElementStartOffset", "DataArray_t", mesh.offsets)
        _node(elements, "ElementConnectivity", "DataArray_t", mesh.connectivity + 1)


def read_cgns(path: Path, zone_path: str = "Base/cone") -> PolygonMesh:
    """Read back a zone written by write_cgns (one NGON_n section)."""
    with h5py.File(path, "r") as file:
        zone = file[zone_path]
        assert isinstance(zone, h5py.Group)

        def data(name: str) -> NDArray[np.generic]:
            dataset = zone[f"{name}/ data"]
            assert isinstance(dataset, h5py.Dataset)
            return np.asarray(dataset)

        points = np.column_stack([data(f"GridCoordinates/Coordinate{axis}") for axis in "XYZ"]).astype(
            np.float64
        )
        connectivity = data("NGON_n/ElementConnectivity").astype(np.int32) - 1
        offsets = data("NGON_n/ElementStartOffset").astype(np.int32)
    return PolygonMesh(points, connectivity, offsets)
