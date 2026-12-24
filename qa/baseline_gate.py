"""Compare an isolated Continuo audit with the user-accepted Windows baseline.
This is a regression gate, not a full release certification. Never rewrites baseline.
"""
from __future__ import annotations
import argparse, collections, json, pathlib, subprocess, sys, tempfile, zipfile
import xml.etree.ElementTree as ET
ROOT = pathlib.Path(__file__).resolve().parents[1]
BASELINE = pathlib.Path(__file__).with_name('windows_baseline_v1.json')
OUTCOMES = ('passed','failed','errors','skipped')

def load_report(path):
    with zipfile.ZipFile(path) as z:
        report = json.loads(z.read('summary.json'))
        modules = {}
        for m in report['modules']:
            name = m['module']
            if name in modules: raise ValueError('duplicate module: '+name)
            cases = {}
            log = m['log']
            xml = log.removesuffix('.log')+'.xml'
            if xml in z.namelist() and log:
                for t in ET.fromstring(z.read(xml)).iter('testcase'):
                    ident = t.get('classname','')+'::'+t.get('name','')
                    if ident in cases: raise ValueError('duplicate case: '+name+' '+ident)
                    outcome, reason = 'passed', ''
                    for tag, status in [('failure','failed'),('error','errors'),('skipped','skipped')]:
                        el = t.find(tag)
                        if el is not None:
                            outcome, reason = status, el.get('message','')
                            break
                    cases[ident] = {'outcome':outcome, **({'reason':reason} if reason else {})}
            counts = collections.Counter(c['outcome'] for c in cases.values())
            if any(counts[k] != m[k] for k in OUTCOMES):
                raise ValueError('XML/report counts disagree: '+name)
            if m['status'] == 'PASS' and (not cases or m['exit_code'] != 0 or any(counts[k] for k in OUTCOMES[1:])):
                raise ValueError('invalid passing module: '+name)
            modules[name] = {'status':m['status'],'exit_code':m['exit_code'],'cases':cases}
        if len(modules) != report['module_count']: raise ValueError('module count mismatch')
        totals = collections.Counter(c['outcome'] for m in modules.values() for c in m['cases'].values())
        if any(totals[k] != report['totals'][k] for k in OUTCOMES): raise ValueError('total mismatch')
        return {'platform':report['platform'],'python':report['python'],'suite':report['suite'], 'missing_snapshot_files':report['missing_snapshot_files'],'modules':modules}

