import {test, expect} from '@playwright/test';

test('Radio Lab can replay five policies across six factories and four limits', async ({page})=>{
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  page.on('request',r=>{if(r.url().includes('/api/'))errors.push(r.url())});
  await page.goto('/exploration.html');
  await expect(page.locator('#scene option')).toHaveCount(6);
  await expect(page.locator('#method option')).toHaveCount(5);
  await expect(page.locator('#limit option')).toHaveCount(4);
  await expect(page.locator('#method')).toHaveValue('vantage');
  await expect(page.locator('#viewport canvas')).toHaveCount(1);
  await page.click('#zero');
  await expect(page.locator('#clock')).toHaveText(/^0,0 /);
  await page.click('#play');
  await expect(page.locator('#clock')).not.toHaveText(/^0,0 /);
  await page.click('#play');
  await page.click('#avoid');
  await expect(page.locator('#note')).toContainText('без прогнозу');
  await page.click('#close');
  await page.click('#fit');
  await page.click('#top');
  await page.click('#view');
  await expect(page.locator('#layer')).toHaveValue('height');
  await page.uncheck('#walls');
  for(const value of ['mu','std','free','truth','risk']) {
    await page.selectOption('#layer',value);
    await expect(page.locator('#source')).toContainText(value==='truth'?'ЕТАЛОН':'ВИДИМА КАРТА');
  }
  await page.click('#end');
  await expect(page.locator('#area')).toHaveText('60,13%');
  await page.click('#compare');
  for (const seed of ['17','83','41','101','102','103']) {
    await page.selectOption('#scene',seed);
    await expect(page.locator('#ctitle')).toContainText('№'+seed);
    await page.click('#end');
    await expect(page.locator('#maps canvas')).toHaveCount(5);
    await expect(page.locator('#maps small')).toHaveText(Array(5).fill(/на базі/));
  }
  for(const limit of ['5','10','30','20']){
    await page.selectOption('#limit',limit);
    await expect(page.locator('#ctitle')).toContainText('до '+limit+' с');
    await expect(page.locator('#results tr')).toHaveCount(5);
    await page.click('#end');
    await expect(page.locator('#maps small')).toHaveText(Array(5).fill(/на базі/));
  }
  await page.click('#maps [data-policy=survey]');
  await expect(page.locator('#method')).toHaveValue('survey');
  await page.setViewportSize({width:390,height:840});
  for (const tab of ['compare','mission']){
    await page.click('#'+tab);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  }
  expect(errors).toEqual([]);
});

test('no WebGL or external model required for the 2D recording',async({page})=>{
  await page.addInitScript(()=>{
    const context=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(type,...args) {
      return type==='webgl2'?null:context.call(this,type,...args);
    };
  });
  await page.goto('/exploration.html');
  await expect(page.locator('#source')).toContainText('2D');
  await expect(page.locator('#viewport canvas.flat')).toBeVisible();
  await page.click('#end');
  await expect(page.locator('#msg')).toContainText('на базі');
});
