"""Rate limiter utility for respectful API compliance (token bucket / sleep)."""

import time
import threading

class RateLimiter:
    """Thread-safe rate limiter implementing minimum interval spacing."""
    def __init__(self, max_per_second: float = 5.0):
        self.min_interval = 1.0 / max_per_second if max_per_second > 0 else 0.0
        self.last_call = 0.0
        self.lock = threading.Lock()

    def acquire(self):
        with self.lock:
            now = time.time()
            elapsed = now - self.last_call
            if elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)
            self.last_call = time.time()
