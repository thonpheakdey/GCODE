# SVG/DXF G-code Generator

A Python app that converts SVG and DXF geometry into simple G-code.

## GUI

Launch the desktop app:

```powershell
python src\gui.py
```

Or double-click `start_gui.bat` on Windows.

The GUI lets you choose an SVG or DXF file, adjust feed/Z/scale/rotate/offset settings, join touching lines, mirror the drawing, force open lines to travel one way on X or Y, preview the X-Axis vs Y-Axis toolpath, show dashed travel moves, inspect the generated G-code, and save it.

## Command line

```powershell
python src\main.py samples\square.svg -o square.gcode
```

Print to the terminal instead of writing a file:

```powershell
python src\main.py samples\square.svg
```

Useful options:

```powershell
python src\main.py input.svg -o output.gcode --feed 600 --cut-z -1.2 --travel-z 5 --scale 1 --rotate 90 --mirror-x --join-lines --one-way-axis x
```

## Supported SVG

- `path`: `M`, `L`, `H`, `V`, `C`, `S`, `Q`, `T`, `A`, `Z`
- `rect`
- `line`
- `polyline`
- `polygon`
- `circle`
- `ellipse`

Curves and arcs are flattened into line segments before G-code is generated.

## Supported DXF

- `LINE`: Simple line segments
- `LWPOLYLINE`: Lightweight polylines
- `POLYLINE`: Polylines
- `CIRCLE`: Circles (converted to closed polylines)
- `ARC`: Arcs (converted to line segments)
- `ELLIPSE`: Ellipses (converted to closed polylines)


