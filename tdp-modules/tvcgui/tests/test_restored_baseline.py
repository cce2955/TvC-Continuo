"""Offline regression contracts for restored native HUD and shared runtime."""
from dataclasses import replace
from unittest.mock import Mock, patch, call
import struct
import pytest
from tvcgui.features.native_tournament import installer as n, controller as c, fonts
from tvcgui.features.native_tournament.notifications import Notifications
from tvcgui.features.overlay.versus_win_tracker import VersusWinTracker
from tvcgui.features.overlay.live_phase import LivePhaseTracker
from tvcgui.runtime.state_engine import Observation, State, Update
from tvcgui.runtime.realtime_sampler import RealtimeCombatSampler
from tvcgui.platform import dolphin as d, patch_manager as p


def rows(text='Ryu 123'):
    return [(text, 12., 24., 1., b'\xff'*4, 0.)]+[('',0.,0.,1.,b'\xff'*4,0.)]*7

@pytest.mark.parametrize('text',['a'*64, '\0', '😀'*32])
def test_invalid_native_string_no_writes(text):
    with patch.object(n,'put') as put, pytest.raises(ValueError):
        n.update(rows(text))
    put.assert_not_called()

def test_native_wrong_row_count_no_writes():
    with patch.object(n,'put') as put, pytest.raises(ValueError): n.update(rows()[:7])
    put.assert_not_called()

def test_native_update_atomic_order_and_utf16():
    with patch.object(n,'owned',return_value=True), patch.object(n,'u',return_value=0), patch.object(n.time,'sleep'), patch.object(n,'put') as put:
        n.update(rows('A9😀'))
    a,b,z=put.call_args_list
    assert a==call(n.MARK+480,n.pack(0)) and z==call(n.MARK+480,n.pack(1))
    assert b.args[0]==n.MARK+0xde4
    blob=b.args[1]; assert len(blob)==1280
    assert struct.unpack_from('>I',blob,24)[0]==4
    assert blob[32:40]=='A9😀'.encode('utf-16-be')

def test_native_busy_callback_never_reenables():
    with patch.object(n,'owned',return_value=True),patch.object(n,'u',side_effect=lambda a: 1 if a==n.MARK+468 else 0),patch.object(n.time,'sleep'),patch.object(n,'put') as put,pytest.raises(RuntimeError,match='settle'):
        n.update(rows())
    put.assert_called_once_with(n.MARK+480,n.pack(0))

def test_native_owner_loss_mid_update():
    with patch.object(n,'owned',side_effect=[True,False]),patch.object(n,'u',return_value=0),patch.object(n.time,'sleep'),patch.object(n,'put') as put,pytest.raises(RuntimeError,match='ownership'):
        n.update(rows())
    put.assert_called_once_with(n.MARK+480,n.pack(0))

def test_native_color_only_writes_one_word():
    before=rows(); after=rows();after[0]=(*before[0][:4],b'\x01\x02\x03\x04',before[0][5])
    with patch.object(n,'owned',return_value=True),patch.object(n,'u',return_value=1),patch.object(n,'put') as put:
        n.update(after,previous=before)
    put.assert_called_once_with(n.MARK+0xde4+16,after[0][4])

def test_install_wrong_game_refuses_writes():
    with patch.object(n,'read',return_value=b'WRONG!'),patch.object(n,'put') as put,pytest.raises(RuntimeError,match='Wrong game'):
        n.ensure_installed('legacy')
    put.assert_not_called()

@pytest.mark.parametrize('key',list(fonts.PRESETS))
def test_bundled_font_resource_valid(key):
    blob=fonts.resource(key)
    assert len(blob)==58236
    fonts.validate(blob)

@pytest.mark.parametrize('status,phase,scene,lifecycle,allowed',[
 ('sampled',4,'BATTLE','ACTIVE',True),('sampled',0,'BATTLE','ENTERING',False),('sampled',9,'BATTLE','EXITING',False),('torn_sample',4,'BATTLE','ACTIVE',False),('disconnected',4,'BATTLE','ACTIVE',False),('sampled',4,'CHARACTER_SELECT','ACTIVE',False),('sampled',4,'BATTLE','UNKNOWN',False)])
def test_native_battle_gate(status,phase,scene,lifecycle,allowed):
    obs=Observation(0,status=status,director=0x81230000,phase=phase)
    state=State(scene,'COMBAT',lifecycle,'BATTLE','training',phase,1,None,'none',False,'verified')
    assert c.battle_text_allowed(Update(state,()),obs,{'active':False}) is allowed

def test_notification_priority_then_resume():
    a=Notifications();a.post('branding','brand',0,1,30);a.post('broadcast','finals',1,9,2)
    assert a.choose(2,{'branding','broadcast'})==('broadcast','finals')
    assert a.choose(3,{'branding','broadcast'})==('branding','brand')

def test_notification_disabling_drops_stale_notice():
    a=Notifications();a.post('broadcast','old',0,duration=10)
    assert a.choose(1,set()) is None
    assert a.choose(2,{'broadcast'}) is None

def test_notification_latest_tie_wins():
    a=Notifications();a.post('a','a',0);a.post('b','b',1)
    assert a.choose(2,{'a','b'})==('b','b')
    a.clear();assert a.choose(2,{'a','b'}) is None


