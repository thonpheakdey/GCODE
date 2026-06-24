from __future__ import annotations

import argparse
import math
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

try:
    import ezdxf
except ImportError:
    ezdxf = None


Point = tuple[float, float]
Polyline = list[Point]


@dataclass(frozen=True)
class MachineConfig:
    feed_rate: float = 1000.0
    travel_z: float = 5.0
    cut_z: float = -1.0
    units: str = "mm"
    curve_steps: int = 20
    scale: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0
    join_lines: bool = False
    mirror_x: bool = False
    mirror_y: bool = False
    rotate_degrees: float = 0.0
    zero_origin: str = "bottom-left"
    one_way_axis: str = "none"


COMMAND_RE = re.compile(
    r"[MmZzLlHhVvCcSsQqTtAa]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"
)


def _strip_namespace(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _num(value: str | None, default: float = 0.0) -> float:
    if value is None:
        return default
    match = re.search(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", value)
    return float(match.group(0)) if match else default


def _points_attr(value: str | None) -> Polyline:
    if not value:
        return []
    values = [float(token) for token in re.findall(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?", value)]
    return [(values[i], values[i + 1]) for i in range(0, len(values) - 1, 2)]


def _sample_cubic(p0: Point, p1: Point, p2: Point, p3: Point, steps: int) -> Polyline:
    points: Polyline = []
    for i in range(1, max(1, steps) + 1):
        t = i / max(1, steps)
        inv = 1.0 - t
        x = inv**3 * p0[0] + 3 * inv**2 * t * p1[0] + 3 * inv * t**2 * p2[0] + t**3 * p3[0]
        y = inv**3 * p0[1] + 3 * inv**2 * t * p1[1] + 3 * inv * t**2 * p2[1] + t**3 * p3[1]
        points.append((x, y))
    return points


def _sample_quadratic(p0: Point, p1: Point, p2: Point, steps: int) -> Polyline:
    points: Polyline = []
    for i in range(1, max(1, steps) + 1):
        t = i / max(1, steps)
        inv = 1.0 - t
        x = inv**2 * p0[0] + 2 * inv * t * p1[0] + t**2 * p2[0]
        y = inv**2 * p0[1] + 2 * inv * t * p1[1] + t**2 * p2[1]
        points.append((x, y))
    return points


def _arc_to_lines(
    start: Point,
    rx: float,
    ry: float,
    x_axis_rotation: float,
    large_arc: float,
    sweep: float,
    end: Point,
    steps: int,
) -> Polyline:
    if rx == 0 or ry == 0 or start == end:
        return [end]

    rx = abs(rx)
    ry = abs(ry)
    phi = math.radians(x_axis_rotation % 360.0)
    cos_phi = math.cos(phi)
    sin_phi = math.sin(phi)
    dx = (start[0] - end[0]) / 2.0
    dy = (start[1] - end[1]) / 2.0
    x1p = cos_phi * dx + sin_phi * dy
    y1p = -sin_phi * dx + cos_phi * dy

    radius_check = (x1p**2 / rx**2) + (y1p**2 / ry**2)
    if radius_check > 1:
        factor = math.sqrt(radius_check)
        rx *= factor
        ry *= factor

    sign = -1 if bool(large_arc) == bool(sweep) else 1
    numerator = max(0.0, rx**2 * ry**2 - rx**2 * y1p**2 - ry**2 * x1p**2)
    denominator = rx**2 * y1p**2 + ry**2 * x1p**2
    coefficient = sign * math.sqrt(numerator / denominator) if denominator else 0.0
    cxp = coefficient * (rx * y1p / ry)
    cyp = coefficient * (-ry * x1p / rx)
    cx = cos_phi * cxp - sin_phi * cyp + (start[0] + end[0]) / 2.0
    cy = sin_phi * cxp + cos_phi * cyp + (start[1] + end[1]) / 2.0

    def angle_between(u: Point, v: Point) -> float:
        dot = u[0] * v[0] + u[1] * v[1]
        det = u[0] * v[1] - u[1] * v[0]
        return math.atan2(det, dot)

    start_vector = ((x1p - cxp) / rx, (y1p - cyp) / ry)
    end_vector = ((-x1p - cxp) / rx, (-y1p - cyp) / ry)
    theta1 = angle_between((1.0, 0.0), start_vector)
    delta = angle_between(start_vector, end_vector)
    if not sweep and delta > 0:
        delta -= 2 * math.pi
    elif sweep and delta < 0:
        delta += 2 * math.pi

    segment_count = max(1, int(math.ceil(abs(delta) / (math.pi / 12))))
    segment_count = max(segment_count, max(1, steps) // 2)
    points: Polyline = []
    for i in range(1, segment_count + 1):
        theta = theta1 + delta * (i / segment_count)
        x = cos_phi * rx * math.cos(theta) - sin_phi * ry * math.sin(theta) + cx
        y = sin_phi * rx * math.cos(theta) + cos_phi * ry * math.sin(theta) + cy
        points.append((x, y))
    return points


class PathReader:
    def __init__(self, data: str, curve_steps: int) -> None:
        self.tokens = COMMAND_RE.findall(data)
        self.index = 0
        self.curve_steps = curve_steps

    def parse(self) -> list[Polyline]:
        polylines: list[Polyline] = []
        current: Point = (0.0, 0.0)
        start: Point = (0.0, 0.0)
        last_cubic_control: Point | None = None
        last_quad_control: Point | None = None
        command = ""

        while self.index < len(self.tokens):
            if self._is_command(self.tokens[self.index]):
                command = self.tokens[self.index]
                self.index += 1
            if not command:
                raise ValueError("SVG path starts without a command.")

            relative = command.islower()
            cmd = command.upper()

            if cmd == "M":
                first = True
                while self._has_number():
                    point = self._point(relative, current)
                    current = point
                    start = point
                    if first:
                        polylines.append([point])
                    else:
                        polylines[-1].append(point)
                    first = False
                last_cubic_control = None
                last_quad_control = None
            elif cmd == "L":
                while self._has_number():
                    current = self._point(relative, current)
                    polylines[-1].append(current)
                last_cubic_control = None
                last_quad_control = None
            elif cmd == "H":
                while self._has_number():
                    value = self._number()
                    x = current[0] + value if relative else value
                    current = (x, current[1])
                    polylines[-1].append(current)
                last_cubic_control = None
                last_quad_control = None
            elif cmd == "V":
                while self._has_number():
                    value = self._number()
                    y = current[1] + value if relative else value
                    current = (current[0], y)
                    polylines[-1].append(current)
                last_cubic_control = None
                last_quad_control = None
            elif cmd == "C":
                while self._has_number():
                    p1 = self._point(relative, current)
                    p2 = self._point(relative, current)
                    end = self._point(relative, current)
                    polylines[-1].extend(_sample_cubic(current, p1, p2, end, self.curve_steps))
                    current = end
                    last_cubic_control = p2
                    last_quad_control = None
            elif cmd == "S":
                while self._has_number():
                    p1 = self._reflect(current, last_cubic_control)
                    p2 = self._point(relative, current)
                    end = self._point(relative, current)
                    polylines[-1].extend(_sample_cubic(current, p1, p2, end, self.curve_steps))
                    current = end
                    last_cubic_control = p2
                    last_quad_control = None
            elif cmd == "Q":
                while self._has_number():
                    p1 = self._point(relative, current)
                    end = self._point(relative, current)
                    polylines[-1].extend(_sample_quadratic(current, p1, end, self.curve_steps))
                    current = end
                    last_quad_control = p1
                    last_cubic_control = None
            elif cmd == "T":
                while self._has_number():
                    p1 = self._reflect(current, last_quad_control)
                    end = self._point(relative, current)
                    polylines[-1].extend(_sample_quadratic(current, p1, end, self.curve_steps))
                    current = end
                    last_quad_control = p1
                    last_cubic_control = None
            elif cmd == "A":
                while self._has_number():
                    rx = self._number()
                    ry = self._number()
                    rotation = self._number()
                    large_arc = self._number()
                    sweep = self._number()
                    end = self._point(relative, current)
                    polylines[-1].extend(
                        _arc_to_lines(current, rx, ry, rotation, large_arc, sweep, end, self.curve_steps)
                    )
                    current = end
                last_cubic_control = None
                last_quad_control = None
            elif cmd == "Z":
                if polylines:
                    polylines[-1].append(start)
                    current = start
                last_cubic_control = None
                last_quad_control = None
            else:
                raise ValueError(f"Unsupported SVG path command: {command}")

        return [polyline for polyline in polylines if len(polyline) > 1]

    def _has_number(self) -> bool:
        return self.index < len(self.tokens) and not self._is_command(self.tokens[self.index])

    @staticmethod
    def _is_command(token: str) -> bool:
        return len(token) == 1 and token.isalpha()

    def _number(self) -> float:
        if not self._has_number():
            raise ValueError("Expected a number in SVG path data.")
        value = float(self.tokens[self.index])
        self.index += 1
        return value

    def _point(self, relative: bool, current: Point) -> Point:
        x = self._number()
        y = self._number()
        if relative:
            return (current[0] + x, current[1] + y)
        return (x, y)

    @staticmethod
    def _reflect(current: Point, control: Point | None) -> Point:
        if control is None:
            return current
        return (2 * current[0] - control[0], 2 * current[1] - control[1])


def svg_to_polylines(svg_file: Path, curve_steps: int = 20) -> list[Polyline]:
    root = ET.parse(svg_file).getroot()
    polylines: list[Polyline] = []

    for element in root.iter():
        tag = _strip_namespace(element.tag)
        attrs = element.attrib
        if tag == "path" and attrs.get("d"):
            polylines.extend(PathReader(attrs["d"], curve_steps).parse())
        elif tag == "rect":
            x = _num(attrs.get("x"))
            y = _num(attrs.get("y"))
            width = _num(attrs.get("width"))
            height = _num(attrs.get("height"))
            if width > 0 and height > 0:
                polylines.append([(x, y), (x + width, y), (x + width, y + height), (x, y + height), (x, y)])
        elif tag == "line":
            polylines.append(
                [
                    (_num(attrs.get("x1")), _num(attrs.get("y1"))),
                    (_num(attrs.get("x2")), _num(attrs.get("y2"))),
                ]
            )
        elif tag == "polyline":
            points = _points_attr(attrs.get("points"))
            if len(points) > 1:
                polylines.append(points)
        elif tag == "polygon":
            points = _points_attr(attrs.get("points"))
            if len(points) > 1:
                polylines.append(points + [points[0]])
        elif tag == "circle":
            cx = _num(attrs.get("cx"))
            cy = _num(attrs.get("cy"))
            radius = _num(attrs.get("r"))
            if radius > 0:
                polylines.append(_ellipse_polyline(cx, cy, radius, radius, curve_steps * 2))
        elif tag == "ellipse":
            cx = _num(attrs.get("cx"))
            cy = _num(attrs.get("cy"))
            rx = _num(attrs.get("rx"))
            ry = _num(attrs.get("ry"))
            if rx > 0 and ry > 0:
                polylines.append(_ellipse_polyline(cx, cy, rx, ry, curve_steps * 2))

    return [polyline for polyline in polylines if len(polyline) > 1]


def _ellipse_polyline(cx: float, cy: float, rx: float, ry: float, steps: int) -> Polyline:
    points: Polyline = []
    steps = max(12, steps)
    for i in range(steps + 1):
        angle = 2 * math.pi * i / steps
        points.append((cx + rx * math.cos(angle), cy + ry * math.sin(angle)))
    return points


def dxf_to_polylines(dxf_file: Path, curve_steps: int = 20) -> list[Polyline]:
    """Convert DXF file to polylines."""
    if ezdxf is None:
        raise ImportError("ezdxf library is required for DXF support. Install it with: pip install ezdxf")
    
    try:
        doc = ezdxf.readfile(str(dxf_file))
    except ezdxf.DXFError as e:
        raise ValueError(f"Failed to read DXF file: {e}")
    
    polylines: list[Polyline] = []
    msp = doc.modelspace()
    
    for entity in msp:
        entity_type = entity.dxftype()
        
        if entity_type == "LINE":
            start = entity.dxf.start
            end = entity.dxf.end
            polylines.append([(start.x, start.y), (end.x, end.y)])
        
        elif entity_type == "LWPOLYLINE":
            points = [(point[0], point[1]) for point in entity.get_points()]
            if len(points) > 1:
                polylines.append(points)
        
        elif entity_type == "POLYLINE":
            points = [(point.dxf.x, point.dxf.y) for point in entity.points]
            if len(points) > 1:
                polylines.append(points)
        
        elif entity_type == "CIRCLE":
            cx = entity.dxf.center.x
            cy = entity.dxf.center.y
            radius = entity.dxf.radius
            if radius > 0:
                polylines.append(_ellipse_polyline(cx, cy, radius, radius, curve_steps * 2))
        
        elif entity_type == "ARC":
            cx = entity.dxf.center.x
            cy = entity.dxf.center.y
            radius = entity.dxf.radius
            start_angle = math.radians(entity.dxf.start_angle)
            end_angle = math.radians(entity.dxf.end_angle)
            
            # Generate arc points
            angle_diff = end_angle - start_angle
            if angle_diff < 0:
                angle_diff += 2 * math.pi
            
            steps = max(1, int(math.ceil(angle_diff / (math.pi / 12))))
            steps = max(steps, max(1, curve_steps) // 2)
            
            arc_points: Polyline = []
            for i in range(steps + 1):
                angle = start_angle + (angle_diff * i / steps)
                x = cx + radius * math.cos(angle)
                y = cy + radius * math.sin(angle)
                arc_points.append((x, y))
            
            if len(arc_points) > 1:
                polylines.append(arc_points)
        
        elif entity_type == "ELLIPSE":
            cx = entity.dxf.center.x
            cy = entity.dxf.center.y
            major_axis = entity.dxf.major_axis
            ratio = entity.dxf.ratio
            rx = math.sqrt(major_axis.x**2 + major_axis.y**2)
            ry = rx * ratio
            if rx > 0 and ry > 0:
                polylines.append(_ellipse_polyline(cx, cy, rx, ry, curve_steps * 2))
    
    return [polyline for polyline in polylines if len(polyline) > 1]


def _close_points(a: Point, b: Point, tolerance: float = 1e-6) -> bool:
    return abs(a[0] - b[0]) <= tolerance and abs(a[1] - b[1]) <= tolerance


def join_touching_polylines(polylines: Iterable[Polyline]) -> list[Polyline]:
    joined = [list(polyline) for polyline in polylines if len(polyline) > 1]
    changed = True

    while changed:
        changed = False
        for left_index, left in enumerate(joined):
            for right_index in range(left_index + 1, len(joined)):
                right = joined[right_index]
                if _close_points(left[-1], right[0]):
                    left.extend(right[1:])
                elif _close_points(left[-1], right[-1]):
                    left.extend(reversed(right[:-1]))
                elif _close_points(left[0], right[-1]):
                    left[:0] = right[:-1]
                elif _close_points(left[0], right[0]):
                    left[:0] = list(reversed(right[1:]))
                else:
                    continue

                del joined[right_index]
                changed = True
                break
            if changed:
                break

    return joined


def _bounds_center(polylines: Iterable[Polyline]) -> Point:
    points = [point for polyline in polylines for point in polyline]
    if not points:
        return (0.0, 0.0)
    min_x = min(x for x, _ in points)
    max_x = max(x for x, _ in points)
    min_y = min(y for _, y in points)
    max_y = max(y for _, y in points)
    return ((min_x + max_x) / 2.0, (min_y + max_y) / 2.0)


def _zero_origin_shift(polylines: Iterable[Polyline], origin: str) -> Point:
    points = [point for polyline in polylines for point in polyline]
    if not points:
        return (0.0, 0.0)
    min_x = min(x for x, _ in points)
    max_x = max(x for x, _ in points)
    min_y = min(y for _, y in points)
    max_y = max(y for _, y in points)
    center_x = (min_x + max_x) / 2.0
    center_y = (min_y + max_y) / 2.0
    origin = origin.lower().replace(" ", "")

    if origin == "bottomleft" or origin == "bottom-left":
        return (min_x, min_y)
    if origin == "bottomright" or origin == "bottom-right":
        return (max_x, min_y)
    if origin == "topleft" or origin == "top-left":
        return (min_x, max_y)
    if origin == "topright" or origin == "top-right":
        return (max_x, max_y)
    if origin == "center":
        return (center_x, center_y)
    return (0.0, 0.0)


def force_one_way_lines(polylines: Iterable[Polyline], axis: str) -> list[Polyline]:
    if axis not in {"x", "y"}:
        return [list(polyline) for polyline in polylines]

    axis_index = 0 if axis == "x" else 1
    output: list[Polyline] = []
    for polyline in polylines:
        ordered = list(polyline)
        if len(ordered) > 1 and not _close_points(ordered[0], ordered[-1]):
            if ordered[0][axis_index] > ordered[-1][axis_index]:
                ordered.reverse()
        output.append(ordered)
    return output


def transform_polylines(polylines: Iterable[Polyline], config: MachineConfig) -> list[Polyline]:
    transformed = [list(polyline) for polyline in polylines if len(polyline) > 1]
    if config.join_lines:
        transformed = join_touching_polylines(transformed)

    center_x, center_y = _bounds_center(transformed)
    angle = math.radians(config.rotate_degrees)
    cos_angle = math.cos(angle)
    sin_angle = math.sin(angle)
    should_rotate = abs(config.rotate_degrees % 360.0) > 1e-9

    output: list[Polyline] = []
    for polyline in transformed:
        output_polyline: Polyline = []
        for x, y in polyline:
            if config.mirror_x:
                x = (2 * center_x) - x
            if config.mirror_y:
                y = (2 * center_y) - y
            if should_rotate:
                dx = x - center_x
                dy = y - center_y
                x = center_x + (dx * cos_angle) - (dy * sin_angle)
                y = center_y + (dx * sin_angle) + (dy * cos_angle)
            output_polyline.append((x * config.scale, y * config.scale))
        output.append(output_polyline)

    # Align the selected origin before applying any manual offsets.
    origin_x, origin_y = _zero_origin_shift(output, config.zero_origin)
    for polyline in output:
        for index, (x, y) in enumerate(polyline):
            polyline[index] = (x - origin_x + config.offset_x, y - origin_y + config.offset_y)

    output = force_one_way_lines(output, config.one_way_axis)
    return output


def polylines_to_gcode(polylines: Iterable[Polyline], config: MachineConfig) -> str:
    unit_command = "G21" if config.units == "mm" else "G20"
    lines = [
        "; Generated by SVG GCODE app",
        unit_command,
        "G90",
        f"G0 Z{config.travel_z:.3f}",
    ]

    for polyline in polylines:
        if len(polyline) < 2:
            continue
        start = polyline[0]
        lines.append(f"G0 X{start[0]:.3f} Y{start[1]:.3f}")
        lines.append(f"G1 Z{config.cut_z:.3f} F{config.feed_rate:.3f}")
        for point in polyline[1:]:
            lines.append(f"G1 X{point[0]:.3f} Y{point[1]:.3f} F{config.feed_rate:.3f}")
        lines.append(f"G0 Z{config.travel_z:.3f}")

    lines.extend(["M5", "M30", ""])
    return "\n".join(lines)


def convert_svg_to_gcode(svg_file: Path, config: MachineConfig) -> str:
    polylines = svg_to_polylines(svg_file, config.curve_steps)
    if not polylines:
        raise ValueError("No supported drawable SVG elements were found.")
    return polylines_to_gcode(transform_polylines(polylines, config), config)


def file_to_polylines(file_path: Path, curve_steps: int = 20) -> list[Polyline]:
    """Convert SVG or DXF file to polylines based on file extension."""
    file_path = Path(file_path)
    suffix = file_path.suffix.lower()
    
    if suffix == ".svg":
        return svg_to_polylines(file_path, curve_steps)
    elif suffix == ".dxf":
        return dxf_to_polylines(file_path, curve_steps)
    else:
        raise ValueError(f"Unsupported file format: {suffix}. Supported formats: .svg, .dxf")


def convert_file_to_gcode(file_path: Path, config: MachineConfig) -> str:
    """Convert SVG or DXF file to G-code."""
    polylines = file_to_polylines(file_path, config.curve_steps)
    if not polylines:
        raise ValueError("No supported drawable elements were found in the file.")
    return polylines_to_gcode(transform_polylines(polylines, config), config)



def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate G-code from SVG geometry.")
    parser.add_argument("svg", type=Path, help="Input SVG file")
    parser.add_argument("-o", "--output", type=Path, help="Output G-code file. Prints to stdout when omitted.")
    parser.add_argument("--feed", type=float, default=800.0, help="Cut feed rate")
    parser.add_argument("--travel-z", type=float, default=5.0, help="Safe travel Z height")
    parser.add_argument("--cut-z", type=float, default=-1.0, help="Cutting Z depth")
    parser.add_argument("--units", choices=["mm", "inch"], default="mm", help="G-code units")
    parser.add_argument("--curve-steps", type=int, default=20, help="Line segments used to flatten curves")
    parser.add_argument("--scale", type=float, default=1.0, help="Scale SVG coordinates")
    parser.add_argument("--offset-x", type=float, default=0.0, help="X offset after scaling")
    parser.add_argument("--offset-y", type=float, default=0.0, help="Y offset after scaling")
    parser.add_argument("--join-lines", action="store_true", help="Join paths with touching endpoints")
    parser.add_argument("--mirror-x", action="store_true", help="Mirror across the drawing center on the X axis")
    parser.add_argument("--mirror-y", action="store_true", help="Mirror across the drawing center on the Y axis")
    parser.add_argument("--rotate", type=float, default=0.0, help="Rotate degrees around the drawing center")
    parser.add_argument(
        "--zero-origin",
        choices=["bottom-left", "bottom-right", "top-left", "top-right", "center"],
        default="bottom-left",
        help="Select the zero origin position for the generated coordinates",
    )
    parser.add_argument(
        "--one-way-axis",
        choices=["none", "x", "y"],
        default="none",
        help="Force open lines to cut one way along X or Y",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = MachineConfig(
        feed_rate=args.feed,
        travel_z=args.travel_z,
        cut_z=args.cut_z,
        units=args.units,
        curve_steps=args.curve_steps,
        scale=args.scale,
        offset_x=args.offset_x,
        offset_y=args.offset_y,
        join_lines=args.join_lines,
        mirror_x=args.mirror_x,
        mirror_y=args.mirror_y,
        rotate_degrees=args.rotate,
        zero_origin=args.zero_origin,
        one_way_axis=args.one_way_axis,
    )

    try:
        gcode = convert_svg_to_gcode(args.svg, config)
    except (ET.ParseError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.output:
        args.output.write_text(gcode, encoding="utf-8")
    else:
        print(gcode, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
