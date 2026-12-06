"""PPC (Broadway) -> C static recompiler. usage: emit.py main.dol outdir"""
import sys,struct,os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from dol import Dol; from ppcdec import mnem
d=Dol(sys.argv[1]); OUT=sys.argv[2]; os.makedirs(OUT,exist_ok=True)
HLE={}; SYM={}
sp=os.path.join(OUT,'..','symbols.txt')
if os.path.exists(sp):
    for l in open(sp):
        p=l.split(); SYM.setdefault(p[2],int(p[0],16))
hp=os.path.join(OUT,'..','hle.txt')
if os.path.exists(hp):
    for l in open(hp):
        p=l.split()
        if not p or p[0].startswith('#'): continue
        a=SYM.get(p[0]) or (int(p[0],16) if all(ch in '0123456789abcdefABCDEF' for ch in p[0]) else None)
        if a is None: print('HLE: unknown symbol',p[0]); continue
        HLE[a]=(p[2] if len(p)>2 else p[0],p[1] if len(p)>1 else 'hle')
def s16(x): return x-0x10000 if x&0x8000 else x
def mask(mb,me):
    m=0;i=mb
    while True:
        m|=1<<(31-i)
        if i==me: return m
        i=(i+1)&31
def btarget(a,w):
    if w>>26==18: t=((w&0x3fffffc)^0x2000000)-0x2000000
    else: t=s16(w&0xfffc)
    return (t if w&2 else a+t)&0xffffffff
W={a:w for a,w in d.text_words()}
# ---- jump tables (CodeWarrior: lis/addi rT; lwzx rX,rT,rI; mtctr rX; bctr) ----
JT={}; JTwords=set()
for a,w in W.items():
    if w!=0x4E800420: continue
    lw=mt=n=lo=base=hiv=None
    for k in range(1,4096):
        p=W.get(a-4*k)
        if p is None: break
        m=mnem(p);rd=(p>>21)&31;ra=(p>>16)&31;rb=(p>>11)&31
        if mt is None:
            if m=='mtspr' and ((p>>16)&31)|(((p>>11)&31)<<5)==9: mt=rd
            elif k>8: break
        elif lw is None:
            if m=='lwzx' and rd==mt: lw=(ra,rb)
            elif k>12: break
        elif lo is None and m=='addi' and rd==lw[0]: lo=s16(p&0xffff); base=ra
        elif lo is None and m=='cmpli' and n is None: n=(p&0xffff)+1
        elif lo is not None and n is None and m=='cmpli' and k<40: n=(p&0xffff)+1
        if lo is not None and m=='addis' and ra==0 and rd==base: hiv=(p&0xffff)<<16; break
        if lo is None and k>40: break
    if hiv is None: continue
    tab=(hiv+lo)&0xffffffff; ents=[]
    for i in range(n or 1024):
        v=d.u32(tab+4*i)
        if v is None or not d.is_code(v) or (n is None and abs(v-a)>0x8000): break
        ents.append(v); JTwords.add(tab+4*i)
    JT[a]=ents
# ---- function starts ----
S={d.entry}
for a,w in W.items():
    if w>>26==18 and w&1: S.add(btarget(a,w))
STRONG=set(S)
for s in d.sections:
    if not s.is_text:
        for i in range(0,s.size-3,4):
            if s.addr+i in JTwords: continue
            v=struct.unpack('>I',d.data[s.off+i:s.off+i+4])[0]
            if v&3==0 and d.is_code(v): S.add(v)
hi={}
for a,w in sorted(W.items()):
    op=w>>26; rd=(w>>21)&31; ra=(w>>16)&31
    if op==15 and ra==0: hi[rd]=(a,(w&0xffff)<<16); continue
    if op in(14,24) and ra in hi and a-hi[ra][0]<64:
        v=(hi[ra][1]+(s16(w&0xffff) if op==14 else (w&0xffff)))&0xffffffff
        if v&3==0 and d.is_code(v): S.add(v)
    if op==18 or (op==19 and ((w>>1)&0x3ff) in(16,528)): hi={}
