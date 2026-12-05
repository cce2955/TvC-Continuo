"""Small numeric editor for the safe Pygame mouse/key-state path."""
from tvcgui.ptx_mechanics.ammo import valid_count, MAX_AMMO

class AmmoEntry:
    def __init__(self, maximum=MAX_AMMO, noun="ammo count", minimum=1):
        self.maximum=maximum;self.noun=noun;self.minimum=minimum
        self.cancel()

    def cancel(self):
        self.context=None
        self.text=''
        self.down=set()

    def start(self, context, down=()):
        self.context=context
        self.text=''
        self.down=set(down)

    def value(self):
        if not self.text or not self.text.isascii() or not self.text.isdigit():
            raise ValueError(f'Enter a whole {self.noun} from {self.minimum} to {self.maximum}.')
        n=int(self.text)
        if not self.minimum<=n<=self.maximum:raise ValueError(f'Enter a whole {self.noun} from {self.minimum} to {self.maximum}.')
        return n

    def poll(self, context, pressed, focused=True):
        if self.context is None:return None
        if context!=self.context or not focused:
            self.cancel();return None
        pressed=set(pressed)
        edges=pressed-self.down
        self.down=pressed
        if 'escape' in edges:self.cancel();return None
        if 'backspace' in edges:self.text=self.text[:-1]
        if 'delete' in edges:self.text=''
        for digit in '0123456789':
            if digit in edges and len(self.text)<12:self.text+=digit
        return 'submit' if 'enter' in edges else None
