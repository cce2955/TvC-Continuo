"""Capture the live Versus HUD records around the known win digit bindings."""

from datetime import datetime, timezone
import hashlib
import math
import struct
import threading
import time

from tvcgui.core.constants import MEM1_HI, MEM1_LO, MEM2_HI, MEM2_LO
from tvcgui.features.character_select.custom_name_tpl import (
    GX_TF_C8, _FONT_5X7, _texture_size, encode_texture,
)
from tvcgui.features.training.win_counter_gate import WIN_PANE_MODE_LOCK, is_win_counter_runtime_active
from tvcgui.platform.dolphin import rbytes, wbytes


_PREVIEW_LOCK = threading.Lock()
_WIN_BINDINGS = (0x80BEB960, 0x80BEC720)
_WIN_PIXELS = 0x921F2A00
_WIN_PALETTE = 0x921F2920
_WIN_PREFIX = bytes.fromhex(
    '050707070605070705313b3a1d07373b073041410c09404107134141201d4141')
_PALETTE_PREFIX = bytes.fromhex(
    '0000100020003000400050006000700070117111712372447245745774667467')


def preview_suffix_in_new_hero(transform=None):
    """Pulse the stock S pane while its side still shows NEW HERO."""
    return _preview_pane_in_new_hero(transform, win_leaf=False)


def preview_win_leaf_in_new_hero(custom_text=False, message=None, x=0.0, y=44.0, side=None,
                                 *, duration=2.0, keep_visible=False):
    """Probe whether the WIN leaf can move independently of NEW HERO."""
    if message is not None and (not 1 <= len(message) <= 24 or
                                any(not 32 <= ord(ch) <= 126 for ch in message)):
        raise ValueError('Enter 1–24 printable ASCII characters.')
    if not all(math.isfinite(value) and abs(value) <= 640 for value in (x, y)):
        raise ValueError('Offsets must be between -640 and 640.')
    if side not in (None, 'P1', 'P2'):
        raise ValueError('Choose P1 or P2.')
    if not math.isfinite(duration) or not 0 < duration <= 15:
        raise ValueError('Preview duration must be greater than 0 and at most 15 seconds.')
    return _preview_pane_in_new_hero('move', win_leaf=True, custom_text=custom_text,
                                     message=message, x=x, y=y, target_side=side,
                                     duration=duration, keep_visible=keep_visible)