S=sorted(x for x in S if d.is_code(x)); ends={}
for i,s in enumerate(S):
    sec=d.section_at(s); e=sec.addr+sec.size
    ends[s]=min(e,S[i+1]) if i+1<len(S) and S[i+1]<e else e
Sset=set(S); stats={'xbranch':0,'unk':0}
def reach(s0):
    R=set(); st=[s0]
    while st:
        a=st.pop()
        while a not in R and a in W and (a==s0 or a not in Sset):
            R.add(a); w=W[a]; op=w>>26; x=(w>>1)&0x3ff
            if op==18:
                t=btarget(a,w)
                if w&1: a+=4; continue
                if t not in Sset and d.is_code(t): st.append(t)
                break
            if op==16:
                t=btarget(a,w)
                if not w&1 and t not in Sset and d.is_code(t): st.append(t)
                if (w>>21)&0x14==0x14: break
                a+=4; continue
            if op==19 and x in(16,528):
                if not w&1 and (w>>21)&0x14==0x14:
                    if x==528: st.extend(t for t in JT.get(a,[]) if t not in Sset)
                    break
                a+=4; continue
            if op==19 and x==50: break
            a+=4
    return R
REACH={s:reach(s) for s in S}
print('dup instrs:',sum(len(r) for r in REACH.values())-len(set().union(*REACH.values())))
if os.environ.get('STATS_ONLY'): sys.exit(); stats={'xbranch':0,'unk':0}
def call(t,ret=''):
    if t in Sset: return f'f_{t:08X}(c);{ret}'
    stats['xbranch']+=1; return f'rt_call(c,0x{t:08X}u);{ret}'
