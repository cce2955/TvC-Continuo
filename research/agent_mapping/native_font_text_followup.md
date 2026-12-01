# Native text rendering follow-up

The live WIN texture pixel address `0x921F2A00` appears in six MEM1
binding records. The two Versus panes `win_vs1P` and `win_vs2P` have
enable bytes 0 before a preview. The four other records, `win_1P`,
`Win_00`, `SVM_win_1P`, and `SVM_win_2P`, have enable bytes 1. Local
enable is not proof of actual visibility because ancestor and scene
gates may suppress them. Nevertheless a shared pixel write cannot
attribute the visible change to the particular Versus pane being moved.
The next discriminating trial is to change pixels while leaving both
Versus panes disabled and check whether the message still appears.

The Versus pane's vtable `0x803BB390` has a draw method at
`0x803249E4` (slot +0x18). It submits a picture quad through flat DOL
`0x00318430` and `0x00317ED0`. The quad call's pane +0x4C argument
is the size pair. The transform routine builds a local matrix at
+0x54 and combines it with the parent into +0x84. These are real pane
fields. Their failed effect in the live preview may reflect the shared
texture appearing in a different pane. Evidence: `win_pane_renderer.txt`,
`win_pane_quad_submit.txt` and `win_quad_geometry.txt`.

In two live 15-second trials, CENTER TEST and MATRIX TEST both remained
at NEW HERO. The local P1 WIN leaf values (103, -100) held through both
trials. The latter also held candidate cached translations (0, -100)
at object +0x90/+0xA0. All preview writes were restored. Neither of
these field pairs controls the final position of the visible message
through this path. Trace the texture quad's coordinates at submission,
or use the native text draw queue once a supported submission path is
available.

## Native text during battle

Flat DOL `0x0005E440` (Wii `0x80073F60`) has two mode paths that
submit independent lines through formatter `0x801A1F38` at Y=8. Their
X expressions are `(iVar8 + 7) * 11` and `(iVar9 + 30) * 11`. They
use color `0xFFA040FF`, which matches the two live blank records at
(99, 8) and (517, 8). Nearby flat `0x0005E310` sets font selector 3
and the same color for a separate Y=38 path. Both call text selector
`0x0005DBD8`, which initializes output from a shared short blank
format string and conditionally formats status messages. This establishes
a native battle text source outside pause. The blank source is shared and
too short for a custom phrase. Reusing it does not yet provide independent
text and position control. Evidence: `battle_text_draw_path.txt` and
`battle_text_source.txt`. No live write in this pass.

The draw producer at flat `0x0005E440` derives both X positions from
the mode flag byte `0x80478A11`. When set, it selects adjustments 2 and
17, yielding the observed X positions 99 and 517; otherwise the formulas
yield 77 and 330. Y is fixed at 8 by the caller. This does not expose
general X/Y data fields. The stock text selector's initial format pointer
is an immediate reference to `0x8034F27F`. Live bytes immediately around
it contain other stock strings including PLEASE WAIT, so extending
the short blank in place would overwrite another message. Neither
altering the mode flag nor expanding the short string solves on-demand
placement by itself.

The restarted STKE08 session contained both stock heading branches and
returned a seven-entry pause draw count. In the loaded 0x10820-byte
sequence, an aligned scan for the exact observed 0x0132, 0x0133, 0x0134
and 0x013C branch forms found only four targets in offsets 0x0900..0x099F:
0x08E0 -> 0x0900, 0x0914 -> 0x095C, 0x0954 -> 0x099C, and
0x0994 -> 0x099C. This does not cover computed targets or other forms.
No additional edit was applied to the restarted game.

For the next live trial, close the in-game pause menu before freezing
Dolphin. Freezing while the pause sequence is active can leave its
instruction pointer inside the region whose command boundaries move.
Validate the stock heading block before applying any replacement. After
resuming, open pause and confirm both labels, a visible menu, responsive
selection, and return to gameplay. Repeat on a P2 pause to verify the
other heading branch. The latest live poll still showed CONTINUE and a
seven-entry pause queue, so the trial was not reapplied.

## Independent TEST draw in the live pause sequence

The live edit fits in the 156-byte heading region at `0x908704E0`.
The identical white setup from both stock heading branches is shared.
The P1 branch retains its own color and draws `TVC LAB!`. The P2
branch at sequence offset `0x0958` retains its own color and draws
`2P PAUSE`. Both paths reach the new block at `0x097C`, which sets
Y=255, submits space-padded `TEST` in its own `0x2CBE` command, then
jumps to stock continuation `0x099C`. The display queue verified
`TVC LAB!` at Y=148, `TEST` at Y=255, and all four unchanged menu
strings including MAIN MENU at Y=235. The screen went blank and the
game crashed during this trial. The original branch bytes were restored
and verified in RAM, retaining the P1 heading text `TVC LAB!`. The
crashed session's draw count stayed at two after restoration. The queue
snapshot therefore verified command submission only. This layout is a
failed experiment and should not be reused. The edit both reordered
the white-state command and rewrote branching while the interpreter was
running, so the failure cannot be attributed to either change alone.

The current 64 MiB MEM2 view contains one match for the first 64 bytes of
the live pause sequence at `0x9086FBE0`. The Versus and Training
CONTROLLER SETTINGS strings both sit within that allocation. A new
command block could reuse the verified Y-position and inline-text forms
and return to sequence offset `0x099C`, with both original heading
branches pointing to the new block after their stock draws. No safe
expanded game-owned allocation and context rebinding have been verified.

## TvC pause-menu text in live game RAM

The running `STKE08` session contains the exact pause labels as contiguous
ASCII in the game sequence area: `1P PAUSE` at `0x90870528`, `CONTINUE` at
`0x908707EC`, `CONTROLLER SETTINGS` at `0x9087088C`, `COMMAND LIST` at
`0x90870934`, and `MAIN MENU` at `0x908709D8`. A second group beginning at
`0x90870E34` includes the training pause labels and live dummy settings
texts. The game resource directory also contains
`game/pause/0000.seq`, `game/pause/1000.seq`, and pause command BRTeX/BRPLT
entries. These are TvC assets, independent of the Wii HOME Menu font.
The labels are embedded in structured records (for example, CONTINUE
follows a record containing `01 3C`). That provides a direct lead for a
game text renderer. It remains to identify the command that consumes
these bytes and correlate it to the active font object's glyph mapping.

The live heading at `0x90870528` accepted an eight-byte replacement,
`TVC LAB!`, with its original terminator intact. A follow-up read found
the replacement at both the source address and a separate RAM location,
`0x8048DC98`. The replacement was visibly rendered in the TvC pause
menu. This establishes custom ASCII words through the game's pause text
path. It does not establish which renderer or font that path uses or
whether the same command can draw during an unpaused match.

