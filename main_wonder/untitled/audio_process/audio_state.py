import threading
from enum import Enum

class AudioState(Enum):
    WAITING = 1
    RECODDING = 2

class AudioControl:

    def __init__(self):
        self.state = AudioState.WAITING
        self.lock = threading.Lock()
    
    def set_state(self, new_state):
        with self.lock:
            self.state = new_state
    
    def get_state(self):
        with self.lock:
            return self.state

