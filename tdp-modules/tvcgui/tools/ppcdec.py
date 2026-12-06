"""Minimal Gekko/Broadway mnemonic classifier (for stats + recompiler dispatch)."""
OP={7:'mulli',8:'subfic',10:'cmpli',11:'cmpi',12:'addic',13:'addic.',14:'addi',15:'addis',16:'bc',17:'sc',18:'b',20:'rlwimi',21:'rlwinm',23:'rlwnm',24:'ori',25:'oris',26:'xori',27:'xoris',28:'andi.',29:'andis.',32:'lwz',33:'lwzu',34:'lbz',35:'lbzu',36:'stw',37:'stwu',38:'stb',39:'stbu',40:'lhz',41:'lhzu',42:'lha',43:'lhau',44:'sth',45:'sthu',46:'lmw',47:'stmw',48:'lfs',49:'lfsu',50:'lfd',51:'lfdu',52:'stfs',53:'stfsu',54:'stfd',55:'stfdu',56:'psq_l',57:'psq_lu',60:'psq_st',61:'psq_stu'}
X31={0:'cmp',4:'tw',8:'subfc',10:'addc',11:'mulhwu',19:'mfcr',20:'lwarx',23:'lwzx',24:'slw',26:'cntlzw',28:'and',32:'cmpl',40:'subf',54:'dcbst',55:'lwzux',60:'andc',75:'mulhw',83:'mfmsr',86:'dcbf',87:'lbzx',104:'neg',119:'lbzux',124:'nor',136:'subfe',138:'adde',144:'mtcrf',146:'mtmsr',150:'stwcx.',151:'stwx',183:'stwux',200:'subfze',202:'addze',215:'stbx',232:'subfme',234:'addme',235:'mullw',246:'dcbtst',247:'stbux',266:'add',278:'dcbt',279:'lhzx',284:'eqv',311:'lhzux',316:'xor',339:'mfspr',343:'lhax',371:'mftb',375:'lhaux',407:'sthx',412:'orc',439:'sthux',444:'or',459:'divwu',467:'mtspr',470:'dcbi',476:'nand',491:'divw',534:'lwbrx',535:'lfsx',536:'srw',567:'lfsux',598:'sync',599:'lfdx',631:'lfdux',662:'stwbrx',663:'stfsx',695:'stfsux',727:'stfdx',759:'stfdux',790:'lhbrx',792:'sraw',824:'srawi',854:'eieio',918:'sthbrx',922:'extsh',954:'extsb',982:'icbi',983:'stfiwx',1014:'dcbz',597:'lswi',725:'stswi',533:'lswx',661:'stswx',595:'mfsr',210:'mtsr',306:'tlbie',566:'tlbsync'}
X19={0:'mcrf',16:'bclr',33:'crnor',50:'rfi',129:'crandc',150:'isync',193:'crxor',225:'crnand',257:'crand',289:'creqv',417:'crorc',449:'cror',528:'bcctr'}
A59={18:'fdivs',20:'fsubs',21:'fadds',24:'fres',25:'fmuls',28:'fmsubs',29:'fmadds',30:'fnmsubs',31:'fnmadds'}
X63={0:'fcmpu',12:'frsp',14:'fctiw',15:'fctiwz',32:'fcmpo',38:'mtfsb1',40:'fneg',64:'mcrfs',70:'mtfsb0',72:'fmr',134:'mtfsfi',136:'fnabs',264:'fabs',583:'mffs',711:'mtfsf'}
A63={18:'fdiv',20:'fsub',21:'fadd',23:'fsel',25:'fmul',26:'frsqrte',28:'fmsub',29:'fmadd',30:'fnmsub',31:'fnmadd'}
X4={0:'ps_cmpu0',32:'ps_cmpo0',40:'ps_neg',64:'ps_cmpu1',72:'ps_mr',96:'ps_cmpo1',136:'ps_nabs',264:'ps_abs',528:'ps_merge00',560:'ps_merge01',592:'ps_merge10',624:'ps_merge11',1014:'dcbz_l'}
A4={10:'ps_sum0',11:'ps_sum1',12:'ps_muls0',13:'ps_muls1',14:'ps_madds0',15:'ps_madds1',18:'ps_div',20:'ps_sub',21:'ps_add',23:'ps_sel',24:'ps_res',25:'ps_mul',26:'ps_rsqrte',28:'ps_msub',29:'ps_madd',30:'ps_nmsub',31:'ps_nmadd'}
def mnem(w):
    op=w>>26
    if op==31: return X31.get((w>>1)&0x3ff,'?31')
    if op==19: return X19.get((w>>1)&0x3ff,'?19')
    if op==59: return A59.get((w>>1)&0x1f,'?59')
    if op==63:
        x=(w>>1)&0x3ff
        return X63[x] if x in X63 else A63.get(x&0x1f,'?63')
    if op==4:
        x=(w>>1)&0x3ff
        if x in X4: return X4[x]
        if (x&0x3f)==6: return 'psq_lx' if not x&0x40 else 'psq_lux'
        if (x&0x3f)==7: return 'psq_stx' if not x&0x40 else 'psq_stux'
        return A4.get(x&0x1f,'?4')
    return OP.get(op,'?%d'%op)
