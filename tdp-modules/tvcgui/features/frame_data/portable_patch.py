"""Export verified script-relative edits, never live pointers."""
from .edit_history import exact


def build_entries(edits):
    groups = {}
    skipped = 0
    for edit in edits:
        meta = getattr(edit, 'portable', None)
        if not meta or any(not (meta['start'] <= a and a+len(old)<=meta['end']) for a,old,new in edit.writes):
            skipped += 1
            continue
        key = (meta['character'], meta['char_id'], meta['move_id'], meta['table_rel'])
        values = groups.setdefault(key,{})
        for addr,old,new in edit.writes:
            for i,(o,n) in enumerate(zip(old,new)):
                off=addr-meta['start']+i
                if off in values and values[off][1]!=o:
                    raise ValueError('Conflicting edits to same move; reset or export one context at a time.')
                values[off]=(values.get(off,(o,n))[0],n)
    chars={}
    for (char,cid,mid,rel),values in groups.items():
        if not any(o!=n for o,n in values.values()):continue
        offsets=sorted(values)
        runs=[]
        for a in offsets:
            if not runs or a!=runs[-1][-1]+1:runs.append([])
            runs[-1].append(a)
        runs=[r for r in runs if any(values[a][0]!=values[a][1] for a in r)]
        if not runs:continue
        entry={'group':'verified_bytes','selector':{'character':char,'char_id':cid,'move_id':mid,'table_rel':rel},'value':[{'offset':r[0],'original':bytes(values[a][0] for a in r).hex(),'replacement':bytes(values[a][1] for a in r).hex()} for r in runs]}
        sec=chars.setdefault(char,{'character':char,'changes':[]})
        sec['changes'].append(entry)
        sec['change_count']=len(sec['changes'])
    return chars,skipped


def apply_verified(entry,start,end,read,write):
    if not isinstance(start,int) or not isinstance(end,int) or end<=start:raise ValueError('Unverified move bounds')
    runs=entry.get('value')
    if not isinstance(runs,list) or len(runs)>4096:raise ValueError('Invalid byte edits')
    plan=[]; seen=set()
    for r in runs:
        off=int(r['offset']); old=bytes.fromhex(r['original']); new=bytes.fromhex(r['replacement'])
        if not old or len(old)!=len(new) or off<0 or start+off+len(old)>end or len(old)>4096:raise ValueError('Edit outside action bounds')
        pos=start+off
        if any(a in seen for a in range(pos,pos+len(old))):raise ValueError('Overlapping patch bytes')
        seen.update(range(pos,pos+len(old)))
        live=exact(read,pos,len(old))
        if live==new:continue
        if live!=old:raise ValueError(f'Original bytes differ at move +0x{off:X}')
        plan.append((pos,old,new))
    attempted=[]
    try:
        for pos,old,new in plan:
            if exact(read,pos,len(old))!=old:raise ValueError('Memory changed during import')
            attempted.append((pos,old,new))
            if not write(pos,new) or exact(read,pos,len(new))!=new:raise ValueError('Patch write failed')
    except Exception as exc:
        ok=True
        for pos,old,new in reversed(attempted):
            try:
                live=exact(read,pos,len(old))
                if live==old:continue
                if live!=new or not write(pos,old) or exact(read,pos,len(old))!=old:ok=False
            except Exception:ok=False
        raise ValueError(str(exc)+(' (rolled back)' if ok else ' (partial write possible; restart game)')) from exc
    return len(plan)


def apply_live(slot,mv,entry):
    from tvcgui.platform.dolphin import rbytes,wbytes,rd32
    from tvcgui.tools.scanners.normal_scanner import (CHR_TBL_READ_PAD_BEFORE, read_and_validate_chr_tbl, parse_chr_tbl_entries, CHR_TBL_PTR_OFF, resolve_chr_tbl_from_live_memory)
    from .binding import binding_from_row
    bind=binding_from_row(slot);base=bind['fighter_base_abs'];table=bind['chr_tbl_abs'];cid=bind['char_id'];sel=entry['selector']
    if not base or not table or not cid or cid!=int(sel['char_id']) or rbytes(0x80000000,6)!=b'STKE08':raise ValueError('Wrong game or fighter')
    # Fighter identity is rechecked by existing live table resolver; do not trust exported addresses.
    from tvcgui.core.constants import OFF_CHAR_ID, SLOTS
    ptr=next((p for label,p,_ in SLOTS if label==bind['slot_label']),None)
    if not ptr or rd32(ptr)!=base or rd32(base+OFF_CHAR_ID)!=cid:raise ValueError('Fighter changed')
    if rd32(base+CHR_TBL_PTR_OFF)!=table and resolve_chr_tbl_from_live_memory(base)!=table:raise ValueError('Table changed')
    buf=read_and_validate_chr_tbl(table)
    if not buf:raise ValueError('No verified table')
    entries=dict(parse_chr_tbl_entries(buf,table-CHR_TBL_READ_PAD_BEFORE,table))
    start=entries.get(int(sel['move_id']))
    if not start or start!=mv.get('abs') or start-table!=int(sel['table_rel']):raise ValueError('Move identity differs')
    end=min((a for a in entries.values() if a>start),default=start)
    return apply_verified(entry,start,end,rbytes,wbytes)
