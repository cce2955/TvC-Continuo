"""Small, context-bound dropdown state for Omotchama's Pygame editor."""
from tvcgui.ptx_mechanics.omotchama import NATIVE_ATTACK

CHAMA_LABELS={5:'Palm',6:'Headbutt',7:'Sumo slam',8:'Go to opponent',9:'Stay by Yatter-2'}

class ChamaDropdown:
    def __init__(self):self.close()
    def close(self):self.key=None;self.context=None
    def open(self,key,context):
        if context is None:raise ValueError('Enter Training with Yatterman-2.')
        self.key=key;self.context=context
    def valid(self,context):return self.key is not None and context is not None and context==self.context
    def select(self,current,value):
        if self.key is None:raise ValueError('Open a dropdown first.')
        if self.key[0]=='command' and value in CHAMA_LABELS:
            return current if current[0]==value else (value,NATIVE_ATTACK if value<8 else 30 if value==8 else 120)
        if self.key[0]=='approach' and current[0]==8 and value in (30,60):return (8,value)
        raise ValueError('Choose an available option.')
    def layout(self,anchor,options,bounds):
        x,y,w,h=anchor; left,top,right,bottom=bounds
        # Prefer below the field, otherwise above it; all options stay in modal.
        total=h*len(options); w=min(max(w,130),right-left)
        x=max(left,min(x,right-w)); y=y+h if y+h+total<=bottom else y-total
        y=max(top,min(y,bottom-total))
        return [(v,label,(x,y+i*h,w,h)) for i,(v,label) in enumerate(options)]

def friendly_status(status,training,locked):
    if locked:return 'Restart Dolphin before editing again.'
    if not training:return 'Enter Training to change the pattern.'
    if status.startswith('Scan blocked:'):
        return 'Pattern not found. Restart Dolphin and try again.' if status.startswith('Scan blocked: 0 matches') else 'Could not verify the pattern. Restart Dolphin and try again.'
    if status.startswith('Finding'):return 'Finding Omotchama’s pattern…'
    if status.startswith('Queued') or status.startswith('Wait until') or status.startswith('Stand idle'):return 'Waiting for Omotchama to leave. Stand idle.'
    if status.startswith('READY /'):return 'Applied: '+status.split(' / ',1)[1]
    if status.startswith('Natural'):return 'Default behavior active.'
    return status