The attempted line insertion into the live row buffer at `0x8048DE98`
verified `MAIN MENU\nTest\0` in RAM, but the original row returned and
the added line did not appear. The buffer is rebuilt from the sequence.
The inline strings follow a word `0x2CBE0000`. In the UI interpreter at
`0x80114400`, the opcode byte indexes the table at `0x80372210`.
Entry BE at `0x80372508` leads to `0x801190DC`, which resolves two
operands via `0x800E0534` and calls `0x8013EF4C` at `0x80119100`.
The `0x3C` entry instead leads to `0x801171B4` and calls
`0x800A9338`. These are distinct dispatch paths. Follow BE and the
heading's positioning commands before adding a second draw record.

Live instruction bytes correct the BE lead above. `0x8013EF4C` is
`li r3,0; blr` in both the running game and the DOL. That outer BE arm
cannot explain the text update. In particular `2C BE 00 00` in the
pause sequence must be traced through its actual stream decoder before
selecting a BE table. The following `01 3C` record after MAIN MENU
has operand `0x4790`; nearby candidate target data contains repeated
`4B 00 00 00` records and integers, with no verified extra text draw.

Live MEM1 contains a second structure separate from the copied strings.
Five consecutive 0x20-byte records at `0x8048C3E0..0x8048C460` point
at the pause heading and the four visible rows through record `+0x14`.
The first words are `01620094`, `016200AF`, `010A00C3`, `014200D7`,
and `015A00EB`. The low halfwords of the selectable rows increase by 20
each. Both following words are float 1.0, and the next word varies with
the selected row. This identifies a plausible draw record with position,
scale, color and text pointer. The first record after MAIN MENU points
to unrelated text left in the same buffer. It cannot be assumed active
or free. Find the producer's used count and frame reset before trying
to append a record. No live writes were performed in this pass.

A subsequent live experiment moved the nonselectable pause heading below
MAIN MENU. The heading source `0x908704E4` immediately after
`2C 5A 13 3F` changed from 148 to 255 and the existing eight-byte heading
became space-padded `Test`. TvC regenerated the draw record at
`0x8048C3E0` with packed coordinates `0x016200FF` and copied the text
to `0x8048DC98`. MAIN MENU remained at Y=235 in `0x8048C460`.
This verifies source-controlled vertical placement and native draw data.
The experiment repurposes the heading. It does not append a sixth record
or preserve the original heading on screen. Visual confirmation is pending.

The producer is now identified. DOL flat `0x0018C5C0` (Wii
`0x801A20E0`) builds 0x20-byte draw records from `0x8048C398` and puts
each string into a corresponding 0x80-byte slot from `0x8048DB98`.
The record text pointer is at record base `+0x1C`; the earlier
`0x8048C3E0` observation starts eight bytes into its record. A signed
halfword at `r13-0x64C8` is the queue count. The producer checks for
`0xC0` slots, writes the record and string, then increments the count.
Flat `0x0018C274` clears that count. The two formatting callers are flat
`0x0018C368` and `0x0018C418`. See `pause_draw_queue_writer.txt` and
`pause_draw_queue_candidates.txt`. A raw host append would race queue
reset and rendering. A stable extra label requires an additional
game-side submission before the queue is consumed.

The startup code at `0x800064E0` loads r13 with `0x80567BA0`,
resolving the draw count to Wii `0x805616D8`. A read-only live poll
observed 7 entries in 98 of 100 reads, and transient counts of 1 and 2.
The last populated record at count 7 is MAIN MENU (index 6, record
`0x8048C458`). The next record is stale at that count. A DOL branch scan
finds writer call sites at `0x801A1F20` and `0x801A1FD0`; among direct
calls to the formatting wrappers, `0x8011AD20` is a UI-area candidate.
Its attribution to the pause sequence remains unverified. The changing
count confirms a host write to the count could race native submission.

At count 7, records 0 and 1 are active and each contains two ASCII spaces.
Both use font selector 3 and scale 0.75, whereas the pause labels use
selector 4 and scale 1. Their positions are (99, 8) and (517, 8). A scan
of the observed MEM2 image found no `2C BE 00 00` inline record with
that two-space payload. Their source may be dynamic and needs identifying
before either draw can be reused. The queue consumer at flat
`0x0018C4C8` (Wii `0x801A1FE8`) loops directly over the live count.
See `pause_queue_render.txt`. No extra record was published.

The queue consumer hands record `+0x1C` to the text renderer at flat
`0x0018CA78`. Its two glyph loops treat byte 10 as a newline, reset the
horizontal advance, and advance the vertical origin by 16 times Y scale.
See `pause_print_string.txt`. The prior live buffer experiment therefore
failed because its input was overwritten, and does not refute multiline
support. The persistent MAIN MENU source still needs at least 15 bytes
including the terminator for `MAIN MENU\nTEST`. Its current aligned
space is 12 bytes. A longer source or an extra submission is required.

The separate draw route now verifies in the live queue. The first heading
branch at `0x90870534` targets sequence offset `0x095C`, submitting
the second heading after the first. The second branch uses the existing
position form to set Y=255 and then branches to `0x0984` for its text
command. The first heading is restored to Y=148 with `TVC LAB!`; the
second submits `TEST`. The live count increased from seven to eight and
the queue repeatedly contained both labels, all four options and MAIN
MENU at Y=235. The live queue has packed coordinates at record
`+0x08/+0x0A`. Reading the earlier halfword produced `0xFFFF` and caused
a false negative in an earlier verification. The successful RAM edit was
left in place for visual inspection.

Visual inspection confirmed both labels appeared. The demo reuses the P2
heading command and is distinct from an independent added label. The live
pause sequence owned by the heap header at `0x9086FBC0` has sequence base
`0x9086FBE0`; the next heap header starts at `0x90880400`. The tail
contains commands and data through `0x908803FC`. The whole 0x10820-byte
payload contains no zero run of 24 bytes. The observed allocation provides
no verified room for an additional position, text, and return sequence.
An expanded, game-owned sequence buffer with a verified binding is the
remaining route for preserving the P2 draw. No new live edit was made.

A live pointer search found three aligned references to sequence base
`0x9086FBE0`: `0x8079316C` in the named `game/pause/0000.seq` resource
record, `0x809BE578` in a live context, and `0x9088047C` in the adjacent
context allocation. The adjacent context also contains an interior
pointer `0x9086FD60` at `0x90880484` (base +0x180). This establishes
that replacing the resource pointer alone would leave existing consumers
pointing into the original allocation. Identify how those contexts are
initialized and released before redirecting them to an expanded copy.

## Letter atlas confirmed in live STKE08 RAM

