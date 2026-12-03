// 1.0.0 isolated local broker only: real encrypted vault and two live clients.
import {chromium as playwright,expect} from '@playwright/test';
import {default as chromium} from '@sparticuz/chromium';
import mqtt from 'mqtt';
import * as C from '../src/crypto.js';
import * as U from '../src/chat-tools.js';
import {canApplyProfile} from '../src/profile-sync.js';
import fs from 'node:fs/promises';
import QRCode from 'qrcode';
import * as P from '../src/personal-sync.js';
import assert from 'node:assert/strict';
assert.equal(U.FEATURES.length,50);assert.equal(new Set(U.FEATURES).size,50);
const t=U.ensureTools();t.chats={ann:{favorite:true,unread:true,folder:'Work'},bob:{pinned:true},old:{archived:true}};
for(const [mode,want] of Object.entries({all:['bob','ann','#group'],archive:['old'],favorites:['ann'],pinned:['bob'],groups:['#group'],direct:['bob','ann'],unread:['ann']}))
  assert.deepEqual(U.filterChats(['ann','bob','#group','old'],t,{}, {},{bob:4,ann:3,'#group':2},{mode}),want);
assert.deepEqual(U.filterChats(['ann','bob'],t,{}, {},{},{folder:'work'}),['ann']);
const base={username:'ann',enc_pub:'encryption',sign_pub:'signature',ts:1,name:'Ann'};
assert(canApplyProfile(base,{...base,ts:2,avatar_b64:null}));
for(const patch of [{ts:0},{enc_pub:'other'},{username:'bob'},{sign_pub:'other'},{profile_rev:'NaN'},{name:'x'.repeat(81)}])assert(!canApplyProfile(base,{...base,...patch}));
const browser=await playwright.launch({executablePath:await chromium.executablePath(),args:chromium.args.filter(a=>!['--single-process','--disable-web-security','--disable-site-isolation-trials'].includes(a)),headless:true,args:[...chromium.args.filter(a=>!['--single-process','--disable-web-security','--disable-site-isolation-trials'].includes(a)),'--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']});
const broker=await mqtt.connectAsync('mqtt://127.0.0.1:18830',{username:'test-client',password:'test-client-only'});
const suffix=Date.now().toString(36),owner='owner'+suffix,friend='friend'+suffix;
const password='Workspace 100 Password!';
const account=await C.createAccount(owner,'Desktop profile',password),other=await C.createAccount(friend,'Friend',password);
const now=C.now(),rows=['text','image','gif','video','voice','file'].map((type,i)=>({id:C.id(),peer:friend,from:i%2?friend:owner,type,ts:now-20+i,text:type==='text'?'Needle https://example.org':'',filename:type==='file'?'cat.txt':type+'.jpg',reactions:{[friend]:'👍'},status:'read',read:true}));
const vault={messages:rows,contacts:{[friend]:other.profile},peers:[friend],groups:{},stories:{},outbox:[],cursor:0,drafts:{},settings:{read:true,typing:false,notifications:false}};
vault.scheduled=[{id:'scheduled'+suffix,peer:friend,text:'Automatically scheduled',at:C.now()-1}];
vault.messages.push({id:'expired'+suffix,peer:friend,from:owner,type:'text',text:'Already expired',ts:C.now()-100,read:true,extra:{ttl:60,expires_at:C.now()-40}});
const group='b'.repeat(20);vault.groups[group]={name:'Poll room',owner,members:[owner,friend],rev:1};vault.peers.push('#'+group);
const sealed=await C.seal(await C.vaultKey(account.ident),vault);
for(const a of [account,other])await broker.publishAsync('catchat/v3/registry/'+a.profile.username,JSON.stringify(a.profile),{qos:1,retain:true});
const contexts=[],errors=[];
async function login(mobile=false){const context=await browser.newContext({baseURL:'http://localhost:8002',permissions:['camera','microphone'],viewport:mobile?{width:390,height:844}:{width:1440,height:1000}});contexts.push(context);const p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));await p.goto('/');await expect(p.locator('#auth-form')).toBeVisible();await p.evaluate(async({owner,sealed})=>{await new Promise((resolve,reject)=>{const r=indexedDB.open('catchat-web',1);r.onupgradeneeded=()=>r.result.createObjectStore('vaults');r.onsuccess=()=>{const db=r.result,t=db.transaction('vaults','readwrite');t.objectStore('vaults').put(sealed,`mqtt:ws://localhost:9001/mqtt|${owner}`);t.oncomplete=()=>{db.close();resolve();};t.onerror=reject;};r.onerror=reject;});},{owner,sealed});await p.locator('[name=username]').fill(owner);await p.locator('[name=password]').fill(password);await p.locator('.auth-submit').click();await expect(p.locator('#new-chat')).toBeVisible({timeout:30000});await p.locator(`[data-peer=${friend}]`).click();return p;}
async function panel(p,tab='organize'){await p.locator('#nav-settings').click();await p.locator('#legacy-chat-settings').click();await p.locator(`[data-pane=${tab}]`).click();}
async function publishProfile(p){await broker.publishAsync('catchat/v3/registry/'+owner,JSON.stringify(p),{qos:1,retain:true});}

