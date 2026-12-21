"""Isolate timed requests in the Linux fixture before starting traffic."""
import multiprocessing as mp35
import os
import traceback


def serve35(pipe, sync, policy, arm):
    ready, begin, published = sync
    try:
        # Each process opens its own Django connections in adaptive().
        assert all(c.connection is None for c in connections.all())
        pipe.send(os.getpid())
        while True:
            job = pipe.recv()
            if job is None:
                break
            index, cid, profile, initial, published.deadline = job
            assert policy.modes[index]=="processes"
            result = adaptive(cid, profile, initial, ready, begin, published,
                              **policy.options(arm,index))
            pipe.send((os.getpid(), result))
    except Exception:
        ready.abort()
        begin.abort()
        traceback.print_exc()
        raise
    finally:
        connections.close_all()
        pipe.close()


def stop35(proc, pipe):
    try:
        if proc.is_alive():
            pipe.send(None)
    except OSError:
        pass
    finally:
        pipe.close()
        proc.join(5)
        if proc.is_alive():
            proc.terminate()
            proc.join(5)


class Placement:
    def __init__(self, stack, policy):
        # Test-only prefork in the single-threaded disposable Django shell.
        import threading
        assert threading.active_count()==1
        connections.close_all()
        local13.__dict__.clear()
        ctx = mp35.get_context("fork")
        n = len(policy.ARMS)
        self.sync = ctx.Barrier(n), ctx.Barrier(n+1), ctx.Event()
        self.workers = {}
        self.policy = policy
        for arm in policy.TIMED:
            parent, remote = ctx.Pipe()
            proc = ctx.Process(target=serve35,args=(remote,self.sync,policy,arm))
            proc.start()
            remote.close()
            stack.callback(stop35,proc,parent)
            assert parent.poll(60) and parent.recv()==proc.pid
            self.workers[arm] = proc, parent

    def group(self,index):
        self.sync[2].clear()
        return self.sync, dict(mode=self.policy.modes[index], coordinator=os.getpid(),
                               repeat=self.policy.repeat)

    def request(self,index,cid,profile,initial,arm):
        ready, begin, published = self.sync
        sent = clock()
        if self.policy.modes[index]=="threads":
            result = adaptive(cid,profile,initial,ready,begin,published,
                              **self.policy.options(arm,index))
            worker = os.getpid()
        else:
            proc, pipe = self.workers[arm]
            pipe.send((index,cid,profile,initial,published.deadline))
            if not pipe.poll(360):
                raise TimeoutError("Unknown checkout outcome; do not retry")
            worker,result = pipe.recv()
            assert worker==proc.pid
        result.update(received=clock(),sent=sent,worker=worker)
        return result
