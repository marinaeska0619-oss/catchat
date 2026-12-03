// 1.0.0 isolated local broker only: real encrypted vault and two live clients.
import {chromium as playwright,expect} from '@playwright/test';
import {default as chromium} from '@sparticuz/chromium';
import mqtt from 'mqtt';
import * as C from '../src/crypto.js';
import * as U from '../src/chat-tools.js';
import {canApplyProfile} from '../src/profile-sync.js';
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
assert.equal(U.FEATURES.length,50);assert.equal(new Set(U.FEATURES).size,50);
const t=U.ensureTools();t.chats={ann:{favorite:true,unread:true,folder:'Work'},bob:{pinned:true},old:{archived:true}};
for(const [mode,want] of Object.entries({all:['bob','ann','#group'],archive:['old'],favorites:['ann'],pinned:['bob'],groups:['#group'],direct:['bob','ann'],unread:['ann']}))
  assert.deepEqual(U.filterChats(['ann','bob','#group','old'],t,{}, {},{bob:4,ann:3,'#group':2},{mode}),want);
assert.deepEqual(U.filterChats(['ann','bob'],t,{}, {},{},{folder:'work'}),['ann']);
const base={username:'ann',enc_pub:'encryption',sign_pub:'signature',ts:1,name:'Ann'};
assert(canApplyProfile(base,{...base,ts:2,avatar_b64:null}));
for(const patch of [{ts:0},{enc_pub:'other'},{username:'bob'},{sign_pub:'other'},{profile_rev:'NaN'},{name:'x'.repeat(81)}])assert(!canApplyProfile(base,{...base,...patch}));
const browser=await playwright.launch({executablePath:await chromium.executablePath(),args:chromium.args.filter(a=>!['--single-process','--disable-web-security','--disable-site-isolation-trials'].includes(a)),headless:true});
const broker=await mqtt.connectAsync('mqtt://127.0.0.1:18830',{username:'test-client',password:'test-client-only'});
const suffix=Date.now().toString(36),owner='owner'+suffix,friend='friend'+suffix;
const password='Workspace 100 Password!';
const account=await C.createAccount(owner,'Desktop profile',password),other=await C.createAccount(friend,'Friend',password);
const now=C.now(),rows=['text','image','gif','video','voice','file'].map((type,i)=>({id:C.id(),peer:friend,from:i%2?friend:owner,type,ts:now-20+i,text:type==='text'?'Needle https://example.org':'',filename:type==='file'?'cat.txt':type+'.jpg',reactions:{[friend]:'👍'},status:'read',read:true}));
const vault={messages:rows,contacts:{[friend]:other.profile},peers:[friend],groups:{},stories:{},outbox:[],cursor:0,drafts:{},settings:{read:true,typing:false,notifications:false}};
const sealed=await C.seal(await C.vaultKey(account.ident),vault);
for(const a of [account,other])await broker.publishAsync('catchat/v3/registry/'+a.profile.username,JSON.stringify(a.profile),{qos:1,retain:true});
const contexts=[],errors=[];
async function login(mobile=false){const context=await browser.newContext({baseURL:'http://localhost:8002',viewport:mobile?{width:390,height:844}:{width:1440,height:1000}});contexts.push(context);const p=await context.newPage();p.on('pageerror',e=>errors.push(e.message));await p.goto('/');await expect(p.locator('#auth-form')).toBeVisible();await p.evaluate(async({owner,sealed})=>{await new Promise((resolve,reject)=>{const r=indexedDB.open('catchat-web',1);r.onupgradeneeded=()=>r.result.createObjectStore('vaults');r.onsuccess=()=>{const db=r.result,t=db.transaction('vaults','readwrite');t.objectStore('vaults').put(sealed,`mqtt:ws://localhost:9001/mqtt|${owner}`);t.oncomplete=()=>{db.close();resolve();};t.onerror=reject;};r.onerror=reject;});},{owner,sealed});await p.locator('[name=username]').fill(owner);await p.locator('[name=password]').fill(password);await p.locator('.auth-submit').click();await expect(p.locator('#new-chat')).toBeVisible({timeout:30000});await p.locator(`[data-peer=${friend}]`).click();return p;}
async function panel(p,tab='organize'){await p.locator('#nav-settings').click();await p.locator('#legacy-chat-settings').click();await p.locator(`[data-pane=${tab}]`).click();}
async function publishProfile(p){await broker.publishAsync('catchat/v3/registry/'+owner,JSON.stringify(p),{qos:1,retain:true});}
try{
 const desktop=await login(),mobile=await login(true);
 // Phone changes profile while PC remains logged in. Include old protocol fallback.
 const pixel='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl6vQAAAABJRU5ErkJggg==';
 let profile=await C.signProfile({...account.profile,name:'Phone profile',avatar_b64:pixel,profile_rev:Date.now()},account.ident);
 await publishProfile(profile);
 for(const p of [desktop,mobile])await expect(p.locator('#my-profile img')).toHaveAttribute('src','data:image/jpeg;base64,'+pixel,{timeout:15000});
 await desktop.locator('#nav-settings').click();await expect(desktop.locator('#profile-form [name=name]')).toHaveValue('Phone profile');
 // An open settings form must not overwrite a later profile update.
 profile=await C.signProfile({...profile,name:'New remote name',avatar_b64:null,profile_rev:profile.profile_rev+1},account.ident);await publishProfile(profile);
 await expect(desktop.locator('#my-profile img')).toHaveCount(0,{timeout:15000});
 await desktop.locator('#profile-form .primary').click();await expect(desktop.locator('#profile-error')).toContainText('изменён');
 await desktop.locator('[data-close]').click();
 // Reject signed rollback, forged signature and an encryption-key substitution.
 for(const p of [await C.signProfile({...profile,avatar_b64:pixel,profile_rev:profile.profile_rev-1},account.ident),{...profile,avatar_b64:pixel},await C.signProfile({...profile,enc_pub:other.ident.enc_pub,profile_rev:profile.profile_rev+10},account.ident)])await publishProfile(p);
 await desktop.waitForTimeout(700);await expect(desktop.locator('#my-profile img')).toHaveCount(0);
 await publishProfile(profile);
 await panel(desktop);
 for(const key of ['pinned','favorite','unread','muted'])await desktop.locator(`[data-chat-pref=${key}]`).check();
 await desktop.locator('#tools-alias').fill('Local alias');await desktop.locator('#tools-folder').fill('Work');await desktop.locator('#tools-note').fill('Private note');await desktop.locator('#tools-color').selectOption('#779edb');await desktop.locator('#tools-save-organize').click();
 await expect(desktop.locator(`[data-peer=${friend}]`)).toContainText('Local alias');
 await expect(mobile.locator('#contact-head')).toContainText('Local alias',{timeout:15000});
 await panel(desktop,'find');
 for(const [kind,n]of [['all',6],['image',2],['video',1],['voice',1],['file',1],['links',1],['text',1]]){await desktop.locator('#tools-kind').selectOption(kind);await expect(desktop.locator('.tool-result')).toHaveCount(n);}
 await desktop.locator('#tools-kind').selectOption('file');await desktop.locator('[data-star]').click();await desktop.locator('#tools-kind').selectOption('bookmarks');await expect(desktop.locator('.tool-result')).toHaveCount(1);
 await desktop.locator('#tools-query').fill('cat.txt');await desktop.locator('#tools-find').click();await expect(desktop.locator('.tool-result')).toHaveCount(1);
 await desktop.locator('#tools-after').fill('2099-01-01');await desktop.locator('#tools-find').click();await expect(desktop.locator('.tool-result')).toHaveCount(0);
 await desktop.locator('#tools-after').fill('');await desktop.locator('#tools-query').fill('');await desktop.locator('#tools-kind').selectOption('all');
 await desktop.locator('#tools-select-all').click();await expect(desktop.locator('[data-select]:checked')).toHaveCount(6);
 desktop.once('dialog',d=>d.accept());const dl=desktop.waitForEvent('download');await desktop.locator('#tools-export').click();const download=await dl;assert((await fs.readFile(await download.path(),'utf8')).includes('Needle'));
 await desktop.locator('[data-jump]').first().click();await expect(desktop.locator('.message-highlight')).toBeVisible();
 await panel(desktop,'look');await desktop.locator('#tools-density').selectOption('compact');await desktop.locator('#tools-font').selectOption('20');await desktop.locator('#tools-width').selectOption('92');await desktop.locator('[data-look-pref=reduceMotion]').check();await desktop.locator('#tools-save-look').click();
 await expect(desktop.locator('.bubble').first()).toHaveCSS('font-size','20px');
 await panel(desktop,'look');await desktop.locator('#tools-template').fill('A saved reply');await desktop.locator('#tools-template-add').click();await desktop.locator('[data-insert]').click();await expect(desktop.locator('#draft')).toHaveValue('A saved reply');await expect(desktop.locator('#draft-counter')).toContainText('13');
 await panel(desktop);await desktop.locator('[data-chat-pref=archived]').check();await desktop.locator('#tools-save-organize').click();await expect(desktop.locator(`[data-peer=${friend}]`)).toHaveCount(0);
 await desktop.locator('#nav-settings').click();await desktop.locator('#legacy-chat-settings').click();await desktop.locator('#tools-list-mode').selectOption('archive');await desktop.locator('#tools-save-organize').click();await expect(desktop.locator(`[data-peer=${friend}]`)).toBeVisible();
 await desktop.reload();await desktop.locator('[name=username]').fill(owner);await desktop.locator('[name=password]').fill(password);await desktop.locator('.auth-submit').click();await expect(desktop.locator(`[data-peer=${friend}]`)).toContainText('Local alias',{timeout:30000});await desktop.locator(`[data-peer=${friend}]`).click();await expect(desktop.locator('#draft')).toHaveValue('A saved reply');
 await panel(desktop);await expect(desktop.locator('#tools-note')).toHaveValue('Private note');
 await desktop.locator('[data-pane=find]').click();await desktop.locator('#tools-kind').selectOption('bookmarks');await expect(desktop.locator('.tool-result')).toHaveCount(1);
 await desktop.locator('#tools-select-all').click();desktop.once('dialog',d=>d.accept());await desktop.locator('#tools-delete').click();await expect(desktop.locator('.message-row')).toHaveCount(5);await expect(mobile.locator('.message-row')).toHaveCount(6);
 await panel(desktop,'look');await desktop.locator('#tools-font').selectOption('18');await desktop.locator('#tools-save-look').click();await expect(mobile.locator('.bubble').first()).toHaveCSS('font-size','18px',{timeout:15000});
 await mobile.locator('#chat-menu').click();await mobile.locator('#chat-media').click();assert(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await mobile.screenshot({path:'web/.data/workspace-mobile.png'});await mobile.locator('[data-close]').click();
 await desktop.screenshot({path:'web/.data/workspace-desktop.png'});
 assert.deepEqual(errors,[]);
 console.log('PASS: 50-item catalogue, filter primitives, desktop/mobile workspace, local organization, full-history media/type/date search, bookmarks, selection/TXT/deletion isolation, navigation, appearance/font, quick replies/draft counter, encrypted reload persistence, same-account live avatar add/remove, signed rollback/forgery/key rejection and stale settings protection.');
}finally{await broker.endAsync();for(const c of contexts)await c.close();await browser.close();}