def _preview_pane_in_new_hero(transform, *, win_leaf, custom_text=False,
                              message=None, x=0.0, y=44.0, target_side=None, duration=2.0,
                              keep_visible=False):
    from tvcgui.features.overlay.editor import VS_WIN_MODE_ENABLES, VS_WIN_PLURAL_S_ENABLES

    with _PREVIEW_LOCK, WIN_PANE_MODE_LOCK:
        for side, suffix in VS_WIN_PLURAL_S_ENABLES.items():
            if target_side is not None and side != target_side:
                continue
            mode = VS_WIN_MODE_ENABLES[side]
            pane_label = 'WIN leaf' if win_leaf else 'S'
            if win_leaf:
                suffix = mode['WIN']
                name = f'win_vs{side[-1]}P'.encode() + b'\0'
                binding = struct.pack('>IIHH', _WIN_PIXELS, _WIN_PALETTE, 41, 18)
            else:
                name = f'vs_{side[-1]}_s'.encode() + b'\0'
                binding = struct.pack('>IIHH', 0x921F2EA0, 0x921F2DE0, 16, 18)

            def same_pane():
                return (rbytes(suffix + 1, len(name)) == name
                        and rbytes(suffix + 0x105, len(binding)) == binding
                        and (not custom_text or all(
                            rbytes(address, len(binding)) == binding for address in _WIN_BINDINGS)))

            def local_new_hero():
                return (is_win_counter_runtime_active()
                        and rbytes(mode['NEWHERO'], 1) == b'\x01'
                        and (win_leaf or rbytes(mode['WIN'], 1) == b'\x00'))

            def new_hero():
                other_win_hidden = all(
                    other == side or rbytes(other_mode['WIN'], 1) == b'\x00'
                    for other, other_mode in VS_WIN_MODE_ENABLES.items()
                ) if custom_text else True
                return local_new_hero() and other_win_hidden

            if not (same_pane() and new_hero() and rbytes(suffix, 1) == b'\x00'):
                continue
            base = suffix - 0x1B
            changes = []
            if transform is not None:
                vtable = 0x803BB390 if win_leaf else 0x803BB2C8
                if rbytes(base + 0x180, 4) != struct.pack('>I', vtable):
                    continue
                if win_leaf and rbytes(base + 0x190, 4) != bytes(4):
                    continue
                if win_leaf:
                    parent = mode['NEWHERO'] - 0x1B + 0x180
                    if rbytes(base + 0x18C, 4) != struct.pack('>I', parent):
                        continue
                if transform == 'move':
                    original_y = -0.0 if win_leaf else (30.0 if side == 'P1' else 197.0)
                    if custom_text:
                        # Center the WIN leaf on its NEW HERO parent and
                        # clear the overlap seen with the 20-unit trial.
                        changes.append((base + 0x1AC, struct.pack('>ff', -25.0, original_y),
                                        struct.pack('>ff', x, y)))
                    else:
                        changes.append((base + 0x1B0, struct.pack('>f', original_y),
                                        struct.pack('>f', original_y + 20.0)))
                elif transform == 'scale':
                    changes.append((base + 0x1C4, struct.pack('>ff', 1.0, 1.0),
                                    struct.pack('>ff', 1.5, 1.5)))
                else:
                    raise ValueError('Unknown S transform probe.')
            if custom_text:
                size = _texture_size(41, 18, GX_TF_C8)
                original = rbytes(_WIN_PIXELS, size)
                palette = rbytes(_WIN_PALETTE, 160)
                if (len(original) != size or not original.startswith(_WIN_PREFIX)
                        or len(palette) != 160 or not palette.startswith(_PALETTE_PREFIX)):
                    continue
                pixels = (_render_set_message(side, 41, 18) if message is None else
                          _render_preview_message(message))
                replacement = encode_texture(pixels, 41, 18,
                                             GX_TF_C8, palette_bytes=palette,
                                             palette_entries=80, palette_format=2)
                if len(replacement) != size:
                    raise RuntimeError('Native text payload did not fit the WIN texture.')
                changes.insert(0, (_WIN_PIXELS, original, replacement))
            changes.append((suffix, b'\x00', b'\x01'))
            if (not same_pane() or not new_hero()
                    or (custom_text and rbytes(_WIN_PALETTE, len(palette)) != palette)
                    or any(rbytes(addr, len(old)) != old for addr, old, _ in changes)):
                continue
            interruption = None
            attempted = []
            try:
                for addr, old, value in changes:
                    attempted.append((addr, old, value))
                    if not wbytes(addr, value) or rbytes(addr, len(value)) != value:
                        raise RuntimeError(f'The {pane_label} probe write could not be verified.')
                deadline = time.monotonic() + duration
                while time.monotonic() < deadline:
                    if not same_pane():
                        interruption = 'pane name or texture binding changed'
                    elif not new_hero():
                        interruption = 'NEW HERO or opposite WIN visibility changed'
                    else:
                        for addr, _, value in changes:
                            current = rbytes(addr, len(value))
                            if current != value:
                                if (custom_text and keep_visible and addr == suffix
                                        and current == b'\x00' and wbytes(addr, value)):
                                    continue
                                field = ('WIN/S enable byte' if addr == suffix else
                                         'WIN pixels' if addr == _WIN_PIXELS else 'pane transform')
                                interruption = f'{field} changed at 0x{addr:08X}'
                                break
                    if interruption is not None:
                        break
                    time.sleep(0.008 if keep_visible else 0.05)
            finally:
                failed = False
                for addr, old, value in reversed(attempted):
                    current = rbytes(addr, len(value))
                    if current == old:
                        continue
                    if same_pane() and (addr != suffix or local_new_hero()) and current == value:
                        if not wbytes(addr, old) or rbytes(addr, len(old)) != old:
                            failed = True
                    else:
                        failed = True
                if failed:
                    raise RuntimeError(f'Could not verify restoration of the {pane_label} pane. Reload Versus to restore the HUD.')
            if interruption is not None:
                return f'{side} {pane_label} preview ended early: {interruption}.'
            label = transform or 'visibility'
            return f'{side} {pane_label} {label} values held for {duration:g} seconds.'
        if custom_text:
            raise RuntimeError('Custom text requires both WIN panes hidden and NEW HERO visible on the chosen side.')
        raise RuntimeError('Start a Versus match with NEW HERO visible on at least one side.')

_SET_GLYPHS = {
    **_FONT_5X7,
    'P': ('11110', '10001', '10001', '11110', '10000', '10000', '10000'),
    'W': ('10001', '10001', '10001', '10101', '10101', '10101', '01010'),
    'N': ('10001', '11001', '10101', '10011', '10001', '10001', '10001'),
    'S': ('01111', '10000', '10000', '01110', '00001', '00001', '11110'),
    'T': ('11111', '00100', '00100', '00100', '00100', '00100', '00100'),
    'H': ('10001', '10001', '10001', '11111', '10001', '10001', '10001'),
    'E': ('11111', '10000', '10000', '11110', '10000', '10000', '11111'),
}