Read-only process memory inspection identified Wii game ID `STKE08` and
matching MEM1/MEM2 views. A loaded layout font list at Wii `0x90A87C04`
names `RevoIpl_UtrilloProGrecoStd_M_32_I4.brfnt`. The surrounding assets
identify the Wii HOME Menu layout. Its loaded font data includes FINF
at `0x90A92630`, TGLP glyph-sheet metadata at `0x90A92650`, and character
maps at `0x90AA07D4` and `0x90AA0890`. FINF points into the corresponding
loaded sections. Decoding the format-1 indexed map and the format-2
character pairs gives all lowercase ASCII letters, uppercase
`ABDFIMNPRSTVWZ`, and no ASCII digits. Lowercase a through z map to glyphs
23 through 48. The map can support mixed-case words, but lacks uppercase
E and H for an exact all-caps set message. This font is resident and its
glyph map is readable. Its use by TvC's battle HUD is unverified.

TvC's separate native text manager also has one active font at
`0x9118C6A0`, slot 0 at `0x8046282C`, with a table at `0x9118C730`.
The object's descriptor matches the static default font configuration.
Its character coverage remains unresolved. Separately, live MEM2 contains
`Name_gac.tpl`, `Name_ryu.tpl`, and `Name_chu.tpl`, consistent with
per-character name images. All addresses are Wii guest addresses from the
observed session and may move after a reload.

## Independent pane above NEW HERO

The saved Versus records contain inline names immediately following the
enable byte: `NewHero_1P` / `NewHero_2P` and `vs_1_s` / `vs_2_s`.
Research Recorder's **Test S with NEW HERO** temporarily enables the stock
suffix after checking the name, binding, and NEW HERO state. A lasting
enable readback still requires visible confirmation. An early reset
indicates a competing HUD update or a scene change.

NEW HERO and the suffix differ in raw byte `enable-1` (4 versus 3) and in
texture dimensions, but the captures contain only one placement per side.
The dimensions describe the bound image and provide no evidence for a
placement write. Around record base `enable-0x1B`, both have a run of float
values at `+0x58..+0x78` with zeros and 1.0 values. This could be transform
state or cached output. Establish its writer and which values reach the draw
routine before changing size or position. If S remains hidden with its enable
held, inspect a pane outside the WIN group or the HUD layout loader.

The stronger transform candidates are later in the same record. The suffix
has a common object signature word `0x803BB2C8` at base `+0x180`. The
three consecutive floats at `+0x1AC` are (0, 30, 0) for P1 and
(0, 197, 0) for P2. The following run has three zero floats, two unit
floats, and the pair (30, 40). The P1 matrix following this run repeats
30 in its second translation column at `+0x1F0`. NEW HERO supplies a
cross-check: its first triple starts at (-103, 0, 0) for P1 and
(131, 0, 0) for P2, with -103 repeated in P1's matrix at `+0x1E0`.
This supports local translation at `+0x1AC..+0x1B4`, probable scale
at `+0x1C4/+0x1C8`, and probable pane bounds at `+0x1CC/+0x1D0`.
The suffix's (30, 40) pane bounds differ from its (16, 18) texture
dimensions. Once S visibility is confirmed, vary only local Y, then only
scale, and restore each value. Screen direction and the parent transform
remain unknown.

The pane objects at record `+0x180` show why S should not be treated as a
simple leaf. On P1, WIN and all three digits reference the NEW HERO object
`0x80BEB7A0` at object `+0x0C`. NEW HERO references `0x80BEB480`,
whereas S references `0x80BE3F20`. On P2, NEW HERO references the P1 S
object `0x80BEC240`, and P2 S references `0x80BE3E20`. The apparent
child count at object `+0x10` is four for NEW HERO, zero for WIN and
each digit, and two for S. The linked child endpoints support that reading:
P1 NEW HERO has links into the WIN and hundreds objects. This is strong
evidence that S is outside the WIN group, but it may carry descendants.
During Move S and Scale S, watch NEW HERO and both sets of win digits for
movement as well as watching S. If any of those move together, S is a
poor donor and the next target should be a leaf outside the WIN group.

## Battle HUD route for a fixed set message

Continuo already addresses the game's Versus win group in
`tdp-modules/tvcgui/features/overlay/editor.py`. Its `_set_vs_win_mode`
selects WIN or NEW HERO through enable bytes at P1 `0x80BEB85B/0x80BEB63B`
and P2 `0x80BEC61B/0x80BEC3FB`. The S suffix enables are
`0x80BEC0DB` and `0x80BECE9B`. `apply_win_count` changes the three
digit panes through paired texture words. The digit panes are spaced
`0x220` apart, with the texture pair `0x105` bytes after each enable
byte. That relationship is verified for the digit panes only.

This is a data-write route to an existing game-owned display above the
health bar. For a fixed set message, first identify the stock WIN artwork
binding and inspect its dimensions, format, and ownership. Inspect the
live win group before and after a stock win, using the existing digit
records as anchors. Check whether a frame of original message art can fit
an existing binding while preserving the numerical panes. The renderer can
then draw the existing pane without a guest call. The binding, asset
storage, and restoration across rematches are still unverified.

Runtime test: use stock Versus to compare zero wins and one win on each
side, then compare one and two wins to isolate the S suffix. Confirm the
same resource and pane identities on rematch before making any change.
For the prototype, confirm the message is visible in Dolphin with the
Continuo overlay disabled and that restoring the pane returns stock text.

A workspace search found no saved HUD memory dump. The recomp archive has
no FPK, BRRES, TPL, BRTEX, or SEQ members, and a printable-string scan in
its DOL found no `win_vs`, `vs_1_`, `vs_2_`, or `NewHero` names.
The standalone reader saw a Dolphin process but returned
`is_hooked() == False` before any RAM read. Capture the pane records in
Continuo's attached process. The first binding candidates to inspect are
the suffix enables plus the digit-derived displacement `0x105`, giving
`0x80BEC1E0` and `0x80BECFA0`. These are read-only hypotheses until the
underlying pane layout and texture descriptors are confirmed.

Continuo already generates original text pixels for the native character
select name pane using `render_text_rgba` and `encode_texture`. The existing
route passes the destination dimensions, format and any palette, and checks
the encoded length against the original pixel span before writing. Reuse
that encoding path for a fixed WIN message after verifying its binding.
The Research Recorder export now lists shared pixel addresses within the
sampled pane records. A shared address would make an in-place change visible
on both sides and favors a pane-specific binding. An absent alias only
describes the captured records and does not establish exclusive ownership.

The WIN parent is exactly one `0x220` record before the ones pane on
both sides. Applying the digit pane's `+0x105` distance to that parent's
enable byte yields P1 `0x80BEB960` and P2 `0x80BEC720`. These are the
first WIN binding candidates to compare against the corresponding
NEW HERO records at `0x80BEB740` and `0x80BEC500`. The parent may be a
container with no image. The probe now exports the raw enable byte
alongside each binding candidate so captures can show which candidate
changes visibility with the stock WIN group.

