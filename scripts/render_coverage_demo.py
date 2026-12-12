#!/usr/bin/env python3
"""Render recorded grid episodes; no robot or solver is started."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, FFMpegWriter
from matplotlib.patches import Polygon

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.audit_radio_routes import read_reference

METHODS=[('geometric','Геометричний','#2d5f99'),('reactive','Реактивне повернення','#b85b39'),
         ('gpr_cost','GPR + невизначеність','#7956a1'),('learned','Навчена політика','#16845a')]
MODES={'mission':'рух до цілі','return':'повернення','goal':'ціль досягнуто',
       'timeout':'час вичерпано','failed':'помилка'}
ACTIONS={'shortest_geometry':'геометричний крок','return_to_measured_good':'до відомого зв’язку',
         'gpr_cost_replan':'перепланування за GPR','learned_waypoint':'ціль за політикою'}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=Path,required=True);p.add_argument('--records',type=Path,required=True)
    p.add_argument('--field',required=True);p.add_argument('--case',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--fps',type=int,default=3);args=p.parse_args()
    manifest,scene,_,_=read_reference(args.archive,args.field)
    traces={method:[json.loads(line) for line in (args.records/f'{args.field}-{args.case}-{method}.jsonl').read_text().splitlines()]
            for method,_,_ in METHODS}
    if not all(traces.values()):raise ValueError('Missing episode')
    fig=plt.figure(figsize=(12,8),constrained_layout=True);grid=fig.add_gridspec(3,2,height_ratios=[1,1,.72])
    axes=[fig.add_subplot(grid[i//2,i%2]) for i in range(4)];signal=fig.add_subplot(grid[2,:]);artists={}
    for ax,(method,label,color) in zip(axes,METHODS):
        for obj in scene['objects']:
            low=obj['center'][2]-obj['size'][2]/2;high=obj['center'][2]+obj['size'][2]/2
            if low>=.8 or high<=.05:continue
            x,y=obj['center'][:2];w,h=obj['size'][:2];angle=obj['yaw_rad'];c,s=np.cos(angle),np.sin(angle)
            coords=[(x+c*dx-s*dy,y+s*dx+c*dy) for dx,dy in [(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]]
            ax.add_patch(Polygon(coords,closed=True,facecolor='#7b8580',edgecolor='#414b45'))
        trace=traces[method];start=trace[0]['position_m'];end=next((r['position_m'] for r in trace if r['mode']=='goal'),None)
        ax.scatter(*scene['tx']['position'][:2],marker='*',s=100,color='#d68e15',label='Tx')
        ax.scatter(*start,marker='o',s=40,color='#2e8060',label='Старт')
        # Goal is shared across methods and comes from summary, never an RF reference.
        summary=json.loads((args.records/'summary.json').read_text())
        case=next(c for c in summary['cases'] if c['id']==args.case)
        ax.scatter(*case['goal'],marker='X',s=55,color='#171717',label='Ціль',zorder=10)
        trail,=ax.plot([],[],color=color,lw=2.5);robot,=ax.plot([],[],'o',color=color,ms=8)
        label_artist=ax.text(.98,.98,'',transform=ax.transAxes,va='top',ha='right',fontsize=8,
            bbox={'facecolor':'white','alpha':.75,'edgecolor':'none'})
        ax.set(title=label,xlim=(-7.6,7.6),ylim=(-6.6,6.6),aspect='equal');ax.grid(alpha=.16)
        artists[method]=(trail,robot,label_artist)
    handles=[]
    for method,label,color in METHODS:
        line,=signal.plot([],[],color=color,lw=1.7,label=label);handles.append((method,line))
    signal.axhline(-47,color='#b52222',ls='--',lw=1,label='−47 dBm')
    signal.set(xlim=(0,max(len(t) for t in traces.values())*2),ylim=(-110,-15),xlabel='Модельний час, с',ylabel='RSSI, dBm')
    signal.grid(alpha=.2);signal.legend(loc='lower left',ncol=3,fontsize=8)
    fig.suptitle(f'{args.field} · {args.case} • Sionna RT: записані вузли • ґратка, не Gazebo/Nav2\n'
                 '★ передавач · зелена точка — старт · × ціль · рухома точка — робот',fontsize=12)
    def update(frame):
        for method,label,color in METHODS:
            rows=traces[method][:min(frame+1,len(traces[method]))];pts=np.array([r['position_m'] for r in rows]);last=rows[-1]
            trail,robot,text=artists[method];trail.set_data(pts[:,0],pts[:,1]);robot.set_data([pts[-1,0]],[pts[-1,1]])
            value=last['rssi_dbm'];value_text='немає' if value is None else f'{value:.1f} dBm'
            mode=MODES.get(last['mode'],last['mode']);action=ACTIONS.get(last['action'],last['action'] or '—')
            text.set_text(f'крок {last["step"]} · RSSI {value_text}\nстан: {mode}\nдія: {action}')
        for method,line in handles:
            rows=traces[method][:min(frame+1,len(traces[method]))]
            line.set_data([i*2 for i in range(len(rows))],[r['rssi_dbm'] if r['rssi_dbm'] is not None else np.nan for r in rows])
        return []
    args.output.parent.mkdir(parents=True,exist_ok=True)
    movie=FuncAnimation(fig,update,frames=max(len(t) for t in traces.values()),interval=1000/args.fps,blit=False)
    movie.save(args.output,writer=FFMpegWriter(fps=args.fps,codec='libx264',extra_args=['-pix_fmt','yuv420p']))
    plt.close(fig)

if __name__=='__main__':main()
