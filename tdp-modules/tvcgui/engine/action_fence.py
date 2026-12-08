"""Lightweight periodic identity validation for an already validated actor.
Initial capture still uses AtlasReader.sample() and its full packet checks.
"""
from .snapshot import SLOT_ADDR,SLOT_INDEX,DIRECTOR,valid_range,u,SnapshotError
from .fields import GAME_ID
from tvcgui.core.constants import BAD_PTRS,INDIR_PROBES


def check(reader,slot,base,cid):
    if reader.exact(0x80000000,6)!=GAME_ID:raise SnapshotError('US game ID not verified')
    director=reader.word(DIRECTOR)
    if not valid_range(director,0x10) or reader.word(director+0xc)!=4:raise SnapshotError('Battle phase unavailable')
    root=reader.word(SLOT_ADDR[slot])
    if root in BAD_PTRS or not valid_range(root,0x30):raise SnapshotError('Actor root invalid')
    relation=None
    if root!=base:
        head=reader.exact(root,0x30)
        relation=next((off for off in INDIR_PROBES if u(head,off)==base),None)
        if relation is None:raise SnapshotError('Actor relation changed')
    head=reader.exact(base,0x28)
    if u(head,4)!=SLOT_INDEX[slot] or u(head,0x14)!=cid or not 0<u(head,0x24)<=80000:raise SnapshotError('Actor identity changed')
    if (reader.word(SLOT_ADDR[slot])!=root or (relation is not None and reader.word(root+relation)!=base) or
        reader.word(DIRECTOR)!=director or reader.word(director+0xc)!=4 or reader.exact(0x80000000,6)!=GAME_ID):
        raise SnapshotError('Scene or actor changed during fence')