def roster():
    return {f'P{side}-C{i}':(0x90000000+side*0x10000+i*0x1000,100,False) for side in (1,2) for i in (1,2)}
def dead(r,*names):
    for name in names:r[name]=(r[name][0],0,True)
    return r

def armed():
    v=VersusWinTracker();v.observe(4,roster());v.observe(4,roster());assert v.armed;return v

def test_score_no_award_on_normal_hit():
    v=armed();r=roster();r['P2-C1']=(r['P2-C1'][0],1,False)
    for _ in range(20):assert v.observe(4,r) is None

def test_score_no_award_on_first_character_ko():
    v=armed();r=dead(roster(),'P2-C1')
    for _ in range(20):assert v.observe(4,r) is None

@pytest.mark.parametrize('loser,winner',[('P1','P2'),('P2','P1')])
def test_score_complete_team_ko_once(loser,winner):
    v=armed();r=dead(roster(),loser+'-C1',loser+'-C2')
    assert v.observe(9,r)==winner
    for _ in range(10):assert v.observe(12,r) is None

def test_score_double_ko_no_false_single_winner():
    v=armed();r=dead(roster(),*roster())
    for _ in range(10):assert v.observe(9,r) is None

def test_score_unarmed_result_never_counts():
    v=VersusWinTracker();assert v.observe(9,dead(roster(),'P2-C1','P2-C2')) is None

def test_score_pointer_gap_preserves_armed_round():
    v=armed()
    for _ in range(5):assert v.observe(9,{}) is None
    assert v.armed and not v.counted
    assert v.observe(9,dead(roster(),'P2-C1','P2-C2'))=='P1'

def test_score_rematch_rearms():
    v=armed();r=dead(roster(),'P2-C1','P2-C2');assert v.observe(9,r)=='P1'
    for _ in range(2):assert v.observe(4,roster()) is None
    assert v.observe(9,r)=='P1'


def sample(**kw):return dict(dict(base=0x90010000,char_id=12,action_id=256,action_frame=0,current_hp=100,held=0),**kw)
def sampler():return RealtimeCombatSampler(autostart=False,queue_limit=16)
def test_sampler_no_duplicate_pressed_edges():
    s=sampler();listener=Mock();s.add_listener(listener);s.publish_packet('P1-C1',sample());s.publish_packet('P1-C1',sample(held=32,pressed=32));s.publish_packet('P1-C1',sample(held=32,pressed=32))
    assert listener.call_count==2
    assert sum(bool(p['pressed'] & 32) for p in s.snapshot_for_slot('P1-C1')[1])==1
    s.publish_packet('P1-C1',sample(held=32,pressed=32,action_frame=1))
    assert s.snapshot_for_slot('P1-C1')[0]['pressed']==0

def test_sampler_release_edge():
    s=sampler();s.publish_packet('P1-C1',sample(held=32));s.publish_packet('P1-C1',sample(held=0))
    assert s.snapshot_for_slot('P1-C1')[0]['released']==32

def test_sampler_bounded_and_copy_safe():
    s=sampler()
    for i in range(50):s.publish_packet('P1-C1',sample(current_hp=i))
    latest,h=s.snapshot_for_slot('P1-C1');assert len(h)==16
    latest['current_hp']=-1;h[-1]['current_hp']=-1
    latest,h=s.snapshot_for_slot('P1-C1');assert latest['current_hp']==h[-1]['current_hp']==49

def test_sampler_bad_listener_does_not_starve_next():
    s=sampler();bad=Mock(side_effect=RuntimeError);good=Mock();s.add_listener(bad);s.add_listener(good)
    s.publish_packet('P1-C1',sample());good.assert_called_once()

def test_sampler_stun_fields_independent():
    s=sampler();s.publish_packet('P1-C1',sample(blockstun_remaining=18,hitstun_remaining=3,impact_freeze_remaining=5))
    r=s.snapshot_for_slot('P1-C1')[0];assert (r['blockstun_remaining'],r['hitstun_remaining'],r['impact_freeze_remaining'])==(18,3,5)

def test_live_phase_gap_never_invents_active_frames():
    t=LivePhaseTracker();t.update('P1-C1',sample(hitbox_mask=0));r=t.update('P1-C1',sample(action_frame=7,hitbox_mask=1));assert not r['complete'];assert r['windows']==[[7,8]]

def test_live_phase_repeat_same_action_restarts():
    t=LivePhaseTracker();t.update('P1-C1',sample(action_frame=4,hitbox_mask=1));r=t.update('P1-C1',sample(action_frame=0,hitbox_mask=1));assert r['windows']==[[0,1]]

@pytest.mark.parametrize('addr',[0x80010000,0x90010000])
def test_quarantine_blocks_data_writes(addr):
    with patch.object(d,'_WRITE_QUARANTINE_ACTIVE',True),patch.object(d,'_trace_quarantined_write') as trace,patch.object(d.dme,'write_bytes') as write:
        assert not d.wbytes(addr,b'abc');write.assert_not_called();trace.assert_called_once()

def test_patch_failed_write_not_cached():
    p.clear_runtime_patch_state()
    try:
        with patch.object(p,'wbytes',side_effect=[False,True]) as w:
            assert not p.write_bytes(0x80010000,b'x',dirty=False)
            assert p.write_bytes(0x80010000,b'x',dirty=False)
            assert w.call_count==2
    finally:p.clear_runtime_patch_state()
