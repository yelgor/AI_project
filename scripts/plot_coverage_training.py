#!/usr/bin/env python3
"""Plot the recorded optimization and validation scores."""
import argparse,json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--model',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();model=json.loads(a.model.read_text());rows=model['training_log']
fig,ax=plt.subplots(figsize=(8,4.5),constrained_layout=True)
ax.plot([r['generation'] for r in rows],[r['train_reward'] for r in rows],'-o',label='Train: найкращий кандидат')
ax.plot([r['generation'] for r in rows],[r['validation_reward'] for r in rows],'-o',label='Validation: той самий кандидат')
ax.axvline(model['selected_generation'],color='#ba6f1b',ls='--',label='Вибрано за validation')
ax.set(xlabel='Покоління',ylabel='Середня винагорода',title='Навчання політики • 8 train + 2 validation геометрії')
ax.grid(alpha=.25);ax.legend();a.output.parent.mkdir(parents=True,exist_ok=True);fig.savefig(a.output,dpi=150)
