"""In-window Character Tools. All callbacks execute on Continuo's main loop."""
import pygame
from tvcgui.ptx_mechanics import CHOICES, WEAPONS
from tvcgui.ptx_mechanics.ammo import MAX_AMMO
from tvcgui.ui.ammo_entry import AmmoEntry
from tvcgui.ui.components import draw_glass_button
from tvcgui.ptx_mechanics.resources import AMMO_SHORT, value_name
from tvcgui.ptx_mechanics.labels import CHOICE_NAMES, weapon_name, ammo_unit, ammo_count, ammo_status, choose_slot, ammo_presets, attack_equivalent, preset_label

class MechanicsPanel:
    def __init__(self, host):
        self.host = host
        self.buttons = []
        self.notice = ''
        self.fonts = {}
        self.selected = None
        self.follow_active = True
        self.ammo_entry = AmmoEntry()
        self.heal_entry = AmmoEntry(500,"healing percentage")
        self.orb_draft = [50,25,25]
        self.orb_entry = AmmoEntry(100,"orb percentage",minimum=0)

    def _entry_context(self, bank):
        v=self.host.view(); c=self.host.controller
        if not c or not c.snapshot or not v['fresh'] or not v['ptx'] or self.selected!=v['slot'] or v['ammo_locked']:return None
        p=v['ptx']; b=bank.lower(); flag=p['bank_'+b+'_flag']
        if flag not in WEAPONS or not 1<=p['ammo_'+b]<=MAX_AMMO:return None
        a=next((a for a in c.snapshot['actors'] if a['slot']==self.selected and a['character_id']==22),None)
        if not a:return None
        return (bank,self.host.token,c.snapshot['director'],c.snapshot['mode'],self.selected,a['base'],flag)

    def _pressed_keys(self):
        keys=pygame.key.get_pressed()
        mapping={str(i):(getattr(pygame,f'K_{i}'),getattr(pygame,f'K_KP{i}')) for i in range(10)}
        mapping.update(enter=(pygame.K_RETURN,pygame.K_KP_ENTER),escape=(pygame.K_ESCAPE,),backspace=(pygame.K_BACKSPACE,),delete=(pygame.K_DELETE,))
        return {name for name,codes in mapping.items() if any(keys[k] for k in codes)}

    def _submit_ammo(self):
        ctx=self.ammo_entry.context
        if ctx is None or self._entry_context(ctx[0])!=ctx:
            self.ammo_entry.cancel();raise ValueError('Weapon or fighter changed; select Custom again.')
        value=self.ammo_entry.value()
        self.host.command('ammo',ctx[0],value,False)
        self.ammo_entry.cancel()
        self.notice=''

    def _poll_ammo_entry(self):
        ctx=self.ammo_entry.context
        if ctx is None:return
        try:
            if self.ammo_entry.poll(self._entry_context(ctx[0]),self._pressed_keys(),pygame.key.get_focused())=='submit':
                self._submit_ammo()
        except Exception as e:self.notice=str(e)

    def _heal_context(self):
        v=self.host.view();c=self.host.controller
        if not c or not v['fresh'] or v['heal_locked']:return None
        if not any(a['slot']==self.selected for a in v['rolls']):return None
        return ('heal',self.host.token,self.host.heal.identity(c.snapshot),self.selected)

    def _submit_heal(self):
        if self.heal_entry.context is None or self.heal_entry.context!=self._heal_context():
            self.heal_entry.cancel();raise ValueError('Roll or battle changed; select Custom again')
        self.host.command('heal',self.heal_entry.value());self.heal_entry.cancel();self.notice=''

    def _poll_heal_entry(self):
        if self.heal_entry.context is None:return
        try:
            if self.heal_entry.poll(self._heal_context(),self._pressed_keys(),pygame.key.get_focused())=='submit':self._submit_heal()
        except Exception as e:self.notice=str(e)

    def _orb_context(self, index):
        v=self.host.view();c=self.host.controller
        if not c or not c.snapshot or not v['fresh'] or v['orb_locked'] or not any(a['slot']==self.selected for a in v['sokis']):return None
        return (index,self.host.token,self.host.orbs.identity(c.snapshot),self.selected)

    def _submit_orb(self):
        ctx=self.orb_entry.context
        if not ctx or self._orb_context(ctx[0])!=ctx:
            self.orb_entry.cancel();raise ValueError('Soki or battle changed; select color again')
        self.orb_draft[ctx[0]]=self.orb_entry.value();self.orb_entry.cancel();self.notice=''

    def _poll_orb(self):
        ctx=self.orb_entry.context
        if ctx is None:return
        try:
            if self.orb_entry.poll(self._orb_context(ctx[0]),self._pressed_keys(),pygame.key.get_focused())=='submit':self._submit_orb()
        except Exception as e:self.notice=str(e)

    def _font(self, size):
        if size not in self.fonts:
            self.fonts[size] = pygame.font.SysFont('Segoe UI', size)
        return self.fonts[size]

    def _selection(self,v,entries):
        if not v['fresh']:
            return
        fighters={a['slot']:a for a in v['fighters']}
        self.selected=choose_slot(self.selected,self.follow_active,entries,fighters,v['slot'])
        # The selected slot may have changed character while the window was open.
        if self.selected in v['slots'] and self.selected!=v['slot']:
            self.host.command('slot',self.selected)

    def draw(self, screen):
        self.buttons = []
        w,h = screen.get_size()
        shade = pygame.Surface((w,h),pygame.SRCALPHA); shade.fill((0,0,0,160)); screen.blit(shade,(0,0))
        panel = pygame.Rect(0,0,min(860,w-12),min(590,h-12)); panel.center=(w//2,h//2)
        pygame.draw.rect(screen,(13,23,36),panel,border_radius=8)
        pygame.draw.rect(screen,(62,83,106),panel,1,border_radius=8)
        scale = min(1.,panel.height/590,panel.width/760)
        # Use height-derived coordinates so all rows remain accessible in small windows.
        sy = panel.height/590
        font=self._font(max(10,int(16*scale))); title=self._font(max(13,int(23*scale)))
        small=self._font(max(10,int(14*scale)))
        x=panel.x+12; width=panel.width-24
        def yy(n): return panel.y+int(n*sy)
        def text(label,y,color=(222,232,245),f=font):
            label=str(label)
            while label and f.size(label)[0]>width: label=label[:-1]
            screen.blit(f.render(label,True,color),(x,yy(y)))
        def button(rect,label,command=None,active=False,enabled=True):
            draw_glass_button(screen,rect,label,font,active=active and enabled,hover=enabled and rect.collidepoint(pygame.mouse.get_pos()),fill=(23,38,56) if enabled else (12,20,30))
            if enabled and command:self.buttons.append((rect,command))
        def row(y, items):
            gap=4; bw=(width-gap*(len(items)-1))//len(items)
            for i,(label,cmd,active,enabled) in enumerate(items):
                button(pygame.Rect(x+i*(bw+gap),yy(y),bw,max(14,int(29*sy))),label,cmd,active,enabled)
        v=self.host.view()
        resources={r['slot']:r for r in v['resources']}
        entries={slot:'PTX-40A' for slot in v['slots']}
        entries.update({slot:r['name'] for slot,r in resources.items()})
        rolls={r['slot']:r for r in v['rolls']}
        entries.update({slot:'Roll' for slot in rolls})
        sokis={r['slot']:r for r in v['sokis']}
        entries.update({slot:'Soki' for slot in sokis})
        try:self._selection(v,entries)
        except Exception as e:self.notice=str(e)
        self._poll_ammo_entry();self._poll_heal_entry();self._poll_orb()
        v=self.host.view(); p=v['ptx']; choices=v['pending'] or v['choices']; fresh=v['fresh']
        resource=resources.get(self.selected)
        roll=rolls.get(self.selected)
        soki=sokis.get(self.selected)
        fighters={a['slot']:a for a in v['fighters']}
        text('Character Tools',12,f=title)
        button(pygame.Rect(panel.right-234,yy(10),146,max(18,int(30*sy))),'Follow active: '+('ON' if self.follow_active else 'OFF'),('follow',),self.follow_active)
        button(pygame.Rect(panel.right-82,yy(10),70,max(18,int(30*sy))),'Close',('close',))
        if entries:
            row(48,[(f'{slot} {name}'+(' *' if fighters.get(slot,{}).get('active') else ''),('select',slot),self.selected==slot,fresh) for slot,name in entries.items()])
        else:
            text('Waiting for PTX-40A, Saki, Polimar, Roll or Soki in an active battle.',49,(163,187,211))
        active=fighters.get(self.selected,{}).get('active')
        if soki:
            slot=soki['slot'];n=soki['souls'];jobs=soki['jobs'];trans=soki['transformed']
            can=fresh and trans and not v['soki_locked'];can_orb=fresh and not v['orb_locked']
            text(f'Soki | {slot} | '+('Onimusha active' if trans else 'Normal form — transform naturally'),83,f=title)
            text(f'Red souls: {n} / 7  |  Hyper Gauge: {soki["meter"]/10000:.2f} bars  |  Orbs in play: {soki["outstanding"]}',112)
            row(136,[(str(i),('soki',slot,'souls',i,False),n==i and not jobs['souls'][1],can) for i in range(8)])
            text('Maintain collected red souls at idle',170,(163,187,211),small)
            row(190,[(f'Hold {i}',('soki',slot,'souls',i,True),jobs['souls']==(i,True),can) for i in range(1,8)]+[('Off',('soki_off',slot,'souls'),jobs['souls'][0] is None,True)])
            text('Sustain Onimusha — minimum Hyper Gauge (bars)',224,(163,187,211),small)
            row(244,[(f'{i} bar'+('s' if i!=1 else ''),('soki',slot,'floor',i*10000,True),jobs['floor'][0]==i*10000,can) for i in range(1,6)]+[('Off',('soki_off',slot,'floor'),jobs['floor'][0] is None,True)])
            row(278,[(('Combat sustain: ON' if v['soki_combat'] else 'Combat sustain: OFF'),('soki_combat',not v['soki_combat']),v['soki_combat'],fresh)])
            text('Orb creation — Red / Blue / Yellow',314,f=title)
            applied=v['orb_weights']; pending=v['orb_pending']
            text('Applied: '+ '/'.join(map(str,applied))+'%'+(' | Requested: '+ '/'.join(map(str,pending))+'%' if pending else ''),343)
            presets=[('Natural',(50,25,25)),('Red only',(100,0,0)),('Blue only',(0,100,0)),('Yellow only',(0,0,100))]
            row(365,[(label,('orb_preset',w),w==(pending or applied),can_orb) for label,w in presets])
            row(398,[(name+' bias',('orb_preset',tuple(80 if i==j else 10 for j in range(3))),False,can_orb) for i,name in enumerate(('Red','Blue','Yellow'))])
            editing=self.orb_entry.context
            row(431,[(name+' '+((self.orb_entry.text or '0–100')+' |' if editing and editing[0]==i else str(self.orb_draft[i])+'%'),('orb_custom',i),bool(editing and editing[0]==i),can_orb) for i,name in enumerate(('Red','Blue','Yellow'))]+[('Set value' if editing else 'Apply custom',('orb_set',) if editing else ('orb_apply',),False,can_orb and (bool(editing) or sum(self.orb_draft)==100))])
            text(f'Custom total: {sum(self.orb_draft)}% | '+('Enter/Set saves color; then Apply custom' if editing else v['orb_status']),466,(163,211,228),small)
            text(v['soki_status'],486,(163,211,228),small)
        elif roll:
            slot=roll['slot'];flags=roll['power_flags'];stacks=roll['puddle_stacks_raw'];jobs=roll['jobs']
            can=fresh and not v['roll_locked'];can_charge=can and flags in (0,1,2,3);can_puddles=can and 0<=stacks<=5
            text(f'Roll | {slot} | '+('Active fighter' if active else 'Partner'),83,f=title)
            text('Broom power: '+('Charged' if flags&1 else 'Normal'),115)
            row(140,[('Charge broom',('roll',slot,'charge',1,False),False,can_charge),('Clear charge',('roll',slot,'charge',0,False),False,can_charge),('Unlimited charge',('roll',slot,'charge',1,True),jobs['charge']==(1,True),can_charge),('Off',('roll_off',slot,'charge'),jobs['charge'][0] is None,True)])
            text(f'Puddles absorbed: {stacks} / 5  |  +{stacks*10}% damage',183)
            row(208,[(str(n)+' puddle'+('' if n==1 else 's'),('roll',slot,'puddles',n,False),stacks==n and not jobs['puddles'][1],can_puddles) for n in range(6)])
            text('Maintain puddle stacks after use',239,(163,187,211),small)
            row(258,[('Hold '+str(n),('roll',slot,'puddles',n,True),jobs['puddles']==(n,True),can_puddles) for n in range(6)]+[('Off',('roll_off',slot,'puddles'),jobs['puddles'][0] is None,True)])
            text(v['roll_status'],291,(163,211,228),small)
            text('Roll Down Time — healing per tick',308,f=title)
            can_heal=fresh and not v['heal_locked'];rate=v['heal_rate'];pending=v['heal_pending']
            text(f'Applied: {rate}% ({120*rate//100} HP/tick)'+(f' | Requested: {pending}%' if pending is not None else ''),338)
            row(363,[(f'{n}% / {120*n//100} HP',('heal',n),n==(pending if pending is not None else rate),can_heal) for n in (50,100,200,300,500)])
            editing=self.heal_entry.context is not None
            row(398,[((self.heal_entry.text or 'Type 1–500')+' |' if editing else 'Custom % (1–500)',('heal_custom',),editing,can_heal),('Set healing rate',('heal_apply',),False,can_heal and editing),('Restore native 120 HP',('heal',100),False,can_heal)])
            text(v['heal_status'] if 'Finding' in v['heal_status'] or 'Scan blocked' in v['heal_status'] else v['heal_ready'] if pending is not None or v['heal_locked'] or v['heal_rate']!=100 else v['heal_status'],435,(244,188,104) if pending is not None or v['heal_locked'] else (163,211,228),small)
            text('Healing duration unchanged. Rate is shared by all Rolls.',465,(163,187,211),small)
        elif resource:
            slot=resource['slot'];cid=resource['cid'];n=resource['value'];target,hold=resource['job']
            maximum=4 if cid==20 else 3
            can_write=fresh and not v['resource_locked'] and isinstance(n,int) and 0<=n<=maximum
            text(f'{resource["name"]} | {slot} | '+('Active fighter' if active else 'Partner'),88,f=title)
            text(('Loaded ammunition: ' if cid==20 else 'Current emblems: ')+value_name(cid,n),123)
            text('Load ammunition once' if cid==20 else 'Set emblems once',158,(163,187,211))
            labels=[AMMO_SHORT[i] for i in range(5)] if cid==20 else [value_name(cid,i) for i in range(4)]
            row(183,[(label,('resource',slot,i,False),n==i and not hold,can_write) for i,label in enumerate(labels)])
            text('Auto-reload this ammunition type after firing' if cid==20 else 'Automatically restore this many emblems after use',229,(163,187,211))
            # Short labels fit even when the HUD is narrower; the heading names the resource.
            row(255,[(('Hold Enhanced' if cid==20 and i==4 else f'Hold {label}'),('resource',slot,i,True),hold and target==i,can_write) for i,label in enumerate(labels)]+[('Off',('resource_off',slot),target is None,True)])
            text(resource['status'],298,(244,188,104) if v['resource_locked'] else (163,211,228))
            text('Restores when Saki is active and standing idle.' if cid==20 else 'Restores when Polimar is active and standing idle.',325,(163,187,211),small)
            if cid==4:text('Emblem field reconstructed from the native script; live validation pending.',350,(163,187,211),small)
        elif not p or self.selected!=v['slot']:
            text('No supported fighter detected.' if not entries else 'Waiting for selected PTX-40A...',100)
            text(v['read_status'] or v['status'],132,(244,188,104))
            text('Controls appear automatically as fighters enter a match.',164,(163,187,211))
        else:
            text(f'PTX-40A | {self.selected}',83,f=title)
            for i,bank in enumerate(('A','B')):
                b=bank.lower(); flag=p['bank_'+b+'_flag']; ammo=p['ammo_'+b]; y=115+i*190
                equivalent=attack_equivalent(flag,ammo)
                text(f'Weapon {bank}: {weapon_name(flag)}  |  {ammo_count(flag,ammo)}'+(f' ({equivalent})' if equivalent else '')+f'  |  Refills: {v["refills"].get(bank,0)}',y)
                can_ammo=fresh and flag in WEAPONS and 0<ammo<=MAX_AMMO and not v['ammo_locked']
                status=v['bank_status'].get(bank,'Auto-refill off')
                job=self.host.controller.jobs.jobs.get(bank) if self.host.controller else None
                presets=ammo_presets(flag)
                text('Set ammunition ('+ammo_unit(flag)+') — '+('10 bullets per observed burst' if flag==1 else '1 missile per shot' if flag in (4,8) else 'raw ammunition count'),y+22,(163,187,211),small)
                if presets:
                    row(y+42,[(preset_label(flag,n),('ammo',bank,n,False),status.startswith('Set:') and f'/ {n} |' in status,can_ammo) for n in presets])
                else:text('Waiting for loaded weapon',y+46,(163,187,211),small)
                editing=bool(self.ammo_entry.context and self.ammo_entry.context[0]==bank)
                # Single-line custom editor with explicit apply; never writes while typing.
                custom_label=(self.ammo_entry.text or 'Type 1–255') if editing else 'Custom (1–255)'
                if editing:custom_label+=' |'
                row(y+75,[(custom_label,('custom',bank),editing,can_ammo),('Set '+ammo_unit(flag),('custom_apply',bank),False,can_ammo and editing),('Unlimited',('ammo',bank,MAX_AMMO,True),bool(job and job[2]),can_ammo),('Off',('off',bank),not bool(job),True)])
                if editing:
                    try:custom_preview=attack_equivalent(flag,self.ammo_entry.value())
                    except ValueError:custom_preview=''
                    text('Type a count; Enter or Set applies, Esc cancels.'+(f'  {custom_preview}.' if custom_preview else ''),y+107,(163,211,228),small)
                elif status not in ('Auto-refill off','Off'):
                    text(ammo_status(flag,status),y+107,(163,211,228),small)
                text('Next native reload: '+CHOICE_NAMES.get(choices[bank],choices[bank]),y+128,(163,187,211))
                row(y+148,[(CHOICE_NAMES[c],('weapon',bank,c),choices[bank]==c,fresh and not v['selector_locked']) for c in CHOICES])
        # Global warnings remain visible regardless of selected fighter.
        if v['selector_locked'] or v['ammo_locked'] or v['resource_locked']:
            msg=('PTX: '+v['status']) if v['selector_locked'] else 'A resource write could not be verified; restart Dolphin.'
            color=(244,188,104)
        elif not fresh:
            msg=v['read_status'] or v['status']; color=(244,188,104)
        elif soki:
            msg='Soul holds restore at idle; meter floor is not a native drain patch. Orb bias is shared.';color=(163,187,211)
        elif roll:
            msg='Charge and puddles restore at idle; healing rate applies to the next super.';color=(163,187,211)
        elif resource:
            msg='Off stops automatic restoration; it does not remove current ammunition or emblems.';color=(163,187,211)
        else:
            msg=v['status']+' | Reload choices are shared between PTX fighters.';color=(163,187,211)
        text(self.notice or msg,507,color,small)
        text('Closing this panel keeps enabled controls running. * = active fighter.',528,(163,187,211),small)
        row(549,[('Restore natural / stop all',('restore',),False,bool(self.host.controller)),('Back to HUD',('close',),False,True)])

    def click(self,pos):
        if not self.host.visible: return False
        if pos is None: return True
        for rect,cmd in self.buttons:
            if not rect.collidepoint(pos): continue
            try:
                if cmd[0] not in ('custom','custom_apply'): self.ammo_entry.cancel()
                if cmd[0] not in ('heal_custom','heal_apply'): self.heal_entry.cancel()
                if cmd[0] not in ('orb_custom','orb_set'):self.orb_entry.cancel()
                if cmd[0]=='orb_custom':
                    ctx=self._orb_context(cmd[1])
                    if ctx is None:raise ValueError('Waiting for Soki')
                    if self.orb_entry.context!=ctx:self.orb_entry.start(ctx,self._pressed_keys())
                elif cmd[0]=='orb_set':self._submit_orb()
                elif cmd[0]=='orb_apply':self.host.command('orb',tuple(self.orb_draft))
                elif cmd[0]=='orb_preset':
                    self.host.command('orb',cmd[1]);self.orb_draft=list(cmd[1])
                elif cmd[0]=='heal_custom':
                    ctx=self._heal_context()
                    if ctx is None:raise ValueError('Waiting for Roll')
                    if self.heal_entry.context!=ctx:self.heal_entry.start(ctx,self._pressed_keys())
                elif cmd[0]=='heal_apply':self._submit_heal()
                elif cmd[0]=='custom':
                    ctx=self._entry_context(cmd[1])
                    if ctx is None:raise ValueError('Waiting for loaded weapon')
                    if self.ammo_entry.context!=ctx:self.ammo_entry.start(ctx,self._pressed_keys())
                elif cmd[0]=='custom_apply':
                    if not self.ammo_entry.context or self.ammo_entry.context[0]!=cmd[1]:raise ValueError('Select Custom first')
                    self._submit_ammo()
                elif cmd[0]=='close': self.host.visible=False
                elif cmd[0]=='follow':self.follow_active=not self.follow_active
                elif cmd[0]=='select':
                    self.selected=cmd[1]; self.follow_active=False
                    if self.selected in self.host.view()['slots']:self.host.command('slot',self.selected)
                elif cmd[0]=='weapon':
                    v=self.host.view(); choices=dict(v['pending'] or v['choices']); choices[cmd[1]]=cmd[2]
                    self.host.command('reload',choices)
                else: self.host.command(*cmd)
                self.notice=''
            except Exception as e: self.notice=str(e)
            break
        return True