The two live captures `win.json` and `win2.json` agree. P1 displays 1 WIN
while P2 is in NEW HERO. Both WIN records bind `0x921F2A00/0x921F2920`
even while P2's WIN record is hidden. Both suffix records bind
`0x921F2EA0/0x921F2DE0`. The second target starts with plausible
big-endian palette entries, including the same initial ramp found in the
known digit pairs. The first target has byte values consistent with pixel
indices. This explains why the relocated image-header test returned no
matches even for known digits. Width, height, texture and palette formats
still need backing descriptor evidence. The capture now includes the
preceding 0x80 bytes for each pointer to look for that metadata. An in-place
replacement at the shared WIN target would affect both sides.

The same live captures already contain a geometry candidate at binding
`+0x08`. Interpreted as two big-endian halfwords, it is 41 by 18 for WIN,
94 by 18 for NEW HERO, 16 by 18 for the suffix and 18 by 18 for each digit.
Binding `+0x14` is 80 for WIN and 64 for the other sampled images, consistent
with palette entry counts. C8 is a strong format candidate: the first WIN
pixel block contains byte values up through 0x41, and the 41-by-18 C8
image occupies 960 bytes after tile padding. That fits the 992-byte gap
before the following suffix palette. The corresponding 18-by-18 digit
payload occupies 480 bytes and fits the spacing of the digit bank. These
are layout inferences. Confirm the image and palette formats and backing
span before using the encoder. A full sentence in a 41-by-18 pane would
also need a wider pane or shorter preview text for legibility.

The manual preview now fits the full result as two lines of 5-by-7
original text. It substitutes the shared WIN pixels for up to two seconds
only while one WIN pane is visible, then checks restoration. A set ending
with both WIN panes visible requires a separate pixel buffer and a
winner-specific binding change. The character-select experiment at
`0x93600000` is a 0x180-byte scratch bank for character-select records.
It is smaller than the inferred 0x3C0-byte WIN image and has no established
ownership in battle. The known NEW HERO image binding is wider and is
also shared. Neither location establishes separate storage for the winner.
The first-to result transition in `overlay/editor.py` identifies the
winner, including when both sides have earned wins. The manual preview
still needs visible confirmation before it can serve as evidence for
automatic set-end display.

## Observed

- Ghidra bridge verified the open program is `main.dol` using the configured
  Python 3.14 interpreter.
- The flat DOL image contains the string `font/0002.brtex` at file-image
  offset `0x0034f0e8`. In DOL section 11, file offset `0x003489e0` maps to
  Wii runtime `0x8034c900`, so this string's runtime address is
  `0x80353008`.
- Nearby file-image strings identify `TXT::CFont` (`0x0034f108`),
  `TXT::CFont_Adv` (`0x0034f114`), `TXT::CFont_Std` (`0x0034f124`),
  `TXT::CFont_Lgt` (`0x0034f134`), `TXT::CFont_Base` (`0x0034f148`),
  `TXT::CText` (`0x0034f158`), and `TXT::CTextMgr` (`0x0034f168`).
- Other file-image strings name NW4R layout/font types, including
  `nw4hbm::lyt::TextBox` (`0x003972b0`), `nw4hbm::ut::ResFont`
  (`0x00398570`), and `nw4hbm::ut::Font` (`0x003985d8`).
- The existing bounded raw string scan found fixed versus resource names such
  as `menu/main/vs` (`0x0034b4f8`) and no arbitrary set-winner phrase.
- This is a flat-file Ghidra image. Direct references to these data strings
  were not resolved by the current reference query; these offsets are DOL
  file-image addresses, not Wii runtime addresses, RAM pointers, or sequence
  offsets.
- The native text subsystem has a concrete manager API:
  - `FUN_0011f964` (Wii `0x80135484`) returns manager base `0x8046222c`.
  - `FUN_00119d48` (Wii `0x8012f868`) reads a 32-bit object pointer from
    `manager + index*4 + 0x40`.
  - `FUN_00124f2c` searches 64 slots. `FUN_00124f98` allocates a `0x448`-byte
    text object with the game allocator, initializes it with
    `FUN_00121d44`, and stores the pointer in the selected slot.
  - `FUN_00121d44` clears the text object and sets its field `+0x444` to
    `0x80386318`, a native color table.
  - `FUN_0011fe04` (Wii entry `0x80135924`) is the arbitrary-text creation
    path. Its arguments are a glyph count/size, font selector, and a pointer
    to a text descriptor. It allocates a manager slot, initializes per-glyph
    records via `FUN_00121df8`, copies the descriptor with `FUN_00121ed0`,
    resolves a font with `FUN_0011fed4`, and stores that font at object `+0x28`.
  - `FUN_00121df8` allocates `count * 0x74` bytes of per-glyph records;
    `FUN_00121ed0` copies `0x428` bytes into the object at `+0x0c`.
  - `FUN_0011fd08` is a wrapper that selects one of seven built-in descriptor
    blocks (`0x80384510`, `0x80384938`, `0x80384d60`, `0x80385188`,
    `0x803855b0`, `0x803859d8`, `0x80385e00`) before calling the arbitrary-text
    path. `FUN_0011ff54` releases all allocated text slots.

## Assessment

The executable includes a native text creation path that accepts a caller
provided text descriptor and constructs per-glyph records using a loaded
font. This is strong evidence that custom native alphanumeric text is possible.
It is not yet established that the resource contains every required glyph or
that the native text manager is updated/drawn during ordinary match play. The
`font/0002.brtex` string identifies a resource path, not the extracted font
payload or glyph table.

This would be a native game UI element, distinct from a Continuo/Pygame badge.
The existing text manager can allocate arbitrary text objects, but the function
currently allocates memory and calls other game routines. Continuo cannot
invoke it through the existing memory-write API alone. The project's
`patch_code` path currently fails closed when the Dolphin JIT-safe code patch
interface is unavailable; a new hook or unsupported remote call must not be
silently substituted.

## Follow-up trace

- A PPC address scan found a reference to Wii runtime `0x8034f0e4`, which is
  **not** the font string address. Under DOL section 11 mapping it corresponds
  to file offset `0x0034b1c4`, where `FUN_0005d594` reads a 0x30-entry table.
  That function checks short request-name prefixes and can rewrite its input;
  its caller `FUN_0005d6a0` then calls `FUN_0004d864` (Wii runtime
  `0x80063384`) to select resource/cache paths using `_DAT_803efb08`. This
  trace does not establish a direct reference from that table to the font
  literal.
- A corrected scan for the font literal's runtime address `0x80353008` found
  no direct PPC `lis`/`addi` reference. This is consistent with a generic
  resource lookup but does not prove how the font is loaded.
