"""Offline cumulative index. Direct branches and raw matches are not semantic proof."""
import argparse, sqlite3, hashlib, pathlib, collections, json
import atlas, atlas_scripts as scripts
from engine_research import decode

def build(dol, fpk, output):
    d=atlas.get_dol(dol); atlas.save_index(dol,output)
    with sqlite3.connect(output) as c:
        c.executescript('''DROP TABLE IF EXISTS native_edges; CREATE TABLE native_edges(source INTEGER PRIMARY KEY,target INTEGER,kind TEXT); CREATE INDEX native_target ON native_edges(target); DROP TABLE IF EXISTS script_assets; CREATE TABLE script_assets(archive TEXT,name TEXT,size INTEGER,sha256 TEXT,entry INTEGER); DROP TABLE IF EXISTS scan_errors; CREATE TABLE scan_errors(archive TEXT,error TEXT); DROP TABLE IF EXISTS research_anchors; CREATE TABLE research_anchors(address INTEGER PRIMARY KEY,description TEXT,word INTEGER);''')
        c.executemany('INSERT INTO native_edges VALUES(?,?,?)',((a,x[7],x[8]) for a,w in d.text_words() if (x:=decode(a,w))[7] is not None and d.is_code(x[7])))
        for archive,raw in scripts.archives(fpk):
            try:
                for name,data in scripts.entries(raw):
                    c.execute('INSERT INTO script_assets VALUES(?,?,?,?,?)',(archive,name,len(data),hashlib.sha256(data).hexdigest(),scripts.header_entry(data)))
            except (ValueError, __import__('struct').error) as e:c.execute('INSERT INTO scan_errors VALUES(?,?)',(archive,str(e)))
        anchors={0x80179c20:'PTX crash investigation: preceding load (runtime context unverified)',0x80179c24:'Reported crash PC; equipment ownership unverified',0x80178f9c:'Shared VM scheduler',0x800eab14:'Battle script base resolver'}
        c.executemany('INSERT INTO research_anchors VALUES(?,?,?)',((a,n,d.u32(a)) for a,n in anchors.items()))
        c.execute('CREATE VIEW IF NOT EXISTS opcode_direct_incoming AS SELECT o.context,o.grp,o.sub,o.handler,e.source,e.kind FROM opcodes o JOIN native_edges e ON e.target=o.handler')
        stats={t:c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('groups','opcodes','native_edges','script_assets','scan_errors','opcode_direct_incoming')}
        stats['unique_named_scripts']=c.execute('SELECT count(*) FROM (SELECT DISTINCT name,sha256 FROM script_assets)').fetchone()[0]
        stats['ptx_words']={hex(a):hex(d.u32(a)) for a in (0x80179c20,0x80179c24)}
        print(json.dumps(stats,indent=2));return stats
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('dol');p.add_argument('fpk');p.add_argument('output');a=p.parse_args();build(a.dol,a.fpk,a.output)
