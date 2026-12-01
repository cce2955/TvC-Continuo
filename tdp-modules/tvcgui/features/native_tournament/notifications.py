"""Bounded, scene-scoped notification arbitration; no emulator writes."""
class Notifications:
    def __init__(self):
        self.clear()
    def clear(self):
        self.items = {}
    def post(self, key, text, now, priority=10, duration=4):
        if text:
            self.items[key] = (priority, now, now+duration, text)
    def choose(self, now, enabled):
        self.items = {k:v for k,v in self.items.items() if v[2]>now and k in enabled}
        if not self.items: return None
        key = max(self.items, key=lambda k:self.items[k][:2])
        return key,self.items[key][3]

OPTIONS = {'match_point':'Match point / double match point', 'streak':'Set win streaks', 'lobby':'Queue advancement', 'broadcast':'Broadcast message', 'branding':'Persistent custom text', 'stage':'Stage introduction'}
SAMPLES = {'match_point':'DOUBLE MATCH POINT', 'streak':'Player 1: 3 SET WIN STREAK!', 'lobby':'Up next: Player 3', 'broadcast':'GRAND FINALS', 'branding':'Continuo', 'stage':'WASTELAND'}
