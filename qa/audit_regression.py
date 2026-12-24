"""Audit every test file in a fresh process and disposable checkout copy.
Run at repository root (or anywhere): python qa/audit_regression.py
Nonzero exit means an unresolved failure, collection error, skip, timeout or no tests.
No production modifications, no commits, no auto-fixes.
"""
from __future__ import annotations
import argparse, concurrent.futures, csv, fnmatch, json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import xml.etree.ElementTree as ET
ROOT = Path(__file__).resolve().parents[1]

def inventory(root):
    # Include recovered untracked tests and tracked assets. Ignore caches, venvs and build outputs.
    data = subprocess.check_output(['git','ls-files','-z','--cached','--others','--exclude-standard'], cwd=root)
    paths = sorted(set(os.fsdecode(x) for x in data.split(b'\0') if x))
    return [p for p in paths if not any(x in {'.git','.venv','venv','__pycache__','.pytest_cache','build','dist','qa-results'} for x in Path(p).parts) and not p.endswith('.pyc')]

def copy_snapshot(source, target, paths):
    missing=[]
    for rel in paths:
        p=source/rel; q=target/rel
        if not p.is_file(): missing.append(rel); continue
        q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,q)
    return missing

def parse_xml(xml):
    counts=dict(passed=0,failed=0,errors=0,skipped=0); details=[]
    if not xml.exists(): return counts,details
    for case in ET.parse(xml).iter('testcase'):
        outcome='passed'
        for tag, key in [('error','errors'),('failure','failed'),('skipped','skipped')]:
            child=case.find(tag)
            if child is not None:
                outcome=key; details.append({'test':case.get('classname','')+'::'+case.get('name',''),'outcome':key,'reason':child.get('message','')});break
        counts[outcome]+=1
    return counts,details

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',choices=['all','current','historical'],default='all')
    p.add_argument('--only',action='append',default=[],help='Filter test file names with a glob; repeat to select multiple')
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--timeout',type=int,default=90,help='Seconds per test module')
    p.add_argument('--dol',type=Path,help='Optional original main.dol; copied into temporary workspace')
    p.add_argument('--output',type=Path,default=ROOT/'qa-results')
    args=p.parse_args(); started=time.monotonic()
    if args.workers<1 or args.timeout<1:p.error('workers and timeout must be positive')
    out=args.output.resolve()/time.strftime('%Y%m%d-%H%M%S');out.mkdir(parents=True,exist_ok=False)
    paths=inventory(ROOT)
    modules=[x for x in paths if Path(x).name.startswith('test_') and x.endswith('.py') and (x.startswith('tdp-modules/tests/') or x.startswith('tdp-modules/tvcgui/tests/') or Path(x).parent.as_posix()=='tdp-modules')]
    if args.suite=='current':modules=[x for x in modules if not x.startswith('tdp-modules/tests/')]
    if args.suite=='historical':modules=[x for x in modules if x.startswith('tdp-modules/tests/')]
    if args.only: modules=[x for x in modules if any(fnmatch.fnmatch(Path(x).name,g) or fnmatch.fnmatch(x,g) for g in args.only)]
    if not modules:raise SystemExit('No test modules matched; refusing a green result')
    with tempfile.TemporaryDirectory(prefix='continuo-audit-') as t:
        base=Path(t)/'snapshot';base.mkdir();missing=copy_snapshot(ROOT,base,paths)
        # The runner files might be ignored/untracked; always copy our guard explicitly.
        shutil.copytree(ROOT/'qa'/'offline_guard',base/'qa'/'offline_guard',dirs_exist_ok=True)
        shutil.copy2(ROOT/'qa'/'audit_worker.py',base/'qa'/'audit_worker.py')
        if args.dol: shutil.copy2(args.dol.resolve(),base/'qa'/'main.dol')
        def run(rel):
            key=rel.replace('/','__').removesuffix('.py'); log=out/(key+'.log'); xml=out/(key+'.xml'); begin=time.monotonic()
            with tempfile.TemporaryDirectory(prefix='case-',dir=t) as td:
                work=Path(td)/'repo';shutil.copytree(base,work)
                home=Path(td)/'home';home.mkdir();temp=Path(td)/'temp';temp.mkdir();cwd=work/'tdp-modules'
                env=os.environ.copy();env.update(HOME=str(home),USERPROFILE=str(home),APPDATA=str(home),LOCALAPPDATA=str(home),TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp),SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy',PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=os.pathsep.join([str(work/'qa'/'offline_guard'),str(cwd),str(work)]))
                if args.dol:env['ATLAS_DOL']=env['TVC_TEST_DOL']=str(work/'qa'/'main.dol')
                else:
                    for k in ('ATLAS_DOL','TVC_TEST_DOL'):env.pop(k,None)
                cmd=[sys.executable,str(work/'qa'/'audit_worker.py'),str(Path(rel).relative_to('tdp-modules')),'-q','-ra','--tb=short','-p','no:cacheprovider','--junitxml='+str(xml)]
                try:
                    with log.open('w',encoding='utf-8') as f: rc=subprocess.run(cmd,cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=args.timeout).returncode
                    timed=False
                except subprocess.TimeoutExpired:rc=124;timed=True
                try:counts,details=parse_xml(xml)
                except (ET.ParseError,OSError):counts=dict(passed=0,failed=0,errors=0,skipped=0);details=[]
                status='TIMEOUT' if timed else 'ERROR' if counts['errors'] or (rc and not counts['failed']) else 'FAIL' if rc or counts['failed'] else 'SKIP' if counts['skipped'] else 'PASS' if counts['passed'] else 'EMPTY'
                return dict(module=rel,status=status,exit_code=rc,**counts,seconds=round(time.monotonic()-begin,2),log=log.name,details=details)
        rows=[]
        print(f'Auditing {len(modules)} modules, {args.workers} workers. Close Dolphin before running.',flush=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures={pool.submit(run,x):x for x in modules}
            for i,future in enumerate(concurrent.futures.as_completed(futures),1):
                try:row=future.result()
                except Exception as ex:row=dict(module=futures[future],status='ERROR',exit_code=-1,passed=0,failed=0,errors=0,skipped=0,seconds=0,log='',details=[{'reason':repr(ex)}])
                rows.append(row);print(f'[{i}/{len(modules)}] {row["status"]:7} P={row["passed"]} F={row["failed"]} E={row["errors"]} S={row["skipped"]} {row["module"]}',flush=True)
    rows.sort(key=lambda x:x['module']);totals={k:sum(x[k] for x in rows) for k in ('passed','failed','errors','skipped')}; status_counts={k:sum(x['status']==k for x in rows) for k in ('PASS','FAIL','ERROR','SKIP','TIMEOUT','EMPTY')}
    report=dict(suite=args.suite,python=sys.version,platform=sys.platform,seconds=round(time.monotonic()-started,2),module_count=len(rows),totals=totals,module_status=status_counts,missing_snapshot_files=missing,modules=rows,release_approved=False)
    (out/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    with (out/'summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=['module','status','exit_code','passed','failed','errors','skipped','seconds','log'],extrasaction='ignore');w.writeheader();w.writerows(rows)
    archive=shutil.make_archive(str(out),'zip',out)
    print('Totals:',totals,'Modules:',status_counts,'Missing files:',len(missing));print('Upload:',archive)
    return int(bool(missing or any(x['status']!='PASS' for x in rows)))
if __name__=='__main__':raise SystemExit(main())
