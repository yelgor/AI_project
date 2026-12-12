#!/usr/bin/env python3
"""Render a time-compressed 3D replay from a completed experiment's real timeline."""
import argparse
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import quote
from playwright.sync_api import sync_playwright


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',required=True);p.add_argument('--base',default='http://127.0.0.1:8010')
    p.add_argument('--output',required=True,type=Path);p.add_argument('--frames',type=int,default=100)
    p.add_argument('--fps',type=int,default=5);p.add_argument('--chromium',default='/usr/bin/chromium')
    args=p.parse_args()
    if not 20<=args.frames<=600 or not 1<=args.fps<=30:p.error('Invalid frame count or frame rate')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chromium,headless=True,
            args=['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        page=browser.new_page(viewport={'width':1440,'height':900},device_scale_factor=1)
        errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
        page.goto(args.base.rstrip('/')+'/experiments.html?run='+quote(args.run)+'&layer=observations',wait_until='domcontentloaded')
        page.wait_for_function('window.experimentLab && window.experimentLab.getReplay() && window.experimentLab.getMeshCount() >= 6',timeout=90000)
        if page.evaluate('window.experimentLab.getReplay().manifest.status')=='running':raise ValueError('Replay is still running')
        slider=page.locator('#timeline');lo=float(slider.get_attribute('min'));hi=float(slider.get_attribute('max'))
        # Record a chronological, evenly sampled replay, explicitly compressed in time.
        page.evaluate('''() => {const node=document.createElement('div');node.id='film-note';node.style.cssText='position:fixed;z-index:99999;right:18px;top:72px;background:#102a24e8;color:#fff;padding:9px 14px;border-radius:8px;font:600 15px sans-serif;pointer-events:none';node.textContent='Gazebo + Sionna RT · час прискорено';document.body.appendChild(node)}''')
        for i in range(args.frames):
            t=lo+(hi-lo)*i/(args.frames-1)
            slider.evaluate('(node,value)=>{node.value=String(value);node.dispatchEvent(new Event("input",{bubbles:true}))}',t)
            if i==0:page.locator('#fit').click()
            if i==args.frames//3:page.locator('#robot-close').click()
            if args.frames//3<i<2*args.frames//3:page.locator('#robot-close').click()
            if i==2*args.frames//3:page.locator('#fit').click()
            page.wait_for_timeout(100)
            page.screenshot(path=str(Path(tmp)/f'{i:05d}.png'))
            if i%20==0:print(f'3D frame {i+1}/{args.frames}',flush=True)
        if errors:raise RuntimeError('Replay JavaScript error: '+errors[0])
        browser.close()
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-framerate',str(args.fps),
            '-i',str(Path(tmp)/'%05d.png'),'-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',str(args.output)],check=True)
    print('Saved time-compressed replay:',args.output)

if __name__=='__main__':main()
