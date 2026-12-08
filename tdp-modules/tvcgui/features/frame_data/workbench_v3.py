"""Lean Frame Data workbench.

This module intentionally keeps the normal interaction path cache-only:
- no live polling
- no automatic background probe workers
- no eager native/raw rendering
- only one page of table rows exists in Tk at a time

Explicit projectile discovery uses a bounded one-shot worker only when requested.
All cached move fields remain reachable from the inspector. Expensive raw
containers are only materialized after an explicit user action.
"""

from __future__ import annotations

from .edit_history import tracked_call, EditHistory, session_history, SESSION_HISTORIES

import json
import math
import struct
import os
import threading
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from collections import defaultdict

from tvcgui.core.tk_host import tk_call
from tvcgui.core.paths import user_data_path
from tvcgui.features.combat.move_filters import filter_purged_moves_for_char

from .editors import FDCellEditorsMixin
from .binding import binding_from_row
from . import utils as U
from . import tree as fd_tree
from . import projectile_integration as FPI
from . import native_projectiles as NP
from . import projectile_engine as PE
from . import glossary as FDGlossary
from . import super_integration as FSI
from .patterns import (
    find_speed_mod_addr,
    find_attack_property_addr,
    fmt_attack_property,
    parse_attack_property,
    find_limb_stretch_packet,
    LIMB_STRETCH_SCAN_MAX,
)
from .write_helpers import (
    write_speed_mod_inline,
    write_u32_field_inline,
)
from .widgets import ask_integer_with_help, get_field_help, apply_titlebar_icon, raise_and_focus
from .timing_observations import apply_observations_to_scan_data
from . import patch_runtime as FDPatchRuntime
from .frame_map import build_map, export_map
from .focused_view import FocusedOverview, FULL_CORE, PROTECTION, atlas_markers, marker_text, protection_rows

try:
    from tvcgui.tools.scanners.bone_scanner import BoneScanner, scale_matrix_basis
except Exception:
    BoneScanner = None

try:
    from tvcgui.features.training.protection_profiler import apply_runtime_protection_observations
except Exception:
    apply_runtime_protection_observations = None



_LABEL_OVERRIDE_FILE = user_data_path("frame_data", "frame_data_label_overrides.json")
_CUSTOM_COLUMNS_FILE = user_data_path("frame_data", "frame_data_custom_columns.json")

def _load_json_dict(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _save_json_dict(path: str, data: dict) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except Exception:
        pass

def _load_custom_columns() -> list[str]:
    doc = _load_json_dict(_CUSTOM_COLUMNS_FILE)
    cols = doc.get("columns") if isinstance(doc, dict) else None
    out = ["move"]
    if isinstance(cols, list):
        for col in cols:
            col = str(col)
            if col and col not in out:
                out.append(col)
    return out

def _save_custom_columns(cols: list[str]) -> None:
    _save_json_dict(_CUSTOM_COLUMNS_FILE, {"columns": [c for c in cols if c != "move"]})

# The table itself only needs columns that are used by a focused comparison
# view or by one of the existing named editors. The inspector is schema-free
# and reads directly from the move dictionary.
_TABLE_VIEW_GROUPS = {
    "core": (
        "move", "startup", "active", "recovery", "damage", "hb_main", "hits", "active2",
        "hitstun", "blockstun", "hitstop", "adv_block_observed", "adv_block_derived",
        "adv_hit_derived", "meter", "invuln", "armor",
    ),
    "defense": (
        "move", "hits", "hitstun", "blockstun", "hitstop",
        "invuln", "guard_point", "armor", "counter", "baroque_probe",
    ),
    "cancel": (
        "move", "startup", "active", "recovery", "custom_cancel_window",
        "baroque_probe", "adv_block_observed", "adv_block_derived",
        "adv_hit_derived", "attack_property", "hit_reaction",
    ),
    "launch": (
        "move", "hits", "damage", "hit_reaction", "hit_result_flags",
        "kb_type", "launch_profile", "kb_unknown", "ground_kb_mode",
        "ground_kb", "ground_kb_y", "kb_x", "air_kb", "combo_kb_mod",
    ),
    "hitbox": (
        "move", "hb_main", "hb", "stretch_part", "stretch_len", "stretch_width", "stretch_height",
        "stretch_time", "hit_spark", "hits", "startup", "active",
    ),
    "projectile": tuple(dict.fromkeys((
        "move", "damage", "source", "proj_engine_route", "proj_speed", "proj_engine_contact_limit", "proj_engine_interval", "proj_engine_hitstun", "proj_engine_blockstun", "proj_engine_clash_class", "proj_hitstop_operand", "proj_raw_flags_a", "proj_raw_flags_b", "proj_accel", "proj_min_speed", "proj_max_speed", "proj_timer_init", "proj_radius", "proj_life", "proj_native_actions", "proj_native_owner", "source", "proj_native_secondary", "proj_native_refs", "kb_x", "air_kb", "proj_emit_count",
        *FPI.PROJECTILE_COLUMNS, "abs",
    ))),
    "super": tuple(dict.fromkeys((
        "move", "hits", "damage", "startup", "active", "recovery",
        *FSI.SUPER_DISPATCH_COLUMNS, "abs",
    ))),
    "research": (
        "move", "kind", "context", "source", "family_role", "table_rel",
        "native_definition_status", "native_field_op_count",
        "native_command_count", "generic_write_verified", "abs",
    ),
}

_TABLE_VIEW_GROUPS["full"] = tuple(dict.fromkeys(FULL_CORE + tuple(c for group in _TABLE_VIEW_GROUPS.values() for c in group)))

_VIEW_LABELS = {
    "full": "All fields",
    "core": "Frame data",
    "defense": "Defense",
    "cancel": "Cancels",
    "launch": "Launch / KB",
    "hitbox": "Bones and reach",
    "projectile": "Projectiles",
    "super": "Supers",
    "research": "Research",
    "custom": "Custom",
}
_LABEL_TO_VIEW = {v: k for k, v in _VIEW_LABELS.items()}
_STRETCH_FIELDS = {"stretch_len": "scale1", "stretch_width": "scale2",
                   "stretch_height": "scale3", "stretch_part": "part", "stretch_time": "timing"}

_STANDARD_EDITABLE = {
    "damage", "meter", "startup", "active", "active2",
    "hitstun", "blockstun", "hitstop", "hit_spark",
    "stretch_part", "stretch_len", "stretch_width", "stretch_height",
    "stretch_time", "post_link", "kb_type", "launch_profile",
    "kb_unknown", "ground_kb", "ground_kb_y", "kb_x", "air_kb",
    "combo_kb_mod", "hit_reaction", "hit_result_flags", "superbg",
    "hb_main", "hb", "speed_mod", "attack_property",
}

# Columns expected by the existing edit mixin are kept as logical columns even
# when hidden. This lets proven write handlers update the row without forcing a
# giant spreadsheet on screen.
_LOGICAL_COLUMNS = tuple(dict.fromkeys(
    [c for group in _TABLE_VIEW_GROUPS.values() for c in group]
    + list(_STANDARD_EDITABLE)
    + ["move", "kind", "context", "abs", "proj_dmg"]
))

_COLUMN_WIDTH = {
    "move": 250,
    "proj_native_actions": 210,
    "proj_native_owner": 100,
    "atlas_countdown": 190,
    "animation_total_frames": 100,
    "hits": 70,
    "damage": 88,
    "meter": 75,
    "startup": 78,
    "active": 90,
    "recovery": 86,
    "hitstun": 82,
    "blockstun": 88,
    "invuln": 150,
    "armor": 110,
    "hitstop": 75,
    "guard_point": 140,
    "counter": 110,
    "custom_cancel_window": 145,
    "baroque_probe": 140,
    "adv_block_observed": 125,
    "adv_block_derived": 125,
    "adv_hit_derived": 115,
    "attack_property": 140,
    "hit_reaction": 125,
    "hit_result_flags": 130,
    "kb_type": 115,
    "launch_profile": 120,
    "kb_unknown": 115,
    "ground_kb_mode": 120,
    "ground_kb": 105,
    "ground_kb_y": 105,
    "kb_x": 90,
    "air_kb": 90,
    "combo_kb_mod": 105,
    "hb_main": 125, "hb": 220,
    "hit_spark": 105,
    "stretch_part": 105,
    "stretch_len": 105,
    "stretch_width": 105,
    "stretch_height": 105,
    "stretch_time": 105,
    "kind": 90,
    "context": 260,
    "source": 150,
    "family_role": 135,
    "table_rel": 115,
    "native_definition_status": 150,
    "native_field_op_count": 100,
    "native_command_count": 100,
    "generic_write_verified": 120,
    "abs": 115,
}


_NATIVE_GUESSES = {
    0x0058: ("State/protection flags +0x0058", "guard-point/protection state bits"),
    0x01E8: ("Action state +0x01E8", "action handoff / action-state field"),
    0x0244: ("Guard height mask +0x0244", "Mid/High/Low guard-point acceptance mask"),
    0x1218: ("Phase timer +0x1218", "phase timer; protected phases also use it"),
    0x13CC: ("Input held +0x13CC", "held-input state"),
    0x13D0: ("Input pressed +0x13D0", "pressed-input state"),
    0x13D4: ("Input released +0x13D4", "released-input state"),
    0x13D8: ("Input buffered +0x13D8", "buffered-input state"),
    0x13DC: ("Input edge +0x13DC", "input edge / transition state"),
    0x444C: ("Baroque lockout +0x444C", "Baroque eligibility lockout, not the cancel window"),
    0x44A4: ("Combat/proration state +0x44A4", "combat-role / alternate proration lane; Baroque-related evidence"),
}
_NATIVE_PROTECTION_NEIGHBORS = {
    0x005C, 0x0060, 0x0064, 0x006C, 0x0074,
    0x4438, 0x4440, 0x4444, 0x4450, 0x4454, 0x4548,
}


def _native_identity(offset: int) -> tuple[str, str]:
    off = int(offset or 0)
    if off in _NATIVE_GUESSES:
        return _NATIVE_GUESSES[off]
    if off in _NATIVE_PROTECTION_NEIGHBORS:
        return (f"Unknown +0x{off:04X}", "protection/combat-state candidate")
    return (f"Unknown +0x{off:04X}", "unknown fighter-relative field")


def _empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().lower() in {"", "-", "none", "n/a", "not found"}
    if isinstance(value, (tuple, list, dict, set, bytes, bytearray)):
        return len(value) == 0
    return False


def _cheap_preview(value, limit: int = 240) -> str:
    """Never deeply stringify native containers during ordinary selection."""
    try:
        if value is None:
            return "not found"
        if isinstance(value, bool):
            return "True" if value else "False"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, float):
            return f"{value:g}"
        if isinstance(value, (bytes, bytearray, memoryview)):
            blob = bytes(value)
            head = blob[:24].hex(" ").upper()
            return f"<{len(blob)} bytes> {head}{' …' if len(blob) > 24 else ''}"
        if isinstance(value, dict):
            return f"<{len(value)} keys>"
        if isinstance(value, (list, tuple, set)):
            return f"<{len(value)} items>"
        text = str(value).replace("\r", " ").replace("\n", " ")
    except Exception:
        text = "<unprintable>"
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _fmt_addr(value) -> str:
    try:
        return f"0x{int(value) & 0xFFFFFFFF:08X}"
    except Exception:
        return ""


def _fmt_adv(v) -> str:
    if v is None or v == "":
        return ""
    try:
        return f"{int(v):+d}"
    except Exception:
        return str(v)


def _merge_profile_projectiles(moves, hits):
    """Materialize optional profile records without replacing existing editable rows."""
    rows = list(moves or ())

    def identity(hit):
        return (hit.get("addr"), hit.get("fmt"), hit.get("move"), hit.get("key"))

    seen = {identity(mv.get("_proj_hit") or {}) for mv in rows if FPI.is_projectile_row(mv)}
    valid = [hit for hit in (hits or ()) if isinstance(hit, dict) and isinstance(hit.get("addr"), int) and hit["addr"] > 0]
    for hit in FPI.with_projectile_emitters(valid):
        key = identity(hit)
        if key in seen:
            continue
        rows.append(FPI.projectile_row_from_hit(hit, len(rows)))
        seen.add(key)
    return rows