R=lambda n:f'c->r[{n}]'; F=lambda n:f'c->f[{n}].ps0'; P=lambda n:f'c->f[{n}].ps1'
RA0=lambda n:'0' if n==0 else R(n)
LD={'lwz':'ld32','lbz':'ld8','lhz':'ld16','lha':'(uint32_t)(int16_t)ld16'}
ST={'stw':'st32','stb':'st8','sth':'st16'}
def ins(a,w,R_,labels):
    m=mnem(w); rd=(w>>21)&31; ra=(w>>16)&31; rb=(w>>11)&31; rc=(w>>6)&31; si=s16(w&0xffff); ui=w&0xffff; Rc=w&1
    rec=f'rec(c,{R(ra)});' if Rc else ''; recd=f'rec(c,{R(rd)});' if Rc else ''
    crf=(w>>23)&7
    def bc(bo,bi):
        pre='';p=[]
        if not bo&4: pre=f'--c->ctr;'; p.append('c->ctr==0' if bo&2 else 'c->ctr!=0')
        if not bo&16: p.append(f'c->cr[{bi}]' if bo&8 else f'!c->cr[{bi}]')
        return pre,' && '.join(p) or '1'
    if m=='b' or m=='bc':
        t=btarget(a,w); lk=w&1
        if m=='b': pre,cond='','1'
        else: pre,cond=bc(rd,ra)
        if lk: body=f'c->lr=0x{a+4:08X}u;'+call(t)
        elif t in R_: body=(f'POLL;' if t<=a else '')+f'goto L_{t:08X};'
        else: body=call(t,'return;')
        return pre+(body if cond=='1' else f'if({cond}){{{body}}}')
    if m=='bclr' or m=='bcctr':
        pre,cond=bc(rd,ra); lk=w&1
        tgt='c->lr' if m=='bclr' else 'c->ctr'
        if lk: body=f'{{uint32_t t={tgt};c->lr=0x{a+4:08X}u;rt_callx(c,t,0x{a:08X}u);}}'
        elif m=='bclr': body='return;'
        else:
            cs=''.join(f'case 0x{t:08X}u:goto L_{t:08X};' for t in sorted(set(JT.get(a,[]))) if t in R_)
            body=f'switch(c->ctr){{{cs}default:rt_callx(c,c->ctr,0x{a:08X}u);return;}}' if cs else f'rt_callx(c,c->ctr,0x{a:08X}u);return;'
        return pre+(body if cond=='1' else f'if({cond}){{{body}}}')
    if m=='addi': return f'{R(rd)}={RA0(ra)}+{si};'
    if m=='addis': return f'{R(rd)}={RA0(ra)}+0x{(ui<<16)&0xffffffff:08X}u;'
    if m in('addic','addic.'): return f'{{uint64_t t=(uint64_t){R(ra)}+(uint32_t){si};{R(rd)}=(uint32_t)t;c->ca=t>>32;}}'+(f'rec(c,{R(rd)});' if m=='addic.' else '')
    if m=='subfic': return f'{{uint64_t t=(uint64_t)(uint32_t)~{R(ra)}+(uint32_t){si}+1;{R(rd)}=(uint32_t)t;c->ca=t>>32;}}'
    if m=='mulli': return f'{R(rd)}=(uint32_t)((int32_t){R(ra)}*{si});'
    if m in('ori','oris','xori','xoris','andi.','andis.'):
        v=ui<<16 if m.endswith('is') or m=='andis.' else ui; op={'o':'|','x':'^','a':'&'}[m[0]]
        return f'{R(ra)}={R(rd)}{op}0x{v:X}u;'+(f'rec(c,{R(ra)});' if m[0]=='a' else '')
    if m=='cmpi': return f'cmps(c,{crf},(int32_t){R(ra)},{si});'
    if m=='cmpli': return f'cmpu(c,{crf},{R(ra)},{ui}u);'
    if m=='cmp': return f'cmps(c,{crf},(int32_t){R(ra)},(int32_t){R(rb)});'
    if m=='cmpl': return f'cmpu(c,{crf},{R(ra)},{R(rb)});'
    if m in('rlwinm','rlwimi','rlwnm'):
        sh=rb; mk=mask(rc,(w>>1)&31); rot=f'rotl({R(rd)},{sh})' if m!='rlwnm' else f'rotl({R(rd)},{R(rb)}&31)'
        if m=='rlwimi': return f'{R(ra)}=({rot}&0x{mk:X}u)|({R(ra)}&0x{~mk&0xffffffff:X}u);'+rec
        return f'{R(ra)}={rot}&0x{mk:X}u;'+rec
    if m in LD or m in(x+'u' for x in LD):
        b=m.rstrip('u'); ea=f'{RA0(ra)}+{si}'
        if m.endswith('u'): return f'{{uint32_t ea={R(ra)}+{si};{R(rd)}={LD[b]}(ea);{R(ra)}=ea;}}'
        return f'{R(rd)}={LD[b]}({ea});'
    if m in ST or m in(x+'u' for x in ST):
        b=m.rstrip('u')
        if m.endswith('u'): return f'{{uint32_t ea={R(ra)}+{si};{ST[b]}(ea,{R(rd)});{R(ra)}=ea;}}'
        return f'{ST[b]}({RA0(ra)}+{si},{R(rd)});'
    X={'lwzx':'lwz','lbzx':'lbz','lhzx':'lhz','lhax':'lha','lwzux':'lwzu','lbzux':'lbzu','lhzux':'lhzu','lhaux':'lhau'}
    if m in X:
        b=X[m].rstrip('u')
        if X[m].endswith('u'): return f'{{uint32_t ea={R(ra)}+{R(rb)};{R(rd)}={LD[b]}(ea);{R(ra)}=ea;}}'
        return f'{R(rd)}={LD[b]}({RA0(ra)}+{R(rb)});'
    X={'stwx':'stw','stbx':'stb','sthx':'sth','stwux':'stwu','stbux':'stbu','sthux':'sthu'}
    if m in X:
        b=X[m].rstrip('u')
        if X[m].endswith('u'): return f'{{uint32_t ea={R(ra)}+{R(rb)};{ST[b]}(ea,{R(rd)});{R(ra)}=ea;}}'
        return f'{ST[b]}({RA0(ra)}+{R(rb)},{R(rd)});'
    if m=='lwbrx': return f'{R(rd)}=__builtin_bswap32(ld32({RA0(ra)}+{R(rb)}));'
    if m=='stwbrx': return f'st32({RA0(ra)}+{R(rb)},__builtin_bswap32({R(rd)}));'
    if m=='sthbrx': return f'st16({RA0(ra)}+{R(rb)},__builtin_bswap16((uint16_t){R(rd)}));'
    if m=='lhbrx': return f'{R(rd)}=__builtin_bswap16(ld16({RA0(ra)}+{R(rb)}));'
    if m=='lmw': return ''.join(f'{R(i)}=ld32({RA0(ra)}+{si+4*(i-rd)});' for i in range(rd,32))
    if m=='stmw': return ''.join(f'st32({RA0(ra)}+{si+4*(i-rd)},{R(i)});' for i in range(rd,32))
    # integer X-form ALU (rd=rS for logical ops -> result in ra)
    L={'and':'&','or':'|','xor':'^'}
    if m in L: return f'{R(ra)}={R(rd)}{L[m]}{R(rb)};'+rec
    if m=='andc': return f'{R(ra)}={R(rd)}&~{R(rb)};'+rec
    if m=='orc': return f'{R(ra)}={R(rd)}|~{R(rb)};'+rec
    if m=='nor': return f'{R(ra)}=~({R(rd)}|{R(rb)});'+rec
    if m=='nand': return f'{R(ra)}=~({R(rd)}&{R(rb)});'+rec
    if m=='eqv': return f'{R(ra)}=~({R(rd)}^{R(rb)});'+rec
    if m=='slw': return f'{R(ra)}=({R(rb)}&32)?0:{R(rd)}<<({R(rb)}&31);'+rec
    if m=='srw': return f'{R(ra)}=({R(rb)}&32)?0:{R(rd)}>>({R(rb)}&31);'+rec
    if m=='srawi': return f'{R(ra)}=srawi(c,{R(rd)},{rb});'+rec
    if m=='sraw': return f'{R(ra)}=srawi(c,{R(rd)},{R(rb)}&63);'+rec
    if m=='cntlzw': return f'{R(ra)}={R(rd)}?__builtin_clz({R(rd)}):32;'+rec
    if m=='extsb': return f'{R(ra)}=(uint32_t)(int8_t){R(rd)};'+rec
    if m=='extsh': return f'{R(ra)}=(uint32_t)(int16_t){R(rd)};'+rec
    A={'add':f'{R(ra)}+{R(rb)}','subf':f'{R(rb)}-{R(ra)}','neg':f'-{R(ra)}','mullw':f'(uint32_t)((int32_t){R(ra)}*(int32_t){R(rb)})',
       'mulhw':f'(uint32_t)(((int64_t)(int32_t){R(ra)}*(int32_t){R(rb)})>>32)','mulhwu':f'(uint32_t)(((uint64_t){R(ra)}*{R(rb)})>>32)',
       'divw':f'divw({R(ra)},{R(rb)})','divwu':f'({R(rb)}?{R(ra)}/{R(rb)}:0)'}
    if m in A: return f'{R(rd)}={A[m]};'+recd
    C={'addc':(R(ra),R(rb),'0'),'subfc':(f'~{R(ra)}',R(rb),'1'),'adde':(R(ra),R(rb),'c->ca'),'subfe':(f'~{R(ra)}',R(rb),'c->ca'),
       'addze':(R(ra),'0','c->ca'),'subfze':(f'~{R(ra)}','0','c->ca'),'addme':(R(ra),'0xFFFFFFFFu','c->ca'),'subfme':(f'~{R(ra)}','0xFFFFFFFFu','c->ca')}
    if m in C:
        x,y,ci=C[m]; return f'{{uint64_t t=(uint64_t)(uint32_t)({x})+(uint32_t)({y})+{ci};{R(rd)}=(uint32_t)t;c->ca=(uint32_t)(t>>32);}}'+recd
    if m in('mfspr','mtspr','mftb'):
        spr=ra|(rb<<5); reg={8:'c->lr',9:'c->ctr',1:'c->xer'}.get(spr)
        if spr==22: return f'{R(rd)}=os_get_dec();' if m=='mfspr' else f'os_set_dec({R(rd)});'
        if 912<=spr<=919: reg=f'c->gqr[{spr-912}]'
        if m=='mftb': return f'{R(rd)}=rt_mftb(c,{spr});'
        if m=='mfspr': return f'{R(rd)}=xer_get(c);' if spr==1 else (f'{R(rd)}={reg};' if reg else f'{R(rd)}=rt_mfspr(c,{spr});')
        return f'xer_set(c,{R(rd)});' if spr==1 else (f'{reg}={R(rd)};' if reg else f'rt_mtspr(c,{spr},{R(rd)});')
    if m=='mfcr': return f'{R(rd)}=cr_get(c);'
    if m=='mtcrf': return f'cr_set(c,{R(rd)},0x{(w>>12)&0xff:X});'
    if m=='mfmsr': return f'{R(rd)}=c->msr;'
    if m=='mtmsr': return f'c->msr={R(rd)};POLL;'
    if m=='mfsr': return f'{R(rd)}=0;'
    if m in('mtsr','sync','isync','eieio','dcbst','dcbf','dcbi','dcbt','dcbtst','icbi','tlbie','tlbsync'): return ''
    if m in('dcbz','dcbz_l'): return f'memset(MP(({RA0(ra)}+{R(rb)})&~31u),0,32);'
    if m=='sc': return 'rt_sc(c);'
    if m=='rfi': return 'rt_rfi(c);return;'
    if m in('rfi','tw'): return f'rt_unimpl(c,0x{a:08X}u,0x{w:08X}u);'
    CR={'crxor':'^','cror':'|','crand':'&'}
    if m in CR: return f'c->cr[{rd}]=c->cr[{ra}]{CR[m]}c->cr[{rb}];'
    if m=='crnor': return f'c->cr[{rd}]=!(c->cr[{ra}]|c->cr[{rb}]);'
    if m=='creqv': return f'c->cr[{rd}]=!(c->cr[{ra}]^c->cr[{rb}]);'
    if m=='crnand': return f'c->cr[{rd}]=!(c->cr[{ra}]&c->cr[{rb}]);'
    if m=='crandc': return f'c->cr[{rd}]=c->cr[{ra}]&!c->cr[{rb}];'
    if m=='crorc': return f'c->cr[{rd}]=c->cr[{ra}]|!c->cr[{rb}];'
    if m=='mcrf': return ''.join(f'c->cr[{crf*4+i}]=c->cr[{((w>>18)&7)*4+i}];' for i in range(4))
    # ---- FP loads/stores ----
    FL={'lfs':0,'lfsu':1,'lfsx':2,'lfsux':3,'lfd':4,'lfdu':5,'lfdx':6,'lfdux':7,'stfs':8,'stfsu':9,'stfsx':10,'stfsux':11,'stfd':12,'stfdu':13,'stfdx':14,'stfdux':15}
    if m in FL:
        k=FL[m]; upd=k&1; idx=k&2; dbl=k&4; st=k&8
        ea=(f'{R(ra)}+{R(rb)}' if upd else f'{RA0(ra)}+{R(rb)}') if idx else (f'{R(ra)}+{si}' if upd else f'{RA0(ra)}+{si}')
        if st: op=f'stf64(ea,{F(rd)});' if dbl else f'stf32(ea,(float){F(rd)});'
        else: op=f'{F(rd)}=ldf64(ea);' if dbl else f'{F(rd)}={P(rd)}=ldf32(ea);'
        return f'{{uint32_t ea={ea};{op}'+(f'{R(ra)}=ea;' if upd else '')+'}'
    if m=='stfiwx': return f'st32({RA0(ra)}+{R(rb)},(uint32_t)fbits({F(rd)}));'
    if m in('psq_l','psq_lu','psq_st','psq_stu'):
        d12=(w&0xfff)-(0x1000 if w&0x800 else 0); Wb=(w>>15)&1; I=(w>>12)&7; upd=m.endswith('u')
        ea=f'{R(ra)}+{d12}' if upd else f'{RA0(ra)}+{d12}'
        fn='psq_ld' if 'l' in m[4:] else 'psq_st'
        return f'{{uint32_t ea={ea};{fn}(c,{rd},ea,{Wb},{I});'+(f'{R(ra)}=ea;' if upd else '')+'}'
    if m in('psq_lx','psq_lux','psq_stx','psq_stux'):
        Wb=(w>>10)&1; I=(w>>7)&7; upd='u' in m[5:]
        ea=f'{R(ra)}+{R(rb)}' if upd else f'{RA0(ra)}+{R(rb)}'
        fn='psq_ld' if m.startswith('psq_l') else 'psq_st'
        return f'{{uint32_t ea={ea};{fn}(c,{rd},ea,{Wb},{I});'+(f'{R(ra)}=ea;' if upd else '')+'}'
    # ---- FP arithmetic ----
    fa,fb,fc=F(ra),F(rb),F(rc)
    SG=lambda x:f'{{double t=(float)({x});{F(rd)}=t;{P(rd)}=t;}}'
    DB={'fadd':f'{fa}+{fb}','fsub':f'{fa}-{fb}','fmul':f'{fa}*{fc}','fdiv':f'{fa}/{fb}','fmadd':f'{fa}*{fc}+{fb}','fmsub':f'{fa}*{fc}-{fb}',
        'fnmadd':f'-({fa}*{fc}+{fb})','fnmsub':f'-({fa}*{fc}-{fb})'}
    if m in DB: return f'{F(rd)}={DB[m]};'
    if m.endswith('s') and m[:-1] in DB: return SG(DB[m[:-1]])
    if m=='fres': return SG(f'1.0/{fb}')
    if m=='frsqrte': return f'{F(rd)}=1.0/sqrt({fb});'
    if m=='frsp': return SG(fb)
    if m=='fmr': return f'{F(rd)}={fb};'
    if m=='fneg': return f'{F(rd)}=-{fb};'
    if m=='fabs': return f'{F(rd)}=fabs({fb});'
    if m=='fnabs': return f'{F(rd)}=-fabs({fb});'
    if m=='fsel': return f'{F(rd)}=({fa}>=0.0)?{fc}:{fb};'
    if m=='fctiwz': return f'{F(rd)}=fctiw(c,{fb},1);'
    if m=='fctiw': return f'{F(rd)}=fctiw(c,{fb},0);'
    if m in('fcmpu','fcmpo'): return f'fcmp(c,{crf},{fa},{fb});'
    if m=='mffs': return f'{F(rd)}=bitsf(0xFFF8000000000000ull|c->fpscr);'
    if m=='mtfsf': return f'c->fpscr=(uint32_t)fbits({fb});'
    if m in('mtfsb0','mtfsb1','mtfsfi','mcrfs'): return ''
    # ---- paired singles ----
    pa,pb,pc=P(ra),P(rb),P(rc)
    PS=lambda x0,x1:f'{{double t0=(float)({x0}),t1=(float)({x1});{F(rd)}=t0;{P(rd)}=t1;}}'
    PB={'ps_add':'+','ps_sub':'-','ps_div':'/'}
    if m in PB: return PS(f'{fa}{PB[m]}{fb}',f'{pa}{PB[m]}{pb}')
    if m=='ps_mul': return PS(f'{fa}*{fc}',f'{pa}*{pc}')
    if m=='ps_madd': return PS(f'{fa}*{fc}+{fb}',f'{pa}*{pc}+{pb}')
    if m=='ps_msub': return PS(f'{fa}*{fc}-{fb}',f'{pa}*{pc}-{pb}')
    if m=='ps_nmadd': return PS(f'-({fa}*{fc}+{fb})',f'-({pa}*{pc}+{pb})')
    if m=='ps_nmsub': return PS(f'-({fa}*{fc}-{fb})',f'-({pa}*{pc}-{pb})')
    if m=='ps_muls0': return PS(f'{fa}*{fc}',f'{pa}*{fc}')
    if m=='ps_muls1': return PS(f'{fa}*{pc}',f'{pa}*{pc}')
    if m=='ps_madds0': return PS(f'{fa}*{fc}+{fb}',f'{pa}*{fc}+{pb}')
    if m=='ps_madds1': return PS(f'{fa}*{pc}+{fb}',f'{pa}*{pc}+{pb}')
    if m=='ps_sum0': return PS(f'{fa}+{pb}',pc)
    if m=='ps_sum1': return PS(fc,f'{fa}+{pb}')
    if m=='ps_merge00': return f'{{double t0={fa},t1={fb};{F(rd)}=t0;{P(rd)}=t1;}}'
    if m=='ps_merge01': return f'{{double t0={fa},t1={pb};{F(rd)}=t0;{P(rd)}=t1;}}'
    if m=='ps_merge10': return f'{{double t0={pa},t1={fb};{F(rd)}=t0;{P(rd)}=t1;}}'
    if m=='ps_merge11': return f'{{double t0={pa},t1={pb};{F(rd)}=t0;{P(rd)}=t1;}}'
    if m=='ps_mr': return f'{F(rd)}={fb};{P(rd)}={pb};'
    if m=='ps_neg': return f'{F(rd)}=-{fb};{P(rd)}=-{pb};'
    if m=='ps_abs': return f'{F(rd)}=fabs({fb});{P(rd)}=fabs({pb});'
    if m=='ps_nabs': return f'{F(rd)}=-fabs({fb});{P(rd)}=-fabs({pb});'
    if m=='ps_res': return PS(f'1.0/{fb}',f'1.0/{pb}')
    if m=='ps_rsqrte': return PS(f'1.0/sqrt({fb})',f'1.0/sqrt({pb})')
    if m=='ps_sel': return f'{{double t0=({fa}>=0.0)?{fc}:{fb},t1=({pa}>=0.0)?{pc}:{pb};{F(rd)}=t0;{P(rd)}=t1;}}'
    if m in('ps_cmpu0','ps_cmpo0'): return f'fcmp(c,{crf},{fa},{fb});'
    if m in('ps_cmpu1','ps_cmpo1'): return f'fcmp(c,{crf},{pa},{pb});'
    stats['unk']+=1
    return f'rt_unimpl(c,0x{a:08X}u,0x{w:08X}u);return;'
