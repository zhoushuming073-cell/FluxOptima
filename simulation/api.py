"""Offline event-driven page API. No scheduler imports or wall-clock calls."""
from collections import deque
from heapq import heappop, heappush
from itertools import count
from random import Random

CASES = ("fast", "slow", "shift", "congestion", "mixed", "throttle", "outage", "writer")
POOLS, RPM = 8, 200


class PageAPI:
    """Call send(page, pool, done), then advance time until callbacks fire.

    done(status, rows, retry_after) runs at the simulated completion instant.
    Every policy sees the same page traits and external events for a given seed.
    """

    def __init__(self, case, seed, pages):
        if case not in CASES or pages < 1:
            raise ValueError("Unknown scenario or empty workload")
        self.case = case
        rng = Random(seed)
        self.slow = set(rng.sample(range(POOLS), 2))
        self.rows = [rng.choice((500, 2000, 3500, 5000)) for _ in range(pages)]
        self.jitter = [rng.uniform(.85, 1.15) for _ in range(pages)]
        self.now = self.writer_free = 0.
        self.inflight = self.peak = self.rejected = self.violations = 0
        self.windows = [deque() for _ in range(POOLS)]
        self.saved = bytearray(pages)
        self.events = []
        self.sequence = count()
        self.latencies = []
        self.busy_seconds = 0.

    def schedule(self, when, action):
        heappush(self.events, (when, next(self.sequence), action))

    def advance(self, deadline, stop=lambda: False):
        if deadline < self.now:
            raise ValueError("Time cannot move backwards")
        while self.events and self.events[0][0] <= deadline:
            self.now = self.events[0][0]
            while self.events and self.events[0][0] == self.now:
                heappop(self.events)[2]()
            if stop():
                return
        self.now = deadline

    def send(self, page, pool, done):
        start = self.now
        self.inflight += 1
        self.peak = max(self.peak, self.inflight)
        window = self.windows[pool]
        while window and window[0] <= start - 60:
            window.popleft()
        limited = len(window) >= RPM
        self.violations += int(limited)
        window.append(start)
        brownout = self.case == "throttle" and 210 <= start < 255 and pool in self.slow

        def finish():
            self.inflight -= 1
            self.busy_seconds += self.now - start
            if limited or brownout:
                self.rejected += 1
                until = 255 if brownout else window[0] + 60
                done(429, 0, max(0., until - self.now))
                return
            if self.saved[page]:
                raise AssertionError(f"Duplicate commit for page {page}")
            self.saved[page] = 1
            self.latencies.append(self.now - start)
            done(200, self.rows[page], 0.)

        if limited or brownout:
            self.schedule(start + .05, finish)
            return

        base = 2.
        if self.case == "fast":
            base = 1.
        elif self.case == "slow":
            base = 3.
        elif self.case == "shift":
            base = 3.5 if 180 <= start < 420 else 1.
        elif self.case == "mixed":
            base = 6. if pool in self.slow else 1.
        elif self.case == "congestion":
            # Convex processing penalty for a shared overloaded backend.
            base = 1.5 + .004 * max(0, self.inflight - 36) ** 2
        arrival = start + base * self.jitter[page]
        if self.case == "outage" and 210 <= arrival < 250:
            # Transport holds responses until recovery; no packets are lost.
            arrival = 250.

        def receive():
            service = self.rows[page] / 32000
            self.writer_free = max(self.now, self.writer_free) + service
            self.schedule(self.writer_free, finish)

        self.schedule(arrival, receive if self.case == "writer" else finish)
