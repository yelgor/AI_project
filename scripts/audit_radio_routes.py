#!/usr/bin/env python3
"""Offline route screening against a recorded Sionna grid. Never a controller."""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import zipfile

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.datasets import field_hash
from app.navigation import free


def read_reference(archive, field):
    """Read a reference nested in a campaign, verifying recorded scene identity."""
    with zipfile.ZipFile(archive) as campaign:
        matches = [n for n in campaign.namelist() if n.endswith('/reference/' + field + '.zip')]
        if len(matches) != 1:
            raise ValueError(f'Expected exactly one reference for {field}, found {len(matches)}')
        payload = campaign.read(matches[0])
    with zipfile.ZipFile(io.BytesIO(payload)) as ref:
        def read_one(suffix):
            names = [n for n in ref.namelist() if n.endswith('/' + suffix)]
            if len(names) != 1:
                raise ValueError('Ambiguous or missing ' + suffix)
            return ref.read(names[0])
        manifest = json.loads(read_one('manifest.json'))
        scene = json.loads(read_one('scenario.json'))
        rows = [json.loads(line) for line in read_one('measurements.jsonl').splitlines()]
    if manifest.get('kind') != 'grid' or manifest.get('status') != 'completed' or not manifest.get('parameters', {}).get('evaluation_only'):
        raise ValueError('Reference must be a completed evaluation-only grid')
    if field_hash(scene) != manifest.get('radio_field_sha256'):
        raise ValueError('Reference scene and RF hash differ')
    return manifest, scene, rows, hashlib.sha256(payload).hexdigest()


def graph(scene, rows, height, step, clearance):
    # Null RSSI is unknown, not good or a numerical floor. It remains in the
    # geometric graph, but is excluded from the all-sampled-good graph.
    rows = [r for r in rows if abs(r['position_m'][2] - height) < 1e-4
            and free(scene, *r['position_m'][:2], clearance=clearance)]
    if any(r['rssi_dbm'] is not None and not math.isfinite(r['rssi_dbm']) for r in rows):
        raise ValueError('RSSI values must be finite or null')
    coords = [tuple(round(float(v), 6) for v in r['position_m'][:2]) for r in rows]
    lookup = {p: i for i, p in enumerate(coords)}
    if len(lookup) != len(coords):
        raise ValueError('Duplicate XY positions at this height')
    edge_i, edge_j = [], []
    for i, (x, y) in enumerate(coords):
        for dx, dy in ((step, 0), (0, step), (-step, 0), (0, -step)):
            j = lookup.get((round(x + dx, 6), round(y + dy, 6)))
            if j is not None and all(free(scene, x+dx*t, y+dy*t, clearance=clearance) for t in (.25, .5, .75)):
                edge_i.append(i); edge_j.append(j)
    return rows, coords, lookup, edge_i, edge_j


def route(rows, coords, edges, start, goal, threshold, step, safe_only=False):
    ei, ej = edges
    if safe_only:
        good = lambda i: rows[i]['rssi_dbm'] is not None and math.isfinite(rows[i]['rssi_dbm']) and rows[i]['rssi_dbm'] >= threshold
        if not good(start) or not good(goal):
            return None
        pairs = [(i, j) for i, j in zip(ei, ej) if good(i) and good(j)]
    else:
        pairs = list(zip(ei, ej))
    ii, jj = zip(*pairs) if pairs else ([], [])
    matrix = csr_matrix((np.full(len(ii), step), (ii, jj)), shape=(len(rows), len(rows)))
    distances, previous = dijkstra(matrix, directed=True, indices=start, return_predecessors=True)
    if not np.isfinite(distances[goal]):
        return None
    path = [goal]
    while path[-1] != start:
        path.append(int(previous[path[-1]]))
        if path[-1] < 0:
            raise ValueError('Invalid predecessor chain')
    path.reverse()
    samples = [{'xy_m': list(coords[i]), 'rssi_dbm': rows[i]['rssi_dbm']} for i in path]
    bad = [p['rssi_dbm'] is not None and p['rssi_dbm'] < threshold for p in samples]
    run = longest = 0
    for flag in bad:
        run = run + 1 if flag else 0
        longest = max(longest, run)
    return {'length_m': float(distances[goal]), 'below_threshold_samples': sum(bad),
            'longest_below_threshold_sample_run': longest,
            'unknown_samples': sum(p['rssi_dbm'] is None for p in samples), 'samples': samples}


def audit(archive, field, start_xy, goal_xy, height=.83228, threshold=-47., clearance=.5):
    if not all(math.isfinite(v) for v in (*start_xy, *goal_xy, height, threshold, clearance)) or clearance < 0:
        raise ValueError('Coordinates, height and threshold must be finite; clearance must be nonnegative')
    manifest, scene, rows, reference_sha256 = read_reference(archive, field)
    step = float(manifest['parameters']['step_m'])
    if not math.isfinite(step) or step <= 0:
        raise ValueError('Grid step must be positive and finite')
    rows, coords, lookup, ei, ej = graph(scene, rows, height, step, clearance)
    try:
        start, goal = lookup[tuple(start_xy)], lookup[tuple(goal_xy)]
    except KeyError as exc:
        raise ValueError(f'Endpoint {exc} is not a free recorded grid point at height {height}') from exc
    return {'purpose': 'offline_oracle_screening_only', 'field': field,
            'reference_dataset_id': manifest['dataset_id'], 'reference_sha256': reference_sha256,
            'radio_field_sha256': manifest['radio_field_sha256'], 'software': manifest['software'],
            'height_m': height, 'grid_step_m': step, 'clearance_m': clearance,
            'threshold_dbm': threshold, 'start_xy_m': list(start_xy), 'goal_xy_m': list(goal_xy),
            'ordinary_grid_route': route(rows, coords, (ei, ej), start, goal, threshold, step),
            'oracle_sampled_good_route': route(rows, coords, (ei, ej), start, goal, threshold, step, True),
            'limitations': ['4-neighbour grid, not Nav2 or Gazebo motion',
                            'RSSI known only at grid points; no guarantee between samples',
                            'oracle route uses full reference, forbidden to online agents and baselines',
                            'a missing route only means none exists in this finite grid under these constraints']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive', type=Path, default=Path('examples/experiments/shadow-benchmark/baseline-100.zip'))
    p.add_argument('--field', default='shadow-a')
    p.add_argument('--start', type=float, nargs=2, default=(7, -6))
    p.add_argument('--goal', type=float, nargs=2, default=(-2, 6))
    p.add_argument('--height', type=float, default=.83228)
    p.add_argument('--threshold', type=float, default=-47.)
    p.add_argument('--clearance', type=float, default=.5)
    p.add_argument('--output', type=Path)
    args = p.parse_args()
    result = audit(args.archive, args.field, args.start, args.goal, args.height, args.threshold, args.clearance)
    data = json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(data, encoding='utf-8')
    else:
        print(data, end='')


if __name__ == '__main__':
    main()
