#!/usr/bin/env python3
"""Record the existing web UI replay for a completed Gazebo experiment."""
import argparse
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import quote
from playwright.sync_api import sync_playwright


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',required=True);p.add_argument('--base',default='http://127.0.0.1:8010')
    p.add_argument('--output',type=Path,required=True);p.add_argument('--seconds',type=float,default=0.,help='0 records until replay ends')
    p.add_argument('--chromium',default='/usr/bin/chromium');args=p.parse_args()
    if not 0<=args.seconds<=300:p.error('seconds must be 0..300')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chromium,headless=True,
            args=['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
        context=browser.new_context(viewport={'width':1440,'height':900},record_video_dir=temp,
                                    record_video_size={'width':1440,'height':900})
        page=context.new_page();errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
        page.goto(args.base.rstrip('/')+'/experiments.html?run='+quote(args.run)+'&layer=observations',wait_until='domcontentloaded')
        page.wait_for_function("window.experimentLab && window.experimentLab.getReplay() && window.experimentLab.getMeshCount() >= 6",timeout=60000)
        if page.evaluate('window.experimentLab.getReplay().manifest.status')=='running':
            raise ValueError('Record only a finished experiment')
        slider=page.locator('#timeline')
        duration=float(slider.get_attribute('max'))-float(slider.get_attribute('min'))
        page.locator('#replay-reset').click();page.locator('#play').click()
        # Software-rendered WebGL can run the UI's replay timer substantially
        # slower than real time, especially for long timelines.
        remaining=args.seconds or min(300.,max(30.,duration*2.5+20.))
        while remaining>0:
            chunk=min(1.,remaining);page.wait_for_timeout(chunk*1000);remaining-=chunk
            if float(slider.input_value())>=float(slider.get_attribute('max'))-.05:break
        if float(slider.input_value())<float(slider.get_attribute('max'))-.05:
            raise TimeoutError('Replay did not reach the end: '
                               f'{slider.input_value()} of {slider.get_attribute("max")} sim seconds; '
                               'increase --seconds or use a shorter episode')
        if errors:raise RuntimeError('Replay JavaScript error: '+errors[0])
        video=page.video;page.close();context.close();source=video.path();browser.close()
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',source,'-c:v','libx264',
                        '-pix_fmt','yuv420p','-movflags','+faststart',str(args.output)],check=True)
    print('Saved 3D Gazebo replay:',args.output)

if __name__=='__main__':main()
