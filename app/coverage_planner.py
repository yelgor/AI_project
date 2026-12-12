"""Turn causal grid-policy decisions into Nav2 waypoint candidates.

This adapter reads geometry and acquired measurements only; it never loads an
RF reference map. Nav2 still validates and executes every returned candidate.
"""
import hashlib
import json
import math
from pathlib import Path
import sys
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from app.navigation import free
from scripts.grid_mission_study import SOURCE_FILES, choose, posterior


def load_policy(relative):
    root=ROOT.resolve(); path=(root/relative).resolve()
    allowed=(root/'research').resolve(), (root/'.runtime'/'models').resolve()
    if not any(path.is_relative_to(p) for p in allowed):
        raise ValueError('Policy must be inside research/ or .runtime/models/')
    payload=path.read_bytes(); model=json.loads(payload)
    if model.get('format_version')!=1 or model.get('algorithm')!='cross_entropy_linear_waypoint_policy':
        raise ValueError('Unsupported waypoint policy artifact')
    expected={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in SOURCE_FILES}
    if model.get('source_sha256')!=expected:raise ValueError('Waypoint policy source hashes do not match')
    weights=np.asarray(model.get('weights'),dtype=float)
    if weights.shape!=(10,) or not np.isfinite(weights).all():raise ValueError('Invalid waypoint weights')
    return model,hashlib.sha256(payload).hexdigest()


class CoverageGraph:
    def __init__(self, scene, bounds, goal, model, height):
        self.step=1.;self.tx=scene['tx']['position'];self.config=dict(model['configuration'])
        self.config['height_m']=height
        xmin,ymin,xmax,ymax=bounds
        if (math.floor((xmax-xmin)/self.step)+1)*(math.floor((ymax-ymin)/self.step)+1)>1600:
            raise ValueError('Coverage waypoint grid limited to 1600 cells')
        self.coords=[]
        for iy in range(math.floor((ymax-ymin)/self.step)+1):
            for ix in range(math.floor((xmax-xmin)/self.step)+1):
                x,y=round(xmin+ix*self.step,6),round(ymin+iy*self.step,6)
                if free(scene,x,y,.56):self.coords.append((x,y))
        if not self.coords:raise ValueError('Coverage waypoint grid has no free cells')
        index={p:i for i,p in enumerate(self.coords)}
        self.neighbors=[[] for _ in self.coords];ii=[];jj=[]
        for i,(x,y) in enumerate(self.coords):
            for dx,dy in ((1,0),(0,1),(-1,0),(0,-1)):
                j=index.get((round(x+dx,6),round(y+dy,6)))
                if j is not None and all(free(scene,x+dx*t,y+dy*t,.56) for t in (.25,.5,.75)):
                    self.neighbors[i].append(j);ii.append(i);jj.append(j)
            self.neighbors[i].sort()
        self.goal=self.nearest(goal)
        if math.dist(self.coords[self.goal],goal[:2])>.75:raise ValueError('Mission goal not near a free grid node')
        adjacency=csr_matrix((np.ones(len(ii)),(ii,jj)),shape=(len(self.coords),len(self.coords)))
        self.dist=dijkstra(adjacency,indices=self.goal,directed=False)

    def nearest(self, point):
        return min(range(len(self.coords)),key=lambda i:math.dist(self.coords[i],point[:2]))


def decision(graph, method, observations, position, now, remaining_s, visited, rejected, weights, explore=False):
    if not observations:raise ValueError('Coverage policy needs a fresh radio measurement')
    cur=graph.nearest(position)
    if math.dist(graph.coords[cur],position[:2])>.9 or not math.isfinite(graph.dist[cur]):
        raise ValueError('Robot is not near a connected free waypoint')
    if cur==graph.goal:
        if method=='gpr_strict' and (observations[-1].get('rssi_dbm') is None or
                                    observations[-1]['rssi_dbm']<graph.config['q_dbm']):
            raise ValueError('No predicted safe path: goal measurement is below the threshold')
        return {'final':True,'position':list(position[:2]),'node':cur}
    rows=[r for r in observations if r.get('rssi_dbm') is not None]
    mean,std=posterior(graph,rows,cur)
    counts=np.zeros(len(graph.coords),dtype=int)
    for point in visited:counts[graph.nearest(point)]+=1
    measured={graph.nearest(r['position_m']) for r in observations}
    recent=[r['rssi_dbm'] for r in observations[-4:] if r.get('rssi_dbm') is not None]
    last=observations[-1]
    duration=0.
    for row in reversed(observations):
        value=row.get('rssi_dbm')
        if value is not None and value>=graph.config['q_dbm']:break
        duration=max(duration,now-row['available_at_sim_time_s'])
    state={'index':cur,'visits':counts,'measured':measured,'last_signal':last.get('rssi_dbm'),
           'recent':recent,'age':max(0.,now-last['available_at_sim_time_s'])/graph.config['step_s'],
           'outage':(duration/graph.config['step_s']+1 if last.get('rssi_dbm') is None or
                     last['rssi_dbm']<graph.config['q_dbm'] else 0),
           'remaining':min(graph.config['max_steps'],max(0.,remaining_s/graph.config['step_s'])),
           'recovering':False,'return_trail':[],'mu':mean,'sigma':std}
    options=[j for j in graph.neighbors[cur] if tuple(graph.coords[j]) not in rejected]
    original=graph.neighbors[cur];graph.neighbors[cur]=options
    try:
        if method=='gpr_strict':
            # A refusal is about the causal posterior only, not a proof that
            # no physically feasible radio route exists in the hidden field.
            safe=mean-graph.config['beta']*std>=graph.config['q_dbm']
            ii=[];jj=[]
            for i,neighbors in enumerate(graph.neighbors):
                if i!=cur and not safe[i]:continue
                for j in neighbors:
                    if safe[j]:ii.append(i);jj.append(j)
            edges=csr_matrix((np.ones(len(ii)),(ii,jj)),shape=(len(graph.coords),len(graph.coords)))
            distance,previous=dijkstra(edges,indices=cur,return_predecessors=True)
            if not math.isfinite(distance[graph.goal]):raise ValueError('No predicted safe path under the current GPR confidence bound')
            node=graph.goal
            while previous[node]!=cur:node=int(previous[node])
            reason='gpr_strict_safe_path'
        else:node,reason=choose(graph,method,state,weights)
    finally:graph.neighbors[cur]=original
    if node is None:raise ValueError('No reachable coverage waypoint candidate')
    probing=False
    if explore and method!='gpr_strict':
        # A local information-seeking detour: only unknown neighbors, no more
        # than one metre farther from the goal in graph distance. The model sees
        # acquired measurements, never the held-out RF reference.
        alternatives=[j for j in options if j not in measured and j!=node and
                      math.isfinite(graph.dist[j]) and graph.dist[j]<=graph.dist[cur]+graph.step]
        if alternatives:
            node=max(alternatives,key=lambda j:(std[j]-.5*max(0.,graph.dist[j]-graph.dist[cur]),-j))
            reason='uncertainty_probe';probing=True
    return {'final':False,'position':list(graph.coords[node]),'node':node,'reason':reason,
            'mean_dbm':float(mean[node]),'std_db':float(std[node]),
            'exploration':probing,'observation_count':len(observations)}