- The `0x80353820` pointer appearing after the `TXT::CTextMgr` type-name entry
  maps to flat-image file offset `0x0034f900`, which contains disc-error text
  and resource data, not an initialized `CTextMgr` object. It is not a usable
  object pointer for the proposed button.
- NW4R `Font` vtable data points to executable addresses including
  `0x80229848`. Its recognized function body returns its first argument and
  calls a helper when the second argument is positive; this alone does not
  identify text drawing. Most neighboring vtable targets have no recognized
  function boundaries or existing instructions in the open Ghidra image, so
  they were not decompiled or disassembled. The existing instructions at
  flat-image `0x00213d28` are a small reference-count-like helper, not a text
  setter/draw path.
- The native arbitrary-text creation path is verified statically, but its
  match-time update/draw reachability and safe live invocation path are not.
  No runtime `CTextMgr` object/slot was observed: a read-only DME attach attempt
  returned `is_hooked() == False`, and reads of the manager/known DOL memory
  were unavailable. No game memory was written.
- A button can be safely implemented only after either (a) an already-running
  game-side command path is found that can accept the custom descriptor, or
  (b) a supported reversible guest-code invocation mechanism exists. Static
  address knowledge alone is insufficient to write a `0x448` text object and
  its `0x74`-byte glyph records correctly.

## Next verification

1. Locate the actual font package/resource and inspect its format, glyph map,
   metrics, and whether ASCII/Latin letters and digits are available.
2. Trace who calls `FUN_0011fe04` and where manager slots are updated and drawn;
   establish whether this manager runs in normal matches or only menus/debug.
3. Identify a safe native text entry point and object lifecycle. Do not add a
   button that writes guessed object fields or installs an unsupported hook.
4. Once safe invocation is established, add a button with a short editable
   message and runtime-test glyph coverage, screen position, persistence through
   VS rematch, and cleanup.

No Continuo, Ghidra, or binary changes were made for this investigation.

## 2026-11-28 caller verification correction

A recomp-chunk instruction site at Wii-looking address `0x800E8C24` contains
`bl 0x80135828` after loading three pointer values from its stack. This is
instruction-level evidence from `chunks/chunk_0053_text1_800E82C0.c`; it is
not a confirmed caller in `main.dol`. Translating the address with the DOL
section map gives flat file offset `0x000D3104`, which is zero-filled in the
open Ghidra `main.dol` image, has no recognized containing function, and has
no wrapper entry xref at flat offset `0x0011FD08`. Treat the recomp chunk as a
separate/unresolved code source or mapping, not as proof that the main DOL's
native text wrapper is reached by this dispatcher. Do not edit Ghidra mappings
to force a match.

Static renderer evidence: `FUN_001260DC` (Wii runtime `0x8013BCEC`) checks a
text-object state field and performs graphics-state setup before calling its
render helper. This is consistent with a native text draw/update path, but the
function has no direct recognized entry references, so dispatch/reachability
is unresolved. The creation wrapper `FUN_0011FD08` and custom descriptor entry
`FUN_0011FE04` still have no verified normal-match caller path in the existing
Ghidra program. No button or game memory modification was made.

### Button readiness

The native text creation and likely draw machinery are identified, but there
is no verified safe invocation path from Continuo. The current supported DME
interface is read/write only; the code-patch interface fails closed without
Dolphin JIT invalidation. A Continuo button cannot safely create a native text
object by writing guessed manager/object fields, and wiring it to a Pygame
overlay would not meet the native-game-graphics requirement. Before adding the
button, establish either a supported reversible guest-function invocation or
an existing game-side command that accepts a caller-owned descriptor, then
verify it live. Current static evidence does not establish either.

## 2026-11-28 verified native-text callsite (supersedes the mapping correction above)

The earlier statement that flat offset `0x000D3104` was zero-filled was caused
by an incorrect Ghidra bridge byte-buffer read. A per-byte `Memory.getByte`
query confirms the open `main.dol` contains `48 04 CC 05` there. The DOL header
from `TvC_Recomp Package.zip` maps runtime `0x800E8C24` to file offset
`0x000D3104`, and the bytes match the recomp instruction `bl 0x80135828`.
No Ghidra mapping was changed. The absence of an entry xref is because the
callsite remains undefined/un-disassembled in the current flat-image listing;
it is not evidence that the call is outside the DOL.

A read-only PPC scan of all seven DOL text sections found exactly one direct
`bl` to wrapper `0x80135828`: runtime `0x800E8C24` (file offset `0x000D3104`).
The call is inside the large routine whose nearest stack-frame prologue is
`0x800E7060` (`stwu r1,-0x540(r1)`) and whose epilogue is at `0x800E933C`.
The callsite path is:

- `0x800E8BE4..0x800E8BF0`: passes `r27` as encoded input record to
  `0x800E0534`; output pointers go to stack locals `r1+0x3C` and `r1+0x38`.
- `0x800E8C04`: calls `0x800E0380` with the same interpreter context and an
  output local at `r1+0x34`.
- `0x800E8C08..0x800E8C20`: dereferences the three resolved values and passes
  them in `r3/r4/r5` to `0x80135828`.
- `0x800E8C28` and `0x800E8C2C`: stores the returned slot/index in `r28+0x54`
  and `r28+0x4C`. The precise type/owner of `r28` is not established.

The Ghidra function at runtime `0x800E0534` is named
`HitRef_SelectSpawnEntryAndSources_entry`; its decompilation decodes selector
bytes from the encoded record and returns descriptor/source pointers. This
makes the wrapper call consistent with a data-driven hit/effect or spawn
command, but does not establish which visible text effect it creates. The
public wrapper takes a glyph-size/count-like value, font selector, and integer
style selector; it maps that selector to one of seven fixed descriptors and
then calls the lower-level descriptor creation routine. It does not itself
accept a caller-provided message string. The seven descriptors at
`0x80384510`, `0x80384938`, `0x80384D60`, `0x80385188`, `0x803855B0`,
`0x803859D8`, `0x80385E00` are in DOL data and consist mostly of numeric,
float, and sentinel fields; their content semantics remain unverified.

This is now a verified executable call path into native text creation, but it
is not yet a button route for arbitrary alphanumeric text. Continuo would need
to cause the game-side command to run and supply a suitable descriptor, or use
a supported guest-function invocation mechanism. Neither is validated. The
app's read/write memory interface does not execute this call, and the existing
code patch API remains fail-closed without JIT invalidation. No game memory,
Ghidra listing, mappings, binaries, or Continuo behavior were changed.

Reproduce the DOL section translation and PPC callsite scan with
`query_native_text_callsite.py`; its output is in
`native_text_callsite_disassembly.txt`.

## 2026-11-28 native text content setter follow-up

