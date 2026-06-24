from pathlib import Path
import sys


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from GCODE.src.main import (
    MachineConfig,
    PathReader,
    convert_svg_to_gcode,
    force_one_way_lines,
    join_touching_polylines,
    svg_to_polylines,
    transform_polylines,
)


def test_rect_sample_generates_closed_square() -> None:
    polylines = svg_to_polylines(Path("samples/square.svg"))

    assert polylines == [[(10.0, 10.0), (90.0, 10.0), (90.0, 90.0), (10.0, 90.0), (10.0, 10.0)]]


def test_path_relative_commands_close_shape() -> None:
    polylines = PathReader("M 0 0 h 10 v 10 h -10 z", curve_steps=8).parse()

    assert polylines == [[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0)]]


def test_gcode_contains_machine_moves() -> None:
    gcode = convert_svg_to_gcode(Path("samples/square.svg"), MachineConfig(feed_rate=500, cut_z=-0.5))

    assert "G21" in gcode
    assert "G0 X10.000 Y10.000" in gcode
    assert "G1 Z-0.500 F500.000" in gcode
    assert "G1 X90.000 Y10.000 F500.000" in gcode


def test_join_touching_polylines_merges_connected_segments() -> None:
    polylines = join_touching_polylines(
        [
            [(0.0, 0.0), (10.0, 0.0)],
            [(10.0, 0.0), (10.0, 10.0)],
            [(20.0, 20.0), (30.0, 30.0)],
        ]
    )

    assert polylines == [
        [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)],
        [(20.0, 20.0), (30.0, 30.0)],
    ]


def test_transform_can_mirror_around_drawing_center() -> None:
    polylines = transform_polylines([[(0.0, 0.0), (10.0, 4.0)]], MachineConfig(mirror_x=True, mirror_y=True))

    assert polylines == [[(10.0, 4.0), (0.0, 0.0)]]


def test_transform_can_rotate_around_drawing_center() -> None:
    polylines = transform_polylines([[(0.0, 0.0), (10.0, 0.0)]], MachineConfig(rotate_degrees=180))

    assert round(polylines[0][0][0], 6) == 10.0
    assert round(polylines[0][0][1], 6) == 0.0
    assert round(polylines[0][1][0], 6) == 0.0
    assert round(polylines[0][1][1], 6) == 0.0


def test_force_one_way_lines_reverses_open_lines_by_axis() -> None:
    polylines = force_one_way_lines(
        [
            [(10.0, 0.0), (0.0, 0.0)],
            [(3.0, 2.0), (3.0, 8.0)],
        ],
        "x",
    )

    assert polylines == [
        [(0.0, 0.0), (10.0, 0.0)],
        [(3.0, 2.0), (3.0, 8.0)],
    ]


def test_force_one_way_lines_can_use_y_axis() -> None:
    polylines = force_one_way_lines([[(2.0, 9.0), (2.0, 1.0)]], "y")

    assert polylines == [[(2.0, 1.0), (2.0, 9.0)]]


def test_force_one_way_lines_does_not_reverse_closed_shapes() -> None:
    square = [(10.0, 0.0), (0.0, 0.0), (0.0, 10.0), (10.0, 0.0)]

    assert force_one_way_lines([square], "x") == [square]
