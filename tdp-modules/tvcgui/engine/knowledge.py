"""Lazy, read-only Atlas export. No Dolphin dependency or persistent database."""
import base64
import json
import math
import re
import zlib
from functools import lru_cache
from pathlib import Path
from collections import defaultdict

# Exact known GUI names; unlisted/ambiguous aliases require manual asset selection.
_NAMES = {'ken the eagle':'gac','casshan':'cas','tekkaman':'tek','polimar':'pol',
 'yatterman-1':'yat','doronjo':'dro','ippatsuman':'ipa','jun the swan':'jun',
 'karas':'krs','gold lightan':'gld','ryu':'ryu','chun-li':'chu','batsu':'bat',
 'morrigan':'mor','alex':'alx','viewtiful joe':'vjo','volnutt':'roc','roll':'rol',
 'saki':'sak','ptx-40a':'ptx','tekkaman blade':'tkb','joe the condor':'joe',
 'yatterman-2':'ya2','zero':'zer','frank west':'fra'}
_IDS = dict(zip((1,2,3,4,5,6,7,8,10,11,12,13,14,15,16,17,18,19,20,22,26,27,28,29,30),_NAMES.values()))
OPS = {0x3500:'Reset',0x3501:'Timing / current clock',0x3503:'Timing / nested clock',0x3504:'Sphere constructor',0x350D:'Line constructor',0x350E:'Line constructor'}

def asset_for_name(name):
    code=_NAMES.get(str(name or '').strip().lower())
    return f'chr/{code}/0000.seq' if code else ''

def asset_for_id(cid):
    code=_IDS.get(cid)
    return f'chr/{code}/0000.seq' if code else ''

def parse_action(text):
    s=str(text).strip()
    if not re.fullmatch(r'(?:0[xX][0-9a-fA-F]+|[0-9]+)',s): raise ValueError('Enter a decimal ID or 0x-prefixed hex ID')
    n=int(s,16 if s.lower().startswith('0x') else 10)
    if not 0<=n<=0xffff: raise ValueError('Action ID out of range')
    return n

class Knowledge:
    def __init__(self,doc):
        from .fields import DOL_SHA1
        if doc.get('schema')!=1 or doc.get('dol_sha1')!=DOL_SHA1:raise ValueError('Atlas knowledge schema/build mismatch')
        self.doc=doc; self.assets=doc['assets']; self.index=defaultdict(dict)
        for asset,data in self.assets.items():
            for action,pc,threshold,assignment,value,scenario in data['markers']:
                key=(pc,threshold,assignment,value)
                self.index[asset].setdefault(action,{}).setdefault(key,set()).add(scenario)
    def markers(self,asset,action):
        return [(*k,tuple(sorted(v))) for k,v in sorted(self.index.get(asset,{}).get(action,{}).items(),key=lambda i:(i[0][1],i[0][0],i[0][2]))]
    def direct(self,asset):return sorted(self.assets.get(asset,{}).get('direct',[]),key=lambda r:r[0])
    def partner(self,asset,action):return [r for r in self.assets.get(asset,{}).get('partner',[]) if r[1]==action]

@lru_cache(maxsize=1)
def get_knowledge():
    from .knowledge_data import PAYLOAD
    return Knowledge(json.loads(zlib.decompress(base64.b85decode(PAYLOAD))))

class CaptureView:
    """Import exported observations only; no calls to runtime capture or memory."""
    def __init__(self,doc):
        from .fields import DOL_SHA1
        if not isinstance(doc,dict) or doc.get('expected_dol_sha1')!=DOL_SHA1:raise ValueError('Capture build label mismatch')
        self.samples=defaultdict(list);self.summaries=defaultdict(list)
        for key,index in [('samples',self.samples),('attack_summaries',self.summaries)]:
            rows=doc.get(key,[])
            if not isinstance(rows,list) or len(rows)>20000:raise ValueError('Invalid capture row count')
            for r in rows:
                if not isinstance(r,dict):raise ValueError('Invalid capture row')
                cid,aid=r.get('character_id'),r.get('action_raw')
                if type(cid) is not int or type(aid) is not int:continue
                a=asset_for_id(cid)
                if not a:continue
                index[(a,aid)].append(r)
        self.gaps=doc.get('gaps','unknown');self.dropped=doc.get('summary_dropped','not recorded')
    @classmethod
    def load(cls,path):
        with open(path,'rb') as f:
            b=f.read(16*1024*1024+1)
        if len(b)>16*1024*1024:raise ValueError('Capture exceeds 16 MiB import limit')
        return cls(json.loads(b))
    def rows(self,asset,action):return self.samples.get((asset,action),[]),self.summaries.get((asset,action),[])

def number(v):
    try:
        return v if type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e12 else None
    except OverflowError:
        return None