let desktopForDebug;
const received=[];
await broker.subscribeAsync('catchat/v3/inbox/'+friend);
broker.on('message',async(topic,raw)=>{if(topic!=='catchat/v3/inbox/'+friend)return;try{const env=JSON.parse(raw);if(env.type==='ack')return;const result=await C.decrypt(other.ident,env,account.ident.sign_pub);received.push({env,...result});}catch(e){}});
try{
 const desktop=await login(),mobile=await login(true);desktopForDebug=desktop;
 assert(await desktop.locator('#circle-record').evaluate(el=>el.nextElementSibling?.id==='record'));
 await expect.poll(()=>received.some(x=>x.meta.text==='Automatically scheduled'),{timeout:15000}).toBe(true);
 await expect(desktop.locator('#messages')).not.toContainText('Already expired');
 // Cross-device folders, note, alias and per-chat appearance; no plaintext in registry.
 await expect(desktop.locator('#chat-tools,#chat-extra,#nav-tools')).toHaveCount(0);await desktop.locator('#chat-menu').click();await desktop.locator('#chat-note').click();await desktop.locator('[name=folder]').fill('Учёба');await desktop.locator('[name=note]').fill('Secret private note 2026');await desktop.locator('[name=alias]').fill('Shared alias');await desktop.locator('#chat-note-form .primary').click();
 await expect(mobile.locator(`[data-peer=${friend}]`)).toContainText('Shared alias',{timeout:15000});
 await mobile.locator('#chat-menu').click();await mobile.locator('#chat-note').click();await expect(mobile.locator('[name=note]')).toHaveValue('Secret private note 2026');await expect(mobile.locator('[name=folder]')).toHaveValue('Учёба');await mobile.locator('[data-close]').click();
 const signed=await desktop.evaluate(owner=>globalThis.CATCHAT_STATIC_TRANSPORT.profiles.get(owner),owner);
 assert(!JSON.stringify(signed).includes('Secret private note 2026'));assert((await P.unseal(signed.personal,account.ident)).records['chat/'+friend+'/note']);
 await desktop.locator('#nav-settings').click();await desktop.locator('#theme-setting').click();await desktop.locator('[data-close]').click();await expect(mobile.locator('html')).toHaveClass(/light/,{timeout:15000});
 // Shared pin, with sender-authenticated feature control.
 await desktop.locator('.message-options').first().click();await desktop.locator('#shared-pin-action').click();await expect(desktop.locator('.pin-badge')).toHaveCount(1);await expect.poll(()=>received.some(x=>x.env.type==='feature'&&x.meta.action==='pin'),{timeout:15000}).toBe(true);
 // Group encrypted poll and vote.
 await desktop.locator(`[data-peer="#${group}"]`).click();await desktop.locator('#chat-menu').click();await desktop.locator('#extra-poll').click();await desktop.locator('[name=question]').fill('Choose a time');await desktop.locator('[name=options]').fill('Now\nLater');await desktop.locator('#poll-form .primary').click();await expect(desktop.locator('.poll-card')).toContainText('Choose a time');await desktop.locator('[data-vote][data-option="1"]').click();await expect.poll(()=>received.some(x=>x.meta.action==='vote'&&x.meta.option===1),{timeout:15000}).toBe(true);const pollPacket=received.find(x=>x.meta.poll);assert.equal(pollPacket.meta.group,group);
 const vote=await C.encrypt(other.ident,friend,owner,account.ident.enc_pub,'feature',C.frame({group,action:'vote',ref:pollPacket.env.id,option:0}));await broker.publishAsync('catchat/v3/inbox/'+owner,JSON.stringify(vote),{qos:1});await expect(desktop.locator('[data-vote][data-option="0"] b')).toHaveText('1',{timeout:15000});
 // Schedule UI can add and cancel without accidental immediate sending.
 await desktop.locator(`[data-peer=${friend}]`).click();await desktop.locator('#chat-menu').click();await desktop.locator('#extra-schedule').click();await desktop.locator('#schedule-form [name=text]').fill('Later, not now');await desktop.locator('#schedule-form .primary').click();await desktop.locator('#chat-menu').click();await desktop.locator('#extra-schedule').click();await expect(desktop.locator('[data-cancel-job]')).toHaveCount(1);await desktop.locator('[data-cancel-job]').click();await expect(desktop.locator('[data-cancel-job]')).toHaveCount(0);await desktop.locator('[data-close]').click();
 // Real MediaRecorder pipeline with Playwright fake camera/mic. No send before confirmation.
 await desktop.bringToFront(); // Canvas capture needs animation frames; mobile login left this tab backgrounded.
 const before=received.filter(x=>x.meta.circle).length;await desktop.locator('#circle-record').click();await expect(desktop.locator('#circle-start')).toBeEnabled({timeout:15000});await desktop.locator('#circle-start').click();await desktop.waitForTimeout(2200);await desktop.locator('#circle-stop').click();await expect(desktop.locator('#circle-send')).toBeVisible({timeout:15000});assert.equal(received.filter(x=>x.meta.circle).length,before);await desktop.locator('#circle-send').click();await expect.poll(()=>received.filter(x=>x.meta.circle).length,{timeout:15000}).toBe(before+1);const circle=received.find(x=>x.meta.circle);assert(circle.data.length>0&&circle.data.length<=600000);await expect(desktop.locator('.bubble .circle-video')).toBeVisible();
 // Closing a camera dialog must release all tracks, not keep the camera recording in background.
 await desktop.locator('#circle-record').click();await expect(desktop.locator('#circle-start')).toBeEnabled();await desktop.locator('[data-close]').click();
 // Already-expired signed retries cannot resurrect a message.
 const stale=await C.encrypt(other.ident,friend,owner,account.ident.enc_pub,'text',C.frame({text:'Expired replay should stay hidden',ttl:60}),C.id(),C.now()-120);await broker.publishAsync('catchat/v3/inbox/'+owner,JSON.stringify(stale),{qos:1});await desktop.waitForTimeout(1700);await expect(desktop.locator('#messages')).not.toContainText('Expired replay should stay hidden');
 // Android-style browser back exits the chat, keeping the authenticated session.
 await mobile.goBack();await expect(mobile.locator('#new-chat')).toBeVisible();await expect(mobile.locator('.messenger')).not.toHaveClass(/chat-open/);await mobile.locator(`[data-peer=${friend}]`).click();await expect(mobile.locator('#draft')).toBeVisible();
 await desktop.screenshot({path:'web/.data/next-desktop.png'});assert.deepEqual(errors,[]);
 console.log('PASS: encrypted same-account folder/note/appearance sync, ciphertext privacy, uncluttered composer/menu, shared authenticated pins, group polls/votes, scheduled dispatch/add/cancel, camera+microphone video-circle recording/preview/confirmation and delivery, expired replay rejection, mobile back keeps login.');
}catch(e){console.error('NEXT DIAGNOSTIC',await desktopForDebug?.evaluate(()=>({camera:document.querySelector('#circle-status')?.textContent,toast:document.querySelector('#toast')?.textContent})),errors);throw e;}finally{await broker.endAsync();for(const c of contexts)await c.close();await browser.close();}
