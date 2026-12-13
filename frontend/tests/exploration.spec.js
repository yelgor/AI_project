import {test, expect} from '@playwright/test';

test('review all nine runs with no robot API', async ({page})=>{
  const errors = [];
  page.on('pageerror',error=>errors.push(error.message));
  page.on('request',r=>{if(r.url().includes('/api/'))errors.push(r.url())});
  await page.goto('/exploration.html');
  await expect(page.locator('#scene option')).toHaveCount(3);
  for (const index of [0,1,2]) {
    await page.selectOption('#scene',{index});
    await page.click('#zero');
    await expect(page.locator('#clock')).toHaveText(/^0\.0 /);
    await page.click('#avoid');
    await expect(page.locator('#msg2')).toContainText('меншим піковим ризиком');
    for (const value of ['mu','std','free','truth']) {
      await page.selectOption('#layer',value);
    }
    await page.click('#view');
    await page.click('#end');
    await expect(page.locator('.reason')).toHaveText([/^На базі/,/^На базі/,/^На базі/]);
  }
  await page.setViewportSize({width:390,height:840});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  expect(errors).toEqual([]);
});
