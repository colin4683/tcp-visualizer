"""Tkinter interface and canvas visualization for the TCP simulation."""

import tkinter as tk
from tkinter import messagebox, ttk

from protocol import Packet
from simulation import Simulation, SimulationConfig, parse_number_set


BACKGROUND = "#eef2f7"
SURFACE = "#ffffff"
INK = "#172033"
MUTED = "#667085"
BLUE = "#2563eb"
ACK_PURPLE = "#7c3aed"
GREEN = "#16a34a"
ORANGE = "#ea580c"
RED = "#dc2626"
GRAY = "#cbd5e1"
WINDOW = "#f59e0b"


class TcpSimulatorApp:
    """Own the application widgets and drive the simulation with Tkinter ticks."""

    TICK_MS = 50

    def __init__(self, root: tk.Tk) -> None:
        """Initialize window state, default settings, widgets, and close handling."""
        self.root = root
        self.root.title("Simplified TCP-like Protocol")
        self.root.geometry("1120x900")
        self.root.minsize(900, 760)
        self.root.configure(bg=BACKGROUND)

        self.simulation: Simulation | None = None
        self.running = False
        self.after_id: str | None = None
        self.displayed_event_count = 0

        self.total_packets_var = tk.StringVar(value="8")
        self.window_size_var = tk.StringVar(value="4")
        self.delay_var = tk.StringVar(value="800")
        self.timeout_var = tk.StringVar(value="2500")
        self.lost_data_var = tk.StringVar(value="2")
        self.lost_ack_var = tk.StringVar(value="")
        self.fast_retransmit_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Ready")
        self.time_var = tk.StringVar(value="Simulation time: 0 ms")

        self._configure_styles()
        self._build_layout()
        self._render()
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _configure_styles(self) -> None:
        """Define the shared colors, fonts, and spacing used by ttk widgets."""
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background=BACKGROUND)
        style.configure("Surface.TFrame", background=SURFACE)
        style.configure("TLabel", background=BACKGROUND, foreground=INK)
        style.configure("Surface.TLabel", background=SURFACE, foreground=INK)
        style.configure(
            "Title.TLabel",
            background=BACKGROUND,
            foreground=INK,
            font=("Segoe UI", 20, "bold"),
        )
        style.configure(
            "Subtitle.TLabel",
            background=BACKGROUND,
            foreground=MUTED,
            font=("Segoe UI", 10),
        )
        style.configure(
            "Status.TLabel",
            background=SURFACE,
            foreground=BLUE,
            font=("Segoe UI", 10, "bold"),
        )
        style.configure("TButton", font=("Segoe UI", 9, "bold"), padding=(12, 7))
        style.configure("Primary.TButton", background=BLUE, foreground="white")
        style.map("Primary.TButton", background=[("active", "#1d4ed8")])
        style.configure("TLabelframe", background=SURFACE, borderwidth=1)
        style.configure(
            "TLabelframe.Label",
            background=SURFACE,
            foreground=INK,
            font=("Segoe UI", 10, "bold"),
        )

    def _build_layout(self) -> None:
        """Create settings, controls, network canvas, log, and statistics panels."""
        shell = ttk.Frame(self.root, padding=(20, 16))
        shell.pack(fill="both", expand=True)

        header = ttk.Frame(shell)
        header.pack(fill="x", pady=(0, 12))
        ttk.Label(header, text="Simplified TCP-like Protocol", style="Title.TLabel").pack(
            anchor="w"
        )

        controls = ttk.LabelFrame(shell, text="Simulation settings", padding=12)
        controls.pack(fill="x", pady=(0, 12))
        self._add_field(controls, "Packets", self.total_packets_var, 0, 0, 8)
        self._add_field(controls, "Window size", self.window_size_var, 0, 1, 8)
        self._add_field(controls, "Delay (ms)", self.delay_var, 0, 2, 10)
        self._add_field(controls, "Timeout (ms)", self.timeout_var, 0, 3, 10)
        self._add_field(controls, "Lose data", self.lost_data_var, 0, 4, 12)
        self._add_field(controls, "Lose ACKs", self.lost_ack_var, 0, 5, 12)

        button_frame = ttk.Frame(controls, style="Surface.TFrame")
        button_frame.grid(row=1, column=0, columnspan=6, sticky="ew", pady=(12, 0))
        ttk.Button(
            button_frame,
            text="Start",
            style="Primary.TButton",
            command=self.start,
        ).pack(side="left")
        ttk.Button(button_frame, text="Pause", command=self.pause).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(button_frame, text="Step", command=self.step).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(button_frame, text="Reset", command=self.reset).pack(
            side="left", padx=(8, 0)
        )
        ttk.Checkbutton(
            button_frame,
            text="Fast retransmit (3 duplicate ACKs)",
            variable=self.fast_retransmit_var,
            command=self._toggle_fast_retransmit,
        ).pack(side="left", padx=(18, 0))
        ttk.Label(button_frame, textvariable=self.status_var, style="Status.TLabel").pack(
            side="right"
        )
        ttk.Label(button_frame, textvariable=self.time_var, style="Surface.TLabel").pack(
            side="right", padx=(18, 18)
        )

        visual_frame = ttk.LabelFrame(shell, text="Simulated network", padding=8)
        visual_frame.pack(fill="both", expand=True, pady=(0, 12))
        self.canvas = tk.Canvas(
            visual_frame,
            height=390,
            bg=SURFACE,
            highlightthickness=0,
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _event: self._render())

        lower = ttk.Frame(shell)
        lower.pack(fill="both")
        lower.columnconfigure(0, weight=3)
        lower.columnconfigure(1, weight=1)

        log_frame = ttk.LabelFrame(lower, text="Event log", padding=8)
        log_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.event_log = tk.Text(
            log_frame,
            height=8,
            bg="#111827",
            fg="#d1fae5",
            insertbackground="white",
            font=("Consolas", 9),
            relief="flat",
            padx=8,
            pady=8,
            state="disabled",
        )
        log_scrollbar = ttk.Scrollbar(
            log_frame,
            orient="vertical",
            command=self.event_log.yview,
        )
        self.event_log.configure(yscrollcommand=log_scrollbar.set)
        self.event_log.pack(side="left", fill="both", expand=True)
        log_scrollbar.pack(side="right", fill="y")

        stats_frame = ttk.LabelFrame(lower, text="Live statistics", padding=12)
        stats_frame.grid(row=0, column=1, sticky="nsew")
        self.statistics_label = ttk.Label(
            stats_frame,
            text=self._statistics_text(),
            style="Surface.TLabel",
            justify="left",
            font=("Segoe UI", 9),
        )
        self.statistics_label.pack(anchor="nw")

    def _add_field(
        self,
        parent: ttk.LabelFrame,
        label: str,
        variable: tk.StringVar,
        row: int,
        column: int,
        width: int,
    ) -> None:
        """Add one labeled text field to the simulation settings grid."""
        frame = ttk.Frame(parent, style="Surface.TFrame")
        frame.grid(row=row, column=column, sticky="w", padx=(0, 14))
        ttk.Label(frame, text=label, style="Surface.TLabel").pack(anchor="w")
        entry = ttk.Entry(frame, textvariable=variable, width=width)
        entry.pack(anchor="w", pady=(4, 0))

    def start(self) -> None:
        """Create a new run when needed, then start or resume automatic ticks."""
        if self.simulation is None or self.simulation.complete:
            if not self._create_simulation():
                return
        if self.running:
            return
        self.running = True
        self.status_var.set("Running")
        self._schedule_tick()

    def pause(self) -> None:
        """Stop automatic ticks without changing the current protocol state."""
        self.running = False
        self._cancel_tick()
        if self.simulation is not None and not self.simulation.complete:
            self.status_var.set("Paused")

    def step(self) -> None:
        """Pause automatic playback and advance virtual time by one tick."""
        self.pause()
        if self.simulation is None or self.simulation.complete:
            if not self._create_simulation():
                return
        self.simulation.advance(self.TICK_MS)
        self.status_var.set("Complete" if self.simulation.complete else "Paused after step")
        self._update_display()

    def reset(self) -> None:
        """Cancel playback and clear all simulation, log, and visual state."""
        self.running = False
        self._cancel_tick()
        self.simulation = None
        self.displayed_event_count = 0
        self.status_var.set("Ready")
        self.time_var.set("Simulation time: 0 ms")
        self.event_log.configure(state="normal")
        self.event_log.delete("1.0", "end")
        self.event_log.configure(state="disabled")
        self._update_display()

    def _create_simulation(self) -> bool:
        """Validate UI values and build a fresh simulation from those settings."""
        try:
            config = SimulationConfig(
                total_packets=int(self.total_packets_var.get()),
                window_size=int(self.window_size_var.get()),
                propagation_delay=int(self.delay_var.get()),
                timeout_interval=int(self.timeout_var.get()),
                lost_data_packets=parse_number_set(
                    self.lost_data_var.get(),
                    "Lost data packets",
                ),
                lost_acknowledgments=parse_number_set(
                    self.lost_ack_var.get(),
                    "Lost ACKs",
                ),
                fast_retransmit_enabled=self.fast_retransmit_var.get(),
            )
            config.validate()
        except ValueError as error:
            messagebox.showerror("Invalid configuration", str(error), parent=self.root)
            return False

        self.simulation = Simulation(config)
        self.simulation.start()
        self.displayed_event_count = 0
        self.event_log.configure(state="normal")
        self.event_log.delete("1.0", "end")
        self.event_log.configure(state="disabled")
        self._update_display()
        return True

    def _toggle_fast_retransmit(self) -> None:
        """Apply the fast retransmit checkbox to a run already in progress."""
        if self.simulation is None or self.simulation.complete:
            return
        self.simulation.set_fast_retransmit(self.fast_retransmit_var.get())
        self._update_display()

    def _schedule_tick(self) -> None:
        """Ask Tkinter to call the simulation tick after one real-time interval."""
        self._cancel_tick()
        self.after_id = self.root.after(self.TICK_MS, self._tick)

    def _cancel_tick(self) -> None:
        """Cancel the pending Tkinter callback so paused time cannot advance."""
        if self.after_id is not None:
            self.root.after_cancel(self.after_id)
            self.after_id = None

    def _tick(self) -> None:
        """Advance virtual time, refresh the UI, and schedule the next tick."""
        self.after_id = None
        if not self.running or self.simulation is None:
            return

        # One 50 ms real-time callback advances virtual time by the same amount.
        # Pause works because it stops these callbacks from being scheduled.
        self.simulation.advance(self.TICK_MS)
        self._update_display()

        if self.simulation.complete:
            self.running = False
            self.status_var.set("Transfer complete")
            return
        self._schedule_tick()

    def _update_display(self) -> None:
        """Refresh time, log, statistics, and every canvas element from state."""
        if self.simulation is not None:
            self.time_var.set(f"Simulation time: {self.simulation.current_time} ms")
            self._append_new_events()
        self.statistics_label.configure(text=self._statistics_text())
        self._render()

    def _append_new_events(self) -> None:
        """Append unseen simulation messages without rebuilding the whole log."""
        if self.simulation is None:
            return
        new_events = self.simulation.events[self.displayed_event_count :]
        if not new_events:
            return
        self.event_log.configure(state="normal")
        for event in new_events:
            self.event_log.insert("end", event + "\n")
        self.event_log.see("end")
        self.event_log.configure(state="disabled")
        self.displayed_event_count = len(self.simulation.events)

    def _statistics_text(self) -> str:
        """Format live counters for the statistics panel."""
        if self.simulation is None:
            return (
                "Delivered: 0\n"
                "Data transmissions: 0\n"
                "ACK transmissions: 0\n"
                "Retransmissions: 0\n"
                "Fast retransmits: 0\n"
                "Timeout retransmits: 0\n"
                "Data lost: 0\n"
                "ACKs lost: 0"
            )
        simulation = self.simulation
        return (
            f"Delivered: {len(simulation.receiver.delivered_packets)} / "
            f"{simulation.config.total_packets}\n"
            f"Data transmissions: {simulation.data_transmissions}\n"
            f"ACK transmissions: {simulation.acknowledgment_transmissions}\n"
            f"Retransmissions: {simulation.retransmissions}\n"
            f"Fast retransmits: {simulation.fast_retransmissions}\n"
            f"Timeout retransmits: {simulation.timeout_retransmissions}\n"
            f"Data lost: {len(simulation.channel.data_packets_lost)}\n"
            f"ACKs lost: {len(simulation.channel.acknowledgments_lost)}"
        )

    def _render(self) -> None:
        """Redraw the network lanes, endpoint state, packets, and sender window."""
        canvas = self.canvas
        # The canvas is a projection of current simulation state, so clearing
        # and redrawing it cannot change protocol behavior.
        canvas.delete("all")
        width = max(canvas.winfo_width(), 820)
        sender_x = 28
        receiver_x = width - 148
        node_width = 120
        lane_start = sender_x + node_width + 18
        lane_end = receiver_x - 18

        self._draw_node(sender_x, 58, node_width, 210, "SENDER")
        self._draw_node(receiver_x, 58, node_width, 210, "RECEIVER")

        canvas.create_line(
            lane_start,
            130,
            lane_end,
            130,
            fill="#93c5fd",
            width=3,
            arrow="last",
        )
        canvas.create_text(
            (lane_start + lane_end) / 2,
            68,
            text="DATA SEGMENTS",
            fill=MUTED,
            font=("Segoe UI", 8, "bold"),
        )
        canvas.create_line(
            lane_end,
            225,
            lane_start,
            225,
            fill="#c4b5fd",
            width=3,
            arrow="last",
        )
        canvas.create_text(
            (lane_start + lane_end) / 2,
            181,
            text="CUMULATIVE ACKS",
            fill=MUTED,
            font=("Segoe UI", 8, "bold"),
        )

        if self.simulation is not None:
            self._draw_in_flight_packets(lane_start, lane_end)
            self._draw_loss_markers(lane_start, lane_end)
            expected = self.simulation.receiver.expected_sequence_number
            base = self.simulation.sender.base
            canvas.create_text(
                sender_x + node_width / 2,
                155,
                text=f"Base: {base}",
                fill=INK,
                font=("Segoe UI", 10, "bold"),
            )
            canvas.create_text(
                sender_x + node_width / 2,
                181,
                text=f"Dup ACKs: {self.simulation.sender.duplicate_ack_count}/3",
                fill=INK,
                font=("Segoe UI", 9, "bold"),
            )
            fast_state = (
                "Fast RTX: ON"
                if self.simulation.sender.fast_retransmit_enabled
                else "Fast RTX: OFF"
            )
            canvas.create_text(
                sender_x + node_width / 2,
                207,
                text=fast_state,
                fill=GREEN if self.simulation.sender.fast_retransmit_enabled else MUTED,
                font=("Segoe UI", 8, "bold"),
            )
            canvas.create_text(
                receiver_x + node_width / 2,
                155,
                text=f"Expecting: {expected}",
                fill=INK,
                font=("Segoe UI", 10, "bold"),
            )
        else:
            canvas.create_text(
                width / 2,
                150,
                text="Press Start to send packets through the channel",
                fill=MUTED,
                font=("Segoe UI", 11),
            )

        self._draw_sender_window(width)

    def _draw_node(self, x: float, y: float, width: float, height: float, label: str) -> None:
        """Draw one sender or receiver endpoint box on the network canvas."""
        self.canvas.create_rectangle(
            x,
            y,
            x + width,
            y + height,
            fill="#f8fafc",
            outline="#94a3b8",
            width=2,
        )
        self.canvas.create_text(
            x + width / 2,
            y + 30,
            text=label,
            fill=INK,
            font=("Segoe UI", 11, "bold"),
        )

    def _draw_in_flight_packets(self, lane_start: float, lane_end: float) -> None:
        """Place moving packet markers according to their remaining channel delay."""
        if self.simulation is None:
            return
        delay = self.simulation.config.propagation_delay
        current_time = self.simulation.current_time

        for in_flight in self.simulation.channel.in_flight_packets:
            # Progress converts virtual channel time into a position from zero
            # at the source to one at the destination.
            elapsed = delay - (in_flight.arrival_time - current_time)
            progress = max(0.0, min(1.0, elapsed / delay))
            packet = in_flight.packet
            if packet.packet_type == "DATA":
                x = lane_start + (lane_end - lane_start) * progress
                y = 130 + ((in_flight.order % 4) - 1.5) * 24
                if packet.retransmission_reason == "fast":
                    label = f"FAST {packet.sequence_number}"
                elif packet.is_retransmission:
                    label = f"RTX {packet.sequence_number}"
                else:
                    label = f"SEQ {packet.sequence_number}"
                color = ORANGE if packet.is_retransmission else BLUE
            else:
                x = lane_end - (lane_end - lane_start) * progress
                y = 225 + ((in_flight.order % 3) - 1) * 26
                label = f"ACK {packet.acknowledgment_number}"
                color = ACK_PURPLE
            self._draw_packet_marker(x, y, label, color)

    def _draw_loss_markers(self, lane_start: float, lane_end: float) -> None:
        """Temporarily draw configured losses as red packet markers and crosses."""
        if self.simulation is None:
            return
        visible_for = max(self.simulation.config.propagation_delay, 600)
        current_time = self.simulation.current_time

        for marker in self.simulation.loss_markers:
            age = current_time - marker.lost_at
            if not 0 <= age <= visible_for:
                continue
            packet = marker.packet
            progress = min(0.58, age / visible_for)
            if packet.packet_type == "DATA":
                x = lane_start + (lane_end - lane_start) * progress
                sequence_number = packet.sequence_number or 0
                y = 130 + ((sequence_number % 4) - 1.5) * 24
                label = f"SEQ {packet.sequence_number} LOST"
            else:
                x = lane_end - (lane_end - lane_start) * progress
                acknowledgment_number = packet.acknowledgment_number or 0
                y = 225 + ((acknowledgment_number % 3) - 1) * 26
                label = f"ACK {packet.acknowledgment_number} LOST"
            self._draw_packet_marker(x, y, label, RED)
            self.canvas.create_line(x - 8, y - 18, x + 8, y - 4, fill=RED, width=3)
            self.canvas.create_line(x + 8, y - 18, x - 8, y - 4, fill=RED, width=3)

    def _draw_packet_marker(self, x: float, y: float, label: str, color: str) -> None:
        """Draw one labeled data, ACK, loss, or retransmission marker."""
        marker_width = max(58, len(label) * 7 + 12)
        self.canvas.create_rectangle(
            x - marker_width / 2,
            y - 12,
            x + marker_width / 2,
            y + 12,
            fill=color,
            outline="white",
            width=2,
        )
        self.canvas.create_text(
            x,
            y,
            text=label,
            fill="white",
            font=("Segoe UI", 8, "bold"),
        )

    def _draw_sender_window(self, width: int) -> None:
        """Draw packet status cells and highlight the active sender window."""
        if self.simulation is not None:
            total_packets = self.simulation.config.total_packets
        else:
            try:
                total_packets = int(self.total_packets_var.get())
            except ValueError:
                total_packets = 8
        total_packets = max(1, min(total_packets, 30))
        start_x = 40
        available_width = width - 80
        gap = 4
        box_width = min(42, (available_width - gap * (total_packets - 1)) / total_packets)
        box_width = max(18, box_width)
        row_width = total_packets * box_width + (total_packets - 1) * gap
        start_x = max(40, (width - row_width) / 2)
        y = 310

        self.canvas.create_text(
            start_x,
            y - 25,
            text="SENDER WINDOW",
            anchor="w",
            fill=INK,
            font=("Segoe UI", 9, "bold"),
        )

        for sequence_number in range(total_packets):
            x = start_x + sequence_number * (box_width + gap)
            fill = GRAY
            outline = "#94a3b8"
            outline_width = 1

            if self.simulation is not None:
                sender = self.simulation.sender
                if sequence_number < sender.base:
                    fill = GREEN
                elif sequence_number in sender.unacknowledged_packets:
                    packet = sender.unacknowledged_packets[sequence_number]
                    fill = ORANGE if packet.is_retransmission else BLUE
                if sender.base <= sequence_number < sender.base + sender.window_size:
                    outline = WINDOW
                    outline_width = 3

            self.canvas.create_rectangle(
                x,
                y,
                x + box_width,
                y + 34,
                fill=fill,
                outline=outline,
                width=outline_width,
            )
            self.canvas.create_text(
                x + box_width / 2,
                y + 17,
                text=str(sequence_number),
                fill="white" if fill != GRAY else INK,
                font=("Segoe UI", 8, "bold"),
            )

        legend = "Green acknowledged    Blue in flight    Orange retransmitted    Gold border current window"
        self.canvas.create_text(
            width / 2,
            y + 55,
            text=legend,
            fill=MUTED,
            font=("Segoe UI", 8),
        )

    def _close(self) -> None:
        """Cancel the pending callback before destroying the Tkinter window."""
        self._cancel_tick()
        self.root.destroy()


def launch() -> None:
    """Create the root window and run Tkinter's event loop until the app closes."""
    root = tk.Tk()
    TcpSimulatorApp(root)
    root.mainloop()
