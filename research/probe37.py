"""Disposable CPython fixture only. Measure collections process-wide."""
import gc
from phase37 import threshold


def resident37():
    with open("/proc/self/status") as stream:
        return next(int(s.split()[1]) for s in stream if s.startswith("VmRSS:"))


class MeasuredPlacement(Placement):
    def __init__(self,stack,policy):
        super().__init__(stack,policy)
        self.original = gc.get_threshold()
        self.events = None
        assert gc.isenabled()
        self.frozen = 0
        if policy.natural:
            # Exclude only startup objects, before services and carts exist.
            # Keep any existing runtime freeze intact. The disposable
            # interpreter exits immediately after this run.
            if not gc.get_freeze_count():
                gc.freeze()
                stack.callback(gc.unfreeze)
            self.frozen = gc.get_freeze_count()
            assert self.frozen>0
        stack.callback(gc.set_threshold,*self.original)
        gc.callbacks.append(self.record)
        stack.callback(gc.callbacks.remove,self.record)

    def record(self,phase,info):
        if self.events is None:
            return
        if phase=="start":
            self.started = clock()
        else:
            self.events.append([self.started,clock(),info["generation"],info["collected"]])

    def group(self,index):
        sync,tags = super().group(index)
        gc.set_threshold(*threshold(self.original,tags["mode"]))
        tags.update(natural=self.policy.natural,frozen_startup=self.frozen,original=self.original,thresholds=gc.get_threshold(),rss_before=resident37())
        self.events = []
        self.started = tags["observing"] = clock()
        return sync,tags

    def finish_group(self,tags):
        assert gc.isenabled() and gc.get_threshold()==tags["thresholds"]
        events,self.events = self.events,None
        tags.update(events=events,observed_until=clock(),rss_after=resident37())
        # The initial experiment forced collection to isolate groups. In the
        # follow-up keep natural collection and report cross-group carryover.
        if self.policy.natural:
            tags.update(cleanup=None,rss_clean=None)
            gc.set_threshold(*self.original)
            return
        # Clear residual cycles between modes equally, after all foreground results.
        # Report this pause separately, including it in the group cycle time.
        start = clock()
        collected = gc.collect()
        end = clock()
        gc.set_threshold(*self.original)
        tags.update(cleanup=[start,end,collected],rss_clean=resident37())


Placement = MeasuredPlacement