class LeanFrameDataWindow(FDCellEditorsMixin):
    PAGE_SIZE = 120

    def __init__(self, master, slot_label: str, target_slot: dict, *, roster_root=None, pane_parent=None):
        self.master = master
        self.slot_label = str(slot_label)
        self.target_slot = target_slot or {}
        self.root = roster_root if roster_root is not None else tk.Toplevel(master)
        self._pane_parent = pane_parent if pane_parent is not None else self.root
        self._embedded = roster_root is not None
        cname = str(self.target_slot.get("char_name") or "-")
        if not self._embedded:
            self.root.title(f"Frame Data Editor: {self.slot_label} ({cname})")
            width = min(1540, self.root.winfo_screenwidth() - 40)
            height = min(860, self.root.winfo_screenheight() - 90)
            self.root.geometry(f"{width}x{height}")
            self.root.minsize(min(width, 900), min(height, 550))
            try:
                apply_titlebar_icon(self.root, master)
            except Exception:
                pass
        try:
            fd_tree.configure_styles(self.root)
        except Exception:
            pass

        # IMPORTANT: references only. No deep copy and no live observation/probe
        # pass in this window.
        self.moves = filter_purged_moves_for_char(self.target_slot, self.target_slot.get("moves", []) or [])
        self.moves = _merge_profile_projectiles(self.moves, self.target_slot.get("profile_projectile_hits"))
        self._all_moves = list(self.moves)
        self._filtered_moves = list(self.moves)
        self._projectile_scanning = False
        self._page = 0
        self._item_to_move: dict[str, dict] = {}
        self.move_to_tree_item = self._item_to_move  # compatibility with editors
        self._selected_move: dict | None = None
        self._selected_item: str | None = None
        self._edit_history = EditHistory()
        self._dirty: set[tuple[int, str]] = set()
        self._dirty_refs: dict[tuple[int, str], tuple[dict, str]] = {}
        self._field_row_to_key: dict[str, str] = {}
        self._unknown_row_to_index: dict[str, int] = {}
        self._raw_key_by_row: dict[str, str] = {}
        self._native_word_row_to_offset: dict[str, int] = {}
        self._search_after = None
        self._closing = False
        self._label_overrides = _load_json_dict(_LABEL_OVERRIDE_FILE)
        self._custom_columns = _load_custom_columns()
        self._current_view_key = "full"
        self._layout = "Focused"
        self._logical_columns = list(_LOGICAL_COLUMNS)
        for _col in self._custom_columns:
            if _col not in self._logical_columns:
                self._logical_columns.append(_col)

        self._status_var = tk.StringVar(master=self.root, value="Cache-only editor ready")
        self._search_var = tk.StringVar(master=self.root, value="")
        self._view_var = tk.StringVar(master=self.root, value=_VIEW_LABELS["full"])
        self._scope_var = tk.StringVar(master=self.root, value="All")
        self._page_var = tk.StringVar(master=self.root, value="")
        self._selection_title_var = tk.StringVar(master=self.root, value="Select a move")
        self._selection_sub_var = tk.StringVar(master=self.root, value="No Dolphin reads occur when you browse.")
        self._field_search_var = tk.StringVar(master=self.root, value="")
        self._show_empty_var = tk.BooleanVar(master=self.root, value=False)
        self._raw_status_var = tk.StringVar(master=self.root, value="Select a cached raw field, then choose Preview or Load full.")

        self._build_ui()
        self._bind_events()
        self._apply_filters(reset_page=True)
        if not self._embedded:
            self.root.protocol("WM_DELETE_WINDOW", self._on_close)
            raise_and_focus(self.root)

    # ------------------------------------------------------------------ UI

    def _build_ui(self):
        outer = ttk.Frame(self._pane_parent)
        self._outer = outer
        if not self._embedded:
            outer.pack(fill="both", expand=True)
        outer.rowconfigure(2, weight=1)
        outer.columnconfigure(0, weight=1)

        title = ttk.Frame(outer, style="WorkbenchBar.TFrame", padding=(14, 9))
        title.grid(row=0, column=0, sticky="ew")
        title.columnconfigure(1, weight=1)
        ttk.Label(title, text="Frame Data", style="WorkbenchTitle.TLabel").grid(row=0, column=0, sticky="w")
        cname = str(self.target_slot.get("char_name") or "-")
        ttk.Label(title, text=f"{cname}  |  {self.slot_label}", style="WorkbenchSubtitle.TLabel").grid(row=0, column=1, sticky="w", padx=(12, 0))
        self._cached_count_var = tk.StringVar(master=self.root, value=f"Cached moves: {len(self._all_moves):,}")
        ttk.Label(title, textvariable=self._cached_count_var, style="BadgeGood.TLabel").grid(row=0, column=2, sticky="e")

        bar = ttk.Frame(outer, style="CommandBar.TFrame", padding=(8, 7))
        bar.grid(row=1, column=0, sticky="ew", pady=(1, 1))
        bar.columnconfigure(1, weight=1)
        ttk.Label(bar, text="Search", style="CommandLabel.TLabel").grid(row=0, column=0, padx=(0, 5))
        search = ttk.Entry(bar, textvariable=self._search_var)
        search.grid(row=0, column=1, sticky="ew", padx=(0, 7))
        self._search_entry = search
        ttk.Button(bar, text="Clear", style="Toolbar.TButton", command=self._clear_search).grid(row=0, column=2, padx=(0, 10))

        ttk.Label(bar, text="Rows", style="CommandLabel.TLabel").grid(row=0, column=3, padx=(0, 5))
        scope = ttk.Combobox(bar, textvariable=self._scope_var, state="readonly", width=13,
                             values=("All", "Normals", "Specials", "Supers", "Projectiles", "Legacy projectiles"))
        scope.grid(row=0, column=4, padx=(0, 10))
        self._scope_combo = scope

        ttk.Button(bar, text="◀", style="Toolbar.TButton", width=3, command=self._prev_page).grid(row=0, column=5)
        ttk.Label(bar, textvariable=self._page_var, style="CommandMuted.TLabel").grid(row=0, column=6, padx=7)
        ttk.Button(bar, text="▶", style="Toolbar.TButton", width=3, command=self._next_page).grid(row=0, column=7, padx=(0, 10))
        tools = ttk.Menubutton(bar, text="Tools")
        tools.grid(row=0, column=8, padx=(0, 6))
        menu = tk.Menu(tools, tearoff=False)
        menu.add_command(label="Glossary", command=lambda: FDGlossary.open_glossary(self.root))
        menu.add_command(label="Native cancels", command=self._open_native_cancels)
        menu.add_command(label="Atlas Move Timeline", command=self._open_atlas_evidence)
        menu.add_command(label="Legacy projectile candidates", command=lambda: self._open_projectile_table(legacy=True))
        menu.add_command(label="Scan projectile definition words (JSON)", command=self._scan_projectile_words)
        menu.add_command(label="Projectile script overrides", command=self._open_projectile_overrides)
        menu.add_command(label="Rescan native projectiles", command=self._rescan_native_projectiles)
        menu.add_command(label="Copy move address", command=self._copy_selected_address)
        menu.add_command(label="Save legacy semantic patch", command=self._save_patch)
        menu.add_command(label="Refresh display", command=self._refresh_selected_display)
        menu.add_command(label="Live bones and hitboxes", command=self._show_bones)
        menu.add_command(label="Advanced raw bone scanner", command=self._show_raw_bones)
        tools.configure(menu=menu)
        ttk.Button(bar, text="Undo", style="Toolbar.TButton", command=self._undo_edit).grid(row=0, column=9, padx=(0, 5))
        ttk.Button(bar, text="Reset to default", style="Toolbar.TButton", command=self._reset_edits).grid(row=0, column=10, padx=(0, 5))
        ttk.Button(bar, text="Export balance patch", style="ToolbarPrimary.TButton", command=self._export_balance_patch).grid(row=0, column=11)

        viewbar = ttk.Frame(bar, style="CommandBar.TFrame")
        viewbar.grid(row=1, column=0, columnspan=12, sticky="ew", pady=(7, 0))
        self._layout_var = tk.StringVar(master=self.root, value="Focused")
        for mode in ("Focused", "Full"):
            ttk.Radiobutton(viewbar, text=mode, value=mode, variable=self._layout_var, command=lambda m=mode: self._switch_layout(m)).pack(side="left", padx=(0, 7))
        ttk.Label(viewbar, text="Columns", style="CommandLabel.TLabel").pack(side="left", padx=(0, 6))
        view = ttk.Combobox(viewbar, textvariable=self._view_var, values=list(_VIEW_LABELS.values()),
                            state="readonly", width=18)
        view.pack(side="left", padx=(0, 8))
        view.bind("<<ComboboxSelected>>", lambda _e: self._change_view())
        self._view_combo = view
        view.configure(state="disabled")
        ttk.Button(viewbar, text="Projectiles", command=self._open_projectile_table).pack(side="left", padx=(0,5))
        ttk.Button(viewbar, text="Native cancels", command=self._open_native_cancels).pack(side="left", padx=(0,5))
        ttk.Button(viewbar, text="Glossary", command=lambda: FDGlossary.open_glossary(self.root)).pack(side="left", padx=(0,5))
        ttk.Button(viewbar, text="Geometry table", command=self._open_geometry_view).pack(side="left", padx=(0,5))
        ttk.Button(viewbar, text="Edit hitbox position / size", command=self._edit_selected_geometry).pack(side="left", padx=(0,5))
        ttk.Button(viewbar, text="Limb stretch", command=self._edit_selected_reach).pack(side="left", padx=(0,5))
        ttk.Button(viewbar, text="Bones / hurtboxes", command=self._show_bones).pack(side="left")

        panes = ttk.Panedwindow(outer, orient="horizontal")
        panes.grid(row=2, column=0, sticky="nsew")

        left = ttk.Frame(panes, padding=(5, 4, 3, 4))
        right = ttk.Frame(panes, padding=(3, 4, 5, 4))
        panes.add(left, weight=1)
        panes.add(right, weight=3)
        self._left_pane, self._right_pane = left, right
        self._panes = panes
        def split_on_open(event):
            if event.width > 1:
                if self._layout == "Focused" and len(panes.panes()) == 2:
                    panes.sashpos(0, min(350, round(event.width * 0.29)))
                panes.unbind("<Configure>", split_binding)
        split_binding = panes.bind("<Configure>", split_on_open)

        left.rowconfigure(0, weight=1)
        left.columnconfigure(0, weight=1)
        self.tree = ttk.Treeview(left, columns=tuple(self._logical_columns), show="headings", selectmode="browse")
        y = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        x = ttk.Scrollbar(left, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        y.grid(row=0, column=1, sticky="ns")
        x.grid(row=1, column=0, sticky="ew")
        for col in self._logical_columns:
            label = self._field_label(col)
            self.tree.heading(col, text=label)
            self.tree.column(col, width=_COLUMN_WIDTH.get(col, 105), minwidth=55, anchor="w" if col in {"move", "context", "source"} else "center", stretch=False)
        self._set_table_view("full")

        right.rowconfigure(1, weight=1)
        right.columnconfigure(0, weight=1)
        hero = ttk.Frame(right, style="InspectorHero.TFrame", padding=(11, 9))
        hero.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(hero, textvariable=self._selection_title_var, style="InspectorHeroTitle.TLabel", wraplength=520).pack(anchor="w")
        ttk.Label(hero, textvariable=self._selection_sub_var, style="InspectorHeroSub.TLabel", wraplength=520).pack(anchor="w", pady=(2, 0))

        nb = ttk.Notebook(right)
        nb.grid(row=1, column=0, sticky="nsew")
        self._notebook = nb

        map_tab = ttk.Frame(nb, padding=5)
        map_tab.rowconfigure(1, weight=1)
        map_tab.columnconfigure(0, weight=1)
        nb.add(map_tab, text="Frame map")
        ttk.Label(map_tab, text="Related cached phases and variants. Values are candidates; animation length is not confirmed action recovery.",
                  wraplength=520, justify="left").grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        map_columns = ("move", "action", "phase", "strength", "active", "active2", "animation", "recovery", "hitstun", "blockstun", "observed", "derived", "source")
        self.frame_map_tree = ttk.Treeview(map_tab, columns=map_columns, show="headings")
        my = ttk.Scrollbar(map_tab, orient="vertical", command=self.frame_map_tree.yview)
        mx = ttk.Scrollbar(map_tab, orient="horizontal", command=self.frame_map_tree.xview)
        self.frame_map_tree.configure(yscrollcommand=my.set, xscrollcommand=mx.set)
        self.frame_map_tree.grid(row=1, column=0, sticky="nsew")
        my.grid(row=1, column=1, sticky="ns")
        mx.grid(row=2, column=0, sticky="ew")
        for key, label, width in (("move", "Move", 150), ("action", "Action", 75), ("phase", "Phase", 115),
                                  ("strength", "Strength", 95), ("active", "Active candidate", 110),
                                  ("active2", "Later active candidate", 130), ("animation", "Clip frames", 90),
                                  ("recovery", "Recovery candidate", 120), ("hitstun", "Hitstun candidate", 110),
                                  ("blockstun", "Blockstun candidate", 120), ("observed", "Block adv observed", 120),
                                  ("derived", "Block adv derived", 120), ("source", "Source", 150)):
            self.frame_map_tree.heading(key, text=label)
            self.frame_map_tree.column(key, width=width, minwidth=60, stretch=False)
        ttk.Button(map_tab, text="Export map CSV", command=self._export_frame_map).grid(row=3, column=0, sticky="w", pady=(5, 0))
        self._frame_map_rows = []

        overview_tab = ttk.Frame(nb)
        self._overview_tab = overview_tab
        nb.insert(0, overview_tab, text="Overview")
        self._overview = FocusedOverview(overview_tab, self)

        # Fields tab
        fields_tab = ttk.Frame(nb)
        fields_tab.rowconfigure(1, weight=1)
        fields_tab.columnconfigure(0, weight=1)
        nb.insert(1, fields_tab, text="Move properties")
        self._fields_tab = fields_tab
        nb.select(overview_tab)
        fieldbar = ttk.Frame(fields_tab, padding=(5, 4))
        fieldbar.grid(row=0, column=0, columnspan=2, sticky="ew")
        fieldbar.columnconfigure(1, weight=1)
        ttk.Label(fieldbar, text="Find property").grid(row=0, column=0, padx=(0, 5))
        ttk.Entry(fieldbar, textvariable=self._field_search_var).grid(row=0, column=1, sticky="ew")
        ttk.Checkbutton(fieldbar, text="Show empty", variable=self._show_empty_var,
                        command=self._refresh_fields).grid(row=0, column=2, padx=(8, 0))
        self.fields_tree = ttk.Treeview(fields_tab, columns=("key", "value", "mode", "address"), show="tree headings", selectmode="browse")
        fy = ttk.Scrollbar(fields_tab, orient="vertical", command=self.fields_tree.yview)
        self.fields_tree.configure(yscrollcommand=fy.set)
        fx = ttk.Scrollbar(fields_tab, orient="horizontal", command=self.fields_tree.xview)
        self.fields_tree.configure(displaycolumns=("value", "mode", "address", "key"), xscrollcommand=fx.set)
        fx.grid(row=2, column=0, sticky="ew")
        self.fields_tree.grid(row=1, column=0, sticky="nsew")
        fy.grid(row=1, column=1, sticky="ns")
        self.fields_tree.heading("#0", text="Field")
        self.fields_tree.heading("key", text="Key")
        self.fields_tree.heading("value", text="Value")
        self.fields_tree.heading("mode", text="Mode")
        self.fields_tree.heading("address", text="Address")
        self.fields_tree.column("#0", width=180, minwidth=120, stretch=False)
        self.fields_tree.column("key", width=145, minwidth=100, stretch=False)
        self.fields_tree.column("value", width=245, minwidth=130, stretch=True)
        self.fields_tree.column("mode", width=58, minwidth=45, stretch=False, anchor="center")
        self.fields_tree.column("address", width=105, minwidth=95, stretch=False, anchor="center")
        fbtn = ttk.Frame(fields_tab, padding=(0, 5, 0, 0))
        fbtn.grid(row=3, column=0, columnspan=2, sticky="ew")
        ttk.Button(fbtn, text="Edit value", style="ToolbarPrimary.TButton", command=self._edit_selected_field).pack(side="left")
        ttk.Button(fbtn, text="Pin to table", style="Toolbar.TButton", command=self._pin_selected_field).pack(side="left", padx=(6, 0))
        more = ttk.Menubutton(fbtn, text="More actions")
        more.pack(side="left", padx=6)
        options = tk.Menu(more, tearoff=False)
        for label, command in (("Copy value", self._copy_selected_field_value),
                               ("Unpin from table", self._unpin_selected_field),
                               ("Relabel", self._relabel_selected_field),
                               ("Open raw data", self._open_selected_field_raw),
                               ("Edit backing memory", self._edit_selected_field_backing)):
            options.add_command(label=label, command=command)
        more.configure(menu=options)

        # Unknown/native tab
        native_tab = ttk.Frame(nb)
        self._native_tab = native_tab
        native_tab.rowconfigure(0, weight=1)
        native_tab.columnconfigure(0, weight=1)
        nb.add(native_tab, text="Unknown / Native")
        self.native_tree = ttk.Treeview(native_tab, columns=("offset", "raw", "signed", "float", "guess", "address"), show="headings", selectmode="browse")
        ny = ttk.Scrollbar(native_tab, orient="vertical", command=self.native_tree.yview)
        self.native_tree.configure(yscrollcommand=ny.set)
        self.native_tree.grid(row=0, column=0, sticky="nsew")
        ny.grid(row=0, column=1, sticky="ns")
        for col, label, width in (
            ("offset", "Field", 170), ("raw", "Raw", 95), ("signed", "Signed", 85),
            ("float", "Float", 90), ("guess", "Best guess", 220), ("address", "Operand addr", 105),
        ):
            self.native_tree.heading(col, text=label)
            self.native_tree.column(col, width=width, minwidth=70, stretch=(col == "guess"))
        nbtn = ttk.Frame(native_tab, padding=(0, 5, 0, 0))
        nbtn.grid(row=1, column=0, columnspan=2, sticky="ew")
        ttk.Button(nbtn, text="Edit raw operand", style="ToolbarPrimary.TButton", command=self._edit_selected_native_operand).pack(side="left")
        ttk.Button(nbtn, text="Copy operand addr", style="Toolbar.TButton", command=self._copy_native_operand_address).pack(side="left", padx=(6, 0))

        # Native words tab: every aligned 32-bit word in the cached native span,
        # including words no semantic decoder has claimed yet. This is the
        # deliberate "show me what we have NOT named" surface.
        words_tab = ttk.Frame(nb)
        words_tab.rowconfigure(0, weight=1)
        words_tab.columnconfigure(0, weight=1)
        nb.add(words_tab, text="Native Words")
        self._native_words_tab = words_tab
        self.native_words_tree = ttk.Treeview(words_tab, columns=("offset", "address", "raw", "signed", "float", "claim"), show="headings", selectmode="browse")
        wy = ttk.Scrollbar(words_tab, orient="vertical", command=self.native_words_tree.yview)
        self.native_words_tree.configure(yscrollcommand=wy.set)
        self.native_words_tree.grid(row=0, column=0, sticky="nsew")
        wy.grid(row=0, column=1, sticky="ns")
        for col, label, width in (
            ("offset", "Offset", 80), ("address", "Address", 105), ("raw", "Raw", 95),
            ("signed", "Signed", 85), ("float", "Float", 95), ("claim", "Claim / status", 300),
        ):
            self.native_words_tree.heading(col, text=label)
            self.native_words_tree.column(col, width=width, minwidth=65, stretch=(col == "claim"))
        wbtn = ttk.Frame(words_tab, padding=(0, 5, 0, 0))
        wbtn.grid(row=1, column=0, columnspan=2, sticky="ew")
        ttk.Button(wbtn, text="Edit word", style="ToolbarPrimary.TButton", command=self._edit_selected_native_word).pack(side="left")
        ttk.Button(wbtn, text="Copy address", style="Toolbar.TButton", command=self._copy_selected_native_word_address).pack(side="left", padx=(6, 0))
        ttk.Label(wbtn, text="Unknown means no current semantic field claims that word.", style="CommandMuted.TLabel").pack(side="left", padx=(12, 0))

        # Raw tab. Nothing heavy is materialized on row selection.
        raw_tab = ttk.Frame(nb)
        raw_tab.rowconfigure(1, weight=1)
        raw_tab.columnconfigure(0, weight=1)
        nb.add(raw_tab, text="Raw")
        self._raw_tab = raw_tab
        raw_top = ttk.Frame(raw_tab, padding=(0, 0, 0, 5))
        raw_top.grid(row=0, column=0, sticky="ew")
        raw_top.columnconfigure(0, weight=1)
        self.raw_combo = ttk.Combobox(raw_top, state="readonly")
        self.raw_combo.grid(row=0, column=0, sticky="ew")
        ttk.Button(raw_top, text="Preview", style="Toolbar.TButton", command=lambda: self._render_raw_selected(full=False)).grid(row=0, column=1, padx=(6, 0))
        ttk.Button(raw_top, text="Load full", style="ToolbarPrimary.TButton", command=lambda: self._render_raw_selected(full=True)).grid(row=0, column=2, padx=(6, 0))
        raw_frame = ttk.Frame(raw_tab)
        raw_frame.grid(row=1, column=0, sticky="nsew")
        raw_frame.rowconfigure(0, weight=1)
        raw_frame.columnconfigure(0, weight=1)
        self.raw_text = tk.Text(raw_frame, wrap="none", bg="#0F1724", fg="#E6EEF8", insertbackground="#FFFFFF", font=("Consolas", 9))
        ry = ttk.Scrollbar(raw_frame, orient="vertical", command=self.raw_text.yview)
        rx = ttk.Scrollbar(raw_frame, orient="horizontal", command=self.raw_text.xview)
        self.raw_text.configure(yscrollcommand=ry.set, xscrollcommand=rx.set)
        self.raw_text.grid(row=0, column=0, sticky="nsew")
        ry.grid(row=0, column=1, sticky="ns")
        rx.grid(row=1, column=0, sticky="ew")
        ttk.Label(raw_tab, textvariable=self._raw_status_var, style="CommandMuted.TLabel").grid(row=2, column=0, sticky="ew", pady=(4, 0))

        status = ttk.Label(outer, textvariable=self._status_var, style="Status.TLabel", anchor="w", padding=(7, 4))
        status.grid(row=3, column=0, sticky="ew")

    def _bind_events(self):
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", self._on_table_double_click)
        self.fields_tree.bind("<Double-1>", lambda _e: self._edit_selected_field())
        self.native_tree.bind("<Double-1>", lambda _e: self._edit_selected_native_operand())
        self.native_words_tree.bind("<Double-1>", lambda _e: self._edit_selected_native_word())
        self._notebook.bind("<<NotebookTabChanged>>", self._on_inspector_tab_changed)
        self._search_var.trace_add("write", lambda *_: self._debounce_filter())
        self._field_search_var.trace_add("write", lambda *_: self._refresh_fields())
        self._scope_combo.bind("<<ComboboxSelected>>", self._on_scope_selected)
        if not self._embedded:
            self._bind_shortcuts()

    def _bind_shortcuts(self):
        self.root.bind("<Control-z>", lambda _e: self._undo_edit())
        self.root.bind("<Control-f>", lambda _e: self._focus_search())
        self.root.bind("<Escape>", lambda _e: self._clear_search())

    # ------------------------------------------------------------ Model/filter

    def _focus_search(self):
        try:
            self._search_entry.focus_set()
            self._search_entry.selection_range(0, "end")
        except Exception:
            pass
        return "break"

    def _debounce_filter(self):
        if self._closing:
            return
        try:
            if self._search_after:
                self.root.after_cancel(self._search_after)
        except Exception:
            pass
        self._search_after = self.root.after(120, lambda: self._apply_filters(reset_page=True))

    def _clear_search(self):
        self._search_var.set("")
        self._apply_filters(reset_page=True)

    def _scope_accepts(self, mv: dict) -> bool:
        scope = self._scope_var.get()
        if scope == "All":
            return not FPI.is_projectile_row(mv) or bool((mv.get("_proj_hit") or {}).get("atlas_native"))
        try:
            if scope in ("Projectiles", "Legacy projectiles"):
                return FPI.is_projectile_row(mv) and bool((mv.get("_proj_hit") or {}).get("atlas_native")) == (scope == "Projectiles")
            if scope == "Supers":
                return bool(FSI.is_super_row(mv) or str(mv.get("kind") or "").lower() in {"super", "hyper"})
        except Exception:
            pass
        kind = str(mv.get("kind") or "").lower()
        if scope == "Specials":
            return kind == "special"
        if scope == "Normals":
            return kind in {"", "normal", "hit"} and not FPI.is_projectile_row(mv) and not FSI.is_super_row(mv)
        return True

    def _search_text_for_move(self, mv: dict) -> str:
        aid = mv.get("id")
        parts = [
            mv.get("move_name"), mv.get("pretty_name"), mv.get("action_name"),
            mv.get("kind"), mv.get("family_role"), mv.get("family_link_label"),
            mv.get("source"), mv.get("proj_native_actions"), f"0x{int(aid):04x}" if isinstance(aid, int) else "",
        ]
        return " ".join(str(x) for x in parts if x is not None).lower()

    def _apply_filters(self, reset_page=False):
        if self._search_after:
            try: self.root.after_cancel(self._search_after)
            except Exception: pass
        self._search_after = None
        q = str(self._search_var.get() or "").strip().lower()
        filtered = []
        for mv in self._all_moves:
            if not isinstance(mv, dict) or not self._scope_accepts(mv):
                continue
            if q and q not in self._search_text_for_move(mv):
                continue
            filtered.append(mv)
        self._filtered_moves = filtered
        if reset_page:
            self._page = 0
        max_page = max(0, (len(filtered) - 1) // self.PAGE_SIZE)
        self._page = min(self._page, max_page)
        self._render_page()

    def _prev_page(self):
        if self._page > 0:
            self._page -= 1
            self._render_page()

    def _next_page(self):
        max_page = max(0, (len(self._filtered_moves) - 1) // self.PAGE_SIZE)
        if self._page < max_page:
            self._page += 1
            self._render_page()

    # --------------------------------------------------------------- Main table

    def _on_scope_selected(self, _event=None):
        scope = self._scope_var.get()
        if scope in ("Projectiles", "Legacy projectiles"):
            legacy = scope == "Legacy projectiles"
            if not self._has_projectile_rows(legacy=legacy):
                self._scope_var.set("All")
                self._apply_filters(reset_page=True)
                self._open_projectile_table(legacy=legacy)
                return
        self._set_table_view(self._current_view_key)
        self._apply_filters(reset_page=True)

    def _has_projectile_rows(self, legacy=False):
        return any(FPI.is_projectile_row(mv) and bool((mv.get("_proj_hit") or {}).get("atlas_native")) != legacy for mv in self._all_moves)

    def _open_projectile_table(self, legacy=False):
        if not self._has_projectile_rows(legacy=legacy):
            self._discover_projectiles(legacy=legacy)
            return
        self._scope_var.set("Legacy projectiles" if legacy else "Projectiles")
        self._search_var.set("")
        self._current_view_key = "projectile"
        self._view_var.set(_VIEW_LABELS["projectile"])
        self._switch_layout("Full", reset_columns=False, render=False)
        self._apply_filters(reset_page=True)
        if legacy:
            self._status_var.set("Legacy candidates: damage/shape guesses, not verified action ownership. Use Projectiles for native references.")

    def _rescan_native_projectiles(self):
        self._discover_projectiles(legacy=False)

    def _scan_projectile_words(self):
        """Explicit bounded snapshot; never writes game memory or changes filters."""
        if self._projectile_scanning:
            self._status_var.set("Projectile scan already running");return
        try:
            base,table=self._bound_actor()
        except Exception as exc:
            self._status_var.set(str(exc));return
        path=filedialog.asksaveasfilename(parent=self.root,title="Export projectile word scan",defaultextension=".json",filetypes=[("JSON","*.json")])
        if not path:return
        key=str(self.target_slot.get("char_name") or self.slot_label).upper()
        self._projectile_scanning=True
        self._status_var.set("Scanning projectile definitions…")
        def worker():
            try:
                from tvcgui.platform.dolphin import rbytes
                from tvcgui.tools.scanners.normal_scanner import resolve_chr_tbl_from_live_memory
                if self._bound_actor()!=(base,table) or resolve_chr_tbl_from_live_memory(base)!=table:
                    raise ValueError("Fighter table changed")
                seq,data=NP.read_resource(rbytes,table)
                result=NP.scan_inventory_words(data,seq,key)
                extended,remaining,profile=PE.resolve_engine(data,seq,key)
                result['engine_records']=extended
                result['engine_unresolved_sites']=remaining
                result['engine_profile']=profile
                if self._bound_actor()!=(base,table):raise ValueError("Fighter changed during scan")
                result['slot']=self.slot_label
                with open(path,"w",encoding="utf-8") as out:json.dump(result,out,indent=2,allow_nan=False)
                msg=f"Exported {len(result['definitions'])} referenced definitions (read-only)"
            except Exception as exc:msg=f"Projectile word scan failed: {exc}"
            def finish(_root):
                self._projectile_scanning=False
                if not self._closing:self._status_var.set(msg)
            tk_call(finish)
        threading.Thread(target=worker,daemon=True,name="FD-projectile-word-scan").start()

    def _discover_projectiles(self, legacy=False):
        """Explicit bounded scan. Native uses two bulk reads, not damage matches."""
        if self._projectile_scanning:
            self._status_var.set("Projectile discovery already running…")
            return
        key = FPI.projectile_key_for_char(self.target_slot.get("char_name"))
        if legacy and not key:
            self._status_var.set("No legacy projectile map for this fighter. Move list unchanged.")
            return
        key = key or str(self.target_slot.get("char_name") or "?")
        try:
            base, table = self._bound_actor()
        except Exception as exc:
            self._status_var.set(f"Projectile discovery unavailable: {exc}")
            return
        char_id = binding_from_row(self.target_slot)["char_id"]
        names = {mv['id']: str(mv.get('pretty_name') or mv.get('move_name') or '')
                 for mv in self._all_moves if isinstance(mv,dict) and isinstance(mv.get('id'),int)}
        selection = (self._scope_var.get(), self._search_var.get(), self._layout, self._current_view_key, self._selected_move)
        self._projectile_scanning = True
        self._status_var.set("Scanning legacy projectile candidates…" if legacy else "Resolving native projectile definitions from action scripts…")

        def worker():
            unknown = 0
            profile = None
            try:
                from tvcgui.platform.dolphin import rbytes
                from tvcgui.tools.scanners.normal_scanner import resolve_chr_tbl_from_live_memory
                if self._bound_actor() != (base, table) or resolve_chr_tbl_from_live_memory(base) != table:
                    raise ValueError("Fighter table changed; reopen Frame Data")
                if legacy:
                    from tvcgui.features.combat.projectile_scanner import scan_slot_projectile_definitions
                    hits = scan_slot_projectile_definitions(self.slot_label, key, base, char_id)
                    hits = [hit for hit in (hits or ()) if isinstance(hit, dict)
                            and isinstance(hit.get("addr"), int) and table <= hit["addr"] < table + 0x90000
                            and hit.get("key") == key]
                else:
                    seq_base,data = NP.read_resource(rbytes,table)
                    hits,unresolved_sites,profile = PE.resolve_engine(data,seq_base,key,names,read=rbytes)
                    unknown = len(unresolved_sites)
                if self._bound_actor() != (base, table):
                    raise ValueError("Fighter table changed during scan; reopen Frame Data")
                err = None
            except Exception as exc:
                hits, err = [], str(exc)
            tk_call(lambda _root: self._finish_projectile_discovery(hits, err, selection, legacy, unknown, profile))

        threading.Thread(target=worker, daemon=True, name="FD-projectile-discovery").start()

    def _finish_projectile_discovery(self, hits, err, selection, legacy=False, unknown=0, profile=None):
        self._projectile_scanning = False
        if self._closing:
            return
        if err or not hits:
            self._status_var.set(f"Projectile discovery failed: {err}" if err else
                                 f"No bounded definition references ({unknown} unresolved command sites). Tools → Legacy projectile candidates for other formats.")
            return
        if legacy:
            self.target_slot["profile_projectile_hits"] = list(hits)
            self.moves = _merge_profile_projectiles(self.moves, hits)
        else:
            # Replace previous native snapshots only after successful discovery.
            self.moves[:] = [mv for mv in self.moves if not (mv.get('_proj_hit') or {}).get('atlas_native')]
            # Never group same-damage records or generate synthetic emitters.
            for hit in hits:
                row = FPI.projectile_row_from_hit(hit, len(self.moves))
                row['proj_native_actions'] = ', '.join(f'0x{a:04X}' for a in hit['atlas_action_ids'])
                row['proj_native_owner'] = self.slot_label + (' (stock)' if hit.get('engine_resource','').startswith('Stock effect') else ' (shared effect)' if hit.get('atlas_catalog_resource')=='effect' else ' (script)')
                row['proj_native_refs'] = ', '.join(f'SEQ+0x{s:X}' for s in hit['atlas_reference_sites'])
                row['proj_native_secondary'] = ', '.join(f'SEQ+0x{s:X}' for s in hit.get('atlas_secondary_offsets',()))
                row['proj_native_header'] = hit['atlas_header']
                row['source'] = ('Effect not bound · rescan' if hit.get('engine_resource','').startswith('Stock effect') else 'Finishing descriptor · editable' if hit.get('fmt')=='finishing_descriptor' and hit.get('atlas_catalog_edit') else 'Live base · read-only' if hit.get('engine_resource') and hit.get('atlas_read_only') else 'Unmapped · read-only' if hit.get('fmt')=='unmapped_reference' else 'Mapped · read-only' if hit.get('atlas_read_only') else 'Live · editable')
                self.moves.append(row)
        self._all_moves = list(self.moves)
        self._cached_count_var.set(f"Cached moves: {len(self._all_moves):,}")
        current = (self._scope_var.get(), self._search_var.get(), self._layout, self._current_view_key, self._selected_move)
        if current[:4] == selection[:4] and current[4] is selection[4]:
            self._open_projectile_table(legacy=legacy)
        else:
            self._apply_filters(reset_page=False)
        if not legacy:
            readonly = sum(bool(h.get("atlas_read_only")) for h in hits)
            layout = f"stock layout: {profile['asset']}" if profile else "custom/unmatched layout"
            self._status_var.set(f"{len(hits)} records · {len(hits)-readonly} editable · {readonly} not bound · {unknown} unresolved fighter sites · {layout}" + (f" · {profile.get('engine_effect',0)} stock effect · {profile.get('engine_finishers',0)} finishers · {profile.get('engine_skipped',0)} changed · {profile.get('engine_candidates',0)} unresolved effect candidate(s)" if profile else ""))

    def _open_geometry_view(self):
        self._activate_view('hitbox')

    def _edit_selected_hitbox(self):
        if self._selected_move is None:
            self._status_var.set('Select a move first.');return
        self._edit_hitbox_main(self._selected_item,self._selected_move,'')

    def _open_properties(self):
        self._notebook.select(self._fields_tab)

    def _edit_overview_value(self, key):
        mv, item = self._selected_move, self._selected_item
        if not isinstance(mv, dict) or not item:
            self._status_var.set("Select a move first."); return
        value = self._format_column(mv, key)
        if value in ("", "not found", None):
            self._status_var.set("No cached value. Inspect the existing properties before editing."); return
        self._route_standard_edit(key, item, mv, value)
        self._refresh_row(item, mv)
        self._refresh_visible_inspector_tab()

    def _switch_layout(self, mode, *, reset_columns=True, render=True):
        if mode not in ("Focused", "Full"):
            return
        self._layout = mode
        self._layout_var.set(mode)
        if mode == "Full":
            if str(self._right_pane) in self._panes.panes():
                self._panes.forget(self._right_pane)
            self._view_combo.configure(state="readonly")
            if reset_columns:
                self._current_view_key = "full"
                self._view_var.set(_VIEW_LABELS["full"])
        else:
            if str(self._right_pane) not in self._panes.panes():
                self._panes.add(self._right_pane, weight=3)
            self._view_combo.configure(state="disabled")
            self._notebook.select(self._overview_tab)
            self.root.update_idletasks()
            self._panes.sashpos(0, min(350, round(self._panes.winfo_width() * .29)))
        self._set_table_view(self._current_view_key)
        if render:
            self._render_page()

    def _change_view(self):
        view_key = _LABEL_TO_VIEW.get(self._view_var.get(), "core")
        self._activate_view(view_key)

    def _activate_view(self, view_key: str):
        if view_key not in _VIEW_LABELS:
            view_key = "core"
        if self._layout == "Focused":
            self._switch_layout("Full", reset_columns=False, render=False)
        self._current_view_key = view_key
        self._view_var.set(_VIEW_LABELS[view_key])
        self._set_table_view(view_key)
        self._render_page()

    def _set_table_view(self, view_key: str):
        if self._layout == "Focused":
            cols = ("move",)
        elif view_key == "custom":
            cols = tuple(c for c in self._custom_columns if c in self._logical_columns)
            if not cols:
                cols = ("move",)
        else:
            cols = tuple(c for c in _TABLE_VIEW_GROUPS.get(view_key, _TABLE_VIEW_GROUPS["core"]) if c in self._logical_columns)
        native_scope=self._scope_var.get()=="Projectiles"
        if native_scope and self._layout=="Full" and view_key=="projectile":
            cols=tuple(c for c in cols if c not in FPI.NATIVE_HIDDEN_COLUMNS)
        self.tree.configure(displaycolumns=cols)
        compact = {"move":210,"startup":65,"active":78,"recovery":76,"damage":70,"meter":65,"hitstun":68,"blockstun":76,"hitstop":68,"invuln":128,"baroque_probe":125,"guard_point":115,"armor":105,"counter":100}
        for col in cols:
            width = compact.get(col,_COLUMN_WIDTH.get(col,105)) if self._layout=="Full" and view_key=="full" else _COLUMN_WIDTH.get(col,105)
            self.tree.heading(col,text=self._field_label(col))
            self.tree.column(col,width=width,stretch=(col=="move" and self._layout=="Focused"))

    def _field_label(self, key: str) -> str:
        key = str(key)
        if self._scope_var.get()=="Projectiles" and key=="source": return "Value source"
        if self._scope_var.get()=="Projectiles" and key in FPI.NATIVE_LABELS: return FPI.NATIVE_LABELS[key]
        if key in FPI.NATIVE_COLUMN_INFO: return FPI.PROJECTILE_LABELS[key]
        if key == "atlas_countdown": return "Atlas countdown markers"
        if key == "proj_native_actions": return "Referencing actions"
        if key == "proj_native_owner": return "Owner slot"
        if key == "proj_native_refs": return "SEQ reference sites"
        if key == "proj_native_secondary": return "Motion block offsets"
        if key == "proj_native_header": return "Definition header (raw)"
        if key == "baroque_probe": return "Baroque cancel"
        if key == "invuln": return "Invulnerability"
        if key == 'hb_main': return 'Hitbox radius / shapes'
        if key == 'stretch_len': return 'Limb stretch length'
        if key in ('hb_x','hb_y'): return 'Legacy raw offset (unverified)'
        override = str((self._label_overrides or {}).get(key) or "").strip()
        if override:
            return override
        return fd_tree.FD_LABELS.get(key, key.replace("_", " ").title())

    def _ensure_tree_column(self, key: str):
        key = str(key)
        if not key:
            return
        if key not in self._logical_columns:
            self._logical_columns.append(key)
            try:
                self.tree.configure(columns=tuple(self._logical_columns))
            except Exception:
                return
        try:
            self.tree.heading(key, text=self._field_label(key))
            self.tree.column(key, width=_COLUMN_WIDTH.get(key, 120), minwidth=60,
                             anchor="w" if key in {"move", "context", "source"} else "center", stretch=False)
        except Exception:
            pass

    def _pin_selected_field(self):
        key = self._selected_field_key()
        if not key:
            self._status_var.set("Select a field to pin first.")
            return
        self._ensure_tree_column(key)
        if key not in self._custom_columns:
            self._custom_columns.append(key)
            _save_custom_columns(self._custom_columns)
        self._activate_view("custom")
        self._status_var.set(f"Pinned {self._field_label(key)} to the Custom table view.")

    def _unpin_selected_field(self):
        key = self._selected_field_key()
        if not key:
            self._status_var.set("Select a field to unpin first.")
            return
        if key == "move":
            self._status_var.set("Move always stays in the Custom table view.")
            return
        if key in self._custom_columns:
            self._custom_columns.remove(key)
            _save_custom_columns(self._custom_columns)
            if self._current_view_key == "custom":
                self._set_table_view("custom")
                self._render_page()
            self._status_var.set(f"Unpinned {self._field_label(key)}.")
        else:
            self._status_var.set(f"{self._field_label(key)} is not pinned.")

    def _relabel_selected_field(self):
        key = self._selected_field_key()
        if not key:
            self._status_var.set("Select a field to relabel first.")
            return
        current = self._field_label(key)
        text = simpledialog.askstring(
            "Relabel field",
            f"Internal key: {key}\nCurrent label: {current}\n\nEnter your label. Leave blank to restore the built-in label.",
            parent=self.root, initialvalue=current,
        )
        if text is None:
            return
        text = str(text).strip()
        builtin = fd_tree.FD_LABELS.get(key, key.replace("_", " ").title())
        if not text or text == builtin:
            self._label_overrides.pop(key, None)
        else:
            self._label_overrides[key] = text
        _save_json_dict(_LABEL_OVERRIDE_FILE, self._label_overrides)
        try:
            if key in self._logical_columns:
                self.tree.heading(key, text=self._field_label(key))
        except Exception:
            pass
        self._refresh_fields()
        self._status_var.set(f"Label for {key}: {self._field_label(key)}")

    def _move_label(self, mv: dict) -> str:
        aid = mv.get("id")
        name = str(mv.get("pretty_name") or mv.get("move_name") or "").strip()
        if not name:
            if isinstance(aid, int):
                try:
                    name = U.pretty_move_name(aid, str(self.target_slot.get("char_name") or ""))
                except Exception:
                    name = f"anim_{aid:04X}"
            else:
                name = "Unknown move"
        if isinstance(aid, int) and f"0x{aid:04X}" not in name:
            name = f"{name} [0x{aid:04X}]"
        return name

    def _hit_count(self, mv: dict) -> str:
        count = mv.get("multi_hit_count")
        if count is None:
            segs = mv.get("hit_segments")
            if isinstance(segs, list) and len(segs) > 1:
                count = len(segs)
        if count is None:
            count = mv.get("hits")
        try:
            n = int(count)
            return str(n) if n > 0 else ""
        except Exception:
            return str(count or "")

    def _format_column(self, mv: dict, col: str) -> str:
        # Projectile / super owned fields have their own canonical formatters.
        try:
            if (col in FPI.PROJECTILE_COLUMNS or col in ("damage", "kb_x", "air_kb")) and FPI.is_projectile_row(mv):
                return FPI.format_projectile_value(mv, col)
        except Exception:
            pass
        try:
            if col in FSI.SUPER_DISPATCH_COLUMNS and FSI.is_super_row(mv):
                return FSI.format_super_value(mv, col)
        except Exception:
            pass

        if col == "atlas_countdown": return marker_text(atlas_markers(self.target_slot, mv))
        if col in {p[3] for p in PROTECTION}:
            row = next(r for r,p in zip(protection_rows(mv),PROTECTION) if p[3]==col)
            original = mv.get(col)
            return _cheap_preview(original, 180) if original and str(original).lower() != "none" else row[2]
        if col == "move": return self._move_label(mv)
        if col == "hits": return self._hit_count(mv)
        if col == "damage": return "" if mv.get("damage") is None else str(mv.get("damage"))
        if col == "meter": return "" if mv.get("meter") is None else str(mv.get("meter"))
        if col == "startup":
            v = mv.get("active_start") if mv.get("active_start") is not None else mv.get("startup")
            return "" if v is None else str(v)
        if col == "active":
            s = mv.get("active_start")
            e = mv.get("active_end")
            return f"{s}-{e}" if s is not None and e is not None else _cheap_preview(mv.get("active"), 80)
        if col == "active2":
            s, e = mv.get("active2_start"), mv.get("active2_end")
            return f"{s}-{e}" if s is not None and e is not None else ""
        if col == "recovery": return "" if mv.get("recovery") is None else str(mv.get("recovery"))
        if col == "hitstun": return U.fmt_stun(mv.get("hitstun"))
        if col == "blockstun": return U.fmt_stun(mv.get("blockstun"))
        if col == "hitstop": return U.fmt_stun(mv.get("hitstop"))
        if col == "adv_block_observed":
            return _fmt_adv(mv.get("adv_block_observed") if mv.get("adv_block_observed") is not None else mv.get("observed_adv_block"))
        if col == "adv_block_derived":
            return _fmt_adv(mv.get("adv_block_derived") if mv.get("adv_block_derived") is not None else mv.get("adv_block"))
        if col == "adv_hit_derived": return _fmt_adv(mv.get("adv_hit_derived") if mv.get("adv_hit_derived") is not None else mv.get("adv_hit"))
        if col == "attack_property":
            try: return fmt_attack_property(mv.get("attack_property")) if mv.get("attack_property") is not None else ""
            except Exception: return _cheap_preview(mv.get("attack_property"), 100)
        if col == "hit_reaction": return U.fmt_hit_reaction(mv.get("hit_reaction"))
        if col == "hit_result_flags": return U.fmt_hit_result_flags_ui(mv)
        if col == "kb_type": return U.fmt_kb_type_ui(mv)
        if col == "launch_profile": return U.fmt_launch_profile_ui(mv)
        if col == "kb_unknown": return U.fmt_kb_unknown_ui(mv)
        if col == "ground_kb": return U.fmt_ground_kb_ui(mv)
        if col == "ground_kb_y": return U.fmt_ground_kb_y_ui(mv)
        if col == "kb_x": return U.fmt_kb_x_ui(mv)
        if col == "air_kb": return U.fmt_air_kb_ui(mv)
        if col == "combo_kb_mod":
            v = mv.get("combo_kb_mod")
            try: return f"{int(v) & 0xFF} (0x{int(v) & 0xFF:02X})" if v is not None else ""
            except Exception: return _cheap_preview(v, 80)
        if col == "hb_main":
            if mv.get('hb_geometry_scanned'):
                vals=mv.get('hb_candidates') or []
                if not vals:return 'No packet'
                return ' / '.join(f'{float(v):g}' for _,v in vals)
            return 'Inspect…'
        if col == 'hb':
            if mv.get('hb_geometry_scanned'):
                return ' | '.join(f'+0x{off:X}: {val:g}' for off,val in (mv.get('hb_candidates') or []))
            return ''

        if col == "hit_spark": return U.fmt_hit_spark_ui(mv)
        if col == "stretch_part": return U.fmt_stretch_part_ui(mv)
        if col == "stretch_len":
            if mv.get("kind") == "normal" and not mv.get("stretch_packet_addr"):
                return "Inspect…"
            return U.fmt_stretch_len_ui(mv)
        if col == "stretch_width": return U.fmt_stretch_width_ui(mv)
        if col == "stretch_height": return U.fmt_stretch_height_ui(mv)
        if col == "stretch_time": return U.fmt_stretch_time_ui(mv)
        if col == "speed_mod": return U.fmt_speed_mod_ui(mv.get("speed_mod")) if mv.get("speed_mod") is not None else ""
        if col == "superbg": return U.fmt_superbg(mv.get("superbg_val")) if mv.get("superbg_val") is not None else ""
        if col == "abs": return _fmt_addr(mv.get("abs"))
        if col == "table_rel":
            try: return f"+0x{int(mv.get('table_rel')):X}" if mv.get("table_rel") is not None else ""
            except Exception: return _cheap_preview(mv.get("table_rel"), 80)
        value = mv.get(col)
        if isinstance(value, int) and (col.endswith("_addr") or col in {"source", "linked_owner_abs"}):
            return _fmt_addr(value)
        if isinstance(value, (list, tuple)):
            # Pinned sidebar fields should remain useful on the main grid.
            try:
                if value and all(isinstance(row, (list, tuple)) and len(row) >= 2 for row in value[:8]):
                    parts = []
                    for row in value[:8]:
                        if len(row) >= 3:
                            parts.append(f"{row[0]}-{row[1]}:{row[2]}")
                        else:
                            parts.append(f"{row[0]}-{row[1]}")
                    text = ", ".join(parts)
                    if len(value) > 8: text += ", …"
                    return text
                text = json.dumps(list(value)[:8], ensure_ascii=False, default=str)
                return text[:180] + ("…" if len(text) > 180 else "")
            except Exception:
                pass
        if isinstance(value, dict):
            try:
                text = json.dumps(dict(list(value.items())[:8]), ensure_ascii=False, default=str)
                return text[:180] + ("…" if len(text) > 180 else "")
            except Exception:
                pass
        return "" if value is None else _cheap_preview(value, 180)

    def _render_page(self):
        self._geometry_generation=getattr(self,"_geometry_generation",0)+1
        if self._closing:
            return
        keep_move = self._selected_move if isinstance(self._selected_move, dict) else None
        keep_item = None
        try:
            self.tree.delete(*self.tree.get_children(""))
        except Exception:
            return
        self._item_to_move.clear()
        start = self._page * self.PAGE_SIZE
        end = min(len(self._filtered_moves), start + self.PAGE_SIZE)
        display_cols = list(self.tree["displaycolumns"])
        for idx, mv in enumerate(self._filtered_moves[start:end], start=start):
            iid = f"m{idx}"
            values = [self._format_column(mv, col) if col in display_cols else "" for col in self._logical_columns]
            try:
                self.tree.insert("", "end", iid=iid, values=values)
                self._item_to_move[iid] = mv
                if mv is keep_move:
                    keep_item = iid
            except Exception:
                continue
        pages = max(1, math.ceil(len(self._filtered_moves) / self.PAGE_SIZE))
        self._page_var.set(f"{self._page + 1}/{pages}  ({len(self._filtered_moves):,})")
        if start < end:
            self._status_var.set(f"Showing {start + 1:,}-{end:,} of {len(self._filtered_moves):,}. Selection is cache-only.")
        else:
            self._status_var.set("No moves match the current filter.")
        if not keep_item and self._item_to_move:
            keep_item = next(iter(self._item_to_move))
            keep_move = self._item_to_move[keep_item]
        if keep_item and keep_move is not None:
            self.tree.selection_set(keep_item)
            self.tree.focus(keep_item)
            self._on_select()
        else:
            self._selected_move = None
            self._selected_item = None
            self._selection_title_var.set("Select a move")
            self._selection_sub_var.set("No Dolphin reads occur when you browse.")
            self._clear_inspector()
        if self._layout == "Full" and self._current_view_key=="hitbox":self._schedule_geometry_page()

    def _refresh_row(self, item: str, mv: dict):
        if not item or not self.tree.exists(item):
            return
        display_cols = list(self.tree["displaycolumns"])
        for col in display_cols:
            try:
                self.tree.set(item, col, self._format_column(mv, col))
            except Exception:
                pass

    # --------------------------------------------------------------- Inspector

    def _on_select(self, _evt=None):
        sel = self.tree.selection()
        if not sel:
            return
        item = sel[0]
        mv = self._item_to_move.get(item)
        if not isinstance(mv, dict):
            return
        self._selected_item = item
        self._selected_move = mv
        self._selection_title_var.set(self._move_label(mv))
        addr = _fmt_addr(mv.get("abs")) or "no native anchor"
        kind = str(mv.get("kind") or "normal")
        if self._current_view_key == 'hitbox':
            writable = any(mv.get(key) for key in ('stretch_len_addr', 'stretch_width_addr', 'stretch_height_addr'))
            hint = ("Double-click radius or reach values to edit this move."
                    if writable else "Edit hitbox size or Edit reach to inspect this move’s native geometry.")
        else:
            hint = f"{len(mv):,} cached fields"
        self._selection_sub_var.set(f"{kind}  |  {addr}  |  {hint}")
        # Geometry is explicit; browsing a cached move never triggers a memory read.
        self._refresh_visible_inspector_tab()

    def _clear_inspector(self):
        for tree in (getattr(self, "fields_tree", None), getattr(self, "native_tree", None), getattr(self, "native_words_tree", None), getattr(self, "frame_map_tree", None)):
            if tree is not None:
                try: tree.delete(*tree.get_children(""))
                except Exception: pass
        self._field_row_to_key.clear()
        self._unknown_row_to_index.clear()
        self._native_word_row_to_offset.clear()
        self._frame_map_rows = []
        self._overview.refresh(None)
        try:
            self.raw_combo.configure(values=())
            self.raw_combo.set("")
            self.raw_text.delete("1.0", "end")
        except Exception:
            pass

    def _on_inspector_tab_changed(self, _evt=None):
        self._refresh_visible_inspector_tab()

    def _refresh_visible_inspector_tab(self):
        if self._layout != "Focused" or not isinstance(self._selected_move, dict):
            return
        try:
            tab = self._notebook.tab(self._notebook.select(), "text")
        except Exception:
            tab = "Move properties"
        if tab == "Overview":
            self._overview.refresh(self._selected_move)
        elif tab == "Move properties":
            self._refresh_fields()
        elif tab == "Unknown / Native":
            self._refresh_native_ops()
        elif tab == "Native Words":
            self._refresh_native_words()
        elif tab == "Raw":
            self._refresh_raw_keys()
        elif tab == "Frame map":
            self._refresh_frame_map()

    def _refresh_frame_map(self):
        self._frame_map_rows = build_map(
            self.target_slot.get('char_name'), self.target_slot.get('char_id') or self.target_slot.get('csv_char_id') or self.target_slot.get('id'),
            self._all_moves, self._selected_move)
        self.frame_map_tree.delete(*self.frame_map_tree.get_children())
        def value(item):
            return 'Unknown' if item is None or item == '' else str(item)
        def window(row, first, last):
            start, end = row[first], row[last]
            return f'{value(start)}–{value(end)}' if start is not None or end is not None else 'Unknown'
        for row in self._frame_map_rows:
            self.frame_map_tree.insert('', 'end', values=(
                row['move'], row['action_id'], row['phase'], row['strength'],
                window(row, 'active_start_candidate', 'active_end_candidate'),
                window(row, 'second_active_start_candidate', 'second_active_end_candidate'),
                value(row['animation_frames']), value(row['recovery_candidate']),
                value(row['hitstun_candidate']), value(row['blockstun_candidate']),
                value(row['block_advantage_observed']), value(row['block_advantage_derived']),
                f"{row['source']} / {row['recovery_source']}"))

    def _export_frame_map(self):
        if not self._frame_map_rows:
            self._status_var.set('Select a move with cached rows before exporting the frame map.')
            return
        path = filedialog.asksaveasfilename(parent=self.root, title='Export frame map',
                                            defaultextension='.csv', filetypes=[('CSV', '*.csv')])
        if not path:
            return
        try:
            export_map(path, self._frame_map_rows)
            self._status_var.set(f'Exported {len(self._frame_map_rows)} candidate rows to {path}')
        except OSError as exc:
            messagebox.showerror('Frame map export', str(exc), parent=self.root)

    def _known_schema_keys(self):
        seen = []
        have = set()
        for _title, fields in getattr(fd_tree, "FD_INSPECTOR_GROUPS", ()): 
            for key in fields:
                key = str(key)
                if key not in have:
                    have.add(key); seen.append(key)
        for key in self._logical_columns:
            if key not in have:
                have.add(key); seen.append(key)
        return seen

    def _field_mode(self, mv: dict, key: str) -> str:
        if key == "atlas_countdown": return "READ"
        if (mv.get("_proj_hit") or {}).get("atlas_native"):
            info = FPI.PROJECTILE_FIELD_INFO.get(key)
            return "EDIT" if info and FPI.projectile_editable(key) and self._field_address_for(mv,key) else "READ"
        if key in ("stretch_part", "stretch_len", "stretch_width", "stretch_height", "stretch_time"):
            return "EDIT" if mv.get(f"{key}_addr") else "READ"
        if key in _STANDARD_EDITABLE or key in ("hb_r","hb_candidates"):
            return "EDIT"
        try:
            if FPI.is_projectile_row(mv) and FPI.projectile_editable(key):
                return "EDIT"
        except Exception:
            pass
        try:
            if FSI.is_super_row(mv) and FSI.super_editable(key):
                return "EDIT"
        except Exception:
            pass
        if key in {"native_property_a", "native_property_b", "native_hit_result_raw"}:
            addr_key = {
                "native_property_a": "native_property_a_addr",
                "native_property_b": "native_property_b_addr",
                "native_hit_result_raw": "native_hit_result_addr",
            }[key]
            if mv.get(addr_key):
                return "RAW"
        if key == "native_field_ops":
            return "RAW"
        # A semantic label is not a lock. If the cache carries an exact native
        # backing address, expose a raw editor even when we do not have a
        # verified high-level writer for that interpretation yet.
        if self._field_address_for(mv, key):
            return "RAW"
        if key.startswith("_"):
            return "INT"
        return "READ"

    def _field_address_for(self, mv: dict, key: str) -> int | None:
        hit = mv.get("_proj_hit") or {}
        if hit.get("atlas_native"):
            info = FPI.PROJECTILE_FIELD_INFO.get(key)
            if not info:return None
            expected = NP.expected_field_address(hit,info[0])
            return expected if expected and FPI.projectile_field_addr(mv,key)==expected else None
        try:
            if FPI.is_projectile_row(mv):
                a = FPI.projectile_field_addr(mv, key)
                if a: return int(a)
        except Exception:
            pass
        try:
            if FSI.is_super_row(mv):
                a = FSI.super_field_addr(mv, key)
                if a: return int(a)
        except Exception:
            pass
        mapping = {
            "damage": ("damage_addr", 0), "meter": ("meter_addr", 0),
            "startup": ("active_addr", 0), "active": ("active_addr", 0),
            "active2": ("active2_addr", 0),
            "hitstun": ("hitstun_addr", 0), "blockstun": ("blockstun_addr", 0),
            "hitstop": ("hitstop_addr", 0), "hit_spark": ("hit_spark_addr", 0),
            "stretch_part": ("stretch_part_addr", 0), "stretch_len": ("stretch_len_addr", 0),
            "stretch_width": ("stretch_width_addr", 0), "stretch_height": ("stretch_height_addr", 0),
            "stretch_time": ("stretch_time_addr", 0), "post_link": ("post_link_addr", 0),
            "kb_type": ("knockback_addr", 1), "launch_profile": ("knockback_addr", 4),
            "kb_unknown": ("knockback_addr", 8), "kb_x": ("knockback_addr", 12),
            "air_kb": ("knockback_addr", 16), "combo_kb_mod": ("combo_kb_mod_addr", 0),
            "speed_mod": ("speed_mod_addr", 0), "attack_property": ("attack_property_addr", 0),
            "superbg": ("superbg_addr", 0), "abs": ("abs", 0),
        }
        key_off = mapping.get(key)
        if key_off:
            addr_key, off = key_off
            addr = mv.get(addr_key)
            if not addr and key in {"hitstun", "blockstun", "hitstop"} and mv.get("stun_addr"):
                addr = int(mv["stun_addr"])
                off = {"hitstun": 15, "blockstun": 31, "hitstop": 38}[key]
            if addr:
                return int(addr) + int(off)
        # A direct <field>_addr is still useful as evidence, even if there is
        # no generic writer for that semantic field.
        direct = mv.get(f"{key}_addr")
        if isinstance(direct, int) and direct:
            return int(direct)
        return None

    def _display_field_value(self, key: str, value) -> str:
        if _empty(value):
            return "not found"
        if isinstance(value, int) and (key.endswith("_addr") or key in {"abs", "parent_abs", "linked_owner_abs", "generic_write_owner_start", "generic_write_owner_end"}):
            return _fmt_addr(value)
        if key == "table_rel" and isinstance(value, int):
            return f"+0x{value:X}"
        # Reuse the friendly table formatter when this is a known combat field.
        if key in self._logical_columns and isinstance(self._selected_move, dict):
            friendly = self._format_column(self._selected_move, key)
            if friendly != "":
                return friendly
        return _cheap_preview(value, 280)

    def _refresh_fields(self):
        tree = self.fields_tree
        try: tree.delete(*tree.get_children(""))
        except Exception: return
        self._field_row_to_key.clear()
        mv = self._selected_move
        if not isinstance(mv, dict):
            return
        q = str(self._field_search_var.get() or "").strip().lower()
        show_empty = bool(self._show_empty_var.get())
        keys = list(self._known_schema_keys()) if show_empty else []
        seen = set(keys)
        for key in mv.keys():
            key = str(key)
            if key not in seen:
                seen.add(key); keys.append(key)

        grouped: dict[str, list[tuple[str, str, str, str, str]]] = defaultdict(list)
        for key in keys:
            if key in ("hb_x","hb_y") and not show_empty:continue
            present = key in mv
            value = mv.get(key) if present else None
            if not show_empty and _empty(value):
                continue
            label = self._field_label(key)
            text = self._display_field_value(key, value)
            mode = self._field_mode(mv, key) if present else "-"
            address = self._field_address_for(mv, key) if present else None
            hay = f"{label} {key} {text} {mode} {_fmt_addr(address)}".lower()
            if q and q not in hay:
                continue
            group = fd_tree.inspector_group_for_key(key)
            grouped[group].append((key, label, text, mode, _fmt_addr(address)))

        order = [title for title, _fields in getattr(fd_tree, "FD_INSPECTOR_GROUPS", ())]
        order += ["Other / cached", "Internal / scanner"]
        default_open = {"Core", "Defense", "Cancels / advantage", "Attack behavior", "Launch / knockback", "Hitbox / reach / FX"}
        if q:
            default_open = set(order)
        for gi, group in enumerate(order):
            rows = grouped.get(group)
            if not rows:
                continue
            gid = f"g{gi}"
            try: tree.insert("", "end", iid=gid, text=group, values=("", f"{len(rows)} fields", "", ""), open=group in default_open)
            except Exception: continue
            for ri, (key, label, text, mode, addr) in enumerate(rows):
                iid = f"f{gi}_{ri}"
                try:
                    tree.insert(gid, "end", iid=iid, text=label, values=(key, text, mode, addr))
                    self._field_row_to_key[iid] = key
                except Exception:
                    pass

    def _selected_field_key(self) -> str | None:
        sel = self.fields_tree.selection()
        if not sel:
            return None
        return self._field_row_to_key.get(sel[0])

    def _copy_selected_field_value(self):
        key = self._selected_field_key()
        mv = self._selected_move
        if not key or not isinstance(mv, dict):
            self._status_var.set("Select a field first.")
            return
        value = mv.get(key)
        try:
            if isinstance(value, bytes):
                payload = value.hex(" ").upper()
            elif isinstance(value, (dict, list, tuple, set)):
                payload = json.dumps(list(value) if isinstance(value, set) else value, indent=2, ensure_ascii=False, default=str)
            else:
                payload = str(value)
            self.root.clipboard_clear(); self.root.clipboard_append(payload)
            self._status_var.set(f"Copied {key}")
        except Exception as exc:
            self._status_var.set(f"Copy failed: {exc}")

    def _open_selected_field_raw(self):
        key = self._selected_field_key()
        if not key:
            self._status_var.set("Select a field first.")
            return
        try:
            self._notebook.select(self._raw_tab)
        except Exception:
            pass
        self._refresh_raw_keys(preselect=key)

    def _edit_field_backing_key(self, key: str, mv: dict):
        if not key or not isinstance(mv, dict):
            self._status_var.set("Select a field with a backing address first.")
            return
        addr = self._field_address_for(mv, key)
        if not addr:
            self._status_var.set(f"{key} has no exact backing address in this cached row.")
            return
        try:
            from tvcgui.platform.dolphin import rbytes, wbytes
        except Exception:
            messagebox.showerror("Raw backing edit", "Dolphin memory I/O is unavailable.", parent=self.root)
            return
        try:
            current = rbytes(int(addr), 4) or b""
            current = bytes(current[:4]).ljust(4, b"\x00")
            raw = int.from_bytes(current, "big", signed=False)
            fval = struct.unpack(">f", current)[0]
        except Exception:
            raw = 0
            fval = 0.0
        text = simpledialog.askstring(
            "Edit native backing",
            f"{self._field_label(key)}\nInternal key: {key}\nAddress: 0x{int(addr):08X}\n"
            f"Current first 4 bytes: 0x{raw:08X} / f32 {fval:g}\n\n"
            "Enter a typed value:\n"
            "u8:255   u16:0x1234   u32:0x12345678   s32:-1   f32:1.25\n\n"
            "This bypasses the semantic label and writes the backing memory directly.",
            parent=self.root, initialvalue=f"u32:0x{raw:08X}",
        )
        if text is None:
            return
        token = str(text).strip()
        try:
            prefix, payload = token.split(":", 1)
            prefix = prefix.strip().lower()
            payload = payload.strip()
            if prefix == "u8":
                blob = int(payload, 0).to_bytes(1, "big", signed=False)
            elif prefix == "u16":
                blob = int(payload, 0).to_bytes(2, "big", signed=False)
            elif prefix == "u32":
                blob = (int(payload, 0) & 0xFFFFFFFF).to_bytes(4, "big", signed=False)
            elif prefix == "s32":
                blob = int(payload, 0).to_bytes(4, "big", signed=True)
            elif prefix == "f32":
                blob = struct.pack(">f", float(payload))
            else:
                raise ValueError("Use u8, u16, u32, s32, or f32")
        except Exception as exc:
            messagebox.showerror("Invalid raw value", str(exc), parent=self.root)
            return
        try:
            ok = tracked_call(self, mv, wbytes, int(addr), blob)
        except Exception:
            ok = False
        if ok is False:
            messagebox.showerror("Write failed", f"Could not write 0x{int(addr):08X}.", parent=self.root)
            return
        _dk = (id(mv), f"raw:{key}")
        self._dirty.add(_dk); self._dirty_refs[_dk] = (mv, f"raw:{key}")
        self._status_var.set(
            f"Raw backing write: {self._field_label(key)} @ 0x{int(addr):08X}. "
            "The cached semantic interpretation is intentionally unchanged."
        )

    def _edit_selected_field_backing(self):
        key = self._selected_field_key()
        mv = self._selected_move
        self._edit_field_backing_key(key, mv)

    def _edit_selected_field(self):
        key = self._selected_field_key()
        mv = self._selected_move
        item = self._selected_item
        if not key or not isinstance(mv, dict) or not item:
            self._status_var.set("Select a writable field first.")
            return
        if key in ("hb_x","hb_y","hb_main","hb_r","hb_candidates"):
            self._open_move_geometry(item,mv);return
        mode = self._field_mode(mv, key)
        if mode == "EDIT":
            current = self._display_field_value(key, mv.get(key))
            self._route_standard_edit(key, item, mv, current)
            self._refresh_row(item, mv)
            self._refresh_fields()
            return
        if mode == "RAW" and key in {"native_property_a", "native_property_b", "native_hit_result_raw"}:
            self._edit_direct_cached_u32(key, mv)
            self._refresh_fields()
            return
        if mode == "RAW" and key != "native_field_ops":
            self._edit_selected_field_backing()
            return
        if key == "native_field_ops":
            self._notebook.select(self._native_tab)
            self._refresh_native_ops()
            self._status_var.set("Select an operand and edit it from Unknown / Native.")
            return
        self._status_var.set(f"{key} is readable but has no verified semantic writer. If it has a native field op, edit that raw operand instead.")

    # -------------------------------------------------------- Unknown/native ops

    def _refresh_native_ops(self):
        tree = self.native_tree
        try: tree.delete(*tree.get_children(""))
        except Exception: return
        self._unknown_row_to_index.clear()
        mv = self._selected_move
        ops = list((mv or {}).get("native_field_ops") or []) if isinstance(mv, dict) else []
        for index, op in enumerate(ops):
            if not isinstance(op, dict):
                continue
            try:
                off = int(op.get("target_offset") or 0)
                raw = int(op.get("value_raw") or 0) & 0xFFFFFFFF
                signed = raw if raw < 0x80000000 else raw - 0x100000000
                fv = op.get("value_float")
                if fv is None:
                    try:
                        test = struct.unpack(">f", struct.pack(">I", raw))[0]
                        fv = test if math.isfinite(test) and abs(test) < 1e12 else None
                    except Exception:
                        fv = None
                label, guess = _native_identity(off)
                packet = int(op.get("packet_abs") or 0)
                addr = packet + 12 if packet else 0
                iid = f"u{index}"
                tree.insert("", "end", iid=iid, values=(label, f"0x{raw:08X}", str(signed), "" if fv is None else f"{float(fv):g}", guess, _fmt_addr(addr)))
                self._unknown_row_to_index[iid] = index
            except Exception:
                continue
        self._status_var.set(f"{len(ops)} cached native field operand(s). No scan was run.")

    def _selected_native_op(self):
        mv = self._selected_move
        if not isinstance(mv, dict): return None, None
        sel = self.native_tree.selection()
        if not sel: return mv, None
        index = self._unknown_row_to_index.get(sel[0])
        ops = mv.get("native_field_ops") or []
        if index is None or index < 0 or index >= len(ops): return mv, None
        return mv, ops[index]

    def _copy_native_operand_address(self):
        _mv, op = self._selected_native_op()
        if not isinstance(op, dict):
            self._status_var.set("Select a native operand first.")
            return
        packet = int(op.get("packet_abs") or 0)
        if not packet:
            self._status_var.set("This operand has no exact packet address.")
            return
        addr = packet + 12
        self.root.clipboard_clear(); self.root.clipboard_append(f"0x{addr:08X}")
        self._status_var.set(f"Copied 0x{addr:08X}")

    def _edit_selected_native_operand(self):
        mv, op = self._selected_native_op()
        if not isinstance(mv, dict) or not isinstance(op, dict):
            self._status_var.set("Select a native operand first.")
            return
        packet = int(op.get("packet_abs") or 0)
        if not packet:
            self._status_var.set("This operand has no exact packet address.")
            return
        addr = packet + 12
        off = int(op.get("target_offset") or 0)
        old = int(op.get("value_raw") or 0) & 0xFFFFFFFF
        label, guess = _native_identity(off)
        text = simpledialog.askstring(
            "Edit native operand",
            f"{label}\nBest guess: {guess}\nOperand address: 0x{addr:08X}\n\n"
            "Enter 0xHEX or decimal. Prefix float with f: and signed integer with s:.",
            initialvalue=f"0x{old:08X}", parent=self.root,
        )
        if text is None: return
        try:
            token = text.strip()
            if token.lower().startswith("f:"):
                raw = struct.unpack(">I", struct.pack(">f", float(token[2:].strip())))[0]
            elif token.lower().startswith("s:"):
                raw = int(token[2:].strip(), 0) & 0xFFFFFFFF
            else:
                raw = int(token, 0) & 0xFFFFFFFF
        except Exception:
            messagebox.showerror("Invalid value", "Use 0xHEX, decimal, f:<float>, or s:<signed integer>.", parent=self.root)
            return
        temp = {"operand_addr": addr, "operand_value": old}
        if not tracked_call(self, mv, write_u32_field_inline, temp, "operand_addr", "operand_value", raw):
            messagebox.showerror("Write failed", "Could not write the native operand.", parent=self.root)
            return
        op["original_value_raw"] = op.get("original_value_raw", old)
        op["value_raw"] = raw
        op["value_signed"] = raw if raw < 0x80000000 else raw - 0x100000000
        try:
            fv = struct.unpack(">f", struct.pack(">I", raw))[0]
            op["value_float"] = fv if math.isfinite(fv) and abs(fv) < 1e12 else None
        except Exception:
            op["value_float"] = None
        _dk = (id(mv), f"native:+0x{off:04X}")
        self._dirty.add(_dk); self._dirty_refs[_dk] = (mv, f"native:+0x{off:04X}")
        self._status_var.set(f"RAW write: {label} = 0x{raw:08X} @ 0x{addr:08X}")
        self._refresh_native_ops()

    # ------------------------------------------------------------ Native words

    def _native_span_bytes(self, mv: dict) -> bytes:
        value = mv.get("native_raw_span_hex")
        if isinstance(value, (bytes, bytearray, memoryview)):
            return bytes(value)
        if isinstance(value, str) and value.strip():
            try:
                cleaned = "".join(ch for ch in value if ch in "0123456789abcdefABCDEF")
                if len(cleaned) % 2:
                    cleaned = cleaned[:-1]
                return bytes.fromhex(cleaned)
            except Exception:
                pass
        value = mv.get("native_script_head_hex")
        if isinstance(value, str) and value.strip():
            try:
                cleaned = "".join(ch for ch in value if ch in "0123456789abcdefABCDEF")
                if len(cleaned) % 2:
                    cleaned = cleaned[:-1]
                return bytes.fromhex(cleaned)
            except Exception:
                pass
        return b""

    def _native_word_claims(self, mv: dict, blob_len: int) -> dict[int, list[str]]:
        base = int(mv.get("abs") or 0)
        claims: dict[int, list[str]] = defaultdict(list)
        if not base or blob_len <= 0:
            return claims
        for key, value in mv.items():
            if not str(key).endswith("_addr"):
                continue
            try:
                addr = int(value or 0)
            except Exception:
                continue
            if not (base <= addr < base + blob_len):
                continue
            word_off = ((addr - base) // 4) * 4
            claims[word_off].append(self._field_label(str(key[:-5] or key)))
        for op in list(mv.get("native_field_ops") or []):
            if not isinstance(op, dict):
                continue
            try:
                addr = int(op.get("packet_abs") or 0) + 12
                target = int(op.get("target_offset") or 0)
            except Exception:
                continue
            if base <= addr < base + blob_len:
                word_off = ((addr - base) // 4) * 4
                label, _guess = _native_identity(target)
                claims[word_off].append(f"field operand: {label}")
        return claims

    def _refresh_native_words(self):
        tree = self.native_words_tree
        try:
            tree.delete(*tree.get_children(""))
        except Exception:
            return
        self._native_word_row_to_offset.clear()
        mv = self._selected_move
        if not isinstance(mv, dict):
            return
        blob = self._native_span_bytes(mv)
        base = int(mv.get("abs") or 0)
        if not blob or not base:
            try:
                tree.insert("", "end", values=("-", "-", "-", "-", "-", "No cached native span for this move"))
            except Exception:
                pass
            return
        claims = self._native_word_claims(mv, len(blob))
        # Bound normal browsing to the cached span. Rendering occurs only when
        # this explicit tab is opened, so a large move does not tax selection.
        usable = len(blob) - (len(blob) % 4)
        for off in range(0, usable, 4):
            chunk = blob[off:off+4]
            raw = int.from_bytes(chunk, "big", signed=False)
            signed = raw if raw < 0x80000000 else raw - 0x100000000
            try:
                fv = struct.unpack(">f", chunk)[0]
                ftxt = f"{fv:g}" if math.isfinite(fv) and abs(fv) < 1e12 else ""
            except Exception:
                ftxt = ""
            claim_list = claims.get(off) or []
            claim = " / ".join(dict.fromkeys(claim_list)) if claim_list else "UNKNOWN / UNCLAIMED"
            iid = f"nw_{off:06X}"
            try:
                tree.insert("", "end", iid=iid, values=(f"+0x{off:04X}", f"0x{base+off:08X}", f"0x{raw:08X}", str(signed), ftxt, claim))
                self._native_word_row_to_offset[iid] = off
            except Exception:
                pass

    def _selected_native_word(self):
        mv = self._selected_move
        if not isinstance(mv, dict):
            return (None, None, None)
        sel = self.native_words_tree.selection()
        if not sel:
            return (mv, None, None)
        off = self._native_word_row_to_offset.get(sel[0])
        if off is None:
            return (mv, None, None)
        try:
            addr = int(mv.get("abs") or 0) + int(off)
        except Exception:
            addr = None
        return (mv, off, addr)

    def _copy_selected_native_word_address(self):
        _mv, _off, addr = self._selected_native_word()
        if not addr:
            self._status_var.set("Select a native word first.")
            return
        text = f"0x{int(addr):08X}"
        self.root.clipboard_clear(); self.root.clipboard_append(text)
        self._status_var.set(f"Copied {text}")

    def _edit_selected_native_word(self):
        mv, off, addr = self._selected_native_word()
        if not isinstance(mv, dict) or off is None or not addr:
            self._status_var.set("Select a native word first.")
            return
        blob = self._native_span_bytes(mv)
        if off + 4 > len(blob):
            return
        old_raw = int.from_bytes(blob[off:off+4], "big", signed=False)
        text = simpledialog.askstring(
            "Edit native word",
            f"Move-relative offset +0x{off:04X}\nAddress: 0x{addr:08X}\nCurrent: 0x{old_raw:08X}\n\n"
            "Enter 0xHEX/decimal, f:1.25, or s:-1. This is an immediate raw write.",
            parent=self.root, initialvalue=f"0x{old_raw:08X}",
        )
        if text is None:
            return
        try:
            token = str(text).strip()
            if token.lower().startswith("f:"):
                raw = struct.unpack(">I", struct.pack(">f", float(token[2:].strip())))[0]
            elif token.lower().startswith("s:"):
                raw = int(token[2:].strip(), 0) & 0xFFFFFFFF
            else:
                raw = int(token, 0) & 0xFFFFFFFF
            payload = raw.to_bytes(4, "big")
            from tvcgui.platform.dolphin import wbytes
            ok = tracked_call(self, mv, wbytes, int(addr), payload)
        except Exception as exc:
            messagebox.showerror("Native word write", str(exc), parent=self.root)
            return
        if ok is False:
            messagebox.showerror("Native word write", f"Could not write 0x{addr:08X}.", parent=self.root)
            return
        # Update the cached raw span so repeated experimentation stays coherent
        # without forcing a live rescan.
        updated = bytearray(blob)
        updated[off:off+4] = payload
        mv["native_raw_span_hex"] = bytes(updated).hex(" ").upper()
        _dk = (id(mv), f"native_word:+0x{off:04X}")
        self._dirty.add(_dk); self._dirty_refs[_dk] = (mv, f"native_word:+0x{off:04X}")
        self._status_var.set(f"RAW word write +0x{off:04X} = 0x{raw:08X}")
        self._refresh_native_words()

    # ---------------------------------------------------------------- Raw tab

    def _refresh_raw_keys(self, preselect: str | None = None):
        mv = self._selected_move
        if not isinstance(mv, dict):
            self.raw_combo.configure(values=())
            return
        # Prefer genuinely heavy/native values first, but every cached key can
        # be selected so nothing is hidden from the user.
        heavy = []
        normal = []
        for key, value in mv.items():
            if isinstance(value, (dict, list, tuple, set, bytes, bytearray)) or (isinstance(value, str) and len(value) > 240) or key.startswith("native_"):
                heavy.append(str(key))
            else:
                normal.append(str(key))
        keys = sorted(set(heavy)) + [k for k in sorted(set(normal)) if k not in set(heavy)]
        self.raw_combo.configure(values=keys)
        if preselect in keys:
            self.raw_combo.set(preselect)
        elif self.raw_combo.get() not in keys:
            self.raw_combo.set(keys[0] if keys else "")
        self._raw_status_var.set(f"{len(keys)} cached field(s). Nothing is rendered until Preview or Load full.")

    def _raw_payload_text(self, value, full: bool) -> str:
        if isinstance(value, (bytes, bytearray, memoryview)):
            blob = bytes(value)
            if not full:
                blob = blob[:1024]
            # Hex dump, 16 bytes per line.
            lines = []
            for off in range(0, len(blob), 16):
                chunk = blob[off:off+16]
                hx = " ".join(f"{b:02X}" for b in chunk)
                asc = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
                lines.append(f"{off:06X}  {hx:<47}  {asc}")
            if not full and len(value) > len(blob):
                lines.append(f"\n... previewed {len(blob):,} of {len(value):,} bytes ...")
            return "\n".join(lines)
        if isinstance(value, set):
            value = list(value)
        if isinstance(value, (dict, list, tuple)):
            if not full:
                if isinstance(value, dict):
                    sample = dict(list(value.items())[:20])
                else:
                    sample = list(value)[:20]
                text = json.dumps(sample, indent=2, ensure_ascii=False, default=str)
                if len(value) > 20:
                    text += f"\n\n... previewed 20 of {len(value):,} entries ..."
                return text
            return json.dumps(value, indent=2, ensure_ascii=False, default=str)
        text = str(value)
        if not full and len(text) > 8000:
            return text[:8000] + f"\n\n... previewed 8,000 of {len(text):,} characters ..."
        return text

    def _render_raw_selected(self, full=False):
        mv = self._selected_move
        key = self.raw_combo.get()
        if not isinstance(mv, dict) or not key:
            self._raw_status_var.set("Select a move and raw field first.")
            return
        value = mv.get(key)
        try:
            text = self._raw_payload_text(value, full=bool(full))
        except Exception as exc:
            text = f"Could not render {key}: {exc}"
        self.raw_text.delete("1.0", "end")
        self.raw_text.insert("1.0", text)
        self._raw_status_var.set(f"{key}: {'full value' if full else 'bounded preview'}")

    # --------------------------------------------------------------- Editing

    def _on_table_double_click(self, event):
        item = self.tree.identify_row(event.y)
        column_token = self.tree.identify_column(event.x)
        if not item or not column_token:
            return
        try:
            display = list(self.tree["displaycolumns"])
            index = int(column_token[1:]) - 1
            col = display[index]
        except Exception:
            return
        if col == "move":
            self.tree.selection_set(item)
            self.tree.focus(item)
            self._on_select()
            self._switch_layout("Focused")
            return
        mv = self._item_to_move.get(item)
        if not isinstance(mv, dict): return
        current = self.tree.set(item, col)
        self._route_standard_edit(col, item, mv, current)
        self._refresh_row(item, mv)
        if mv is self._selected_move:
            self._refresh_visible_inspector_tab()

    def _edit_selected_geometry(self):
        if self._selected_move is None:
            self._status_var.set('Select a move first.');return
        self._open_move_geometry(self._selected_item,self._selected_move)

    def _open_move_geometry(self,item,mv):
        try:
            from tvcgui.platform.dolphin import rbytes,wbytes
            from .geometry_tools import populate_geometry
            from .geometry_window import open_move_geometry_window
            context=self._geometry_table();bounds=self._geometry_bounds(mv,context[2])
            def guard():
                now=self._geometry_table()
                if now[:2]!=context[:2] or self._geometry_bounds(mv,now[2])!=bounds:raise ValueError('Fighter or move ownership changed')
            def get_packets():
                guard();return self._read_move_geometry(mv,context)
            def changed(row,values):
                mv['hb_off']=row['offset'];populate_geometry(mv,get_packets())
                self._refresh_row(item,mv);self._refresh_visible_inspector_tab()
                if values[-1]!=row['radius']:self._after_cell_write(item,mv,'hb_main')
                self._status_var.set('Shape changed; export verified geometry through Export balance patch.')
            open_move_geometry_window(self.root,self._move_label(mv),get_packets,guard,rbytes,
                wbytes,changed,
                undo=self._undo_edit, reset=self._reset_edits, transaction=lambda f,*a: self._tracked_call(mv,f,*a))
        except Exception as exc:self._status_var.set(str(exc));messagebox.showinfo('Move geometry',str(exc),parent=self.root)

    def _edit_selected_reach(self):
        if self._selected_move is None:
            self._status_var.set("Select a normal to edit its reach.")
            return
        self._edit_static_reach(self._selected_item, self._selected_move, "stretch_len")

    def _bound_actor(self, require_table=True):
        from tvcgui.core.constants import SLOTS, OFF_CHAR_ID
        from tvcgui.platform.dolphin import rd32, rbytes
        from tvcgui.tools.scanners.normal_scanner import CHR_TBL_PTR_OFF, resolve_chr_tbl_from_live_memory
        binding=binding_from_row(self.target_slot)
        ptr=next((p for label,p,_ in SLOTS if label==self.slot_label),None)
        base=rd32(ptr) if ptr else None
        director=rd32(0x803EFB4C)
        table=binding['chr_tbl_abs']
        # Same slot source as normal_scanner.read_slots_from_constants; the
        # generic resolver's 80k HP limit incorrectly rejects giant fighters.
        if (not isinstance(base,int) or not 0x90000000<=base<=0x94000000-0x4664 or (require_table and not table) or rbytes(0x80000000,6)!=b'STKE08'
                or not isinstance(director,int) or not (0x80000000<=director<=0x81800000-64 or 0x90000000<=director<=0x94000000-64) or rd32(director+12)!=4
                or not binding['char_id'] or rd32(base+OFF_CHAR_ID)!=binding['char_id']
                or binding['fighter_base_abs'] not in (None,base)):
            raise ValueError('Fighter changed or unavailable; reopen Frame Data for the current fighter')
        if require_table and rd32(base+CHR_TBL_PTR_OFF)!=table and resolve_chr_tbl_from_live_memory(base)!=table:
            raise ValueError('Live action table changed; reopen Frame Data')
        return base,table

    def _geometry_table(self):
        from tvcgui.tools.scanners.normal_scanner import CHR_TBL_READ_PAD_BEFORE,read_and_validate_chr_tbl,parse_chr_tbl_entries
        base,table=self._bound_actor();buf=read_and_validate_chr_tbl(table)
        if not buf:raise ValueError('Live action table could not be verified')
        entries=dict(parse_chr_tbl_entries(buf,table-CHR_TBL_READ_PAD_BEFORE,table))
        return base,table,entries

    @staticmethod
    def _geometry_bounds(mv,entries):
        start=mv.get('abs')
        if not start or entries.get(mv.get('id'))!=start:
            raise ValueError('This row has no matching static action root')
        end=min((a for a in entries.values() if a>start),default=start)
        if end<=start:raise ValueError('Move end could not be verified')
        return start,end

    def _read_move_geometry(self,mv,context=None):
        from tvcgui.platform.dolphin import rbytes
        from .geometry_tools import exact,geometry_packets,MAX_SCAN
        base,table,entries=context or self._geometry_table()
        start,end=self._geometry_bounds(mv,entries)
        if self._bound_actor()!=(base,table):raise ValueError('Fighter or table changed')
        raw=exact(rbytes,start,min(end-start,MAX_SCAN))
        return geometry_packets(raw,start)

    def _schedule_geometry_page(self):
        from .geometry_tools import populate_geometry
        generation=self._geometry_generation
        try:context=self._geometry_table()
        except Exception as exc:self._status_var.set(str(exc));return
        jobs=iter(list(self._item_to_move.items()))
        def batch():
            if self._closing or self._layout != "Full" or generation!=self._geometry_generation or self._current_view_key!='hitbox' or not self.root.winfo_exists():return
            try:
                for _ in range(6):
                    item,mv=next(jobs)
                    try:packets=self._read_move_geometry(mv,context)
                    except ValueError:continue
                    populate_geometry(mv,packets);self._refresh_row(item,mv)
                    if mv is self._selected_move:self._refresh_visible_inspector_tab()
            except StopIteration:
                self._status_var.set('Hitbox geometry loaded for verified static actions. Double-click a radius to edit.');return
            except Exception as exc:self._status_var.set(str(exc));return
            self.root.after(15,batch)
        self.root.after_idle(batch)

    def _edit_hitbox_main(self,item,mv,_current):
        from tvcgui.platform.dolphin import rbytes,wbytes
        from .geometry_tools import populate_geometry,set_radius
        try:
            context=self._geometry_table();packets=self._read_move_geometry(mv,context)
            populate_geometry(mv,packets);self._refresh_row(item,mv)
            if not packets:raise ValueError('No supported 35/0D geometry packet in this action; no guessed offset was written.')
            # Choose a specific native shape; one semantic saved-patch entry per move.
            listing='\n'.join(f"{i+1}: +0x{p['offset']:X} — {p['radius']:g} (bones {p['bones'][0]}/{p['bones'][1]})" for i,p in enumerate(packets[:40]))
            if len(packets)>1:
                idx=simpledialog.askinteger('Choose hitbox',listing+'\n\nSelect a shape number:',minvalue=1,maxvalue=len(packets),initialvalue=1,parent=self.root)
                if idx is None:return
                packet=packets[idx-1]
            else:packet=packets[0]
            value=simpledialog.askfloat('Edit hitbox radius',f"{self._move_label(mv)}\nGeometry at +0x{packet['offset']:X}\nNew radius (native script units)",initialvalue=packet['radius'],minvalue=0,maxvalue=100000,parent=self.root)
            if value is None:return
            def guard():
                now=self._geometry_table()
                if now[:2]!=context[:2] or self._geometry_bounds(mv,now[2])!=self._geometry_bounds(mv,context[2]):raise ValueError('Fighter or action ownership changed')
            actual=tracked_call(self, mv, set_radius, rbytes,wbytes,packet,value,guard)
            if actual is False:return
            mv['hb_off']=packet['offset'];populate_geometry(mv,self._read_move_geometry(mv));self._after_cell_write(item,mv,'hb_main')
            self._status_var.set(f'Verified geometry operand {actual:g} at 0x{packet["address"]:08X}. Applies when the shape is next created.')
        except Exception as exc:self._status_var.set(str(exc));messagebox.showinfo('Hitbox radius',str(exc),parent=self.root)

    def _edit_hitbox(self,item,mv,current):
        self._edit_hitbox_main(item,mv,current)

    def _read_static_reach(self, mv):
        from tvcgui.platform.dolphin import rbytes
        _base,_table,entries=self._geometry_table()
        start,end=self._geometry_bounds(mv,entries)
        packet=find_limb_stretch_packet(start,rbytes,scan_len=min(end-start,LIMB_STRETCH_SCAN_MAX))
        if not packet:raise ValueError('No limb-stretch command in this move; use Edit hitbox position / size for actual reach geometry.')
        return packet

    def _edit_static_reach(self, item, mv, col):
        from tvcgui.platform.dolphin import wbytes
        field = _STRETCH_FIELDS[col]
        title = self._field_label(col)
        try:
            packet = self._read_static_reach(mv)
            mv["stretch_packet_addr"] = packet["packet_addr"]
            for key, source in _STRETCH_FIELDS.items():
                mv[key] = packet[source]
                mv[key + "_addr"] = packet[source + "_addr"]
            self._refresh_row(item, mv)
            self._refresh_visible_inspector_tab()
            current = packet[field]
            prompt = f"{self._move_label(mv)}\n{title}"
            if col in ("stretch_part", "stretch_time"):
                value = simpledialog.askinteger(title, prompt, initialvalue=current,
                                                minvalue=0, maxvalue=0xFFFFFFFF, parent=self.root)
                fmt = ">I"
            else:
                value = simpledialog.askfloat(title, prompt + " (1.0 = normal scale)", initialvalue=current, parent=self.root)
                fmt = ">f"
            if value is None:
                return
            if not math.isfinite(value):
                raise ValueError("Enter a finite value.")
            payload = struct.pack(fmt, value)
            fresh = self._read_static_reach(mv)
            address = packet[field + "_addr"]
            if fresh[field + "_addr"] != address or fresh[field] != current:
                raise ValueError("This move's reach changed while editing. Select it again.")
            if not tracked_call(self, mv, wbytes, address, payload):
                raise ValueError("Dolphin did not accept the edit.")
            mv[col] = struct.unpack(fmt, payload)[0]
            self._after_cell_write(item, mv, col)
        except (ValueError, OverflowError, OSError, struct.error) as exc:
            if 'No limb-stretch command' in str(exc):
                self._open_move_geometry(item,mv);return
            self._status_var.set(str(exc))
            messagebox.showinfo(title, str(exc), parent=self.root)

    def _route_standard_edit(self, col_name: str, item: str, mv: dict, current_val: str) -> None:
        if col_name == "atlas_countdown":
            self._status_var.set("Static script evidence only; not an editable cancel window."); return
        if (mv.get("_proj_hit") or {}).get("atlas_native"):
            if self._field_address_for(mv,col_name) and FPI.projectile_editable(col_name):
                self._edit_projectile_value(col_name,item,mv)
            else:self._status_var.set("No direct writable operand for this column. Select a mapped property or raw word; rescan if the effect resource is not loaded.")
            return
        if col_name in ("hb_r","hb_candidates","hb_main","hb","hb_x","hb_y"):
            self._open_move_geometry(item,mv);return
        if col_name in _STRETCH_FIELDS:
            self._edit_static_reach(item, mv, col_name)
            return
        # Projectile and super rows own many additional typed fields.
        try:
            if FSI.is_super_row(mv) and FSI.super_editable(col_name):
                self._edit_super_value(col_name, item, mv)
                return
        except Exception:
            pass
        try:
            if FPI.is_projectile_row(mv) and FPI.projectile_editable(col_name):
                self._edit_projectile_value(col_name, item, mv)
                return
        except Exception:
            pass

        routes = {
            "damage": self._edit_damage,
            "meter": self._edit_meter,
            "startup": self._edit_startup,
            "active": self._edit_active,
            "active2": self._edit_active2,
            "hitstun": self._edit_hitstun,
            "blockstun": self._edit_blockstun,
            "hitstop": self._edit_hitstop,
            "hit_spark": self._edit_hit_spark,
            "post_link": self._edit_post_link,
            "kb_type": self._edit_kb_type,
            "launch_profile": self._edit_launch_profile,
            "kb_unknown": self._edit_kb_unknown,
            "ground_kb": self._edit_ground_kb,
            "ground_kb_y": self._edit_ground_kb_y,
            "kb_x": self._edit_kb_x,
            "air_kb": self._edit_air_kb,
            "combo_kb_mod": self._edit_combo_kb_mod,
            "hit_reaction": self._edit_hit_reaction,
            "hit_result_flags": self._edit_hit_result_flags,
            "hb_main": self._edit_hitbox_main,
            "hb": self._edit_hitbox,
        }
        fn = routes.get(col_name)
        if fn:
            fn(item, mv, current_val)
            return
        if col_name == "superbg":
            self._toggle_superbg(item, mv); return
        if col_name == "speed_mod":
            self._edit_speed_mod(item, mv, current_val); return
        if col_name == "attack_property":
            self._edit_attack_property(item, mv, current_val); return
        if self._field_address_for(mv, col_name):
            self._edit_field_backing_key(col_name, mv)
            return
        self._status_var.set(f"{self._field_label(col_name)} has no exact writable backing address. It is cached/provenance data, not a game value.")

    def _edit_projectile_value(self, col: str, item: str, mv: dict):
        info = FPI.PROJECTILE_FIELD_INFO.get(col)
        if not info:
            self._status_var.set(f"No projectile writer for {col}"); return
        _key, label, typ = info
        if (mv.get("_proj_hit") or {}).get("atlas_native"):label=FPI.NATIVE_LABELS.get(col,label)
        current = FPI.format_projectile_value(mv, col)
        hit = mv.get('_proj_hit') or {}
        if hit.get('atlas_native') and not self._field_address_for(mv,col):
            self._status_var.set('No live operand for this field. Rescan projectiles to locate missing resources.');return
        meaning = FDGlossary.description(col)
        if hit.get('atlas_catalog_edit'):
            if _key.startswith('raw_'):meaning = (meaning or '') + '\nRaw native word: changing this may alter flags or unmapped behavior.'
            meaning = (meaning or '') + '\nShared definitions or motion blocks affect every referencing attack.'

        help_line = f"\n\n{meaning}" if meaning else ""
        text = simpledialog.askstring(f"Edit {label}", f"{label}\nType: {typ}\nCurrent: {current}{help_line}\n\nNew value:", parent=self.root, initialvalue=str(current or "0"))
        if text is None: return
        try:
            value = float(text) if typ == "f32" else int(text, 0)
            hit = mv.get("_proj_hit") or {}
            if hit.get("atlas_native"):
                from tvcgui.platform.dolphin import rbytes
                base,table = self._bound_actor()
                fresh=NP.verify_live(rbytes,table,hit)
                NP.validate_edit(fresh,_key,value)
                if self._bound_actor() != (base,table):raise ValueError("Fighter table changed during verification")
                expected = NP.expected_field_address(hit,_key)
                if not expected or FPI.projectile_field_addr(mv,col) != expected or hit.get("proj_damage_peers"):
                    raise ValueError("No exact native field writer for this value")
                if typ == "f32" and not math.isfinite(value):raise ValueError("Expected finite value")
                if col == "damage" and not hit.get("atlas_catalog_edit") and hit.get("fmt") != "super_beam_card" and not 0 <= value <= 65535:
                    raise ValueError("Template damage must be 0–65535")
                for k in ("min_speed","max_speed","speed","accel","arc","arc2"):
                    if k in fresh:hit[k]=fresh[k]
            ok = tracked_call(self, mv, FPI.write_projectile_value, mv, col, value)
        except Exception as exc:
            messagebox.showerror("Invalid value", str(exc), parent=self.root); return
        if not ok:
            messagebox.showerror("Write failed", f"Could not write {label}.", parent=self.root); return
        if _key in {"speed", "accel", "min_speed", "max_speed", "arc", "arc2", "super_speed", "super_accel"} and hit.get("engine_motion"):
            # The detailed variant summary was a snapshot, not a live feed.
            hit["engine_motion"] = "Motion edited; reopen Frame Data for a fresh variant snapshot"
        _dk = (id(mv), col); self._dirty.add(_dk); self._dirty_refs[_dk] = (mv, col); self._refresh_row(item, mv)
        if hit.get('atlas_catalog_edit'):self._refresh_projectile_aliases()
        self._refresh_visible_inspector_tab()
        self._status_var.set(f"Wrote {label}")

    def _refresh_projectile_aliases(self):
        from tvcgui.platform.dolphin import rbytes
        # One snapshot per bound resource, then update all cached aliases.
        resources={}
        for row in self.moves:
            hit=row.get('_proj_hit') or {}
            if not hit.get('atlas_catalog_edit'):continue
            key=(hit['atlas_edit_base'],hit['atlas_edit_size'])
            if key not in resources:resources[key]=rbytes(*key)
            data=resources[key]
            if not data or len(data)!=key[1]:continue
            for field,(off,typ) in hit['atlas_field_map'].items():
                hit[field]=struct.unpack_from('>'+typ,data,off)[0]
            if 'dmg' in hit:row['damage']=hit['engine_damage']=hit['dmg']
            if 'raw_flags_a' in hit and 'raw_flags_b' in hit:
                a,b=hit['raw_flags_a'],hit['raw_flags_b']
                hit['engine_flags']=f'0x{a:08X} / 0x{b:08X}'
                hit['engine_default_hitstun']=12 if a&1 else 17 if a&2 else 21 if a&4 else 17
                hit['engine_default_blockstun']=9 if a&1 else 12 if a&2 else 15 if a&4 else 12
                hit['engine_clash_class']=f'0x{(b&0x1c0) or 0x100:X}'
                hit['engine_reflection_veto']='Set' if b&1 else 'Clear'
                hit['engine_reflection_request']='Set' if a&0x8000 else 'Clear'
        for item,row in self._item_to_move.items():
            if (row.get('_proj_hit') or {}).get('atlas_catalog_edit'):self._refresh_row(item,row)

    def _edit_super_value(self, col: str, item: str, mv: dict):
        info = FSI.super_field_edit_info(col)
        if not info:
            self._status_var.set(f"No super writer for {col}"); return
        _key, label, typ = info
        current = FSI.format_super_value(mv, col)
        text = simpledialog.askstring(f"Edit {label}", f"{label}\nType: {typ}\nCurrent: {current}\n\nNew value:", parent=self.root, initialvalue=str(current or "0"))
        if text is None: return
        try:
            value = float(text) if typ == "f32" else int(text, 0)
            ok = tracked_call(self, mv, FSI.write_super_value, mv, col, value)
        except Exception as exc:
            messagebox.showerror("Invalid value", str(exc), parent=self.root); return
        if not ok:
            messagebox.showerror("Write failed", f"Could not write {label}.", parent=self.root); return
        _dk = (id(mv), col); self._dirty.add(_dk); self._dirty_refs[_dk] = (mv, col); self._refresh_row(item, mv)
        self._status_var.set(f"Wrote {label}")

    def _ensure_speed_mod(self, mv):
        if mv.get("speed_mod_addr") is not None: return
        move_abs = mv.get("abs")
        if not move_abs: return
        try:
            from tvcgui.platform.dolphin import rbytes
            addr, cur, sig = find_speed_mod_addr(move_abs, rbytes)
        except Exception:
            addr, cur, sig = (None, None, None)
        if addr:
            mv["speed_mod_addr"] = addr; mv["speed_mod"] = cur; mv["speed_mod_sig"] = sig

    def _edit_speed_mod(self, item, mv, current):
        self._ensure_speed_mod(mv)
        addr = mv.get("speed_mod_addr")
        if not addr:
            messagebox.showerror("Speed Modifier", "Signature not found for this move.", parent=self.root); return
        cur = mv.get("speed_mod")
        try: cur = int(cur if cur is not None else str(current).split()[0])
        except Exception: cur = 0
        new = ask_integer_with_help(self.root, title="Edit Speed Modifier", prompt="New speed modifier byte (0-255)", help_text=get_field_help("speed_mod"), initialvalue=cur, minvalue=0, maxvalue=255, address=int(addr))
        if new is None: return
        if tracked_call(self, mv, write_speed_mod_inline, mv, int(new), U.WRITER_AVAILABLE):
            mv["speed_mod"] = int(new); self.tree.set(item, "speed_mod", U.fmt_speed_mod_ui(new)); self._after_cell_write(item, mv, "speed_mod")
        else:
            messagebox.showerror("Speed Modifier", "Failed to write speed modifier byte.", parent=self.root)

    def _ensure_attack_property(self, mv):
        if mv.get("attack_property_addr") is not None: return
        move_abs = mv.get("abs")
        if not move_abs: return
        try:
            from tvcgui.platform.dolphin import rbytes
            addr, cur, sig = find_attack_property_addr(move_abs, rbytes)
        except Exception:
            addr, cur, sig = (None, None, None)
        if addr:
            mv["attack_property_addr"] = addr; mv["attack_property"] = cur; mv["attack_property_sig"] = sig

    def _edit_attack_property(self, item, mv, current):
        self._ensure_attack_property(mv)
        addr = mv.get("attack_property_addr")
        if not addr:
            messagebox.showerror("Attack Property", "Signature not found for this move.", parent=self.root); return
        cur = mv.get("attack_property")
        if cur is None: cur = parse_attack_property(current) or 0
        text = simpledialog.askstring("Edit Attack Property", f"Current: {fmt_attack_property(cur)}\nAddress: 0x{int(addr):08X}\n\nEnter byte as decimal or 0xHEX:", initialvalue=f"0x{int(cur)&0xFF:02X}", parent=self.root)
        if text is None: return
        try: value = int(text.strip(), 0) & 0xFF
        except Exception:
            messagebox.showerror("Invalid value", "Use decimal or 0xHEX.", parent=self.root); return
        try:
            from tvcgui.platform.dolphin import wbytes
            ok = tracked_call(self, mv, wbytes, int(addr), bytes([value]))
        except Exception:
            ok = False
        if not ok:
            messagebox.showerror("Write failed", "Failed to write attack property byte.", parent=self.root); return
        mv["attack_property"] = value; self.tree.set(item, "attack_property", fmt_attack_property(value)); self._after_cell_write(item, mv, "attack_property")

    def _edit_direct_cached_u32(self, key: str, mv: dict):
        addr_key = {"native_property_a": "native_property_a_addr", "native_property_b": "native_property_b_addr", "native_hit_result_raw": "native_hit_result_addr"}.get(key)
        addr = mv.get(addr_key) if addr_key else None
        if not addr:
            self._status_var.set(f"No exact write address for {key}."); return
        old = int(mv.get(key) or 0) & 0xFFFFFFFF
        text = simpledialog.askstring("Edit raw native value", f"{key}\nAddress: 0x{int(addr):08X}\n\nEnter decimal or 0xHEX:", initialvalue=f"0x{old:08X}", parent=self.root)
        if text is None: return
        try: value = int(text.strip(), 0) & 0xFFFFFFFF
        except Exception:
            messagebox.showerror("Invalid value", "Use decimal or 0xHEX.", parent=self.root); return
        if not tracked_call(self, mv, write_u32_field_inline, mv, addr_key, key, value):
            messagebox.showerror("Write failed", f"Could not write {key}.", parent=self.root); return
        _dk = (id(mv), key); self._dirty.add(_dk); self._dirty_refs[_dk] = (mv, key); self._status_var.set(f"Wrote {key} = 0x{value:08X}")

    # FDCellEditorsMixin callbacks / compatibility.
    def _after_cell_write(self, item, mv, col_name=None):
        if col_name:
            _dk = (id(mv), str(col_name))
            self._dirty.add(_dk); self._dirty_refs[_dk] = (mv, str(col_name))
        self._refresh_row(item, mv)
        if mv is self._selected_move:
            self._refresh_visible_inspector_tab()
        self._status_var.set(f"Wrote {fd_tree.FD_LABELS.get(str(col_name), str(col_name))}")

    def _apply_row_tags(self, item, mv):
        return

    def _set_status_for_item(self, item, mv):
        if isinstance(mv, dict):
            self._status_var.set(f"{self._move_label(mv)}  |  {_fmt_addr(mv.get('abs')) or 'no address'}")

    # --------------------------------------------------------------- Patch save

    def _patch_group_for_col(self, col: str) -> str | None:
        mapping = {
            "startup": "active", "active": "active", "active2": "active2",
            "damage": "damage", "meter": "meter", "hitstun": "hitstun",
            "blockstun": "blockstun", "hitstop": "hitstop",
            "hit_spark": "hit_spark", "stretch_part": "stretch_part",
            "stretch_len": "stretch_len", "stretch_width": "stretch_width",
            "stretch_height": "stretch_height", "stretch_time": "stretch_time",
            "post_link": "post_link", "launch_profile": "launch_profile",
            "kb_unknown": "kb_unknown", "kb_x": "kb_x", "air_kb": "air_kb",
            "speed_mod": "speed_mod", "attack_property": "attack_property",
            "hit_reaction": "hit_reaction", "hit_result_flags": "hit_result_flags",
            "superbg": "superbg", "combo_kb_mod": "combo_kb_mod",
            "proj_dmg": "proj_dmg", "hb_main": "hb", "hb": "hb",
        }
        return mapping.get(str(col))

    def _patch_value(self, mv: dict, group: str):
        if group == "active":
            s, e = mv.get("active_start"), mv.get("active_end")
            return None if s is None or e is None else {"start": int(s), "end": int(e)}
        if group == "active2":
            s, e = mv.get("active2_start"), mv.get("active2_end")
            return None if s is None or e is None else {"start": int(s), "end": int(e)}
        if group == "superbg":
            raw = mv.get("superbg_val")
            return None if raw is None else {"enabled": bool(int(raw) == 0x04), "raw": int(raw) & 0xFF}
        if group == "hb":
            return None if mv.get("hb_r") is None else float(mv.get("hb_r"))
        if group in {"kb_x", "air_kb", "stretch_len", "stretch_width", "stretch_height"}:
            v = mv.get(group)
            return None if v is None else float(v)
        v = mv.get(group)
        return v

    def _patch_addresses(self, mv: dict) -> dict:
        keys = (
            "abs", "damage_addr", "meter_addr", "active_addr", "active2_addr",
            "stun_addr", "knockback_addr", "speed_mod_addr", "attack_property_addr",
            "hit_reaction_addr", "hit_result_addr", "superbg_addr", "combo_kb_mod_addr",
            "hit_spark_addr", "stretch_part_addr", "stretch_len_addr", "stretch_width_addr",
            "stretch_height_addr", "stretch_time_addr", "post_link_addr", "proj_tpl", "hb_off",
        )
        out = {}
        base = mv.get("abs")
        for key in keys:
            value = mv.get(key)
            if value in (None, ""):
                continue
            if key == "hb_off":
                try: out[key] = int(value)
                except Exception: out[key] = str(value)
                continue
            try:
                iv = int(value)
                out[key] = f"0x{iv:08X}"
                if base and key != "abs":
                    out[f"{key}_rel"] = iv - int(base)
            except Exception:
                out[key] = str(value)
        return out

    def _export_balance_patch(self):
        from .session_export import export_dialog
        result=export_dialog(self.root)
        if result:
            count,skipped=result
            self._status_var.set(f'Exported {count} verified move(s); {skipped} nonportable edit(s) skipped.')

    def _save_patch(self):
        if not self._dirty_refs:
            self._status_var.set("No semantic frame-data edits to save yet.")
            return
        entries = []
        seen = set()
        skipped = 0
        for _dk, (mv, col) in list(self._dirty_refs.items()):
            if (mv.get('_proj_hit') or {}).get('atlas_catalog_edit'):
                skipped+=1;continue
            group = self._patch_group_for_col(col)
            if not group:
                skipped += 1
                continue
            dedupe = (id(mv), group)
            if dedupe in seen:
                continue
            seen.add(dedupe)
            value = self._patch_value(mv, group)
            if value is None:
                continue
            entries.append({
                "group": group,
                "value": value,
                "original": None,
                "display": {},
                "selector": {
                    "character": str(self.target_slot.get("char_name") or self.slot_label),
                    "move_label": self._move_label(mv),
                    "move_id": mv.get("id"),
                    "current_move_id": mv.get("id"),
                    "kind": mv.get("kind"),
                    "segment_index": mv.get("_hit_segment_index"),
                    "tier": mv.get("dup_index"),
                    "scan_index": mv.get("_scan_index"),
                    "abs": _fmt_addr(mv.get("abs")) or None,
                    "projectile": bool(FPI.is_projectile_row(mv)),
                },
                "addresses": self._patch_addresses(mv),
            })
        if not entries:
            self._status_var.set("The current edits are raw/research writes and are not supported by the normal patch runtime. They remain live in this session.")
            return
        default_dir = FDPatchRuntime.patch_default_dir()
        os.makedirs(default_dir, exist_ok=True)
        char = str(self.target_slot.get("char_name") or "character")
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save frame-data patch",
            initialdir=default_dir,
            initialfile=f"{char}_frame_patch.json",
            defaultextension=".json",
            filetypes=[("JSON patch", "*.json"), ("All files", "*.*")],
        )
        if not path:
            return
        now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
        key = str(self.target_slot.get("char_name") or self.slot_label or "Unknown")
        doc = {
            "schema": FDPatchRuntime.SCHEMA,
            "title": f"{key} frame-data patch",
            "created_by": "TvC Continuo Lean Frame Data Workbench",
            "created_at": now,
            "updated_at": now,
            "characters": {
                key: {
                    "character": key,
                    "slot_label": self.slot_label,
                    "change_count": len(entries),
                    "changes": entries,
                }
            },
        }
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(doc, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
        except Exception as exc:
            messagebox.showerror("Save patch", str(exc), parent=self.root)
            return
        msg = f"Saved {len(entries)} semantic change(s) to {os.path.basename(path)}"
        if skipped:
            msg += f". {skipped} raw/research write(s) are session-only."
        self._status_var.set(msg)

    # ------------------------------------------------------------- Misc actions

    def _show_bones(self):
        try:
            from tvcgui.platform.dolphin import rbytes,wbytes
            from .geometry_window import open_geometry_window
            base,table=self._bound_actor(require_table=False)
            def guard():
                if self._bound_actor(require_table=False)!=(base,table):raise ValueError('Fighter changed; reopen Frame Data')
            open_geometry_window(self.root,base,guard,rbytes,wbytes,self.slot_label)
        except Exception as exc:messagebox.showerror('Bones',str(exc),parent=self.root)

    def _show_raw_bones(self):
        if BoneScanner is None:
            messagebox.showerror("Bones", "Bone scanner is unavailable in this build.", parent=self.root)
            return
        from tvcgui.core.constants import SLOTS, OFF_CHAR_ID
        from tvcgui.platform.dolphin import rd32, rbytes, wbytes
        from tvcgui.tools.scanners.fighter_resolver import SlotResolver
        binding = binding_from_row(self.target_slot)
        ptr = next((address for label, address, _team in SLOTS if label == self.slot_label), None)
        resolver = SlotResolver()
        def current_actor():
            actor, fresh = resolver.resolve_base(ptr) if ptr else (None, False)
            if fresh and actor and binding['char_id'] and rd32(actor + OFF_CHAR_ID) == binding['char_id']:
                return actor
            return None
        base = current_actor()
        if not base or binding['fighter_base_abs'] not in (None, base):
            messagebox.showinfo("Live bones", "Open Frame Data for the current fighter during a match to scan its bones.", parent=self.root)
            return
        win = tk.Toplevel(self.root)
        try: apply_titlebar_icon(win, self.root)
        except Exception: pass
        win.title(f"Bones: {self.slot_label} @ 0x{base:08X}")
        win.geometry("1040x560")
        top = ttk.Frame(win, padding=8); top.pack(fill="x")
        start_var = tk.StringVar(value="0x3000")
        len_var = tk.StringVar(value="0x5000")
        budget_var = tk.StringVar(value="96")
        status_var = tk.StringVar()
        ttk.Label(top, text="Start +").pack(side="left")
        ttk.Entry(top, textvariable=start_var, width=10).pack(side="left", padx=(4, 12))
        ttk.Label(top, text="Length").pack(side="left")
        ttk.Entry(top, textvariable=len_var, width=10).pack(side="left", padx=(4, 12))
        ttk.Label(top, text="Budget").pack(side="left")
        ttk.Entry(top, textvariable=budget_var, width=6).pack(side="left", padx=(4, 12))
        tree = ttk.Treeview(win, columns=("addr", "floats", "zeros", "changes", "patterns", "score", "sample"), show="headings")
        for col, label, width in (("addr","Address",120),("floats","Floats",70),("zeros","Zeros",70),("changes","Changes",75),("patterns","Patterns",75),("score","Score",75),("sample","Sample",480)):
            tree.heading(col, text=label); tree.column(col, width=width, anchor="w" if col=="sample" else "center", stretch=(col=="sample"))
        tree.pack(fill="both", expand=True, padx=8, pady=(0,6))
        ttk.Label(win, textvariable=status_var, anchor="w").pack(fill="x", padx=8, pady=(0,8))
        state = {"scanner": None, "running": True, "signature": None}
        def parse(token, default):
            try: return int(str(token).strip(), 0)
            except Exception: return default
        def rebuild():
            start = parse(start_var.get(), 0x3000); length = parse(len_var.get(), 0x5000)
            try:
                state["scanner"] = BoneScanner(base, start_off=start, scan_len=length, max_results=256)
                state["running"] = True
                state["signature"] = None
                tree.delete(*tree.get_children())
                status_var.set(f"Candidate blocks in 0x{base+start:08X}–0x{base+start+length:08X}. Select a row to edit or scale.")
            except Exception as exc:
                messagebox.showerror("Bones", str(exc), parent=win)
        def toggle():
            state["running"] = not state["running"]
            pause_btn.configure(text="Pause" if state["running"] else "Resume")
        ttk.Button(top, text="Apply range", command=rebuild).pack(side="left", padx=(0,6))
        pause_btn = ttk.Button(top, text="Pause", command=toggle); pause_btn.pack(side="left")
        def edit_selected(_evt=None, *, scale=False):
            sel = tree.selection()
            if not sel:
                status_var.set("Select a candidate block first.")
                return
            addr = int(tree.set(sel[0], "addr"), 16)
            try:
                if current_actor() != base:
                    raise ValueError("The fighter changed or disconnected. Reopen Frame Data.")
                size = 48 if scale else 32
                raw = rbytes(addr, size)
                if not raw or len(raw) != size:
                    raise ValueError("Could not read the selected block.")
                if scale:
                    scale_matrix_basis(raw, 1.0)
                    factor = simpledialog.askfloat("Scale candidate bone", f"Scale factor for 0x{addr:08X} (1 = current size)",
                                                   initialvalue=1.0, parent=win)
                    if factor is None:
                        return
                    # Use the current pose after the dialog closes.
                    raw = rbytes(addr, size) or b""
                    payload = scale_matrix_basis(raw, factor)
                else:
                    values = struct.unpack(">8f", raw)
                    text = simpledialog.askstring("Edit candidate block", f"Eight float values at 0x{addr:08X}",
                        parent=win, initialvalue=", ".join(f"{v:.9g}" for v in values))
                    if text is None:
                        return
                    values = [float(x.strip()) for x in text.split(",")]
                    if len(values) != 8 or not all(map(math.isfinite, values)):
                        raise ValueError("Enter eight finite numbers.")
                    payload = struct.pack(">8f", *values)
                if current_actor() != base or rbytes(addr, size) != raw:
                    raise ValueError("The fighter or pose changed. Pause Dolphin and try again.")
                if not wbytes(addr, payload):
                    raise ValueError("Dolphin did not accept the write.")
                status_var.set(f"Updated candidate block at 0x{addr:08X}.")
            except Exception as exc:
                messagebox.showerror("Bones", str(exc), parent=win)
        ttk.Button(top, text="Edit values", command=edit_selected).pack(side="left", padx=6)
        ttk.Button(top, text="Scale selected", command=lambda: edit_selected(scale=True)).pack(side="left")
        tree.bind("<Double-1>", edit_selected)
        def tick():
            if not win.winfo_exists(): return
            scanner = state.get("scanner")
            if state.get("running") and scanner is not None:
                if current_actor() != base:
                    tree.delete(*tree.get_children())
                    status_var.set("The fighter changed or disconnected. Waiting for the original fighter.")
                    state["after"] = win.after(200, tick)
                    return
                try: scanner.step(budget_blocks=max(16, min(512, parse(budget_var.get(), 96))))
                except Exception: pass
                rows = list(getattr(scanner, "results", []) or [])[:96]
                sig = tuple((r.addr, round(r.score,2), r.change_count) for r in rows)
                if sig != state.get("signature"):
                    state["signature"] = sig
                    selection = tree.selection()
                    tree.delete(*tree.get_children(""))
                    for r in rows:
                        sample = ", ".join(f"{v:.3g}" for v in (r.sample or ()))
                        tree.insert("", "end", iid=str(r.addr), values=(f"0x{r.addr:08X}", r.float_count, r.zero_count, r.change_count, r.pattern_hits, f"{r.score:.2f}", sample))
                    if selection and tree.exists(selection[0]):
                        tree.selection_set(selection[0])
            state["after"] = win.after(100, tick)
        def cleanup(event):
            if event.widget == win and state.get("after"):
                win.after_cancel(state.pop("after"))
        win.bind("<Destroy>", cleanup)
        rebuild(); tick()

    def _edit_owner(self):
        from tvcgui.platform.dolphin import rd32, mem2_latch_info
        base, table = self._bound_actor()
        return (base, table, rd32(0x803EFB4C), mem2_latch_info().get('pid'), self.slot_label)

    def _tracked_call(self, mv, fn, *args, **kwargs):
        try:
            owner = self._edit_owner()
            self._edit_history=session_history(owner)
            portable=None
            try:
                base,table,entries=self._geometry_table()
                start,end=self._geometry_bounds(mv,entries)
                portable={'character':str(self.target_slot.get('char_name') or self.slot_label), 'char_id':binding_from_row(self.target_slot)['char_id'], 'move_id':int(mv['id']), 'table_rel':start-table, 'start':start,'end':end}
            except Exception:pass
            dirty = {k:v for k,v in self._dirty_refs.items() if k[0] == id(mv)}
            return self._edit_history.call(owner, mv, dirty, fn, *args, portable=portable, **kwargs)
        except Exception as exc:
            self._status_var.set(str(exc))
            messagebox.showerror('Frame data edit', str(exc), parent=self.root)
            return False

    def _restore_edits(self, all_edits=False):
        from tvcgui.platform.dolphin import rbytes, wbytes
        try:self._edit_history=session_history(self._edit_owner())
        except Exception as exc:self._status_var.set(str(exc));return False
        if not self._edit_history.entries:
            self._status_var.set('No edits recorded for the current live fighter.')
            return False
        if all_edits and not messagebox.askyesno('Reset to default',
                'Restore all edits recorded for this fighter to their values before editing? Saved patch files are not deleted. Earlier or external changes are not included.', parent=self.root):
            return False
        try:
            candidates=self._edit_history.entries if all_edits else self._edit_history.entries[-1:]
            _,table=self._bound_actor()
            for edit in candidates:
                hit=edit.move.get('_proj_hit') or {}
                if hit.get('atlas_catalog_edit'):NP.verify_live(rbytes,table,hit)
            edits = self._edit_history.restore(self._edit_owner(), rbytes, wbytes, all_edits=all_edits)
            for edit in reversed(edits):
                for key in list(self._dirty_refs):
                    if key[0] == id(edit.move): self._dirty_refs.pop(key)
                self._dirty_refs.update(edit.dirty)
                for mv in self._item_to_move.values():
                    if (edit.move.get('_proj_hit') or {}).get('atlas_catalog_edit'):continue
                    if mv is not edit.move and mv.get('abs')==edit.move.get('abs') and mv.get('id')==edit.move.get('id') and mv.get('_hit_segment_index')==edit.move.get('_hit_segment_index'):
                        mv.update(edit.move)
            self._dirty = set(self._dirty_refs)
            if any((e.move.get('_proj_hit') or {}).get('atlas_catalog_edit') for e in edits):self._refresh_projectile_aliases()
            for item, mv in self._item_to_move.items():
                self._refresh_row(item, mv)
            self._refresh_visible_inspector_tab()
            self._status_var.set(f'Restored {len(edits)} recorded edit(s) in live memory.')
            return True
        except Exception as exc:
            self._status_var.set(str(exc))
            messagebox.showerror('Restore frame data', str(exc), parent=self.root)
            return False

    def _undo_edit(self):
        return self._restore_edits()

    def _reset_edits(self):
        return self._restore_edits(all_edits=True)

    def _open_projectile_overrides(self):
        from .projectile_override_view import open_overrides
        open_overrides(self)

    def _open_native_cancels(self):
        from .native_cancel_view import open_native_cancels
        move=self._selected_move or {}
        source=move.get("id") if not move.get("_proj_hit") else None
        open_native_cancels(self.root,self.slot_label,self.target_slot,source=source if isinstance(source,int) else None)

    def _open_atlas_evidence(self):
        from .atlas_evidence import open_evidence
        move = self._selected_move or {}
        open_evidence(self.root, self.target_slot.get("char_name"), move.get("id"))

    def _copy_selected_address(self):
        mv = self._selected_move
        if not isinstance(mv, dict) or not mv.get("abs"):
            self._status_var.set("Select a move with a native address first.")
            return
        text = _fmt_addr(mv.get("abs"))
        self.root.clipboard_clear(); self.root.clipboard_append(text)
        self._status_var.set(f"Copied {text}")

    def _refresh_selected_display(self):
        """Refresh only UI formatting from the current cached dictionary.

        This is deliberately not a scanner button. Expensive re-probing stays
        outside normal workbench use so the editor cannot become hungry again.
        """
        mv, item = self._selected_move, self._selected_item
        if isinstance(mv, dict) and item:
            self._refresh_row(item, mv)
            self._refresh_visible_inspector_tab()
            self._status_var.set("Refreshed selected row from cache. No scan was run.")
        else:
            self._status_var.set("Select a move first.")

    def _on_close(self):
        self._closing = True
        try:
            if self._search_after:
                self.root.after_cancel(self._search_after)
        except Exception:
            pass
        try:
            (self._outer if self._embedded else self.root).destroy()
        except Exception: pass


def open_editable_frame_data_window(slot_label, scan_data):
    import time
    launch_started = time.perf_counter()
    if not scan_data:
        return
    target = None
    for slot in scan_data:
        if isinstance(slot, dict) and slot.get("slot_label") == slot_label:
            target = slot; break
    if not target:
        return
    _prepare_roster_target(target)

    def create(master_root):
        ui_started = time.perf_counter()
        LeanFrameDataWindow(master_root, slot_label, target)
        elapsed = (time.perf_counter() - ui_started) * 1000.0
        if elapsed >= 250.0:
            print(f"[fd window] Tk construction {slot_label}: {elapsed:.0f} ms", flush=True)

    prep_elapsed = (time.perf_counter() - launch_started) * 1000.0
    if prep_elapsed >= 250.0:
        print(f"[fd window] profile preparation {slot_label}: {prep_elapsed:.0f} ms", flush=True)
    tk_call(create)


def _prepare_roster_target(target):
    # Preserve observed timing enrichment, but only for the requested fighter.
    # The old entry point walked every slot before even deciding which window
    # to open.
    try:
        apply_observations_to_scan_data([target])
    except Exception:
        pass
    # Runtime protection capture is a small JSON overlay and restores the exact
    # invulnerability / guard / counter / armor / Baroque windows without
    # starting any live poller or scanner.
    if apply_runtime_protection_observations is not None:
        try:
            char_id = int(target.get("char_id") or target.get("id") or target.get("character_id") or 0)
        except Exception:
            char_id = 0
        if char_id > 0:
            try:
                apply_runtime_protection_observations(target.get("moves", []) or [], char_id)
            except Exception:
                pass



ROSTER_SLOTS = ("P1-C1", "P1-C2", "P2-C1", "P2-C2")
_ROSTER_WINDOW = None


class RosterFrameDataWindow:
    """One native window, prebuilt fighter panes, independent edit histories."""
    def __init__(self, master, rows, names, validate, refresh, *, loading=None, notice=""):
        self.master = master
        self.root = tk.Toplevel(master)
        self.root.title("Frame Data — roster")
        width = min(1540, self.root.winfo_screenwidth() - 40)
        height = min(860, self.root.winfo_screenheight() - 90)
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(min(width, 900), min(height, 550))
        try:
            apply_titlebar_icon(self.root, master)
        except Exception:
            pass
        fd_tree.configure_styles(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.panes = {}
        self.selected = None
        self._preload_after = None
        self._pending = []
        self._preloading = False
        self._preload_errors = {}
        self._closed = False
        self.tabs = {}
        self.header = ttk.Frame(self.root, style="FD.TFrame", padding=(8, 5))
        self.header.pack(fill="x")
        for slot in ROSTER_SLOTS:
            button = ttk.Button(self.header, command=lambda slot=slot: self.select(slot))
            button.pack(side="left", expand=True, fill="x", padx=2)
            self.tabs[slot] = button
        self.refresh_button = ttk.Button(self.header, text="Refresh roster", command=refresh)
        self.refresh_button.pack(side="right", padx=5)
        self.status = ttk.Label(self.root, style="Muted.Top.TLabel", padding=(12, 6))
        self.status.pack(fill="x")
        self.body = ttk.Frame(self.root, style="FD.TFrame")
        self.body.pack(fill="both", expand=True)
        self.wait_card = ttk.Frame(self.body, style="Hero.TFrame", padding=(28, 24))
        self.wait_title = ttk.Label(self.wait_card, style="HeroTitle.TLabel")
        self.wait_title.pack(anchor="w")
        self.message = ttk.Label(self.wait_card, style="HeroSub.TLabel", wraplength=670, justify="left")
        self.message.pack(anchor="w", pady=(12, 14))
        self.progress = ttk.Progressbar(self.wait_card, mode="indeterminate", length=360)
        self.progress.pack(fill="x", pady=(0, 12))
        self.detail = ttk.Label(self.wait_card, style="HeroSub.TLabel", wraplength=670, justify="left")
        self.detail.pack(anchor="w")
        self.update(rows, names, validate, refresh, loading=loading, notice=notice)

    def _cancel_preload(self):
        if self._preload_after is not None:
            self.root.after_cancel(self._preload_after)
            self._preload_after = None
        self._pending.clear()
        self._preloading = False

    def _hide_panes(self):
        for pane in self.panes.values():
            pane._outer.pack_forget()
        self.progress.stop()
        self.wait_card.place_forget()
        for key in ("<Control-z>", "<Control-f>", "<Escape>"):
            self.root.unbind(key)

    def update(self, rows, names, validate, refresh, *, focus=True, loading=None, notice=""):
        if self._closed:
            return
        self._cancel_preload()
        self._preload_errors.clear()
        self.validate = validate
        self.loading = loading
        self.notice = notice
        self.names = dict(names)
        self.refresh_button.configure(command=refresh)
        self.rows = {r["slot_label"]: r for r in rows if r.get("slot_label") in ROSTER_SLOTS}
        for slot, pane in list(self.panes.items()):
            # Preserve edit/undo state only while the original table is still live.
            if slot not in self.rows or not validate(slot, pane.target_slot):
                pane._on_close()
                del self.panes[slot]
        for slot, button in self.tabs.items():
            name = names.get(slot) or "Empty"
            state = (" · Cached" if slot in self.rows else
                     " · Loading" if name != "Empty" and loading else
                     " · Unverified" if name != "Empty" else "")
            button.configure(text=f"{slot} · {name}{state}")
        self.selected = self.selected or next(iter(self.rows), ROSTER_SLOTS[0])
        if loading:
            self._hide_panes()
            for button in self.tabs.values():
                button.state(["disabled"])
            self.refresh_button.state(["disabled"])
            phase, explanation = {
                "preview": ("Checking live fighters", "Confirming the current roster and character-table identities."),
                "workbench": ("Loading saved move profiles", "Reading cached frame data for all four fighters."),
                "dynamic": ("Building missing fighter profiles", "Scanning missing profiles."),
                "verify": ("Verifying scanned profiles", "Rechecking the live character tables after the scan."),
                "final_workbench": ("Loading verified profiles", "Reopening the saved profiles for the current roster."),
            }.get(loading, ("Loading Frame Data", "Preparing fighter profiles."))
            self.status.configure(text=phase + "…")
            self._show_message(phase + "…", explanation,
                               busy=True)
            if focus:
                raise_and_focus(self.root)
            return
        self._pending = [slot for slot in ROSTER_SLOTS
                         if slot in self.rows and slot not in self.panes and validate(slot, self.rows[slot])]
        if self._pending:
            # Build cached widgets in small batches on Tk's own thread. No
            # gameplay worker, live scan, or per-switch construction.
            self._preloading = True
            self._preload_total = len(self._pending)
            self._hide_panes()
            for button in self.tabs.values():
                button.state(["disabled"])
            self.refresh_button.state(["disabled"])
            self._show_preload_progress()
            self._preload_after = self.root.after(15, self._preload_next)
        else:
            self._finish_preload()
        if focus:
            raise_and_focus(self.root)

    def _show_message(self, title, text, detail="", *, busy=False):
        self.wait_title.configure(text=title)
        self.message.configure(text=text)
        self.detail.configure(text=detail)
        self.progress.stop()
        if busy:
            if not self.progress.winfo_manager():
                self.progress.pack(fill="x", pady=(0, 12), before=self.detail)
            self.progress.start(18)
        else:
            self.progress.pack_forget()
        self.wait_card.place(relx=0.5, rely=0.40, anchor="center", relwidth=0.68)

    def _show_preload_progress(self):
        slot = self._pending[0]
        done = self._preload_total - len(self._pending)
        name = self.rows[slot].get("char_name") or slot
        self.status.configure(text=f"Preparing fighter views · {done}/{self._preload_total}")
        self._show_message("Preparing fighter views…", f"{name} · {slot}   |   {done} of {self._preload_total} new views prepared",
                           busy=True)

    def _preload_next(self):
        self._preload_after = None
        if self._closed or not self._preloading:
            return
        slot = self._pending.pop(0)
        row = self.rows.get(slot)
        if row is not None and self.validate(slot, row):
            # If construction fails, clean up only the new pane's widgets.
            before = set(self.body.winfo_children())
            try:
                _prepare_roster_target(row)
                if self.validate(slot, row):
                    pane = LeanFrameDataWindow(self.master, slot, row, roster_root=self.root, pane_parent=self.body)
                    if self.validate(slot, row):
                        self.panes[slot] = pane
                    else:
                        pane._on_close()
            except Exception as exc:
                for widget in set(self.body.winfo_children()) - before:
                    widget.destroy()
                self._preload_errors[slot] = str(exc)
                print(f"[fd roster] {slot} preparation failed: {exc!r}", flush=True)
        if self._pending:
            self._show_preload_progress()
            self._preload_after = self.root.after(15, self._preload_next)
        else:
            self._finish_preload()

    def _finish_preload(self):
        self._preloading = False
        for button in self.tabs.values():
            button.state(["!disabled"])
        self.refresh_button.state(["!disabled"])
        total = sum(bool(name) for name in self.names.values())
        ready = len(self.panes)
        for slot, button in self.tabs.items():
            name = self.names.get(slot) or "Empty"
            state = " · Ready" if slot in self.panes else " · Unverified" if name != "Empty" else ""
            button.configure(text=f"{slot} · {name}{state}")
        self.status.configure(text=self.notice or f"{ready} of {total} live fighter views ready")
        if self.selected not in self.panes and self.panes:
            self.selected = next(slot for slot in ROSTER_SLOTS if slot in self.panes)
        self.select(self.selected)

    def select(self, slot):
        if self._closed or self._preloading or self.loading or slot not in self.tabs:
            return
        self.selected = slot
        for key, button in self.tabs.items():
            button.state(["pressed"] if key == slot else ["!pressed"])
        self._hide_panes()
        row = self.rows.get(slot)
        pane = self.panes.get(slot)
        if pane is not None and not self.validate(slot, pane.target_slot):
            pane._on_close()
            del self.panes[slot]
            pane = None
        if row is None or not self.validate(slot, row) or pane is None:
            reason = self._preload_errors.get(slot)
            name = self.names.get(slot) or "Empty slot"
            if reason:
                title, text = "View preparation failed", str(reason)
            elif not self.names.get(slot):
                title, text = "No fighter in this slot", "Enter a match with a fighter in this slot, then refresh the roster."
            else:
                title, text = "Profile not verified", f"{name} · {slot} could not be safely matched to an editable profile."
            self._show_message(title, text, (self.notice + " " if self.notice else "") +
                               "Select a ready fighter or use Refresh roster to retry. No stale addresses will be used.")
            return
        pane._outer.pack(fill="both", expand=True)
        pane._bind_shortcuts()

    def close(self):
        global _ROSTER_WINDOW
        self._closed = True
        self._cancel_preload()
        self.progress.stop()
        for pane in self.panes.values():
            pane._on_close()
        self.panes.clear()
        self.root.destroy()
        if _ROSTER_WINDOW is self:
            _ROSTER_WINDOW = None


def open_roster_frame_data_window(rows, names, validate, refresh, *, update_only=False, loading=None, notice=""):
    def create(master):
        global _ROSTER_WINDOW
        if _ROSTER_WINDOW is None or not _ROSTER_WINDOW.root.winfo_exists():
            if update_only:
                return
            _ROSTER_WINDOW = RosterFrameDataWindow(master, rows, names, validate, refresh, loading=loading, notice=notice)
        else:
            _ROSTER_WINDOW.update(rows, names, validate, refresh, focus=not update_only, loading=loading, notice=notice)
    tk_call(create)
