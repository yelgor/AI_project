"""Seeded packet-queue abstraction driven by measured Sionna RSSI.

This is a toy packet model, not a modem, measured network, or Sionna PHY.
"""
from collections import deque
import math
import random


class PacketLink:
    def __init__(self, start_s, threshold_dbm, seed=911, rate_hz=4., queue_limit=256, retries=3):
        self.next_slot=float(start_s)+1./rate_hz
        self.period=1./rate_hz
        self.threshold=float(threshold_dbm)
        self.queue_limit=queue_limit
        self.retries=retries
        self.rng=random.Random(seed)
        self.queue=deque()
        self.signal=None
        self.generated=0;self.delivered=0;self.dropped=0;self.attempts=0
        self.delay_sum=0.;self.delay_max=0.

    def update(self, now, signal):
        # Each slot generates one packet and allows at most two attempts, based
        # on the last observed RSSI. Spare capacity can drain a blackout queue.
        while self.next_slot<=now+1e-9:
            t=self.next_slot;self.generated+=1
            if len(self.queue)>=self.queue_limit:self.dropped+=1
            else:self.queue.append([t,0])
            for _ in range(2):
                if not self.queue or self.signal is None:break
                x=max(-40.,min(40.,(self.signal-self.threshold)/3.))
                probability=1./(1.+math.exp(-x));self.attempts+=1
                packet=self.queue[0];packet[1]+=1
                if self.rng.random()<probability:
                    self.queue.popleft();delay=t-packet[0];self.delivered+=1
                    self.delay_sum+=delay;self.delay_max=max(self.delay_max,delay)
                elif packet[1]>=self.retries:
                    self.queue.popleft();self.dropped+=1
            self.next_slot+=self.period
        self.signal=signal
        return self.metrics()

    def metrics(self):
        return {'generated':self.generated,'delivered':self.delivered,'dropped':self.dropped,
                'queued':len(self.queue),'attempts':self.attempts,
                'mean_delay_s':self.delay_sum/self.delivered if self.delivered else None,
                'max_delay_s':self.delay_max if self.delivered else None}
