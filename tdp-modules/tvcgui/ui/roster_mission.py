"""Single Mission Mode roster selector. Commands are marshalled to main."""
import tkinter as tk
from tkinter import ttk
from tvcgui.core.tk_host import tk_call

SLOTS = ("P1-C1", "P1-C2", "P2-C1", "P2-C2")
_window = None


def open_mission_roster(names, active, choose):
    def create(master):
        global _window
        if _window is None or not _window.winfo_exists():
            _window = tk.Toplevel(master)
            _window.title("Mission Mode — roster")
            _window.minsize(380, 230)
        win = _window
        for child in win.winfo_children():
            child.destroy()
        frame = ttk.Frame(win, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Mission Mode", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Select the fighter to train. Only one mission owner is active.",
                  wraplength=355).pack(anchor="w", pady=(3, 8))
        for slot in SLOTS:
            name = names.get(slot) or "Empty"
            button = ttk.Button(frame, text=f"{slot} · {name}" + ("  [Active]" if slot == active else ""),
                                command=lambda slot=slot: choose(slot))
            button.pack(fill="x", pady=2)
            if not names.get(slot) or slot == active:
                button.state(["disabled"])
        ttk.Button(frame, text="Turn Mission Mode off", command=lambda: choose(None),
                   state="normal" if active else "disabled").pack(fill="x", pady=(8, 0))
        win.deiconify()
        win.lift()
    tk_call(create)
