/**
 * End-to-end browser check for a fresh, prepopulated Quayside demo workspace.
 * Start the local server, install playwright-core and Chromium, then:
 *    node scripts/browser.cjs http://127.0.0.1:8766 /tmp/po-browser-evidence
 * Optional: CHROME_PATH points to installed Chrome; RECORD_VIDEO=1 produces a WebM.
 * All assertions observe the UI or files downloaded through the UI; no API mocking.
 */
const {chromium}=require('playwright-core'),fs=require('fs'),path=require('path');
const assert=require('node:assert/strict'),{createHash}=require('node:crypto');
const [url,out]=process.argv.slice(2);if(!url||!out)throw Error('Usage: node scripts/browser.cjs LOCAL_URL FRESH_OUTPUT_DIR');
const origin=new URL(url).origin;if(!['127.0.0.1','localhost','[::1]'].includes(new URL(url).hostname))throw Error('A loopback demo server is required.');
fs.mkdirSync(out,{recursive:true});if(fs.existsSync(path.join(out,'e2e.json')))throw Error('Use an empty evidence directory.');
const record=process.env.RECORD_VIDEO==='1',vp={width:1440,height:900};
const hash=x=>createHash('sha256').update(x).digest('hex');
(async()=>{const b=await chromium.launch(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{});
const c=await b.newContext({viewport:vp,deviceScaleFactor:1,reducedMotion:'reduce',...(record?{recordVideo:{dir:out,size:vp}}:{})});
let p;const scenes=[],shots=[],exceptions=[],external=[];const t0=performance.now()/1000;
const time=()=>+(performance.now()/1000-t0).toFixed(3);
try{
 p=await c.newPage();p.setDefaultTimeout(5500);p.on('pageerror',e=>exceptions.push(e.message));p.on('request',r=>{if(new URL(r.url()).origin!==origin)external.push(r.url())});
 const q=s=>p.locator(s),hold=ms=>p.waitForTimeout(record?Math.round(ms*1.35):120);
 const scene=(title,caption)=>{scenes.push({start:scenes.length?time():0,title,caption});console.log(title)};
 const snap=async name=>{await hold(1000);await p.screenshot({path:path.join(out,name+'.png')});shots.push({name,at:time(),text:await q('body').innerText()});};
 const click=async loc=>{await loc.click();await hold(850);};
 const text=async str=>{await p.getByText(str,{exact:false}).first().waitFor();};
 const download=async sel=>{const [dl]=await Promise.all([p.waitForEvent('download'),q(sel).click()]);return {name:dl.suggestedFilename(),bytes:fs.readFileSync(await dl.path())};};
 scene('Open the proof desk','The French demo aligns a common base with the current upstream and long-term support catalogs.');
 await p.goto(url,{waitUntil:'networkidle'});await q('#tab-review').waitFor();await hold(1700);
 await snap('desk');
 scene('Compare the conflict','Both branches revised “Dispatch now”. Read all three translations before choosing what belongs in the stable release.');
 await q('#status-filter').selectOption('conflict');await click(q('.entry[data-status="conflict"]').first());await text('Valider le départ');await text('Envoyer maintenant');
 await click(p.locator('summary').filter({hasText:'Exact-key evidence'}));assert(await p.locator('details[open] summary').filter({hasText:'Exact-key evidence'}).isVisible());await hold(1000);
 await snap('conflict');await hold(1700);
 scene('Protect the stable wording','Keep the target edit for the dispatch action. This saves a review decision without changing the input catalogs.');
 await click(q('#skip'));await hold(1500);
 scene('Take a safe upstream change','For “Print receipt”, the target still matches the base. Bring the updated French translation into the stable branch.');
 await q('#status-filter').selectOption('candidate');
 const print=q('.entry').filter({hasText:'Print receipt'});await click(print);await text('Imprimer le justificatif');
 await snap('candidate');await click(q('#take'));await hold(1400);
 scene('Inspect a blocked translation','The upstream change for “Pier number” is fuzzy. It remains visible for comparison but cannot be applied from the proof desk.');
 await q('#status-filter').selectOption('blocked');await click(q('.entry').filter({hasText:'Pier number'}));await text('fuzzy');
 assert(await q('#take').isDisabled(),'Fuzzy translation is unexpectedly applicable');await snap('blocked');await hold(1000);
 scene('Reload the saved review','Reopen the same workspace in the browser. The two decisions persist across a page reload.');
 await p.reload({waitUntil:'networkidle'});await q('#tab-review').waitFor();await hold(1600);
 scene('Build the handoff','Export the reviewed catalog and its report under a named handoff.');
 await click(q('#tab-handoff'));await q('#export-name').fill('fr-lts-review');await hold(900);await click(q('#export'));await q('#download-po').waitFor();await q('#download-receipt').waitFor();
 await snap('handoff');await hold(1450);
 scene('Download and verify both files','The exported PO combines the chosen upstream receipt translation with the protected stable-branch dispatch wording.');
 const po=await download('#download-po'),rec=await download('#download-receipt'),body=po.bytes.toString('utf8'),report=JSON.parse(rec.bytes.toString('utf8'));
 assert(body.includes('Imprimer le justificatif'),'No selected upstream wording in PO');assert(body.includes('Valider le départ'),'Missing protected stable wording in PO');
 assert(!body.includes('Envoyer maintenant'),'Conflicting upstream was applied');assert(!body.includes('Ouvrir le fichier'),'Untouched candidate was applied');
 assert.equal(report.output_sha256,hash(po.bytes),'Downloaded PO does not match the downloaded receipt');assert.equal(report.applied_count,1);
 const kept=report.results.find(x=>x.msgid==='Dispatch now');assert(kept&&kept.action==='skip'&&kept.decision_source!=='default','Explicit conflict choice did not persist');
 assert.equal(exceptions.length,0);assert.equal(external.length,0);await hold(2200);
 fs.writeFileSync(path.join(out,'chapters.json'),JSON.stringify({scenes,end:time()},null,2));
 fs.writeFileSync(path.join(out,'e2e.json'),JSON.stringify({result:'passed',browser:b.version(),viewport:vp,shots,downloads:[{file:po.name,sha256:hash(po.bytes),size:po.bytes.length},{file:rec.name,sha256:hash(rec.bytes),size:rec.bytes.length}],report,exceptions,external},null,2));
 console.log('PASS: persistent review + both downloaded artifacts verified.');
}catch(e){if(p){await p.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});fs.writeFileSync(path.join(out,'failure.txt'),await p.locator('body').innerText().catch(()=>''));}throw e;}
finally{await c.close();if(record&&p)console.log('Raw video:',await p.video().path());await b.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});



