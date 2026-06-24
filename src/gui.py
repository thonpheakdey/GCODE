from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from main import MachineConfig, file_to_polylines, convert_file_to_gcode, svg_to_polylines, transform_polylines

Point = tuple[float, float]
Polyline = list[Point]
TravelSegment = tuple[Point, Point]


class SvgGcodeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("SVG G-code Generator")
        self.geometry("1180x760")
        self.minsize(980, 620)

        self.svg_path = tk.StringVar(value=str(Path("samples/square.svg")))
        self.output_path = tk.StringVar(value=str(Path("samples/square.gcode")))
        self.feed_rate = tk.StringVar(value="1000")
        self.travel_z = tk.StringVar(value="5")
        self.cut_z = tk.StringVar(value="-1")
        self.units = tk.StringVar(value="mm")
        self.curve_steps = tk.StringVar(value="20")
        self.scale = tk.StringVar(value="1")
        self.offset_x = tk.StringVar(value="0")
        self.offset_y = tk.StringVar(value="0")
        self.rotate_degrees = tk.StringVar(value="0")
        self.zero_origin = tk.StringVar(value="bottom-left")
        self.join_lines = tk.BooleanVar(value=False)
        self.mirror_x = tk.BooleanVar(value=False)
        self.mirror_y = tk.BooleanVar(value=False)
        self.one_way_axis = tk.StringVar(value="none")
        self.show_travel = tk.BooleanVar(value=True)
        self.preview_visible = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Open an SVG or generate the sample square.")
        self.current_gcode = ""
        self.preview_polylines: list[Polyline] = []
        self.preview_travels: list[TravelSegment] = []
        self.preview_panel: ttk.Frame | None = None

        self._configure_style()
        self._build_layout()
        self.after(150, self.generate_preview)

        # Zoom and pan state
        self.zoom_scale = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        
        # Track mouse position for dragging
        self.drag_start_x = 0
        self.drag_start_y = 0

        # Bindings for zooming (Mouse Wheel)
        self.canvas.bind("<MouseWheel>", self.on_zoom)          # Windows / macOS
        self.canvas.bind("<Button-4>", self.on_zoom)            # Linux scroll up
        self.canvas.bind("<Button-5>", self.on_zoom)            # Linux scroll down

        # Bindings for panning (Right-click or Middle-click drag)
        self.canvas.bind("<ButtonPress-3>", self.start_pan)     # Right click down
        self.canvas.bind("<B3-Motion>", self.pan)               # Right click drag



    def _configure_style(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TFrame", background="#f6f7f9")
        style.configure("Panel.TFrame", background="#ffffff", relief="solid", borderwidth=1)
        style.configure("TLabel", background="#f6f7f9", foreground="#1f2933")
        style.configure("Panel.TLabel", background="#ffffff", foreground="#1f2933")
        style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"), background="#f6f7f9")
        style.configure("Status.TLabel", background="#eef2f7", foreground="#324152", padding=(10, 6))
        style.configure("TButton", padding=(10, 6))
        style.configure("Accent.TButton", padding=(12, 7))

    def _build_layout(self) -> None:
        self.columnconfigure(0, weight=0, minsize=330)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)

        header = ttk.Frame(self, padding=(16, 14, 16, 8))
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="CNC MAKE GCODE GENERATOR | ខ្មែរ ", style="Header.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(header, text="Generate", style="Accent.TButton", command=self.generate_preview).grid(row=1, column=1)
        ttk.Button(header, text="Save G-code", command=self.save_gcode).grid(row=1, column=2, padx=(8, 0))
        ttk.Button(header, text="Settings",).grid(row=1, column=3, padx=(8, 0))

        controls = ttk.Frame(self, style="Panel.TFrame", padding=14)
        controls.grid(row=1, column=0, sticky="nsew", padx=(16, 8), pady=(0, 12))
        controls.columnconfigure(1, weight=1)

        row = 0
        row = self._path_row(controls, row, "Vector File", self.svg_path, self.browse_svg)
        row = self._path_row(controls, row, "Output", self.output_path, self.browse_output)

        ttk.Separator(controls).grid(row=row, column=0, columnspan=3, sticky="ew", pady=14)
        row += 1

        for label, variable in (
            ("Feed rate", self.feed_rate),
            ("Travel Z", self.travel_z),
            ("Cut Z", self.cut_z),
            ("Curve steps", self.curve_steps),
            ("Scale", self.scale),
            ("Rotate", self.rotate_degrees),
            ("Offset X", self.offset_x),
            ("Offset Y", self.offset_y),
        ):
            ttk.Label(controls, text=label, style="Panel.TLabel").grid(row=row, column=0, sticky="w", pady=5)
            entry = ttk.Entry(controls, textvariable=variable, width=12)
            entry.grid(row=row, column=1, columnspan=2, sticky="ew", pady=5)
            entry.bind("<Return>", lambda _event: self.generate_preview())
            row += 1

        ttk.Label(controls, text="Zero origin", style="Panel.TLabel").grid(row=row, column=0, sticky="w", pady=5)
        ttk.Combobox(
            controls,
            textvariable=self.zero_origin,
            values=("bottom-left", "bottom-right", "top-left", "top-right", "center"),
            state="readonly",
            width=10,
        ).grid(row=row, column=1, columnspan=2, sticky="ew", pady=5)
        row += 1

        ttk.Label(controls, text="Units", style="Panel.TLabel").grid(row=row, column=0, sticky="w", pady=5)
        ttk.Combobox(controls, textvariable=self.units, values=("mm", "inch"), state="readonly", width=10).grid(
            row=row, column=1, columnspan=2, sticky="ew", pady=5
        )
        row += 1

        ttk.Separator(controls).grid(row=row, column=0, columnspan=3, sticky="ew", pady=14)
        row += 1
        ttk.Checkbutton(controls, text="Join lines", variable=self.join_lines, command=self.generate_preview).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        row += 1
        ttk.Checkbutton(controls, text="Mirror X", variable=self.mirror_x, command=self.generate_preview).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        row += 1
        ttk.Checkbutton(controls, text="Mirror Y", variable=self.mirror_y, command=self.generate_preview).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        row += 1
        ttk.Label(controls, text="Line travel", style="Panel.TLabel").grid(row=row, column=0, sticky="w", pady=5)
        line_travel = ttk.Combobox(
            controls,
            textvariable=self.one_way_axis,
            values=("none", "x", "y"),
            state="readonly",
            width=10,
        )
        line_travel.grid(row=row, column=1, columnspan=2, sticky="ew", pady=5)
        line_travel.bind("<<ComboboxSelected>>", lambda _event: self.generate_preview())
        row += 1
        ttk.Separator(controls).grid(row=row, column=0, columnspan=3, sticky="ew", pady=14)
        row += 1
        ttk.Checkbutton(controls, text="Show travel moves", variable=self.show_travel, command=self.draw_preview).grid(
            row=row, column=0, columnspan=3, sticky="w", pady=(0, 8)
        )
        row += 1
        ttk.Button(controls, text="Preview", command=self.generate_preview).grid(row=row, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        row += 1
        ttk.Button(controls, text="Open Sample", command=self.open_sample).grid(row=row, column=0, columnspan=3, sticky="ew")

        main_area = ttk.Frame(self, padding=(8, 0, 16, 12))
        main_area.grid(row=1, column=1, sticky="nsew")
        main_area.columnconfigure(0, weight=1)
        main_area.rowconfigure(0, weight=1)

        self.preview_splitter = ttk.PanedWindow(main_area, orient="vertical")
        self.preview_splitter.grid(row=0, column=0, sticky="nsew")

        preview_panel = ttk.Frame(self.preview_splitter, style="Panel.TFrame", padding=10)
        self.preview_panel = preview_panel
        preview_panel.columnconfigure(0, weight=1)
        preview_panel.rowconfigure(1, weight=1)
        preview_header = ttk.Frame(preview_panel, style="Panel.TFrame")
        preview_header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        preview_header.columnconfigure(0, weight=1)
        ttk.Label(preview_header, text="X-Axis vs Y-Axis preview", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(preview_header, text="Hide", command=self.toggle_preview).grid(row=0, column=1, sticky="e")
        self.canvas = tk.Canvas(preview_panel, background="#ffffff", highlightthickness=0)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda _event: self.draw_preview())

        gcode_panel = ttk.Frame(self.preview_splitter, style="Panel.TFrame", padding=10)
        gcode_panel.columnconfigure(0, weight=1)
        gcode_panel.rowconfigure(2, weight=1)
        gcode_header = ttk.Frame(gcode_panel, style="Panel.TFrame")
        gcode_header.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        gcode_header.columnconfigure(0, weight=1)
        ttk.Label(gcode_header, text="G-code", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        self.show_preview_button = ttk.Button(gcode_header, text="Show Preview", command=self.toggle_preview)
        text_frame = ttk.Frame(gcode_panel)
        text_frame.grid(row=2, column=0, sticky="nsew")
        text_frame.columnconfigure(0, weight=1)
        text_frame.rowconfigure(0, weight=1)
        self.gcode_text = tk.Text(text_frame, wrap="none", undo=False, font=("Consolas", 10), height=10)
        self.gcode_text.grid(row=0, column=0, sticky="nsew")
        yscroll = ttk.Scrollbar(text_frame, orient="vertical", command=self.gcode_text.yview)
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll = ttk.Scrollbar(text_frame, orient="horizontal", command=self.gcode_text.xview)
        xscroll.grid(row=1, column=0, sticky="ew")
        self.gcode_text.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.preview_splitter.add(preview_panel, weight=3)
        self.preview_splitter.add(gcode_panel, weight=2)

        ttk.Label(self, textvariable=self.status, style="Status.TLabel").grid(row=2, column=0, columnspan=2, sticky="ew")

    def _path_row(self, parent: ttk.Frame, row: int, label: str, variable: tk.StringVar, command) -> int:
        ttk.Label(parent, text=label, style="Panel.TLabel").grid(row=row, column=0, sticky="w", pady=5)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=5, padx=(8, 6))
        ttk.Button(parent, text="Browse", command=command).grid(row=row, column=2, sticky="e", pady=5)
        return row + 1

    def browse_svg(self) -> None:
        filename = filedialog.askopenfilename(
            title="Choose SVG or DXF File",
            filetypes=(("Vector files", "*.svg *.dxf"), ("SVG files", "*.svg"), ("DXF files", "*.dxf"), ("All files", "*.*")),
        )
        if filename:
            self.svg_path.set(filename)
            if not self.output_path.get().strip():
                self.output_path.set(str(Path(filename).with_suffix(".gcode")))
            self.generate_preview()

    def browse_output(self) -> None:
        filename = filedialog.asksaveasfilename(
            title="Save G-code",
            defaultextension=".gcode",
            filetypes=(("G-code files", "*.gcode *.nc *.tap"), ("All files", "*.*")),
        )
        if filename:
            self.output_path.set(filename)

    def open_sample(self) -> None:
        self.svg_path.set(str(Path("samples/square.svg")))
        self.output_path.set(str(Path("samples/square.gcode")))
        self.generate_preview()

    def _config(self) -> MachineConfig:
        return MachineConfig(
            feed_rate=float(self.feed_rate.get()),
            travel_z=float(self.travel_z.get()),
            cut_z=float(self.cut_z.get()),
            units=self.units.get(),
            curve_steps=max(1, int(float(self.curve_steps.get()))),
            scale=float(self.scale.get()),
            offset_x=float(self.offset_x.get()),
            offset_y=float(self.offset_y.get()),
            join_lines=self.join_lines.get(),
            mirror_x=self.mirror_x.get(),
            mirror_y=self.mirror_y.get(),
            rotate_degrees=float(self.rotate_degrees.get()),
            zero_origin=self.zero_origin.get(),
            one_way_axis=self.one_way_axis.get(),
        )
    

    def on_zoom(self, event) -> None:
        # Determine scroll direction
        if event.num == 4 or event.delta > 0:    # Zoom In
            factor = 1.2
        elif event.num == 5 or event.delta < 0:  # Zoom Out
            factor = 0.8
        else:
            factor = 1.0
            
        # Optional: Set limits so user doesn't zoom infinitely out or in
        new_zoom = self.zoom_scale * factor
        if 0.1 <= new_zoom <= 50.0:
            # Zoom relative to current mouse pointer location
            mouse_x = event.x
            mouse_y = event.y
            
            self.pan_x = mouse_x - (mouse_x - self.pan_x) * factor
            self.pan_y = mouse_y - (mouse_y - self.pan_y) * factor
            self.zoom_scale = new_zoom
            self.draw_preview()

    def start_pan(self, event) -> None:
        self.drag_start_x = event.x
        self.drag_start_y = event.y

    def pan(self, event) -> None:
        # Calculate how far mouse has moved
        dx = event.x - self.drag_start_x
        dy = event.y - self.drag_start_y
        
        # Update offsets
        self.pan_x += dx
        self.pan_y += dy
        
        # Reset starting point for next delta calculation
        self.drag_start_x = event.x
        self.drag_start_y = event.y
        
        self.draw_preview()


    def toggle_preview(self) -> None:
        if self.preview_panel is None:
            return
        if self.preview_visible.get():
            self.preview_splitter.forget(self.preview_panel)
            self.show_preview_button.grid(row=0, column=1, sticky="e")
            self.preview_visible.set(False)
        else:
            self.preview_splitter.insert(0, self.preview_panel, weight=3)
            self.show_preview_button.grid_remove()
            self.preview_visible.set(True)
            self.draw_preview()


    def generate_preview(self) -> None:
        try:
            file_path = Path(self.svg_path.get().strip())
            config = self._config()
            raw_polylines = file_to_polylines(file_path, config.curve_steps)
            self.preview_polylines = transform_polylines(raw_polylines, config)
            self.preview_travels = self._travel_segments(self.preview_polylines)
            self.current_gcode = convert_file_to_gcode(file_path, config)
        except Exception as exc:  # UI boundary: show parse/config errors instead of crashing.
            self.preview_polylines = []
            self.preview_travels = []
            self.current_gcode = ""
            self.gcode_text.delete("1.0", "end")
            self.draw_preview()
            self.status.set(f"Error: {exc}")
            return

        self.gcode_text.delete("1.0", "end")
        self.gcode_text.insert("1.0", self.current_gcode)
        self.draw_preview()
        line_count = len([line for line in self.current_gcode.splitlines() if line.strip()])
        self.status.set(
            f"Ready: {len(self.preview_polylines)} cut path(s), "
            f"{len(self.preview_travels)} travel move(s), {line_count} G-code line(s)."
        )

    def _travel_segments(self, polylines: list[Polyline]) -> list[TravelSegment]:
        segments: list[TravelSegment] = []
        previous_end: Point | None = (0.0, 0.0)
        for polyline in polylines:
            if len(polyline) < 2:
                continue
            if previous_end is not None and previous_end != polyline[0]:
                segments.append((previous_end, polyline[0]))
            previous_end = polyline[-1]
        return segments




    def draw_preview(self) -> None:
        self.canvas.delete("all")
        polylines = self.preview_polylines
        travels = self.preview_travels if self.show_travel.get() else []
        width = max(1, self.canvas.winfo_width())
        height = max(1, self.canvas.winfo_height())
        padding = 45

        self.canvas.create_rectangle(0, 0, width, height, fill="#ffffff", outline="")
        if not polylines:
            self.canvas.create_text(width / 2, height / 2, text="No preview", fill="#7b8794", font=("Segoe UI", 12))
            return

        # Calculate initial fit bounding box
        points = [point for polyline in polylines for point in polyline]
        if travels:
            points.extend(point for segment in travels for point in segment)
        min_x = min(x for x, _ in points)
        max_x = max(x for x, _ in points)
        min_y = min(y for _, y in points)
        max_y = max(y for _, y in points)
        span_x = max(max_x - min_x, 1.0)
        span_y = max(max_y - min_y, 1.0)
        
        # Base auto-fit variables
        base_scale = min((width - padding * 2) / span_x, (height - padding * 2) / span_y)
        base_origin_x = (width - span_x * base_scale) / 2
        base_origin_y = (height - span_y * base_scale) / 2

        # Modified mapping function incorporating self.zoom_scale and self.pan_x/y
        def map_point(point: tuple[float, float]) -> tuple[float, float]:
            x, y = point
            # 1. Map to default fitting coordinates
            fit_x = base_origin_x + (x - min_x) * base_scale
            fit_y = height - (base_origin_y + (y - min_y) * base_scale)
            
            # 2. Apply interactive zoom & pan modifiers
            zoomed_x = fit_x * self.zoom_scale + self.pan_x
            zoomed_y = fit_y * self.zoom_scale + self.pan_y
            return (zoomed_x, zoomed_y)

        # --- Static Overlays (Unchanged by Zoom) ---
        grid_color = "#edf1f5"
        axis_color = "#9aa5b1"
        for i in range(1, 5):
            gx = width * i / 5
            gy = height * i / 5
            self.canvas.create_line(gx, 0, gx, height, fill=grid_color)
            self.canvas.create_line(0, gy, width, gy, fill=grid_color)

        self.canvas.create_line(padding, height - padding, width - padding, height - padding, fill=axis_color, arrow="last")
        self.canvas.create_line(padding, height - padding, padding, padding, fill=axis_color, arrow="last")
        self.canvas.create_text(width - padding, height - padding + 16, text="X-Axis", anchor="e", fill="#52606d", font=("Segoe UI", 9))
        self.canvas.create_text(padding + 8, padding, text="Y-Axis", anchor="w", fill="#52606d", font=("Segoe UI", 9))

        # --- Dynamic Elements (Transformed by map_point) ---
        if travels:
            for start, end in travels:
                start_x, start_y = map_point(start)
                end_x, end_y = map_point(end)
                self.canvas.create_line(start_x, start_y, end_x, end_y, fill="#ef4444", width=2, dash=(7, 5), arrow="last")

        colors = ("#0f766e", "#2563eb", "#b45309", "#7c3aed")
        for index, polyline in enumerate(polylines):
            mapped = [coord for point in polyline for coord in map_point(point)]
            if len(mapped) >= 4:
                self.canvas.create_line(*mapped, fill=colors[index % len(colors)], width=2, capstyle="round", joinstyle="round")
                start_x, start_y = map_point(polyline[0])
                self.canvas.create_oval(start_x - 4, start_y - 4, start_x + 4, start_y + 4, fill="#111827", outline="")

        # Physical origin marker zooms along with paths
        origin_x, origin_y = map_point((0.0, 0.0))
        self.canvas.create_oval(origin_x - 5, origin_y - 5, origin_x + 5, origin_y + 5, outline="#ef4444", width=2)
        self.canvas.create_text(origin_x + 8, origin_y - 8, text="0,0", anchor="sw", fill="#ef4444", font=("Segoe UI", 9))

        # --- Legend Overlay (Static Positions) ---
        bounds = f"X {min_x:.2f}..{max_x:.2f}   Y {min_y:.2f}..{max_y:.2f}"
        self.canvas.create_text(12, 12, text=bounds, anchor="nw", fill="#52606d", font=("Segoe UI", 9))
        self.canvas.create_line(12, 34, 46, 34, fill="#0f766e", width=2)
        self.canvas.create_text(54, 34, text="Cut", anchor="w", fill="#52606d", font=("Segoe UI", 9))
        self.canvas.create_line(96, 34, 130, 34, fill="#ef4444", width=2, dash=(7, 5), arrow="last")
        self.canvas.create_text(138, 34, text="Travel", anchor="w", fill="#52606d", font=("Segoe UI", 9))
    def save_gcode(self) -> None:
        if not self.current_gcode:
            self.generate_preview()
        if not self.current_gcode:
            return

        output = Path(self.output_path.get().strip())
        if not output:
            self.browse_output()
            output = Path(self.output_path.get().strip())
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(self.current_gcode, encoding="utf-8")
        except OSError as exc:
            messagebox.showerror("Save failed", str(exc))
            self.status.set(f"Error: {exc}")
            return
        self.status.set(f"Saved: {output}")


def main() -> None:
    app = SvgGcodeApp()
    app.mainloop()


if __name__ == "__main__":
    main()