The neighboring dispatcher case is actionable evidence about text content:

- Opcode `0x5D` enters at `0x800E8BE4`; its single in-DOL direct wrapper call
  is `0x800E8C24 -> 0x80135828`. The returned native text slot is stored in
  interpreter context `r28+0x54` and `r28+0x4C`.
- Opcode `0x5E` enters at `0x800E8C34`; after resolving two selectors from its
  encoded record via `0x800E0534`, it dereferences them and calls
  `0x80135AF4(slot, text_resource)`. This wrapper resolves the slot through the
  text manager, clears object fields `+0x42C` and `+0x430`, then calls
  `0x80137B60` (`FUN_00122040`).
- The formatter path reaches `0x80137BEC` (`FUN_001220CC`), which checks text
  object `+0x434`, resets `+0x438`, and calls `0x8013809C`
  (`FUN_0012257C`) with the supplied content resource. `FUN_0012257C` obtains
  resource data through `FUN_00120F64` (object/resource `+0x28`), reads its
  encoded length/header, then calls `FUN_0012266C` (`0x8013818C`). That parser
  iterates encoded 16-bit or 32-bit glyph/control units, resolves glyphs via
  `FUN_00121040`, and builds native per-glyph records. This supports an
  encoded native text-resource payload, not a raw UTF-8 C string guarantee.
- Opcode `0x5F` begins at `0x800E8C60`; it resolves two values and calls
  `0x80135CA0`, which stores two floats in the selected text object at `+0x5C`
  and `+0x60`. Its likely role is text position/scale, but the semantic units
  remain unverified.

This establishes a data-driven native text create -> set-content -> set-two-
float sequence. It is materially closer to arbitrary native text than the
fixed descriptor wrapper alone. It still does not provide a Continuo button:
we have not identified an active script context that can safely accept a new
`0x5D/0x5E/0x5F` sequence, a supported way to schedule that sequence, or the
runtime encoding/glyph coverage needed for an arbitrary user-entered message.
The DOL parser supports multibyte encoded glyph/control units; the available
`font/0002.brtex` payload is not present in the workspace package, so ASCII
coverage has not been verified. No application or game changes were made.

Exact supporting excerpts: `native_text_opcode_5e_5f_excerpt.txt`,
`native_text_opcode_5e_setter_excerpt.txt`,
`native_text_value_format_excerpt.txt`, `native_text_format_parser_2257c.txt`,
and `native_text_string_pipeline.txt`.

## 2026-11-28 draw-address and live-read correction

The earlier note gave `FUN_001260DC` runtime address `0x8013BCEC`; that was
the queried interior address, not the function entry. The correct mapping is
flat DOL offset `0x001260DC` -> Wii runtime `0x8013BBFC`. Its renderer helper
`FUN_0012620C` is flat `0x0012620C` -> runtime `0x8013BD2C`. A raw data scan
found the draw-entry address stored at runtime `0x8001533C` in a 3-word
function/address/size table, but the table's ownership and dispatch semantics
are unverified; this does not prove ordinary-match rendering reachability.

A read-only `dolphin_memory_engine` attach attempt against the sole currently
listed `Dolphin.exe` process returned `is_hooked() == False`. No RAM reads or
writes were performed. This does not identify the process's game; live text
manager and glyph coverage remain unobserved. No port or attachment
troubleshooting was performed.

Opcode map and call scan reproducible with `query_native_text_callsite.py`:
`0x5D -> 0x800E8BE4`, `0x5E -> 0x800E8C34`, `0x5F -> 0x800E8C60`; direct
calls are `0x800E8C24 -> 0x80135828`, `0x800E8C58 -> 0x80135AF4`, and
`0x800E8CB8` / `0x800E8FB0 -> 0x80135CA0`. This is a create/set-content/
set-floats command path in the script dispatcher. It still does not expose a
Continuo-side scheduler or guest-function-call API. Button remains unimplemented
until the command/resource ownership and a supported trigger are established.

## 2026-11-28 glyph encoding evidence

`FUN_00121040` (`0x80136B60`) classifies text units as either 16-bit or
32-bit values. For 16-bit units it checks flag bits `0x8000` and `0x4000`; for
32-bit units it checks `0x80000000` and `0x40000000`, then splits encoded
multi-unit values into glyph/control fields. Ordinary units are masked to
`0x3FFF` or `0x3FFFFFFF`. The parser's font lookup helper
`FUN_001217B4` (`0x801372D4`) checks the requested glyph index against the
loaded font table count and dispatches through the font entry's vtable.
Therefore the format can represent multibyte glyph/control records, but the
presence of a specific ASCII letter or digit remains unverified without the
loaded font resource (`font/0002.brtex`). The local recomp package includes
`main.dol` and code chunks only; the font payload and game FPK text resources
are absent.

A read-only attachment attempt during this pass found one `Dolphin.exe`
process but `dme.is_hooked()` was false. No live manager slots, script records,
font table, or visible text events were read. Do not treat the static parser as
proof that a custom user-entered string renders in a fight. The safe next
runtime check is to attach through Continuo's existing Research diagnostics,
validate the active game using existing scene/fighter signatures, then observe
one known native text event from opcode creation through the manager slot and
glyph output before attempting a custom message resource.

## 2026-11-28 text-command cleanup opcodes

The native sequence command table at Wii runtime `0x8036CD9C` maps additional
entries relevant to a bounded message lifecycle:

- Opcode `0x62` -> handler `0x800E8D38` -> `0x80135B78`. The wrapper resolves
  a text slot and calls `FUN_00121F68` on its object. That helper clears the
  per-glyph record state across `count` records at object `+0x434` with `0x74`
  stride and resets object `+0x438` to zero. This resets text/glyph state; it
  does not release the slot.
- Opcode `0x63` -> handler `0x800E8D58` -> `0x80135A00` (`FUN_0011FEE0`). It
  releases the manager slot through `FUN_00125018` and frees the per-slot
  allocation at manager `+index*8+0x754` with `FUN_00120B98`.

Together with `0x5D` creation, `0x5E` encoded-content assignment and `0x5F`
two-float update, the command set provides a native create/set/position/reset/
release lifecycle. The address and behavior are statically supported; no
live script invoking these opcodes or custom resource was observed. A Continuo
button still needs a verified scheduler/sequence context or supported
reversible guest invocation, plus an encoded text resource and loaded-font
coverage validation.

Attachment-scope clarification: `dme.is_hooked() == False` came from the standalone Python process used for this read-only probe. The DME module's state is process-local; this does not report whether an already-running Continuo process is attached. No attempt was made to inspect or alter another process's Python state. A live test must use Continuo's own Research/runtime UI or an explicitly supported shared connection.

## 2026-11-28 native text draw-list dispatch

