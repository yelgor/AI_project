#!/usr/bin/env python3
"""Visualise the evaluation-only route audit; never used for navigation."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.audit_radio_routes import read_reference, graph


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--audit', type=Path, default=Path('research/shadow-a-route-audit.json'))
    p.add_argument('--archive', type=Path, default=Path('examples/experiments/shadow-benchmark/baseline-100.zip'))
    p.add_argument('--output', type=Path, default=Path('research/shadow-a-route-audit.png'))
    args = p.parse_args()
    audit = json.loads(args.audit.read_text())
    manifest, scene, rows, reference_hash = read_reference(args.archive, audit['field'])
    if manifest['radio_field_sha256'] != audit['radio_field_sha256'] or reference_hash != audit['reference_sha256']:
        raise ValueError('Audit and reference differ')
    rows, _, _, _, _ = graph(scene, rows, audit['height_m'], audit['grid_step_m'], audit['clearance_m'])
    fig, (ax, profile) = plt.subplots(1, 2, figsize=(13, 6), constrained_layout=True)
    finite = [r for r in rows if r['rssi_dbm'] is not None]
    dots = ax.scatter([r['position_m'][0] for r in finite], [r['position_m'][1] for r in finite],
                      c=[r['rssi_dbm'] for r in finite], cmap='RdYlGn', vmin=-80, vmax=-25, s=65, marker='s', alpha=.7)
    fig.colorbar(dots, ax=ax, label='RSSI Sionna, dBm', shrink=.8)
    for obj in scene['objects']:
        low, high = obj['center'][2]-obj['size'][2]/2, obj['center'][2]+obj['size'][2]/2
        if low >= .8 or high <= .05: continue
        x, y = obj['center'][:2]; w, h = obj['size'][:2]; a = obj['yaw_rad']
        c, s = np.cos(a), np.sin(a)
        corners = [(x+c*dx-s*dy, y+s*dx+c*dy) for dx,dy in [(-w/2,-h/2),(w/2,-h/2),(w/2,h/2),(-w/2,h/2)]]
        ax.add_patch(Polygon(corners, color='0.25', alpha=.9))
    for key, label, color, style in [('ordinary_grid_route','Геометричний шлях','navy','-'),
                                      ('oracle_sampled_good_route','Еталонний шлях (oracle)','darkorange','--')]:
        route = audit[key]
        if route is None: continue
        points = np.array([r['xy_m'] for r in route['samples']]); values = [r['rssi_dbm'] for r in route['samples']]
        ax.plot(points[:,0], points[:,1], style, color=color, lw=2.8, label=f'{label}: {route["length_m"]:g} м')
        profile.plot(np.arange(len(values))*audit['grid_step_m'], values, style, color=color, lw=2, label=label)
    for pt, label in [(audit['start_xy_m'], 'Старт'), (audit['goal_xy_m'], 'Ціль')]:
        ax.scatter(*pt, color='black', s=80, zorder=5); ax.annotate(label, pt, xytext=(5,7), textcoords='offset points', weight='bold')
    ax.set(xlabel='X, м', ylabel='Y, м', title='Записана сітка Sionna: '+audit['field'], aspect='equal')
    ax.grid(alpha=.2); ax.legend(loc='lower left')
    profile.axhline(audit['threshold_dbm'], color='red', lw=1, label=f'Поріг {audit["threshold_dbm"]:g} dBm')
    profile.set(xlabel='Довжина на ґратці, м', ylabel='RSSI, dBm', title='Лише значення у вузлах сітки')
    profile.grid(alpha=.3); profile.legend(); fig.suptitle('Офлайн-перевірка сценарію: еталон не доступний агенту')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=150)


if __name__ == '__main__': main()
