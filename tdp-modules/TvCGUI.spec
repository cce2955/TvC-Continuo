# -*- mode: python ; coding: utf-8 -*-


def _data(src, dst):
    return (src, dst) if __import__("pathlib").Path(src).exists() else None



# Required native renderer resources: fail the build if any are missing.
from pathlib import Path
_native_dir = Path('tvcgui/features/native_tournament')
_native_datas = []
for _name in ['tvc_font_original.bin', 'tvc_font_v10.bin', 'v12_payload.bin', 'quote_bank.json'] + [f'font_{k}{suffix}' for k in ('barlow','inter','exo2','oswald','roboto') for suffix in ('.bin','_OFL.txt')]:
    _src = _native_dir / _name
    if not _src.is_file():
        raise FileNotFoundError(f"Required native renderer resource missing: {_src}")
    _native_datas.append((str(_src), str(_native_dir)))

from PyInstaller.utils.hooks import collect_all
from PIL import Image, ImageFont, ImageDraw, _imaging, _imagingft
_pil_datas, _pil_binaries, _pil_hidden = collect_all("PIL")

a = Analysis(
    ['launcher.py'],
    pathex=[],
    binaries=_pil_binaries,
    datas=[x for x in [
        _data('data/animation/animation_frames.json', 'data/animation'),
        _data('data/animation/character_fpk_registry.json', 'data/animation'),
        _data('data/assists/quick_assists.json', 'data/assists'),
        _data('data/combat/projectilemap.json', 'data/combat'),
        _data('data/combat/projectile_ids.json', 'data/combat'),
        _data('data/combat/move_id_map_charagnostic.csv', 'data/combat'),
        ('data/frame_data/frame_data_profiles', 'data/frame_data/frame_data_profiles') if __import__('pathlib').Path('data/frame_data/frame_data_profiles').is_dir() else None,
        _data('data/frame_data/frame_data_preview_profiles.json', 'data/frame_data'),
        _data('data/templates/TvC_Frame_Data_Observed_template.csv', 'data/templates'),
        _data('data/hitboxes/hitbox_range_profiles.json', 'data/hitboxes'),
        ('missions', 'missions') if __import__('pathlib').Path('missions').is_dir() else None,
        # Mutable runtime state is intentionally not bundled; this CSV is a blank release template.
    ] if x] + _native_datas + _pil_datas,
    hiddenimports=['PIL.ImageFont', 'PIL.ImageDraw', 'PIL._imagingft', 'tvcgui.features.native_tournament.fonts', 'tvcgui.features.native_tournament.controller', 'tvcgui.features.native_tournament.installer', 'tvcgui.features.native_tournament.native_tournament_v12', 'tvcgui.features.native_tournament.window', 'tvcgui.features.native_tournament.notifications', 'tvcgui.platform.dolphin', 'tvcgui.platform.patch_manager', 'tvcgui.ui.debug_panel', 'tvcgui.ui.portraits', 'tvcgui.ui.overseer', 'tvcgui.ui.main_window', 'tvcgui.features.training.timer_debug', 'tvcgui.tools.scanners.normal_scanner', 'tvcgui.tools.scanners.bone_scanner', 'tvcgui.tools.scanners.special_runtime_finder', 'tvcgui.features.frame_data.move_families', 'tvcgui.features.frame_data.spreadsheet_export', 'tvcgui.features.frame_data.projectile_integration', 'tvcgui.features.combat.projectile_scanner', 'tvcgui.features.training.flags', 'tvcgui.features.training.mission_manager', 'tvcgui.features.training.mission_mode', 'tvcgui.features.training.megacrash_window', 'tvcgui.features.training.win_counter_gate', 'tvcgui.features.training.win_counter_window', 'tvcgui.features.training.stun_profiler', 'tvcgui.features.overlay.master_renderer', 'tvcgui.features.overlay.hud_renderer', 'tvcgui.features.hitboxes.renderer'] + _pil_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='TvCGUI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='TvCGUI',
)
