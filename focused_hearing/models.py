"""The slow models, loaded once and shared."""
import threading


class Models:
    def __init__(self, device=None):
        self.device, self.lock, self._falcon, self._prints = device, threading.Lock(), None, None
        self.state, self.error = "waiting", None

    @property
    def falcon(self):
        with self.lock:
            if self._falcon is None:
                from .falcon import Falcon
                self._falcon = Falcon(self.device)
            return self._falcon

    @property
    def prints(self):
        with self.lock:
            if self._prints is None:
                from .prints import Prints
                self._prints = Prints()
            return self._prints

    def warm(self):
        """Load everything in the background so the first click is quick. Downloads 47 MB the first time."""
        def work():
            self.state = "loading"
            try:
                self.falcon, self.prints
                self.state = "ready"
            except Exception as e:
                self.state, self.error = "failed", f"{type(e).__name__}: {e}"[:300]
        threading.Thread(target=work, daemon=True).start()
        return self
