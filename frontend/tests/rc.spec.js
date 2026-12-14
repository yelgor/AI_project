import {readFileSync} from 'node:fs';
import {test,expect} from '@playwright/test';

test('three-band screen sweep works without ROS or Gazebo',async({page})=>{
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(r.url().includes('/api/'))errors.push(r.url());});
 await page.goto('/experiments.html?mode=screen');
 await expect(page.locator('#values')).toContainText('-37,8 dB');
 await page.click('#reference');await expect(page.locator('#values')).toContainText('0,0 dB');
 await page.click('#moving');
 await page.selectOption('#band','868');
 await expect(page.locator('#values')).toContainText('-59,2 dBm');
 await page.selectOption('#band','915');
 await expect(page.locator('#values')).toContainText('-59,8 dBm');
 await expect(page.locator('#band-limit')).toContainText('наближення');
 await page.selectOption('#band','2400');await page.selectOption('#rate','2');
 await expect(page.locator('#services')).toContainText('41,4 с');
 await page.selectOption('#power','0');await expect(page.locator('#rc-state')).toHaveClass('fail');
 await page.click('#reference');await expect(page.locator('#rc-state')).toHaveClass('pass');
 await page.click('#play');await expect(page.locator('#sweep')).not.toHaveValue('7');
 await page.click('#weakest');await expect(page.locator('#sweep')).toHaveValue('7');
 await page.selectOption('#field-type','reference');
 await page.setViewportSize({width:390,height:844});
 await expect.poll(()=>page.evaluate(()=>document.body.scrollWidth)).toBeLessThanOrEqual(390);
 expect(errors).toEqual([]);
});
test('example is separate from live data and no-WebGL projection remains usable',async({browser})=>{
 const page=await browser.newPage();
 await page.addInitScript(()=>{
   const f=HTMLCanvasElement.prototype.getContext;
   HTMLCanvasElement.prototype.getContext=function(kind,...args){return kind==='webgl2'?null:f.call(this,kind,...args)};
 });
 await page.route('**/api/state',async route=>{
   const response=await route.fetch(),state=await response.json();
   await route.fulfill({response,json:{...state,experiment:null,robot_pose:null,mission:null,robot_status:'stopped'}});
 });
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/experiments.html');
 await expect(page.locator('#preview-run')).toBeVisible({timeout:30000});
 await expect(page.locator('#map-scale')).toContainText('без WebGL');
 expect(await page.evaluate(()=>window.experimentLab.atTime().map)).toBeNull();
 expect(await page.evaluate(()=>window.experimentLab.getSurfaceStats()?.source)).toEqual('example');
 await page.click('#preview-run');
 await expect(page.locator('#source-badge')).toContainText('ЗАПИС');
 await expect.poll(()=>page.evaluate(()=>window.experimentLab?.getSurfaceStats()?.source)).toBe('prediction');
 await page.close();expect(errors).toEqual([]);
});
test('the archive isolates the door from motion and fades at fixed XY',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/inspection.html#motion');
 await expect(page.locator('#impact')).toContainText('16,0 dB',{timeout:20000});
 await expect(page.locator('#impact')).toContainText('ворота');
 const time=await page.inputValue('#scrub');
 for(const layer of ['clear','now','loss','prediction']){
   await page.selectOption('#relief',layer);
   expect(await page.inputValue('#scrub')).toEqual(time);
 }
 await page.selectOption('#relief','loss');await page.uncheck('#walls');
 await expect(page.locator('#relief')).toHaveValue('prediction');
 await page.click('#fading');await expect(page.locator('#impact')).toContainText('24 dB');
 await page.selectOption('#dynamic','0');
 await expect(page.locator('#impact')).toContainText('0,0 dB');
 await expect(page.locator('#fading')).toBeDisabled();
 expect(errors).toEqual([]);
});

test('downloaded RC player works without any server or remote assets',async({page,context})=>{
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(r.url().startsWith('http'))errors.push(r.url());});
 await context.setOffline(true);
 // Use the exact offline bundle in memory. Managed Chromium blocks file: navigation.
 await page.setContent(readFileSync(new URL('../public/rc.html',import.meta.url),'utf8'));
 await expect(page.locator('#values')).toContainText('-37,8 dB');
 await page.selectOption('#band','915');
 await expect(page.locator('#values')).toContainText('-59,8 dBm');
 await page.click('#reference');
 await expect(page.locator('#values')).toContainText('0,0 dB');
 expect(errors).toEqual([]);
});
