# Continuo Engine Research — NTSC-U

Read-only companion to Continuo. No Dolphin connection, game patches, or native port build. Based on the MIT-licensed TvC-Stars translator (commit 520069cadd4d1d764fce8dab501f983677b58847); its license is included. This kit contains no original game executable or generated game C source. Generate the index locally from your own DOL.

## V2 — visible build status

The build now shows progress at the top of the window, automatically searches the current query on completion, and selects the first result. Errors appear in a dialog and in the lower pane. On Windows, the default index directory is `%LOCALAPPDATA%\Continuo\EngineResearch` (outside OneDrive). If a build fails, check `engine_build_error.log` and, if translation started, `engine_translator.log` in the selected index folder. A mismatching DOL is still rejected; use the exact original US executable.

## Start

1. Extract this ZIP anywhere; it does not overwrite Continuo.
2. Double-click `Launch-Engine-Research.bat` (Python 3 with Tkinter required).
3. Choose your US main.dol and press **Build local index**. The verified SHA-1 is `8a24ef8a04786d650100b6ce811e040012a47715`. Other builds are intentionally rejected.
4. Choose a search mode and enter a hexadecimal address/offset, or a mnemonic such as `lwz`. Select a result to see the surrounding generated C. Full generated files are in the selected index folder under `generated`. The index and generated files used approximately 175 MiB in testing. Regeneration needs additional temporary disk space.

| Mode | Use |
|---|---|
| Address | Show original words around a native address |
| Offset | Find common loads/stores with a matching 16-bit displacement |
| Callers | Find direct linked branch instructions to a target |
| Branches | Find direct branches including calls |
| Immediate | Match raw 16-bit immediate on selected instruction forms |
| Mnemonic | Find an instruction class |
| Functions | Look up a candidate entry address |

The index uses the original DOL text words, including possible embedded data. Register columns are raw instruction bitfields, not a full disassembler. Indirect calls and computed addresses are not resolved by the callers query. Search results are capped at 1,000. Function memberships may overlap; previews are centered on the selected instruction and limited to 12 memberships. The upstream emitter detected 11,791 candidate functions and 387 jump tables, 417,642 duplicate reachable instruction occurrences, and 76 unimplemented instruction occurrences. This is a research aid, not proof of semantic equivalence or a working US native port. No PAL HLE addresses or patches are applied.

## Omotchama research starting points

From the earlier verified live choreography experiments: Yatterman-2 character ID 28; owner +0x460C summon flag; effect `eft/chr/ya2/1000.seq` has three rows starting at 0xEF9C, each 88 bytes, ten command/parameter pairs followed by (-1,-1). Native attack commands 5/6/7 are Palm/Headbutt/Sumo Slam, with native animation-completion parameter -1. Commands 8/9 are approach and stay near owner respectively (stay duration verified; approach duration not established). Custom attack durations caused a freeze in live testing. Do not reintroduce them.

The research manifest also shows repeated `16FC0009 00000000 0000EF9C` at effect offsets 0x9D88 and 0x9D9C (see exact offsets in prior manifest; the table address is script-relative, not a DOL address). This is a promising table access instruction candidate; its semantics and runtime index are still unverified. The next step is to resolve the SEQ handler for 0x16FC, then determine where the schedule cursor increments and where the terminal command exits. A bounded repeat needs to preserve native animation completion, cleanup, and the script's local state. Do not write beyond the 264-byte native table or replace the terminator without a verified alternate exit path.

Example **Offset** search `460C` returns 11 direct displacement references in the DOL. One group at 0x80064CAC–0x80064CDC is gated by character ID 7, not Yatterman-2 (28). Another at 0x8015C730–0x8015C764 clears a contiguous resource region. Neither is proof of a robot loop handler. The actual summon behavior is driven by the effect bytecode, so the generic VM needs to be mapped in addition to the actor fields.

## Tests

`python -m unittest discover -s tests` runs eight independent checks. Setting `TVC_TEST_INDEX` to a generated index directory adds seven tests on the verified US DOL. Build/index and all 15 tests were exercised in the development environment. Windows launch and interactive rendering were not live-tested.
