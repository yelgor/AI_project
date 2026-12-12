#!/usr/bin/env python3
"""Render an existing Gazebo/Sionna timeline; never moves or starts the robot."""
import argparse
import json
from pathlib import Path
import zipfile
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, FFMpegWriter
from matplotlib.patches import Polygon


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--fps',type=int,default=4)
    p.add_argument('--sim-seconds-per-frame',type=float,default=.8);args=p.parse_args()
    with zipfile.ZipFile(args.archive) as z:
        def read(suffix):
            matches=[n for n in z.namelist() if n.endswith('/'+suffix)]
            if len(matches)!=1:raise ValueError('Archive missing or ambiguous: '+suffix)
            return z.read(matches[0])
        scene=json.loads(read('scenario.json'));manifest=json.loads(read('manifest.json'))
        timeline=[json.loads(line) for line in read('timeline.jsonl').splitlines()]
    poses=[e for e in timeline if e['kind']=='pose'];observations=[e for e in timeline if e['kind']=='observation']
    if not poses or not observations:raise ValueError('Recording has no pose or radio measurements')
    start=min(e['sim_time_s'] for e in timeline);end=max(e['sim_time_s'] for e in timeline)
    frames=np.arange(start,end+args.sim_seconds_per_frame,args.sim_seconds_per_frame)
    fig,(ax,chart)=plt.subplots(1,2,figsize=(12,6),constrained_layout=True)
    for obj in scene['objects']:
        low=obj['center'][2]-obj['size'][2]/2;high=obj['center'][2]+obj['size'][2]/2
        if low>=.8 or high<=.05:continue
        x,y=obj['center'][:2];w,h=obj['size'][:2];a=obj['yaw_rad'];c,s=np.cos(a),np.sin(a)
        points=[(x+c*dx-s*dy,y+s*dx+c*dy) for dx,dy in [(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]]
        ax.add_patch(Polygon(points,facecolor='#84918a',edgecolor='#46534b'))
    points=np.array([e['pose']['position'][:2] for e in poses]);margin=2
    xmin=min(points[:,0].min(),scene['tx']['position'][0])-margin;xmax=max(points[:,0].max(),scene['tx']['position'][0])+margin
    ymin=min(points[:,1].min(),scene['tx']['position'][1])-margin;ymax=max(points[:,1].max(),scene['tx']['position'][1])+margin
    for route in (e for e in timeline if e['kind']=='route'):
        target=route.get('target',{}).get('base')
        if target:xmin=min(xmin,target[0]-1);xmax=max(xmax,target[0]+1);ymin=min(ymin,target[1]-1);ymax=max(ymax,target[1]+1)
    ax.set(xlim=(xmin,xmax),ylim=(ymin,ymax),aspect='equal',xlabel='X, м',ylabel='Y, м',title='Фактична поза Gazebo та цілі Nav2')
    ax.grid(alpha=.2);ax.scatter(*scene['tx']['position'][:2],marker='*',s=140,color='#d18a0c',label='Tx')
    ax.scatter(*points[0],marker='o',s=55,color='#247d4c',label='Старт')
    trail,=ax.plot([],[],color='#23639d',lw=2,label='Шлях Husky');robot,=ax.plot([],[],'o',color='#db6c2d',ms=9)
    target,=ax.plot([],[],'x',color='#bd2548',ms=9,mew=2,label='Ціль Nav2')
    ax.legend(loc='lower right',fontsize=8)
    q=manifest['config']['q_safe_dbm'];chart.axhline(q,color='#bc3131',ls='--',lw=1,label=f'Поріг {q:g} dBm')
    rss,=chart.plot([],[],color='#23639d',lw=1.7,label='RSSI Sionna')
    chart.set(xlim=(0,max(1,end-start)),ylim=(-110,-10),xlabel='Симуляційний час, с',ylabel='RSSI, dBm',title='Отримані вимірювання')
    chart.grid(alpha=.2);chart.legend(loc='lower left')
    state=chart.text(.02,.98,'',transform=chart.transAxes,va='top',fontsize=10,
                     bbox={'facecolor':'white','alpha':.85,'edgecolor':'none'})
    fig.suptitle('Запис симуляції Gazebo · Husky A200 · Nav2 · Sionna RT',fontsize=14)
    def update(t):
        ps=[e for e in poses if e['sim_time_s']<=t];obs=[e for e in observations if e['sim_time_s']<=t]
        if ps:
            pos=np.array([e['pose']['position'][:2] for e in ps]);trail.set_data(pos[:,0],pos[:,1]);robot.set_data([pos[-1,0]],[pos[-1,1]])
        decisions=[e for e in timeline if e['kind'] in ('route','target') and e['sim_time_s']<=t]
        if decisions:
            coord=decisions[-1]['target']['base'];target.set_data([coord[0]],[coord[1]])
        if obs:
            rss.set_data([e['sim_time_s']-start for e in obs],
                [e['measurement']['rssi_dbm'] if e['measurement']['rssi_dbm'] is not None else np.nan for e in obs])
        modes=[e for e in timeline if e['kind']=='mode' and e['sim_time_s']<=t]
        mode=modes[-1]['mode'] if modes else '—';value=obs[-1]['measurement']['rssi_dbm'] if obs else None
        state.set_text(f't = {max(0,t-start):.1f} с\nстан: {mode}\nRSSI: {value:.1f} dBm' if value is not None else f't = {max(0,t-start):.1f} с\nстан: {mode}\nRSSI: немає')
        return []
    args.output.parent.mkdir(parents=True,exist_ok=True)
    movie=FuncAnimation(fig,update,frames=frames,interval=1000/args.fps,blit=False)
    movie.save(args.output,writer=FFMpegWriter(fps=args.fps,codec='libx264',extra_args=['-pix_fmt','yuv420p']))
    plt.close(fig)

if __name__=='__main__':main()
