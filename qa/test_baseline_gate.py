import copy, json, unittest
from pathlib import Path
from baseline_gate import compare, BASELINE

class GateTests(unittest.TestCase):
    def setUp(self):
        self.base=json.loads(BASELINE.read_text(encoding='utf-8'));self.current=copy.deepcopy(self.base)
        self.mod=next(n for n,m in self.base['modules'].items() if m['status']=='PASS');self.case=next(iter(self.base['modules'][self.mod]['cases']))
    def run_gate(self):return compare(self.base,self.current)
    def test_same(self):self.assertTrue(self.run_gate()['regression_gate_passed'])
    def test_pass_to_failure(self):
        self.current['modules'][self.mod]['cases'][self.case]['outcome']='failed';self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_pass_to_skip(self):
        self.current['modules'][self.mod]['cases'][self.case]['outcome']='skipped';self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_missing_pass(self):
        del self.current['modules'][self.mod]['cases'][self.case];self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_missing_module(self):
        del self.current['modules'][self.mod];self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_new_failure(self):
        self.current['modules'][self.mod]['cases']['new::test']={'outcome':'failed'};self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_new_pass(self):
        self.current['modules'][self.mod]['cases']['new::test']={'outcome':'passed'};self.assertTrue(self.run_gate()['regression_gate_passed'])
    def test_existing_failure_fixed(self):
        m=next(m for m in self.current['modules'].values() if m['status']=='FAIL');c=next(c for c in m['cases'].values() if c['outcome']=='failed');c['outcome']='passed';r=self.run_gate();self.assertTrue(r['regression_gate_passed']);self.assertTrue(r['improvements'])
    def test_new_timeout(self):
        self.current['modules'][self.mod]['status']='TIMEOUT';self.current['modules'][self.mod]['exit_code']=124;self.current['modules'][self.mod]['cases']={};self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_partial_report(self):
        self.current['modules']={self.mod:self.current['modules'][self.mod]};self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_snapshot_missing(self):
        self.current['missing_snapshot_files']=['main.py'];self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_wrong_platform(self):
        self.current['platform']='linux';self.assertFalse(self.run_gate()['regression_gate_passed'])
    def test_quick(self):
        self.current['modules']={k:v for k,v in self.current['modules'].items() if k in self.base['quick_modules']};self.assertTrue(compare(self.base,self.current,True)['regression_gate_passed'])
    def test_clean_process_crash(self):
        self.current['modules'][self.mod]['exit_code']=1;self.current['modules'][self.mod]['status']='ERROR';self.assertFalse(self.run_gate()['regression_gate_passed'])
if __name__=='__main__':unittest.main()