# ---- emit ----
fns=list(S); CH=600; files=[]; HOOK={}
for ci in range(0,len(fns),CH):
    out=['#include "ppc.h"']
    for s in fns[ci:ci+CH]:
        if s in HLE and HLE[s][1]!='hook':
            nm,act=HLE[s]
            if act=='hook': HOOK[s]=nm
            act={'nop':'','ret0':'c->r[3]=0;','ret1':'c->r[3]=1;'}.get(act)
            if act is None: out.append(f'void hle_{nm}(Ctx*c);'); act=f'hle_{nm}(c);'
            out.append(f'void f_{s:08X}(Ctx*c){{{act}}}'); continue
        R_=REACH[s]; order=sorted(R_); labels={s}
        for a in order:
            w=W[a]; op=w>>26
            if (op==18 or op==16) and not w&1:
                t=btarget(a,w)
                if t in R_: labels.add(t)
            for t in JT.get(a,[]):
                if t in R_: labels.add(t)
            if a+4 in R_: labels.add(a+4)
        body=[f'goto L_{s:08X};'] if order[0]!=s else []
        for i,a in enumerate(order):
            if a in labels and not (i==0): body.append(f'L_{a:08X}:')
            elif i==0: body.append(f'L_{a:08X}:')
            body.append(ins(a,W[a],R_,labels))
            nx=order[i+1] if i+1<len(order) else None
            if nx!=a+4:
                if a+4 in R_: body.append(f'goto L_{a+4:08X};')
                else: body.append(f'rt_fallthrough(c,0x{a+4:08X}u);return;')
        out.append(f'void f_{s:08X}(Ctx*c){{g_lastfn=0x{s:08X}u;\n'+'\n'.join(body)+'\n}')
    fn=f'rc_{ci//CH:03d}.c'; files.append(fn)
    open(os.path.join(OUT,fn),'w').write('\n'.join(out))
with open(os.path.join(OUT,'funcs.h'),'w') as f:
    f.write('#pragma once\n'+''.join(f'void f_{s:08X}(Ctx*c);\n' for s in S))
with open(os.path.join(OUT,'table.c'),'w') as f:
    f.write('#include "ppc.h"\nconst FnEntry g_fn_table[]={\n'+''.join(f'{{0x{s:08X}u,f_{s:08X}}},\n' for s in S)+f'}};\nconst unsigned g_fn_count={len(S)};\n')
print('functions',len(S),'jumptables',len(JT),'files',len(files),stats)
open(os.path.join(OUT,'..','funcs.txt'),'w').write('\n'.join('%08X'%s for s in S))
