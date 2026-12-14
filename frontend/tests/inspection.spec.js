import {test,expect} from '@playwright/test';

test('inspection, relays, changed obstacles, delivered maps and battery reserve',async({page})=>{
  test.setTimeout(180000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(r.url().includes('/api/'))errors.push(r.url())});
  await page.goto('/inspection.html');
  await expect(page.locator('#facts')).toContainText('Оглянуто');
  await expect(page.locator('#viewport canvas')).toHaveCount(1);
  await page.click('#zero');
  await page.uncheck('#walls');
  await expect(page.locator('#source')).toContainText('ВИМІРЯНА');
  await page.click('#play');
  await expect(page.locator('#clock')).not.toHaveText(/^0,0 /);
  await page.click('#play');
  await page.click('#demo');
  await expect(page.locator('#msg')).toContainText('Сканування');
  await page.click('[data-mode=relays]');
  await expect(page.locator('#facts')).toContainText('2 / 2');
  await page.check('#signal');
  await page.click('#events button:first-child');
  await expect(page.locator('#facts')).toContainText('1 / 2');
  await page.click('[data-mode=motion]');
  await expect(page.locator('#facts')).toContainText('Зачинено');
  await page.selectOption('#dynamic','0');
  await expect(page.locator('#facts')).toContainText('Немає');
  await page.selectOption('#dynamic','1');
  await page.click('[data-mode=network]');
  await expect(page.locator('#link-hud')).toContainText('61,4 с');
  const times=await page.locator('.duo p').allTextContents();
  expect(times[0]).not.toEqual(times[1]);
  await page.selectOption('#policy','off');
  await page.click('#demo');
  await expect(page.locator('#link-hud')).toContainText('149,9 с');
  await page.click('#end');
  await page.click('#delivery summary');
  await expect(page.locator('#receipts')).toContainText('пізно');
  await page.selectOption('#policy','predictive');
  await page.click('[data-mode=energy]');
  await page.selectOption('#power','9-12');
  await page.click('#end');
  await expect(page.locator('#note')).toContainText('Бракує енергії');
  await page.selectOption('#power','9-42');
  await expect(page.locator('#msg')).toContainText('повернувся на базу');
  await page.click('[data-mode=results]');
  await expect(page.locator('#rows tr')).toHaveCount(4);
  await expect(page.locator('#profiles button')).toHaveCount(3);
  await page.selectOption('#scene','101');
  const download=page.waitForEvent('download');
  await page.click('#csv');
  expect((await download).suggestedFilename()).toBe('inspection.csv');
  await page.setViewportSize({width:390,height:844});
  for(const mode of ['results','tasks','network']){
    await page.click('[data-mode='+mode+']');
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  }
  expect(errors).toEqual([]);
});

test('the standalone HTML works without network access and WebGL',async({page})=>{
  const response=await page.request.get('/inspection.html');
  const html=await response.text();
  await page.addInitScript(()=>{
    const get=HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext=function(name,...args){
      return name==='webgl2'?null:get.call(this,name,...args);
    };
  });
  await page.route('**/*',route=>route.request().isNavigationRequest()
    ?route.fulfill({body:html,contentType:'text/html; charset=utf-8'}):route.abort());
  await page.goto('/inspection.html#network');
  await expect(page.locator('#remote-stat')).toContainText('клітинок');
  await page.click('[data-mode=tasks]');
  await expect(page.locator('.flat')).toBeVisible();
  await page.click('#end');
  await expect(page.locator('#note')).toContainText('Оглянуто 10 із 10');
});