def compare(base, current, quick=False):
    regressions, known, improvements, review = [], [], [], []
    bm, cm = base['modules'], current['modules']
    expected = {k:v for k,v in bm.items() if not quick or k in base['quick_modules']}
    def add(to, module, test, msg): to.append({'module':module,'test':test,'message':msg})
    if current['platform'] != base['platform']:
        add(regressions,'<audit>','','Different platform: '+current['platform'])
    if current['missing_snapshot_files']:
        add(regressions,'<audit>','','Missing snapshot files: '+str(current['missing_snapshot_files']))
    for mod, old in expected.items():
        if mod not in cm:
            add(regressions,mod,'','Baseline module missing from report'); continue
        new = cm[mod]; oc,nc = old['cases'],new['cases']
        if old['exit_code']==0 and new['exit_code']!=0:
            add(regressions,mod,'','Previously clean process now exits '+str(new['exit_code']))
        # A timed-out or crashed process cannot certify previously passing tests.
        if new['status'] in ('TIMEOUT','EMPTY') or (new['status']=='ERROR' and not nc):
            if new['status']==old['status'] and new['exit_code']==old['exit_code'] and not oc and not nc:
                add(known,mod,'',new['status']+' already observed; no coverage claimed')
            else: add(regressions,mod,'','Incomplete module: '+new['status'])
        elif old['status'] in ('TIMEOUT','EMPTY') and nc:
            add(improvements,mod,'','Previously incomplete module now has results')
        if new['exit_code'] not in (0,1,2,124) or (new['exit_code']==2 and new['status']!='ERROR'):
            add(regressions,mod,'','Unexpected audit exit: '+str(new['exit_code']))
        for ident, prior in oc.items():
            actual = nc.get(ident); prev = prior['outcome']
            if actual is None:
                if prev=='passed': add(regressions,mod,ident,'Previously passing test missing')
                else: add(review,mod,ident,'Previously nonpassing test missing; verify removal or collection recovery')
                continue
            now = actual['outcome']
            if prev=='passed' and now!='passed': add(regressions,mod,ident,'Previously passed, now '+now)
            elif prev!='passed' and now=='passed': add(improvements,mod,ident,'Previously '+prev+', now passed; review before ratcheting')
            elif prev!='passed' and prev!=now: add(regressions,mod,ident,'Outcome changed: '+prev+' -> '+now)
            elif now!='passed':
                add(known,mod,ident,now+' already observed')
                if prior.get('reason','').splitlines()[:1] != actual.get('reason','')[:240].splitlines()[:1]:
                    add(review,mod,ident,'Diagnostic text changed; inspect full audit (paths/line numbers may differ)')
        for ident, actual in nc.items():
            if ident not in oc and actual['outcome']!='passed': add(regressions,mod,ident,'New nonpassing test: '+actual['outcome'])
    for mod,new in cm.items():
        if mod in expected: continue
        if mod in bm: # quick audit must not accidentally treat a known module as new
            add(regressions,mod,'','Unexpected module in quick report'); continue
        if new['status'] in ('TIMEOUT','EMPTY') or (new['status']=='ERROR' and not new['cases']) or new['exit_code'] not in (0,1,2):
            add(regressions,mod,'','New incomplete module: '+new['status'])
        for ident,c in new['cases'].items():
            if c['outcome']!='passed': add(regressions,mod,ident,'New nonpassing test: '+c['outcome'])
    return dict(regressions=regressions,known=known,improvements=improvements,review=review,baseline_passed=sum(c['outcome']=='passed' for m in expected.values() for c in m['cases'].values()),current_passed=sum(c['outcome']=='passed' for m in cm.values() for c in m['cases'].values()),regression_gate_passed=not regressions,release_approved=False)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=pathlib.Path);p.add_argument('--quick',action='store_true');p.add_argument('--workers',type=int,default=4);p.add_argument('--timeout',type=int,default=90);p.add_argument('--baseline',type=pathlib.Path,default=BASELINE);args=p.parse_args()
    base=json.loads(args.baseline.read_text(encoding='utf-8'))
    if args.report: report=args.report.resolve()
    else:
        output=ROOT/'qa-results';output.mkdir(exist_ok=True)
        run_dir=pathlib.Path(tempfile.mkdtemp(prefix='gate-',dir=output))
        cmd=[sys.executable,str(ROOT/'qa/audit_regression.py'),'--workers',str(args.workers),'--timeout',str(args.timeout),'--output',str(run_dir)]
        if args.quick:
            for m in base['quick_modules']:cmd.extend(['--only',m])
        rc=subprocess.run(cmd,cwd=ROOT).returncode
        reports=list(run_dir.glob('*.zip'))
        if rc not in (0,1) or len(reports)!=1: raise SystemExit('Audit did not produce exactly one complete report; regression gate failed.')
        report=reports[0]
    current=load_report(report); result=compare(base,current,args.quick)
    target=report.with_suffix('.gate.json');target.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('\nREGRESSION GATE:', 'PASS (known issues remain advisory)' if result['regression_gate_passed'] else 'FAIL')
    print('Baseline passing tests:',result['baseline_passed'],'Current passing tests:',result['current_passed'])
    for k in ('regressions','known','improvements','review'):print(k+':',len(result[k]))
    for x in result['regressions']:print('REGRESSION:',x['module'],x['test'],x['message'])
    print('Detailed comparison:',target);print('Full release certification: NOT PROVIDED')
    return int(not result['regression_gate_passed'])
if __name__=='__main__':raise SystemExit(main())
