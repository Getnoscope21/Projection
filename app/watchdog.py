"""Decide when the engine needs (re)starting.

The engine reads the PC's network address once, when it starts. After the address
changes, or after sleep, devices may no longer find it until it is restarted.
This module holds only the decisions, so they can be tested without a window.
"""
import socket

SLEEP_GAP = 30          # seconds without a check that mean the PC was asleep
CRASH_WINDOW = 60       # seconds
MAX_CRASH_RESTARTS = 3  # within CRASH_WINDOW


def local_addresses() -> frozenset:
    """The IPv4 address of the default route, or nothing if there is none.

    The engine only advertises an adapter that has a gateway, so this matches it.
    Virtual adapters are ignored, as is IPv6, which rotates often.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))     # picks a route; sends nothing
            address = probe.getsockname()[0]
        except OSError:
            return frozenset()
    if address.startswith(("127.", "169.254.", "0.")):
        return frozenset()
    return frozenset([address])


class Watchdog:
    def __init__(self):
        self.addresses = frozenset()  # as they were when the engine started
        self.last_check = None
        self.stale = False            # a restart is due once nobody is connected
        self.crashes = []
        self.previous = None          # addresses seen at the last check

    def started(self, addresses: frozenset) -> None:
        self.addresses = self.previous = addresses
        self.last_check = None        # time spent stopped is not sleep
        self.stale = False

    def check(self, now: float, addresses: frozenset, connected: bool) -> str:
        """Call regularly while the engine runs. Returns "restart" or ""."""
        slept = self.last_check is not None and now - self.last_check > SLEEP_GAP
        self.last_check = now
        # Let the network settle: want the same answer twice, and not just woken.
        settled = bool(addresses) and addresses == self.previous and not slept
        self.previous = addresses
        if slept or (addresses and addresses != self.addresses):
            self.stale = True
        if self.stale and settled and not connected:
            self.stale = False
            return "restart"
        return ""

    def may_restart_after_crash(self, now: float) -> bool:
        self.crashes = [t for t in self.crashes if now - t < CRASH_WINDOW]
        if len(self.crashes) >= MAX_CRASH_RESTARTS:
            return False
        self.crashes.append(now)
        return True
