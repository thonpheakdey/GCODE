# SVG G-code Generator

A small dependency-free Python app that converts SVG geometry into simple G-code.

## GUI

Launch the desktop app:

```powershell
python src\gui.py
```

Or double-click `start_gui.bat` on Windows.

The GUI lets you choose an SVG, adjust feed/Z/scale/rotate/offset settings, join touching lines, mirror the drawing, force open lines to travel one way on X or Y, preview the X-Axis vs Y-Axis toolpath, show dashed travel moves, inspect the generated G-code, and save it.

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

