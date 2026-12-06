"""Static mappings from original STKE08 PPC. No live writes."""
import struct
CONTROL = {
  0x0002: (0x80163D7C, 'Stop current dispatch', '80163D7C sets returned next pointer to zero; exact scheduler consequence not yet established.'),
  0x0003: (0x80163D84, 'Save next PC and yield', '80163D84–80163D90 saves PC+4 at context+0 and returns zero.'),
  0x0005: (0x80163DB8, 'Save next PC and wait value', '80163DB8–80163DCC saves PC+8 at context+0, stores inline word at +0x74, returns zero; wait units not established.'),
  0x0007: (0x80163EFC, 'Clear repeat bookkeeping', '80163EFC–80163F0C clears context+0x64 and +0x68 and advances PC by 4.'),
  0x000C: (0x80163FD0, 'Relative jump', '80163FD0–80163FE4 calls 80164268 on PC+4, clears context+0x64. Helper adds aligned offset to operand address.'),
  0x000D: (0x80163FE8, 'Jump if result == 0', '80163FE8–80164010 reads signed result at context+0x6C; zero jumps, nonzero advances 8 bytes.'),
  0x000E: (0x80164014, 'Jump if result != 0', '80164014–8016403C reads result at context+0x6C; nonzero jumps, zero advances 8 bytes.'),
  0x000F: (0x80164040, 'Jump if result > 0', '80164040–80164068 signed comparison; bLE skips the jump.'),
  0x0010: (0x8016406C, 'Jump if result >= 0', '8016406C–80164094 signed comparison; bLT skips the jump.'),
  0x0011: (0x80164098, 'Jump if result < 0', '80164098–801640C0 signed comparison; bGE skips the jump.'),
  0x0012: (0x801640C4, 'Jump if result <= 0', '801640C4–801640EC signed comparison; bGT skips the jump.'),
  0x0013: (0x801640F0, 'Jump if result < 0 (alternate)', '801640F0–80164118 same signed branch test as 0011 in shared context.'),
  0x0014: (0x8016411C, 'Jump if result >= 0 (alternate)', '8016411C–80164144 same signed branch test as 0010 in shared context.'),
  0x0015: (0x80164148, 'Decrement counter and branch', '80164148–80164184 branches if context+0x5C < 0, otherwise decrements and branches unless result zero. Exact counter role unverified.'),
  0x0016: (0x80164188, 'Indexed relative switch', '80164188–801641DC resolves index, reads count, branches using selected relative entry if 0<=index<count and entry != 0; otherwise skips table.'),
  0x0018: (0x80164220, 'Jump through resolved operand', '80164220–8016423C uses resolved operand value as next PC, clears context+0x64.'),
  0x0028: (0x8016424C, 'Advance one word', '8016424C advances PC by 4; no other observed case-specific write.'),
  0x0404: (0x80164A6C, 'Bitwise complement assignment', '80164A88–80164A94 loads source, NORs with itself, writes destination and context+0x6C.'),
  0x0405: (0x80164A9C, 'Integer negation assignment', '80164AB8–80164AC4 loads source, negates, writes destination and context+0x6C.'),
  0x0409: (0x80164B70, '16-bit assignment', '80164B8C–80164B98 stores low halfword of source and sign-extends into context+0x6C.'),
  0x040A: (0x80164BA0, 'Jump if operand == 0', '80164BB0–80164BD4 reads operand, conditionally calls relative target helper, clears +0x64 on taken branch.'),
  0x040B: (0x80164BD8, 'Jump if operand != 0', '80164BE8–80164C08 reads operand, conditionally calls relative target helper, clears +0x64 on taken branch.'),
}

def relative_target(operand_address, word):
    # PPC adds 3 then masks low 2 bits, with 32-bit wrapping.
    return (operand_address + ((word+3)&0xfffffffc))&0xffffffff

def switch_targets(count_address, words):
    count=words[0]
    if not 0<=count<=len(words)-1: raise ValueError('Truncated switch')
    end=count_address+4+count*4
    return [relative_target(count_address+4+i*4, v) if v else end for i,v in enumerate(words[1:count+1])],end

FIELDS=[('0x00','Saved/next script PC','80163D84–80163D88; 80163E78–80163E7C'),('0x5C','Signed countdown used by branch 0015','80164148–80164180'),('0x64','Repeat-block start pointer / bookkeeping','80163DD0; 80163E78; 80163EFC'),('0x68','Repeat-block remaining count','80163E00; 80163E68–80163E70'),('0x6C','Integer result / branch predicate','80164A34; 80163FE8'),('0x70','Second result location (table read)','80176AE0–80176B64'),('0x74','Saved wait/continuation parameter','80163DC4–80163DC8; 80163E88')]

def evidence_words(manifest):
    out={}
    for region in manifest['regions']:
        b=bytes.fromhex(region['hex'])
        for i in range(0,len(b)-3,4):out[region['start']+i]=struct.unpack_from('>I',b,i)[0]
    return out

def flow_edges(manifest):
    w=evidence_words(manifest);out=[]
    def branch(pc,label):
        out.append((pc,relative_target(pc+4,w[pc+4]),label,f'{w[pc]:08X} {w[pc+4]:08X}'))
    branch(0x9db4,'Sentinel -1 (result zero)')
    targets,end=switch_targets(0x9dc0,[w[a] for a in range(0x9dc0,0x9dec,4)])
    names={5:'Palm',6:'Headbutt',7:'Sumo Slam',8:'Approach',9:'Stay by Yatter-2'}
    for i,t in enumerate(targets):out.append((0x9dbc,t,f'Case {i}: {names.get(i,"unobserved")}',f'entry {w[0x9dc4+i*4]:08X}'))
    out.append((0x9dbc,end,'Default / invalid index','00160008'))
    for pc,label in [(0xa028,'Palm: step++ then loop'),(0xa144,'Headbutt: step++ then loop'),(0xa224,'Sumo Slam: step++ then loop')]:branch(pc,label)
    for pc in [0xa000,0xa054,0xa1b4]:branch(pc,'Custom timing branch (parameter != -1)')
    return out