Read-only Ghidra listing and the matching DOL/recomp instructions establish
the draw-side dispatch that was missing from the earlier notes. Wii runtime
entry `0x8015945C` (DOL file offset `0x0014393C`) iterates a linked render
list. It advances a node through `node+0x08`, reads the associated object
pointer from `node+0x00`, compares the object's `+0x14` field against the
caller filter in `r5`, and uses object `+0x10` as a bounded type index. The
routine rejects indices above `0x19` and dispatches through a pointer table at
Wii runtime `0x80387858` (DOL file offset `0x00383938`). Table entry 25
(offset `+0x64` from the table base) points to `0x80159604`; that case passes
the object's `+0x18` pointer to renderer `0x8013BBFC` at call site
`0x80159608`. This proves a native render-list type routes to the native text
renderer. The type-25 interpretation is supported by the inclusive bound
`0x19`, the table entry, and the specific renderer call; no live list entry
was observed. Reproduce the table/runtime-to-file mapping with
`query_native_text_render_dispatch.py`; the captured output is
`native_text_render_dispatch_table.txt`.

The dispatcher has phase/global gates before iterating: a word at runtime
`0x80478194` must equal 2, `0x8014B890()` must return zero, and the global
address computed from `r13-27288` must be zero. Caller `0x80159638` (DOL
offset `0x00143B18`) supplies a render-list root candidate computed as `0x8047A030`
and calls the dispatcher at `0x8015969C`; this is one of many direct callers.
The global/list owner, the meanings of the `+0x10/+0x14` fields, and the
initialization/registration path for type-25 entries remain unverified. Static
address references do not prove this path is active in ordinary gameplay.

The native text manager lifecycle is also anchored by decompilation:
`FUN_0011F964` returns singleton address `0x8046222C`. `FUN_00124F2C`
searches 64 slots whose object pointers are stored at manager `+0x640` with a
4-byte stride. `FUN_00124F98` allocates `0x448` bytes for an empty slot and
calls constructor `FUN_00121D44`; that constructor sets object `+0x444` to
`0x80386318`, clears the glyph-record pointer at `+0x434`, and resets the
object's other text state. `FUN_0011FD08` selects one of seven static
descriptors from its style argument and enters the allocation path. The
creation path also clears per-text-slot metadata at manager `+index*0x18` and
uses a per-slot allocation pointer at `+0x754 + index*8`; cleanup releases
these. `manager+0x600` is a separate 16-entry font/resource pointer pool, not
text-slot metadata.
See `native_text_manager_lifecycle.txt`,
`native_text_create_registration_helpers.txt`, and
`native_text_registration_path.txt`. The static manager pool and the type-25
draw-list pointer have not yet been correlated to the same live object.

The font setup path adds a candidate for glyph coverage. `FUN_00120950`
(`0x80136470`) loads resource class `font/0002.brtex` through its descriptor
at runtime `0x80353008`, allocates/configures font slot 0 in the 16-entry pool
at manager `+0x600`, and calls `FUN_00121228` with static descriptors at
`0x8037CB50` and `0x8037CB80`. The first descriptor contains `0x15` at `+0x10`;
`FUN_00121228` uses that count to allocate a mode-specific mapping table and
`FUN_0012168C` copies the supplied table records. `FUN_001217B4` bounds a
requested glyph index against the loaded font object's `+0x10` count and
looks up the corresponding mapping entry. The static count is observed, but
the descriptor's semantic meaning and the actual character-to-glyph mapping
are not. `native_text_font_descriptors.txt` preserves the DOL bytes;
`native_text_font_table_path.txt` has the relevant decompilation. The font
resource payload is absent locally, so this does not validate alphabet or
digit coverage.

Renderer-side routine `FUN_00118EEC` (runtime `0x8012EA0C`) reads a font-slot
index from its context, resolves that slot through the manager, walks
glyph/layout records, computes transformed quad corners, and writes vertices
and glyph attributes into a graphics buffer. It calls `FUN_00121B9C` for
font-index mapping and graphics submission helpers `FUN_000C9C88` /
`FUN_000C9C04`. Ghidra shows no direct callers; indirect invocation and its
relationship to the type-25 `0x8013BBFC` renderer remain unknown. This
supports that the font pool participates in native glyph rendering, but does
not prove which messages or glyphs are visible in a match. Details are in
`native_text_manager_lifecycle_callers.txt` and
`native_text_renderer_linkage.txt`.

The creation helpers narrow down what a custom-message button would need.
`FUN_00121ED0` (`0x801379F0`) copies a `0x428`-byte style descriptor to text
object `+0x0C`. `FUN_00121DF8` records the glyph capacity/count and allocates
`count*0x74 + 0x10` bytes for glyph records at object `+0x434`.
`FUN_0011FED4` (`0x801359F4`) returns an object pointer from the manager slot
array; `FUN_00121F0C` (`0x80137A2C`) stores a supplied resource/object pointer
at text object `+0x28`. These helpers initialize/copy text state but do not
show a call that registers a render-list node. The exact provenance and
format of the pointer passed to `+0x28` still needs tracing. Parser helper
`FUN_00120F64` (`0x8013704C`) returns `resource_base+0x28`; the parser reads a
big-endian header there and uses a relative offset from `resource_base` to
locate encoded content. This confirms a resource record, not a plain C string
parameter. Details are in `native_text_clone_and_content_helpers.txt` and
`native_text_resource_accessors.txt`.

**Continuo application.** This gives a concrete read-only research target:
watch font slots at `0x8046222C+0x600` (16 pointers, 4-byte stride), text
slots at `0x8046222C+0x640` (64 pointers, 4-byte stride), and
the first render-list node at root candidate `0x8047A030+0x08`, then correlate
slot object, render-list object `+0x18`, glyph count/state (`+0x04`, `+0x438`),
and draw call. Each memory-derived pointer must be range/readability checked;
menu transitions and deallocation must be sampled to establish reuse rules.
The manager APIs (`0x80135828`, `0x80135AF4`, `0x80135CA0`, `0x80135A00`)
and draw dispatcher still do not give Continuo a safe way to construct or
schedule a new object. Displaying a new string would require an existing
supported game-side command path or a supported guest-call route; no such
Continuo capability has been verified, and this pass made no writes or hooks.
Runtime validation: use a known native text event (menu/result message),
capture manager slots and list entries across creation/draw/removal, then
correlate one object to renderer type 25. Only after node lifetime and glyph
coverage are validated should any custom-message experiment be attempted.
`font/0002.brtex` payload and alphanumeric glyph coverage remain unavailable.

Current Continuo/Dolphin execution boundary: the installed
`dolphin_memory_engine` module exposes hook/status, pointer-following, memory
read and memory-write methods, but no guest function-call or PPC-register
execution API. `tvcgui.platform.dolphin.patch_code` explicitly fails closed
because the backend has no verified JIT invalidation mechanism. No supported
existing route was found to invoke `0x80135828` or feed a custom text command
to the interpreter from a Continuo button. A separate read-only DME probe
returned unhooked; this is not evidence about the running Continuo process.

