"""Two independent virtual-time workloads. No network or credentials."""
import random
import numpy as np
from simulation.api import PageAPI

WIRE = ['cold','warm','drift','noise','slow','congestion','writer','fault','sip','queue','slowdown','recovery']
FIFO = 'base warm tail mixed server cpu disk dense jump'.split()

def make_link(scene,seed,n,part):
    rnd=random.Random(seed*100+part)
    rows=[rnd.choice([500,2000,3500,5000]) for i in range(n)]
    service=[.55+x/3100+rnd.uniform(.05,.65) for x in rows]
    if scene=='slow' or (scene=='drift' and part==0):
        service=[rnd.uniform(2.5,3.4) for x in rows]
    if scene in ('sip','queue','slowdown','recovery'):
        service=[(.11+x/9500)*rnd.lognormvariate(0,.42) for x in rows]
        if scene=='slowdown':
            service=[x*(3.7 if k>=n//2 else 1.) for k,x in enumerate(service)]
        if scene=='recovery':
            service=[x*(2.8 if k<n//3 else 1.) for k,x in enumerate(service)]
    if scene=='noise':
        service=[x*(rnd.uniform(3,6) if rnd.random()<.1 else rnd.uniform(.55,1.25)) for x in service]
    costs=[rnd.uniform(.65,1.65) for _ in range(80)]
    return rows,service,costs

class Wire(PageAPI):
    def __init__(self,scene,seed,n,part,clock=0.,warm=0):
        super().__init__('writer' if scene=='writer' else 'fast',seed,n)
        self.rows,self.jitter,self.costs=make_link(scene,seed,n,part)
        self.now=clock
        self.scene=scene
        self.part=part
        self.warm=warm
        self.connects=0
        self.failed=set()
        self.sendtimes=[[] for _ in range(8)]
        self.last=clock
    def send(self,page,pool,done):
        self.last=self.now
        q=self.sendtimes[pool]
        if len(q)>=192:assert self.now-q[-192]>=60-1e-7
        if q:assert self.now-q[-1]>=60/192-1e-7
        q.append(self.now)
        self.cost=0.
        if self.inflight>=self.warm:
            self.cost=self.costs[self.warm]
            self.warm+=1
            self.connects+=1
        width=self.inflight+1
        base=self.jitter[page]
        penalty=.005*max(0,width-36)**2
        if self.scene=='slow' or (self.scene=='drift' and not self.part):penalty=0.
        if self.scene=='congestion':penalty=.014*max(0,width-32)**2
        if self.scene=='drift' and self.part:penalty=.012*max(0,width-34)**2
        if self.scene=='queue':penalty=.042*max(0,width-13)
        if self.scene=='writer':penalty=0.
        self.jitter[page]=base+self.cost+penalty
        fail=(self.scene=='fault' and (page%223==96 or page==len(self.rows)-2) and page not in self.failed)
        def receive(status,rows,delay):
            if fail:
                self.failed.add(page); self.saved[page]=0; self.latencies.pop()
                done(429,0,1.5)
            else:done(status,rows,delay)
        super().send(page,pool,receive)
        self.jitter[page]=base

def data(s,n,h,part=0):
    g=np.random.default_rng([h,part])
    rows=g.choice([500,1500,2500,4500],n)
    jitter=.72 if s=='tail' else .22
    delay=(.64+rows/5100)*g.lognormal(-jitter*jitter/2,jitter,n)
    if s=='jump':delay[n//2:]*=2.5
    if s=='dense':rows*=4
    net=rows/(30000 if s=='server' else 200000)
    cpu=rows/(39000 if s=='cpu' else 290000)
    write=rows/(26000 if s=='disk' else 160000)
    x=np.ascontiguousarray(np.stack([delay,net,cpu,write,g.uniform(.45,1.6,n),rows],1))
    mult=np.array([.65,.8,1,1,1.3,2,4,5]) if s=='mixed' else np.ones(8)
    return x,mult,40 if s=='warm' else 0

class Tandem(PageAPI):
    """Propagation, then FIFO shared transfer, CPU and write stations."""

    def __init__(self, scene, seed, n):
        super().__init__("fast", seed, n)
        self.x, self.m, self.warm = data(scene, n, seed)
        self.rows = self.x[:, 5].astype(int).tolist()
        self.free = [0.] * 3

    def send(self, page, pool, done):
        start = self.now
        self.cost = float(self.x[page, 4]) if self.inflight >= self.warm else 0.
        self.inflight += 1
        self.warm = max(self.inflight, self.warm)

        def finish():
            assert not self.saved[page]
            self.saved[page] = 1
            self.inflight -= 1
            self.latencies.append(self.now - start)
            done(200, self.rows[page], 0.)

        def arrive():
            a = self.now
            for i in range(3):
                a = max(a, self.free[i]) + self.x[page, i+1]
                self.free[i] = a
            self.schedule(float(a), finish)

        self.schedule(float(start + self.x[page, 0]*self.m[pool] + self.cost), arrive)
