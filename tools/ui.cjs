// Development only. Use a local Chrome and Playwright, with Flight Desk running.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const base='http://127.0.0.1:'+fs.readFileSync('.runtime/port.txt','utf8').trim();
fs.mkdirSync('.work',{recursive:true});

async function checkTypography(page, examples){
  for(const [selector,size,weight] of examples){
    const font=await page.locator(selector).first().evaluate(node=>{
      const style=getComputedStyle(node);
      return [style.fontFamily,style.fontSize,style.fontWeight];
    });
    assert.deepEqual(font,['Tahoma, Geneva, sans-serif',size+'px',String(weight)],selector);
  }
}

(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    const p=await browser.newPage({viewport:{width:1366,height:768},permissions:['clipboard-write','clipboard-read']});
    p.setDefaultTimeout(100000);
    const errors=[];
    p.on('pageerror',e=>{errors.push(e.message);console.error(e)});
    p.on('console',m=>{if(m.type()==='error')console.warn(m.text().slice(0,250))});
    p.on('response',async r=>{
      if(r.url().endsWith('/api/brief'))console.log('validation',JSON.stringify(await r.json()).slice(0,400));
    });
    await p.goto(base);
    await p.keyboard.press('Tab');
    assert.equal(await p.evaluate(()=>document.activeElement.id),'help');
    await p.keyboard.press('Enter');
    await p.waitForSelector('dialog[open]');
    await checkTypography(p,[
      ['body',12,400],['h1',36,700],['#trip h2',14,700],['#trip label',12,400],
      ['#origin',12,400],['#date',12,400],['#departure',12,400],['#demo',12,400],
      ['#go',12,700],['footer',11,400],['dialog p',12,400],['dialog button',12,700],
    ]);
    if(process.platform==='win32'){
      const cdp=await p.context().newCDPSession(p);
      await cdp.send('DOM.enable');
      await cdp.send('CSS.enable');
      const {root}=await cdp.send('DOM.getDocument');
      for(const selector of ['h1','label[for="origin"]','#demo']){
        const {nodeId}=await cdp.send('DOM.querySelector',{nodeId:root.nodeId,selector});
        const {fonts}=await cdp.send('CSS.getPlatformFontsForNode',{nodeId});
        assert.ok(fonts.some(font=>font.familyName==='Tahoma'),selector+' should render in Tahoma');
      }
      await cdp.detach();
    }
    await p.keyboard.press('Escape');
    await p.evaluate(()=>document.activeElement.blur());
    await p.waitForFunction(()=>document.querySelector('#engine').innerText==='Local AI ready',null,{timeout:69000});
    await p.screenshot({path:'.work/home.png'});
    await p.click('#demo');
    await p.waitForSelector('#progress');
    await p.waitForSelector('#results:visible');
    await checkTypography(p,[
      ['.verdict h2',16,700],['.guidance',12,700],['.panel h3',14,700],
      ['.source summary',12,700],['.source summary small',12,400],
    ]);
    if(await p.locator('.source pre').count()) await checkTypography(p,[['.source pre',12,400]]);
    console.log((await p.innerText('#results')).slice(0,660));
    await p.screenshot({path:'.work/demo.png',fullPage:true});
    assert.match(await p.innerText('#results'),/Local AI briefing/);
    await p.click('#copy');
    await p.waitForFunction(()=>document.querySelector('#state').innerText==='Briefing copied');
    const clip=await p.evaluate(()=>navigator.clipboard.readText());
    for(const part of ['JFK','SFO','https://api.weather.gov','https://aviationweather.gov','https://nasstatus.faa.gov','UTC'])assert.ok(clip.includes(part));
    assert.equal(await p.locator('.source a').count(),6);
    await p.locator('.source summary').first().click();
    assert.match(await p.locator('.source').first().innerText(),/Source update/);
    await p.setViewportSize({width:375,height:800});
    await checkTypography(p,[['h1',32,700],['#demo',12,400],['footer',11,400]]);
    await p.screenshot({path:'.work/mobile.png',fullPage:true});
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await p.click('#reset');
    await p.fill('#origin','nyc'); await p.fill('#destination','jfk');await p.click('#go');
    await p.waitForSelector('#fromInfo.invalid');
    await p.setViewportSize({width:1366,height:768});
    await p.fill('#origin','lax');await p.fill('#destination',process.env.DEST||'MIA');
    await p.waitForFunction(()=>document.querySelector('#date').min!=='');
    await p.waitForFunction(()=>document.querySelector('#toInfo').innerText.includes('/'));
    await p.fill('#date',await p.getAttribute('#date','min'));
    await p.click('#timing summary');
    const tz=await p.evaluate(()=>document.querySelector('#toInfo').innerText.split(' · ').at(-1));
    if(tz.includes('/')){
      const t=await p.evaluate(tz=>new Date(Date.now()+900000).toLocaleTimeString('en-GB',{timeZone:tz,hour:'2-digit',minute:'2-digit'}),tz);
      await p.fill('#arrival',t);
    }
    await p.click('#go');
    await p.waitForSelector('#results:visible');
    console.log((await p.innerText('#results')).slice(0,1700));
    await p.screenshot({path:'.work/second.png',fullPage:true});
    assert.match(await p.innerText('#results'),/Local AI briefing/);
    // Ocean Reef has no four-letter terminal forecast ID in this catalog.
    await p.fill('#origin','OCA');
    await p.click('#go');
    await p.waitForSelector('#results:visible');
    const mixed=await p.innerText('#results');
    console.log('Mixed coverage',mixed.slice(0,620));
    assert.match(mixed,/Local AI briefing/);
    assert.match(mixed,/OCA AWC/);
    await p.reload();await p.waitForSelector('#origin');
    await p.click('#demo');await p.waitForSelector('#progress');
    await p.click('#reset');
    assert.equal(await p.isVisible('#results'),false);
    assert.equal(await p.isEnabled('#copy'),false);
    if((await (await p.request.get(base+'/api/health')).json()).model==='browser'){
      await p.route('**/model.gguf',route=>route.fulfill({status:503,body:'unavailable'}));
      await p.reload();await p.click('#demo');
      await p.waitForSelector('#results:visible');
      assert.match(await p.innerText('#results'),/AI briefing unavailable/);
      assert.equal(await p.locator('.source').count(),6);
      console.log('Model outage passed');
    }
    assert.deepEqual(errors,[]);
    console.log('UI checks passed');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
