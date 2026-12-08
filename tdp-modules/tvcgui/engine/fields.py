"""V7.18 direct fighter packet layout; offsets are hexadecimal here.

Source: README-V718 and V718-packet-fields. Static evidence, not runtime proof.
Properties with unspecified representation remain raw words.
"""
ATLAS_VERSION = '7.18'
DOL_SHA1 = '8a24ef8a04786d650100b6ce811e040012a47715'
GAME_ID = b'STKE08'
PACKET = 0x224
PACKET_SIZE = 0x2B4
FIGHTER_PREFIX = PACKET + PACKET_SIZE
DELTA = 0x1D0
ACTION_CLOCK = 0x1D8
GATES = 0x2118
SHAPES = 0x500
COMPANION = 0xB00
CAPACITY = 24
LEDGER_CAPACITY = 32
