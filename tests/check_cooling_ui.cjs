// Local fixture only. Start preview_web_ui.py; no appliance is contacted.
const {chromium}=require(process.env.PCS_PLAYWRIGHT_MODULE || 'playwright');
const fs=require('node:fs');
const path=require('node:path');
(async()=>{
 const base=process.env.PCS_UI_PREVIEW_URL || 'http://127.0.0.1:8776';
 if(!base.startsWith('http://127.0.0.1:'))throw Error('Use a loopback fixture');
 const out=path.resolve(process.env.PCS_COOLING_UI_OUTPUT || 'docs/validation/cooling-2026-12-09');
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:process.env.PCS_CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
 const issues=[];
 for(const javaScriptEnabled of [true,false]){
  const context=await browser.newContext({javaScriptEnabled});
  const page=await context.newPage();
  page.on('pageerror',error=>issues.push(String(error)));
  await page.goto(base+'/admin/cooling');
  if(!page.url().includes('/admin/login'))issues.push('cooling login missing');
  await page.locator('#password').fill('ui-preview-password');
  await page.getByRole('button',{name:'Sign in to PCS Administration'}).click();
  for(const width of [1440,360]){
   await page.setViewportSize({width,height:1000});
   await page.goto(base+'/admin/cooling');
   if(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth))issues.push('cooling overflow '+width);
   if(!await page.locator('option[value=silent]').evaluate(option=>option.disabled))issues.push('silent gate missing');
   if(await page.locator('form[method=POST]').count()<10)issues.push('cooling forms missing');
   if(await page.locator('input[name=csrf]').count()<10)issues.push('CSRF inputs missing');
   await page.screenshot({path:path.join(out,'cooling-'+width+(javaScriptEnabled?'':'-nojs')+'.png'),fullPage:true});
  }
  await page.locator('select[name=mode]').selectOption('maximum');
  await page.getByRole('button',{name:'Save mode',exact:true}).click();
  if(!page.url().includes('saved=1'))issues.push('mode POST failed');
  await context.close();
 }
 await browser.close();
 const result={fixture:true,widths:[1440,360],javascript:[true,false],issues};
 fs.writeFileSync(path.join(out,'cooling-browser.json'),JSON.stringify(result,null,2));
 console.log(JSON.stringify(result));
 if(issues.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