## 2026-11-28 creation-to-update registration link

The public style wrapper `FUN_0011FD08` (flat DOL offset `0x0011FD08`, Wii
runtime `0x80135828`) calls `FUN_0011FE04` and, on a successful slot result,
calls `FUN_00120C20(slot, 0, 8)` at runtime call site `0x801358E8`. In mode 0,
`FUN_00120C20` (flat `0x00120C20`, Wii runtime `0x80136740`) selects a block
from the manager render-state pool at `manager+0x958`, using stride `0x35C`,
initializes it through `FUN_00113C30` and `FUN_001149B4`, and stores its
pointer/parameter at `manager+0x754+slot*8` and `+0x758+slot*8`. This ties
successful object creation to a per-slot graphics/state block; the block is
not itself evidence that a message was displayed.

The manager service constructor `FUN_00120E0C` (flat `0x00120E0C`, runtime
`0x8013692C`) creates a scheduled service with callback `0x8013684C`, stores
the singleton `0x8046222C` in its context, initializes 64 render-state entries,
and registers it through `FUN_00140D70`. Callback `FUN_00120D2C` (runtime
`0x8013684C`) calls `FUN_001205D0` (flat `0x001205D0`, runtime `0x801360F0`)
once its state reaches 1 and the scheduler flags include `0x40`. The updater
walks text objects through the 64-entry collection at manager `+0x640`, updates
their state/glyph work, and clears `0x3C00` bytes at manager `+0x958`. This
establishes a registered, recurring game-owned update path for slots. It does
not establish direct linkage to the generic type-25 draw-list discussed above
or guarantee that this callback submits visible glyphs on every scene.

**Continuo application.** These memory areas support a bounded read-only
runtime experiment: observe manager `0x8046222C`, text-object entries at
`+0x640` (64 pointers, 4-byte stride), per-slot render-state pointer/parameter
at `+0x754/+0x758` (8-byte stride), and the backing pool at `+0x958` with
`0x35C` stride. Correlate a naturally created sequence message with the slot
and state block while checking pointer ranges and lifecycle boundaries. A
Continuo button still cannot call `0x80135828` or submit the native sequence
through the installed DME interface, which exposes memory I/O but no supported
guest-function invocation. The wrapper also accepts a slot capacity/resource
plus one of seven static style descriptors, not a user string; message content
uses a separate resource-backed setter. Therefore no button was wired to claim
native output. Runtime test: record one ordinary native message creation and
removal through Continuo's Research capture, confirm the pointer/slot/backing
relationships, then verify glyph output before testing custom content. Static
addresses are DOL runtime addresses here; the `0x35C` value is a structure
stride, and `0x3C00` is a buffer length.

## 2026-11-28 native creation caller and scheduler boundary

The saved PPC callsite context (`native_text_callsite_disassembly.txt`)
confirms the only direct `bl 0x80135828` found by scanning the original DOL's
seven text sections is at runtime `0x800E8C24` (file offset `0x000D3104`). It
is in the opcode `0x5D` arm of a data-driven interpreter. Immediately before
the call, `0x800E8BF0` passes the encoded record through selector resolver
`0x800E0534`; `0x800E8C04` resolves another operand; then the caller loads the
three resolved words into r3/r4/r5. The result is stored in command-context
fields `r28+0x54` and `r28+0x4C`. The command operands are context-relative
selectors, not a host-call mailbox. The matching `0x5E` arm invokes the encoded
resource setter, and `0x5F` sets two floats. See
`native_text_command_operand_helpers.txt` and
`native_text_callsite_disassembly.txt`. The scan is bounded to original DOL
text sections and direct relative branch-with-link instructions; it does not
exclude indirect calls or code outside those sections.

The update callback is registered through the general service framework:
`FUN_00140AC0` creates a task-like object with callback `0x8013684C`, and
`FUN_00140D70` obtains its service/context and invokes the callback with flag
zero during registration. The callback's later `param2 & 0x40` gate invokes
`FUN_001205D0`. No request object or message payload is passed through this
registration path. Therefore the updater is not a valid source for a button
trigger; reusing it would still require a new native command route or a
supported guest-call mechanism.

**Continuo application.** A native-message button would need to submit a
well-formed sequence command/resource to an active game-owned interpreter, or
invoke native creation and content/position setters through a supported guest
execution path. Current Continuo/DME exposes neither a guest-function call nor
a known interpreter request interface. The one statically located direct call
is embedded in a command context whose selectors derive from an existing
record; it cannot be called with arbitrary button arguments from the GUI. No
button was added because it would not produce verified native output. Runtime
confirmation still requires recording an ordinary `0x5D/0x5E` event through
Continuo's Research capture, correlating command record/context with manager
slot/render state, and validating the loaded glyph resources. The code scan is
static; no live game test was performed.

## 2026-11-28 native text API pointer-table scan

An offline aligned big-endian word scan of the complete `main.dol` found one
occurrence each of the create (`0x80135828`), set-content (`0x80135AF4`),
release (`0x80135A00`), set-position (`0x80135CA0`), and text-renderer
(`0x8013BBFC`) addresses. The first four occur in DOL data section 8 around
runtime `0x80014E5C`; the renderer entry occurs around `0x8001533C`. Nearby
words repeat a `[preceding pointer, function address, following word]` pattern
(for example, the create entry is preceded by `0x8000BB44` and followed by
`0xFC`; content-set is preceded by `0x8000BB64` and followed by `0x74`). The
preceding pointers resolve to non-string data in DOL data section 7. This is
consistent with a function/metadata table, but the record schema and meaning
of its fields are unknown; the words are not call sites and do not establish
a game-side invocation route. Reproduce with
`query_native_text_function_pointers.py`; raw hits are in
`native_text_function_pointer_hits.txt`.

**Continuo application.** These are static DOL values, so sampling them from
live memory would not show that a message was requested or rendered. They may
help identify a native dispatch/metadata structure in future static work, but
they do not provide a safe button target. No code address is called based on
this table until its consumer and field semantics are independently verified.

The currently open Ghidra reference manager reports no recorded references to
the five table words. A separate heuristic scan of original DOL text slots
0-6 found no simple `lis rD,0x8001` plus `addi`/`ori` or load-displacement
sequence materializing the table address ranges. These are bounded negative
results only: the flat image has incomplete code/xref coverage, and references
through r13-relative globals, relocations, or indirect data flow are not ruled
out. The scan is reproducible with `query_native_text_metadata_consumers.py`;
its empty result is saved in `native_text_metadata_consumer_hits.txt`.
