"""Shared record of takeovers. It is how a host notices that the chip was reset.

A reset puts the chip back to owner 0, epoch 0, and forgets everything. Later takeovers raise the epoch again,
so the epoch alone cannot reveal it. Every host therefore writes down each takeover BEFORE making it: what the
chip said, and the new owner (a random number) and epoch. A job is safe to reason about only if logged takeovers
lead from the owner and epoch it was sent under to the ones the chip shows now, with no fresh start in between.

Keep the log where the jobs are kept. It must be as durable as they are, and visible to every host at once.
"""
import json, os

class TakeoverLog:
    """Kept in a file if `path` is given, else in memory. For other storage, override `append` and `entries`."""
    def __init__(self, path=None): self.path, self.mem = path, []

    def append(self, before, after):
        """Must not return until the entry is safe."""
        if self.path is None: self.mem.append((tuple(before), tuple(after))); return
        new = not os.path.exists(self.path)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:                                              # the leading newline ends a line that a crash cut short
            line = b"\n" + json.dumps([before, after]).encode() + b"\n"
            if os.write(fd, line) != len(line): raise OSError("takeover log: short write")
            os.fsync(fd)
        finally: os.close(fd)
        if new:
            d = os.open(os.path.dirname(os.path.abspath(self.path)), os.O_RDONLY)
            try: os.fsync(d)
            finally: os.close(d)

    def entries(self):
        if self.path is None: return list(self.mem)
        out = []
        try: text = open(self.path).read()
        except FileNotFoundError: return out
        for l in text.splitlines():
            try: (a, b), (c, d) = json.loads(l)
            except ValueError: continue                   # cut short by a crash, so that takeover was never made
            out.append(((a, b), (c, d)))
        return out

    def unbroken(self, start, now):
        """True only if the chip cannot have been reset since `start`. Both are (owner, epoch)."""
        log = self.entries(); at = None
        for before, after in log:
            if at is None:
                if after == start: at = {start}           # the takeover the job was sent under
            elif before[1] == 0: return False             # someone found the chip freshly reset
            elif before in at: at.add(after)              # a set: a takeover that lost the race is logged too
        return at is not None and now in at
