# Native debug display/event candidate

## Static evidence

- `FUN_0017B380` (flat DOL `0x0017B380`, Wii runtime `0x80190EA0`) packs its
  first argument into high/low 16-bit values and passes those values plus a
  third ID to `FUN_001087A0` (runtime `0x8011B2C0`). `FUN_0017B39C` constructs
  a related packed coordinate value and calls this wrapper.
- `FUN_001087A0` resolves manager base `0x80428AC8` through
  `FUN_001064B0`, enters the manager through `FUN_001077F8`, and reaches
  `FUN_001078BC`. That routine searches 0x48-byte records starting at manager
  `+0x60`, dispatches matched entries to `FUN_00107998`, and increments a
  manager count at `+0x50`. `FUN_00107998` handles record types 1 through 4;
  type 1 creates an asynchronous resource-backed object, while types 2/3
  modify/select existing objects and type 4 selects a weighted entry.
- `FUN_0017B308` and `FUN_0017B394` return constant 1. This alone does not
  establish a live debug mode or visible text.
- A separate manager at `0x8042B158` is returned by `FUN_0010628C`.
  `FUN_0010610C` passes values into `FUN_0010B898`, which walks 0x28-byte
  records and dispatches typed entries through `FUN_0010BA1C`. Its ownership
  and relation to either the display-event manager or native text manager are
  unknown.
- The queried chains do not expose a raw string argument, UTF/glyph encoder,
  or connection to native text manager `0x8046222C`. They are resource/event
  candidates, not an established arbitrary-message API.

## Continuo application

This path may be worth watching only if a naturally occurring debug/resource
event is captured. Candidate addresses are `0x80428AC8+0x50`, record array
`+0x60` with `0x48` stride, and separate manager `0x8042B158` with records
reached through its `+0x48` table and `0x28` stride. These are read targets
only if a runtime scene establishes their validity and ownership. No Continuo
button should target these fields: no text payload format or call semantics
are established, and the event manager appears resource-driven.

**Read/write boundary:** memory observation could establish whether these
records change during an ordinary native display event. Triggering them from
Continuo would require a validated game-side request field, a supported guest
call, or a game patch. None has been identified. Do not write manager records,
force debug flags, or patch the executable.

**Runtime test:** during an ordinary, unforced game display/resource event,
record these manager fields and correlate any resource/object pointer with a
known renderer. Do not enable a debug mode solely to test this candidate. No
live test was performed; the single Dolphin process was present, but the
standalone DME attachment attempt failed before any memory read.
