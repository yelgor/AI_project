#!/usr/bin/env python3
"""Plot real Gazebo poses, Sionna samples, and simulated packet events from a ZIP."""
import argparse
import json
from pathlib import Path
import zipfile
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.patches import Rectangle
from matplotlib.transforms import Affine2D
import numpy as np


def load(path):
    with zipfile.ZipFile(path) as z:
        def read(name):
            match=[n for n in z.namelist() if n.endswith('/'+name)]
            if len(match)!=1:raise ValueError('Archive lacks unique '+name)
            return z.read(match[0])
        return json.loads(read('scenario.json')),json.loads(read('manifest.json')),[json.loads(x) for x in read('timeline.jsonl').splitlines()]


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('archive',type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
    scene,manifest,events=load(a.archive);poses=[e for e in events if e['kind']=='pose'];obs=[e for e in events if e['kind']=='observation'];packets=[e for e in events if e['kind']=='packet_model']
    if not poses or not obs:raise ValueError('Run needs recorded Gazebo poses and radio samples')
    t0=poses[0]['sim_time_s'];t=lambda e:e['sim_time_s']-t0
    plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    fig=plt.figure(figsize=(15,8.5),facecolor='#f4f7f5',layout='constrained');gs=fig.add_gridspec(2,2,width_ratios=[1.15,1])
    ax=fig.add_subplot(gs[:,0]);rx=fig.add_subplot(gs[0,1]);px=fig.add_subplot(gs[1,1])
    for obj in scene['objects']:
        if obj['center'][2]+obj['size'][2]/2<=.01:continue
        x,y=obj['center'][:2];w,h=obj['size'][:2];r=Rectangle((x-w/2,y-h/2),w,h,facecolor='#9baaa1',edgecolor='#61766c',alpha=.8)
        r.set_transform(Affine2D().rotate_around(x,y,obj['yaw_rad'])+ax.transData);ax.add_patch(r)
    xy=np.array([e['pose']['position'][:2] for e in poses]);points=xy.reshape(-1,1,2);segments=np.concatenate([points[:-1],points[1:]],axis=1)
    lines=LineCollection(segments,cmap='viridis',linewidth=3,norm=plt.Normalize(0,max(t(poses[-1]),.1)));lines.set_array(np.array([t(e) for e in poses[:-1]]));ax.add_collection(lines)
    ax.scatter(*xy[0],s=110,c='#2c9d8f',edgecolors='white',zorder=5,label='Старт');ax.scatter(*xy[-1],s=110,marker='*',c='#e47b39',edgecolors='white',zorder=6,label='Кінець запису')
    for i,g in enumerate(manifest['config']['route']):ax.scatter(*g[:2],marker='x',s=75,c='#e47b39');ax.annotate(f'Ц{i+1}',g[:2],xytext=(5,5),textcoords='offset points',fontsize=9)
    first=scene['tx']['position'];ax.scatter(*first[:2],marker='^',s=95,c='#e47b39',label='Передавач',zorder=5)
    probe_label=True
    for e in events:
        if e['kind']=='transmitter_position' and e['position']!=first:ax.scatter(*e['position'][:2],marker='^',s=95,c='#a74f2a',zorder=5)
        if e['kind']=='exploration_measurement':
            ax.scatter(*e['position'][:2],marker='P',s=75,c='#9b56d0',zorder=7,label='Додатковий показ' if probe_label else None);probe_label=False
    relay=manifest['config'].get('relay_position')
    if relay:ax.scatter(*relay[:2],marker='D',s=70,c='#7654bb',label='Ретранслятор',zorder=5)
    ax.autoscale();ax.set_aspect('equal');ax.set_title('Проєкція траєкторії Gazebo на XY',loc='left',weight='bold');ax.set(xlabel='X, м',ylabel='Y, м');ax.grid(alpha=.15);ax.legend(loc='lower left',fontsize=9);fig.colorbar(lines,ax=ax,label='Час місії, с',shrink=.74)
    xs=[t(e) for e in obs];measure=[e['measurement'] for e in obs];rx.plot(xs,[m.get('rssi_dbm',np.nan) if m.get('rssi_dbm') is not None else np.nan for m in measure],color='#18786e',lw=1.8,label='Обраний канал');rx.plot(xs,[m.get('direct_rssi_dbm',np.nan) if m.get('direct_rssi_dbm') is not None else np.nan for m in measure],color='#c7804e',lw=1,alpha=.7,label='Прямий канал');rx.axhline(manifest['config']['q_safe_dbm'],color='#cf5a57',ls='--',lw=1,label='Поріг')
    for e in events:
        if e['kind']=='transmitter_position' and e['position']!=first:rx.axvline(t(e),color='#8055a1',ls=':',lw=1.4,label='Зміна Tx')
    rx.set_title('Радіосигнал Sionna RT',loc='left',weight='bold');rx.set(xlabel='Час місії, с',ylabel='RSSI, dBm');rx.grid(alpha=.15);rx.legend(loc='best',fontsize=8)
    if packets:
        tt=[t(e) for e in packets]
        for key,color,label in [('delivered','#18786e','Доставлено'),('queued','#bc8d30','У черзі'),('dropped','#ca5b58','Втрачено')]:px.plot(tt,[e['metrics'][key] for e in packets],lw=2,color=color,label=label)
        px.legend(loc='best',fontsize=8)
    px.set_title('Спрощена модель черги пакетів',loc='left',weight='bold');px.set(xlabel='Час місії, с',ylabel='Кількість пакетів');px.grid(alpha=.15)
    m=manifest.get('metrics',{});fig.suptitle(f"HUSKY A200 · 3D-місія в складному середовищі\n{m.get('goals_reached',0)}/{m.get('goals_total',0)} цілей · {m.get('duration_sim_s',0):.1f} sim с · без зв’язку {m.get('outage_s',0):.1f} с",fontsize=17,weight='bold',color='#17372f')
    fig.text(.5,.006,'Запис поз Gazebo та вимірювань Sionna RT; пакети — окрема стохастична модель, не реальна мережа.',ha='center',fontsize=9,color='#52675e')
    a.output.parent.mkdir(parents=True,exist_ok=True);fig.savefig(a.output,dpi=150,facecolor=fig.get_facecolor());plt.close(fig)
    print('Saved',a.output)

if __name__=='__main__':main()