def _render_preview_message(message):
    """Rasterize original text and fit it to the native WIN image."""
    import pygame

    if not pygame.font.get_init():
        pygame.font.init()
    font = pygame.font.Font(None, 22)
    words = message.strip().split()
    if not words:
        raise ValueError('Enter visible text.')
    lines = [' '.join(words)]
    if len(words) > 1 and len(lines[0]) > 7:
        split = min(range(1, len(words)),
                    key=lambda i: abs(len(' '.join(words[:i])) - len(' '.join(words[i:]))))
        lines = [' '.join(words[:split]), ' '.join(words[split:])]
    rendered = [font.render(line, True, (255, 255, 255)) for line in lines]
    canvas = pygame.Surface((41, 18), pygame.SRCALPHA)
    row_height = 16 // len(lines)
    for row, glyphs in enumerate(rendered):
        factor = min(39 / glyphs.get_width(), row_height / glyphs.get_height())
        size = (max(1, int(glyphs.get_width() * factor)), max(1, int(glyphs.get_height() * factor)))
        fitted = pygame.transform.smoothscale(glyphs, size)
        canvas.blit(fitted, ((41 - size[0]) // 2, 1 + row * row_height))
    raw = pygame.image.tobytes(canvas, 'RGBA')
    return list(struct.iter_unpack('4B', raw))


def _render_set_message(side, width, height):
    """Fit the full message in the native 41 by 18 WIN texture."""
    pixels = [(0, 0, 0, 0)] * (width * height)
    strokes = []
    for top, line in ((1, f'{side} WINS'), (10, 'THE SET')):
        advance = sum(4 if letter == ' ' else 6 for letter in line)
        left = (width - advance) // 2
        for letter in line:
            for y, row in enumerate(_SET_GLYPHS[letter], top):
                for x, bit in enumerate(row, left):
                    if bit == '1':
                        strokes.append((x, y))
            left += 4 if letter == ' ' else 6
    for x, y in strokes:
        pixels[(y + 1) * width + x + 1] = (0, 0, 0, 128)
    for x, y in strokes:
        pixels[y * width + x] = (255, 255, 255, 255)
    return pixels


def preview_native_win():
    """Temporarily replace the stock WIN pixels for the captured VS layout."""
    if not _PREVIEW_LOCK.acquire(blocking=False):
        raise RuntimeError('A native WIN preview is already running.')
    try:
        _preview_native_win()
    finally:
        _PREVIEW_LOCK.release()


def _preview_native_win():
    width, height, colors = 41, 18, 80
    signature = struct.pack('>IIHHIII', _WIN_PIXELS, _WIN_PALETTE,
                            width, height, 0, 0, colors)

    def bindings_match():
        return all(rbytes(address, len(signature)) == signature for address in _WIN_BINDINGS)

    def visible_side():
        if not is_win_counter_runtime_active() or not bindings_match():
            return None
        enables = tuple(rbytes(address - 0x105, 1) for address in _WIN_BINDINGS)
        return {(b'\x01', b'\x00'): 'P1', (b'\x00', b'\x01'): 'P2'}.get(enables)

    side = visible_side()
    if side is None:
        raise RuntimeError('Preview requires the captured Versus HUD layout with exactly one WIN pane visible.')
    size = _texture_size(width, height, GX_TF_C8)
    original = rbytes(_WIN_PIXELS, size)
    palette = rbytes(_WIN_PALETTE, colors * 2)
    if (len(original) != size or not original.startswith(_WIN_PREFIX)
            or len(palette) != colors * 2 or not palette.startswith(_PALETTE_PREFIX)):
        raise RuntimeError('Stock WIN texture or palette signature changed.')
    replacement = encode_texture(_render_set_message(side, width, height), width, height,
                                 GX_TF_C8, palette_bytes=palette,
                                 palette_entries=colors, palette_format=2)
    if (len(replacement) != size or visible_side() != side
            or rbytes(_WIN_PIXELS, size) != original
            or rbytes(_WIN_PALETTE, len(palette)) != palette):
        raise RuntimeError('WIN texture changed before the preview.')
    write_verified = False
    try:
        if not wbytes(_WIN_PIXELS, replacement) or rbytes(_WIN_PIXELS, size) != replacement:
            raise RuntimeError('Could not verify the WIN preview write.')
        write_verified = True
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and visible_side() == side:
            time.sleep(0.05)
    finally:
        current = rbytes(_WIN_PIXELS, size)
        if current != original:
            # A failed write can copy a leading span. Only restore a partial
            # image if it matches that exact pattern and the binding survives.
            owned = current == replacement
            if not owned and not write_verified and len(current) == size:
                first_mismatch = next(
                    (i for i, pair in enumerate(zip(current, replacement)) if pair[0] != pair[1]),
                    size,
                )
                owned = current[first_mismatch:] == original[first_mismatch:]
            if not owned or not bindings_match() or rbytes(_WIN_PALETTE, len(palette)) != palette:
                raise RuntimeError('WIN pixels changed during preview. Reload Versus to restore stock artwork.')
            if not wbytes(_WIN_PIXELS, original) or rbytes(_WIN_PIXELS, size) != original:
                raise RuntimeError('WIN restore could not be verified. Reload Versus to restore stock artwork.')


def _image_header_candidate(prefix, paired_pointer):
    """Recognize a relocated image descriptor that points to its paired word."""
    height, width, fmt, pixels = struct.unpack_from('>HHII', prefix)
    if pixels != paired_pointer or not (1 <= width <= 1024 and 1 <= height <= 1024):
        return None
    size = _texture_size(width, height, fmt)
    if not 0 < size <= 65536 or pixels % 4 or not MEM2_LO <= pixels <= MEM2_HI - size:
        return None
    data = rbytes(pixels, size)
    return {
        'width': width, 'height': height, 'format_raw': fmt,
        'pixel_address': hex(pixels), 'pixel_size': size,
        'pixel_sha256': hashlib.sha256(data).hexdigest() if len(data) == size else None,
    }


def _pane_neighborhood(suffix):
    """Follow bounded candidate parent and sibling links from a known pane."""
    pending = [(suffix - 0x1B + 0x180, 0)]
    nodes = {}
    while pending and len(nodes) < 16:
        address, depth = pending.pop(0)
        key = hex(address)
        if key in nodes or address % 4 or not MEM1_LO + 0x180 <= address <= MEM1_HI - 0x54:
            continue
        header = rbytes(address, 0x54)
        if len(header) != 0x54:
            continue
        vtable, next_link, prev_link, parent, count, first, last = struct.unpack_from('>7I', header)
        if not MEM1_LO <= vtable < MEM1_HI or count > 128:
            continue
        label = rbytes(address - 0x180 + 0x1C, 16).split(b'\0', 1)[0]
        nodes[key] = {
            'name_candidate': label.decode('ascii') if label.isascii() and label.isprintable() else None,
            'vtable_candidate': hex(vtable),
            'parent_candidate': hex(parent),
            'child_count_candidate': count,
            'links_raw': [hex(link) for link in (next_link, prev_link, first, last)],
            'transform_raw_hex': header[0x2C:].hex(),
        }
        if depth < 2:
            pending.extend((linked, depth + 1) for linked in
                           (parent, next_link - 0x14, prev_link - 0x14, first - 0x14, last - 0x14))
    return nodes


def _hud_font_evidence():
    """Inventory TPL headers near the HUD bindings and the native font pool."""
    start, end = 0x921CD000, 0x921F5000
    blob = rbytes(start, end - start)
    textures = []
    if len(blob) == end - start:
        for offset in range(0, len(blob) - 11, 4):
            if blob[offset:offset + 4] != b'\x00\x20\xaf\x30':
                continue
            count, table = struct.unpack_from('>II', blob, offset + 4)
            table_offset = table - start if start <= table < end else offset + table
            if not 1 <= count <= 256 or not offset + 12 <= table_offset <= len(blob) - 8:
                continue
            header = struct.unpack_from('>I', blob, table_offset)[0]
            image_offset = header - start if start <= header < end else offset + header
            if not offset + 12 <= image_offset <= len(blob) - 12:
                continue
            height, width, fmt, pixels = struct.unpack_from('>HHII', blob, image_offset)
            if 0 < width <= 1024 and 0 < height <= 1024 and _texture_size(width, height, fmt):
                textures.append({'tpl_address': hex(start + offset), 'image_count': count,
                                 'first_image_width': width, 'first_image_height': height,
                                 'first_image_format': fmt, 'first_pixels_raw': hex(pixels)})
            if len(textures) == 256:
                break
    pool = rbytes(0x8046222C + 0x600, 64)
    return {
        'hud_scan_range': [hex(start), hex(end)],
        'hud_scan_complete': len(blob) == end - start,
        'tpl_candidates': textures,
        'native_font_pool_raw': [hex(word) for word in struct.unpack('>16I', pool)] if len(pool) == 64 else None,
    }


def capture_win_panes():
    from tvcgui.features.overlay.editor import (
        SCORE_DIGIT_TEXTURES,
        VS_WIN_MODE_ENABLES,
        VS_WIN_PLURAL_S_ENABLES,
        WIN_DIGIT_BANKS,
    )

    digit_pairs = set(SCORE_DIGIT_TEXTURES.values())
    sides = {}
    for side, mode in VS_WIN_MODE_ENABLES.items():
        suffix = VS_WIN_PLURAL_S_ENABLES[side]
        digit_bindings = WIN_DIGIT_BANKS[side]['VS']
        start = mode['NEWHERO'] - 0x1B
        end = suffix + 0x220
        before = rbytes(start, end - start)
        after = rbytes(start, end - start)
        if len(before) != end - start or before != after:
            sides[side] = {'status': 'unavailable: short or changing read'}
            continue

        def pair_at(address):
            return struct.unpack_from('>II', before, address - start)

        digits = [pair_at(a) for a, _ in digit_bindings]
        if not any(pair in digit_pairs for pair in digits):
            sides[side] = {'status': 'unavailable: no known Versus digit binding'}
            continue
        # Search at the same relative location as each confirmed digit
        # binding. Retain a short prefix for format/size identification.
        bindings = []
        for address in range(digit_bindings[0][0] - 2 * 0x220, end - 7, 0x220):
            pair = pair_at(address)
            prefixes = []
            preceding = []
            image_headers = []
            for index, pointer in enumerate(pair):
                if pointer % 4 or not MEM2_LO <= pointer <= MEM2_HI - 32:
                    prefixes.append(None)
                    preceding.append(None)
                    continue
                data = rbytes(pointer, 32)
                prefixes.append(data.hex() if len(data) == 32 else None)
                # The VS bindings can point directly to pixels and palette
                # entries. Nearby bytes may hold their resource descriptors.
                context = rbytes(pointer - 0x80, 0x80) if pointer >= MEM2_LO + 0x80 else b''
                preceding.append(context.hex() if len(context) == 0x80 else None)
                if len(data) == 32:
                    header = _image_header_candidate(data, pair[1 - index])
                    if header is not None:
                        image_headers.append({'header_address': hex(pointer), **header})
            bindings.append({
                'address': hex(address),
                'words': [hex(word) for word in pair],
                'enable_candidate_address': hex(address - 0x105),
                'enable_candidate_raw': before[address - 0x105 - start],
                'known_digit_binding': pair in digit_pairs,
                'target_prefixes_hex': prefixes,
                'target_preceding_0x80_hex': preceding,
                'relocated_image_header_candidates': image_headers,
            })
        neighborhood = _pane_neighborhood(suffix)
        if rbytes(start, end - start) != before:
            sides[side] = {'status': 'unavailable: pane changed during target reads'}
            continue
        sides[side] = {
            'status': 'observed with known digit binding',
            'base_address': hex(start),
            'win_enable': before[mode['WIN'] - start],
            'new_hero_enable': before[mode['NEWHERO'] - start],
            'suffix_enable': before[suffix - start],
            'suffix_binding_candidate_address': hex(suffix + 0x105),
            'suffix_binding_candidate_words': [hex(word) for word in pair_at(suffix + 0x105)],
            'digit_binding_addresses': [hex(a) for a, _ in digit_bindings],
            'binding_candidates': bindings,
            'pane_neighborhood_candidates': neighborhood,
            'raw_hex': before.hex(),
        }
    if not any('raw_hex' in row for row in sides.values()):
        raise RuntimeError('No stable Versus HUD digit bindings found. Capture during a Versus match.')
    # An in-place pixel replacement would affect every pane using that image.
    # Report aliases within the sampled records so a shared WIN texture can
    # be distinguished from a per-side copy.
    image_users = {}
    for side, row in sides.items():
        for binding in row.get('binding_candidates', ()):
            for header in binding['relocated_image_header_candidates']:
                image_users.setdefault(header['pixel_address'], []).append({
                    'side': side,
                    'binding_address': binding['address'],
                    'known_digit_binding': binding['known_digit_binding'],
                })
    return {
        'schema_version': 8,
        'captured_at_utc': datetime.now(timezone.utc).isoformat(),
        'read_method': 'pane bytes checked before and after bounded target reads; sides sampled separately',
        'sides': sides,
        'font_evidence': _hud_font_evidence(),
        'shared_image_candidates': {
            address: users for address, users in image_users.items() if len(users) > 1
        },
    }
