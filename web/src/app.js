import * as P from "./personal-sync.js";
import * as X from "./next-features.js";
import * as U from "./chat-tools.js";
import { canApplyProfile } from "./profile-sync.js";
import * as C from "./crypto.js";
import { REACTIONS, emojiOnly, emojiMotion } from "./emoji.js";
import { downloadsHTML } from "./downloads.js";
import * as A from "./admin-protocol.js";
import { mountAdmin } from "./admin-ui.js";
import logoFallback from "./logo-fallback.js";
import * as H from "./history-transfer.js";
import { initSiteFeatures } from "./site-features.js";

const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const app = $("#app");
const directMqtt = globalThis.CATCHAT_STATIC_TRANSPORT || null;
const storageKey = (nick) => (directMqtt ? directMqtt.storageKey(nick) : nick);
const icons = {
  workspace: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  chat: '<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-2 2V11.5a9.5 9.5 0 0 1 19 0Z"/><path d="M7 11h10M7 15h6"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  settings:
    '<path d="m10 3-1 3-3 1-3 3 2 3v3l3 2 3 3 3-2 3-1 3-3-2-3V9l-3-2-2-4Z"/><circle cx="12" cy="12" r="3"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3"/>',
  arrow: '<path d="M19 12H5m6-6-6 6 6 6"/>',
  send: '<path d="m3 3 19 9-19 9 4-9-4-9ZM7 12h15"/>',
  attach: '<path d="m8 13 7-7a3 3 0 0 1 4 4L9 20a5 5 0 0 1-7-7L13 2"/>',
  smile:
    '<circle cx="12" cy="12" r="9"/><path d="M8 14s1 3 4 3 4-3 4-3M8 8h.01M16 8h.01"/>',
  video: '<rect x="3" y="5" width="12" height="14" rx="4"/><path d="m15 9 6-3v12l-6-3"/>',
  mic: '<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  shield:
    '<path d="m12 2 9 4v6c0 6-9 10-9 10S3 18 3 12V6Z"/><path d="m8 12 3 3 5-6"/>',
  logout: '<path d="M9 3H4v18h5M13 7l5 5-5 5M8 12h14"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
  close: '<path d="m6 6 12 12M6 18 18 6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 1v2M12 21v2M1 12h2M21 12h2M4 4l2 2M18 18l2 2M4 20l2-2M18 6l2-2"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  group:
    '<circle cx="9" cy="8" r="3"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M16 5a3 3 0 0 1 0 6M19 14a5 5 0 0 1 3 5v2"/>',
};
const icon = (n, cls = "") =>
  `<svg class="icon ${cls}" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[n] || icons.chat}</svg>`;
const logo = () =>
  '<img class="brand-logo" src="/icon.png" alt="CatChat" width="150" height="150" decoding="async">';
document.addEventListener(
  "error",
  (event) => {
    const image = event.target;
    if (
      image instanceof HTMLImageElement &&
      image.classList.contains("brand-logo") &&
      image.getAttribute("src") !== logoFallback
    )
      image.src = logoFallback;
  },
  true,
);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const button = (label, ic, cls = "icon-btn", extra = "") =>
  `<button class="${cls}" title="${esc(label)}" aria-label="${esc(label)}" ${extra}>${icon(ic)}</button>`;
const validNick = (n) => /^[a-z0-9]{3,32}$/.test(n);
const nickOf = (p) => p?.username || "";
const S = {
  config: null,
  profile: null,
  ident: null,
  key: null,
  vault: null,
  peer: null,
  filter: "",
  tab: "all",
  reply: null,
  recording: null,
  typing: {},
  online: {},
  busy: false,
  adminMode: false,
  blocked: null,
  historyLimit: 60,
  unreadAnchor: null,
  markingRead: false,
  notifications: new Map(),
  generation: 0,
};
let dbPromise;
function db() {
  return (dbPromise ||= new Promise((resolve, reject) => {
    const r = indexedDB.open("catchat-web", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("vaults");
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  }));
}
async function disk(mode, key, value) {
  const d = await db();
  return new Promise((resolve, reject) => {
    const t = d.transaction("vaults", mode);
    const r = t
      .objectStore("vaults")
      [mode === "readonly" ? "get" : "put"](
        ...(mode === "readonly" ? [key] : [value, key]),
      );
    t.oncomplete = () => resolve(r.result);
    t.onerror = () => reject(t.error);
  });
}
let draftTimer;
function stashDraft() {
  if (!S.vault || !S.peer || !$("#draft")) return;
  S.vault.drafts ||= {};
  const text = $("#draft").value.slice(0, 10000);
  if (text || S.reply)
    S.vault.drafts[S.peer] = {
      text,
      reply: S.reply ? structuredClone(S.reply) : null,
    };
  else delete S.vault.drafts[S.peer];
  clearTimeout(draftTimer);
  draftTimer = setTimeout(() => {
    if (S.vault) save();
  }, 250);
}
let saving = Promise.resolve();
function save() {
  if (!S.vault) return Promise.resolve();
  capturePersonal();
  const key = S.key,
    nick = S.profile.username,
    vaultAddress = storageKey(nick),
    snapshot = structuredClone(S.vault);
  saving = saving
    .catch(() => {})
    .then(async () =>
      disk("readwrite", vaultAddress, await C.seal(key, snapshot)),
    );
  saving.catch(() =>
    toast(
      "Не удалось сохранить историю. Проверьте свободное место в браузере.",
      true,
    ),
  );
  return saving;
}
async function api(path, options = {}) {
  if (directMqtt) return directMqtt.api(path, options);
  const r = await fetch("/api/" + path, {
    credentials: "same-origin",
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  let d;
  try {
    d = await r.json();
  } catch {
    throw Error("Сервер временно недоступен");
  }
  if (!r.ok)
    throw Object.assign(
      Error(typeof d.detail === "string" ? d.detail : "Некорректный запрос"),
      { status: r.status },
    );
  return d;
}
const post = (path, body) =>
  api(path, { method: "POST", body: JSON.stringify(body) });
let toastTimer;
function toast(message, error = false) {
  const t = $("#toast");
  t.textContent = message;
  t.className = error ? "show error" : "show";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = ""), 4500);
}
function modal(title, html, setup) {
  const d = $("#modal");
  if (d.open) d.close();
  d.classList.remove("message-sheet");
  delete d.dataset.sending;
  d.innerHTML = `<div class="modal-head"><h2>${esc(title)}</h2>${button("Закрыть", "close", "icon-btn", "data-close")}</div>${html}`;
  $("[data-close]", d).onclick = () => d.close();
  d.showModal();
  setup?.(d);
}
$("#modal").addEventListener("click", (e) => {
  if (e.target === $("#modal") && e.target.dataset.sending !== "true") {
    const r = e.target.getBoundingClientRect();
    if (
      e.clientX < r.left ||
      e.clientX > r.right ||
      e.clientY < r.top ||
      e.clientY > r.bottom
    )
      e.target.close();
  }
});
function safe(fn) {
  return async (...args) => {
    try {
      return await fn(...args);
    } catch (e) {
      console.error(e);
      toast(e.message || "Что-то пошло не так", true);
    }
  };
}
function avatar(peer, size = "") {
  const p = typeof peer === "string" ? contact(peer) : peer;
  const nick = typeof peer === "string" ? peer : p?.username;
  const name = p?.name || nick || "?";
  const hue = [...name].reduce((a, c) => a + c.charCodeAt(0), 0) % 5;
  const img = p?.avatar_b64;
  return `<span class="avatar color-${hue} ${size}">${img ? `<img src="data:image/jpeg;base64,${esc(img)}" alt="">` : esc(name[0]?.toUpperCase())}</span>`;
}
let personalTimer, personalBusy=false, personalDirty=false;
const personalDevice=localStorage.getItem('catchat-personal-device')||C.id();
localStorage.setItem('catchat-personal-device',personalDevice);
function capturePersonal(){if(!S.vault||!S.ident)return;const t=toolsState();if(P.capture(t,personalDevice)){personalDirty=true;clearTimeout(personalTimer);personalTimer=setTimeout(()=>publishPersonal().catch(()=>{}),1200);}}
async function publishPersonal(){if(personalBusy||!personalDirty||!S.vault||!S.ident||S.blocked)return;personalBusy=true;personalDirty=false;const vault=S.vault,ident=S.ident;try{const personal=await P.seal(toolsState(),ident);if(vault!==S.vault)return;const next=await C.signProfile({...S.profile,personal,ts:C.now(),profile_rev:Math.max(Date.now(),Number(S.profile.profile_rev||S.profile.ts*1000||0)+1)},ident);await api('profile',{method:'PUT',body:JSON.stringify(next)});if(vault===S.vault&&canApplyProfile(S.profile,next))S.profile=next;}catch(e){if(vault===S.vault)personalDirty=true;console.warn('Personal sync pending:',e.message);}finally{personalBusy=false;if(personalDirty&&vault===S.vault){clearTimeout(personalTimer);personalTimer=setTimeout(()=>publishPersonal().catch(()=>{}),5000);}}}
async function receivePersonal(blob){if(!blob)return;const t=toolsState(),remote=await P.unseal(blob,S.ident);const changed=P.merge(t,remote);if(C.canonical(t._sync.records)!==C.canonical(remote.records)){personalDirty=true;clearTimeout(personalTimer);personalTimer=setTimeout(()=>publishPersonal().catch(()=>{}),1200);}if(changed){applyToolsLook();if($('#chat-list'))renderList();if(S.peer&&$('#contact-head strong'))$('#contact-head strong').textContent=name(S.peer);renderMessages(false);}}
function pinsFor(peer){S.vault.sharedPins||={};return S.vault.sharedPins[peer]||={};}
async function toggleSharedPin(m){const group=m.peer.startsWith('#')?S.vault.groups[m.peer.slice(1)]:null;if(group&&group.owner!==S.profile.username)throw Error('В группе закрепляет только владелец');const pins=pinsFor(m.peer),enabled=!pins[m.id]?.enabled;const stamp=[C.now(),C.id()];X.pin(pins,m.id,enabled,stamp);await sendControl('feature',{action:'pin',ref:m.id,enabled},m.peer,stamp);await save();toast(enabled?'Сообщение закреплено':'Закрепление снято');}
function advancedChat(){const peer=S.peer;if(!peer)return;X.advanced({modal,peer,esc,tools:toolsState(),save,refresh:()=>{renderList();renderMessages(false);},send:(type,meta,data)=>sendMessage(type,meta,data,peer),schedule:()=>scheduleMessage(peer),pins:pinsFor(peer),rows:messages(peer),jump:id=>jumpExact(id),own:S.profile,contact:()=>getProfile(peer),recordCircle:()=>safe(()=>X.recordCircle({modal,esc,send:(type,meta,data)=>sendMessage(type,meta,data,peer)}))()});}
function jumpExact(id){const all=messages(S.peer),index=all.findIndex(m=>m.id===id);if(index<0)return;S.historyLimit=Math.max(S.historyLimit,all.length-index+10);renderMessages(false);const el=$(`[data-mid="${id}"]`),area=$('#message-area');if(el&&area)area.scrollTop+=el.getBoundingClientRect().top-area.getBoundingClientRect().top-40;}
function scheduleMessage(peer){S.vault.scheduled||=[];const jobs=S.vault.scheduled.filter(j=>j.peer===peer);const at=new Date(Date.now()+3600000);at.setMinutes(at.getMinutes()-at.getTimezoneOffset());modal('Отложенная отправка',`<form id="schedule-form"><label>Сообщение<textarea name="text" maxlength="10000" required>${esc($('#draft')?.value||'')}</textarea></label><label>Местное время<input name="when" type="datetime-local" value="${at.toISOString().slice(0,16)}" required></label><p class="muted">Очередь на этом устройстве. Вкладка должна работать и быть подключена. После закрытия отправка задержится до следующего входа.</p><p id="schedule-error" class="form-error"></p><button class="primary">Запланировать</button></form><div class="menu-list">${jobs.map(j=>`<button data-cancel-job="${j.id}">${esc(new Date(j.at*1000).toLocaleString('ru'))} · ${esc(j.text.slice(0,40))} · Отменить</button>`).join('')}</div>`,d=>{$('#schedule-form',d).onsubmit=safe(async e=>{e.preventDefault();const f=new FormData(e.target),when=new Date(f.get('when')).getTime()/1000;if(!Number.isFinite(when)||when<=C.now())return $('#schedule-error',d).textContent='Укажите будущее время';S.vault.scheduled.push({id:C.id(),peer,text:f.get('text').trim(),at:when});await save();d.close();toast('Сообщение запланировано на этом устройстве');});for(const b of $$('[data-cancel-job]',d))b.onclick=safe(async()=>{S.vault.scheduled=S.vault.scheduled.filter(j=>j.id!==b.dataset.cancelJob);await save();scheduleMessage(peer);});});}
let nextBusy=false;
async function nextTick(){if(!S.vault||nextBusy||S.blocked)return;nextBusy=true;try{const gone=new Set(S.vault.messages.filter(m=>X.expired(m.extra,C.now())).map(m=>m.id));if(gone.size){S.vault.messages=S.vault.messages.filter(m=>!gone.has(m.id));S.vault.outbox=S.vault.outbox.filter(x=>!gone.has(x.env.id));for(const id of gone){const url=urls.get(id);if(url)URL.revokeObjectURL(url);urls.delete(id);}await save();renderMessages(false);renderList();}if(!S.config.online)return;for(const j of [...(S.vault.scheduled||[])]){if(j.at>C.now())continue;if(!S.vault.messages.some(m=>m.id===j.id))await sendMessage('text',{text:j.text},new Uint8Array(),j.peer,j.id);S.vault.scheduled=S.vault.scheduled.filter(x=>x.id!==j.id);await save();}}finally{nextBusy=false;}}
function leaveChat(){stashDraft();S.peer=null;app.classList.remove('chat-open');renderConversation();renderList();}
window.addEventListener('popstate',()=>{if(S.peer)leaveChat();});
let edgeSwipe;
app.addEventListener('touchstart',e=>{const t=e.changedTouches[0];edgeSwipe=S.peer&&t.clientX<28?{x:t.clientX,y:t.clientY,at:Date.now()}:null;},{passive:true});
app.addEventListener('touchend',e=>{const t=e.changedTouches[0];if(edgeSwipe&&t.clientX-edgeSwipe.x>90&&Math.abs(t.clientY-edgeSwipe.y)<70&&Date.now()-edgeSwipe.at<800){leaveChat();if(history.state?.catchatChat)history.back();}edgeSwipe=null;},{passive:true});

function toolsState() { return S.vault.tools = U.ensureTools(S.vault.tools); }
function applyToolsLook() {
  if (!S.vault) return;
  const t = toolsState(), a = t.appearance, c = U.chatOptions(t, S.peer || "");
  if (a.theme) {
    const light=a.theme==='light';document.documentElement.classList.toggle('light',light);
    localStorage.setItem('catchat-theme',light?'light':'dark');
  }
  if (a.accent) {localStorage.setItem('catchat-accent',a.accent);applyAppearance();}
  app.dataset.density = a.density || "normal";
  app.classList.toggle("tools-hide-avatars", Boolean(a.hideAvatars));
  app.classList.toggle("tools-focus", Boolean(a.focus));
  document.documentElement.classList.toggle("tools-reduce-motion", Boolean(a.reduceMotion));
  app.style.setProperty("--chat-font", (c.font || 16) + "px");
  app.style.setProperty("--bubble-width", (a.width || 78) + "%");
}
function editChatNote(peer){const o=U.chatOptions(toolsState(),peer);modal('Заметка к чату',`<form id="chat-note-form"><label>Название для меня<input name="alias" maxlength="80" value="${esc(o.alias||'')}"></label><label>Папка<input name="folder" maxlength="40" value="${esc(o.folder||'')}"></label><label>Личная заметка<textarea name="note" maxlength="4000" rows="4">${esc(o.note||'')}</textarea></label><button class="primary full">Сохранить</button></form>`,d=>{$('#chat-note-form',d).onsubmit=safe(async e=>{e.preventDefault();const f=new FormData(e.target);Object.assign(o,{alias:f.get('alias').trim(),folder:f.get('folder').trim(),note:f.get('note')});await save();renderList();const title=$('#contact-head strong');if(title&&peer===S.peer)title.textContent=name(peer);d.close();});});}
function mediaLibrary(peer){modal('Медиа и файлы',`<div class="media-filters"><input id="media-query" placeholder="Найти текст или файл" aria-label="Поиск по истории"><select id="media-kind" aria-label="Раздел">${[['image','Фото'],['video','Видео'],['voice','Голосовые'],['file','Файлы'],['links','Ссылки'],['bookmarks','Избранное'],['all','Вся история']].map(([key,title])=>`<option value="${key}">${title}</option>`).join('')}</select></div><div id="media-results" class="media-results"></div>`,d=>{const fill=()=>{const rows=U.filterMessages(messages(peer),toolsState(),{query:$('#media-query',d).value,kind:$('#media-kind',d).value});$('#media-results',d).innerHTML=rows.slice(0,150).map(m=>`<button class="media-result" data-media-jump="${esc(m.id)}">${m.data&&['image','gif'].includes(m.type)?`<img src="${mediaURL(m)}" loading="lazy" alt="Фото">`:icon(m.type==='voice'?'mic':'attach')}<span><strong>${esc((m.text||m.filename||preview(m)).slice(0,120))}</strong><small>${esc(new Date(m.ts*1000).toLocaleString('ru'))}</small></span></button>`).join('')||'<p class="muted">Здесь пока пусто</p>';for(const b of $$('[data-media-jump]',d))b.onclick=()=>{d.close();jumpExact(b.dataset.mediaJump);};};$('#media-query',d).oninput=fill;$('#media-kind',d).onchange=fill;fill();});}
function createPoll(peer){modal('Опрос в группе','<form id="poll-form"><label>Вопрос<input name="question" maxlength="200" required></label><label>Варианты с новой строки<textarea name="options" rows="4" maxlength="1000" required></textarea></label><p class="muted">2–10 вариантов. Голоса видны участникам.</p><p id="poll-error" class="form-error"></p><button class="primary full">Отправить опрос</button></form>',d=>{$('#poll-form',d).onsubmit=safe(async e=>{e.preventDefault();const f=new FormData(e.target),poll={question:f.get('question').trim(),options:f.get('options').split('\n').map(x=>x.trim()).filter(Boolean)};if(!X.metadata({poll},0).poll)return $('#poll-error',d).textContent='Нужны вопрос и 2–10 вариантов до 100 символов';await sendMessage('text',{text:'Опрос: '+poll.question,poll},new Uint8Array(),peer);d.close();});});}
function workspace(peer = S.peer) {
  const t = toolsState(), rows = peer ? messages(peer) : S.vault.messages;
  const names = Object.fromEntries([S.profile.username, ...S.vault.peers, ...Object.keys(S.vault.contacts)].map(p => [p,name(p)]));
  U.mountWorkspace({t, peer, rows, names, peers:S.vault.peers, modal, esc, save, mediaURL,
    refresh:()=>{applyToolsLook();renderList();renderMessages(false);},
    insert:text=>{if (!$("#draft")) return;$("#draft").value += text;stashDraft();updateDraftCount();},
    jump:async(mid,p)=>{await openChat(p);if(!mid)return;const all=messages(p),i=all.findIndex(m=>m.id===mid);if(i<0)return;S.historyLimit=Math.max(60,all.length-i+10);renderMessages(false);const el=$(`[data-mid="${mid}"]`),a=$("#message-area");if(el&&a){a.scrollTop+=el.getBoundingClientRect().top-a.getBoundingClientRect().top-40;el.classList.add("message-highlight");}},
    remove:async ids=>{const set=new Set(ids);S.vault.messages=S.vault.messages.filter(m=>!set.has(m.id));S.vault.outbox=S.vault.outbox.filter(x=>!set.has(x.env.id));t.bookmarks=t.bookmarks.filter(id=>!set.has(id));await save();renderMessages(false);renderList();},
    download:(filename,text)=>{const url=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  });
}
function updateDraftCount(){const node=$("#draft-counter");if(node)node.textContent=`${$("#draft")?.value.length||0} / 10000`;}
function contact(peer) {
  return peer === S.profile?.username
    ? S.profile
    : peer?.startsWith("#")
      ? {
          username: peer,
          name: S.vault.groups[peer.slice(1)]?.name || "Группа",
        }
      : S.vault && Object.hasOwn(S.vault.contacts, peer)
        ? S.vault.contacts[peer]
        : undefined;
}
const name = (peer) => (S.vault?.tools?.chats?.[peer]?.alias || contact(peer)?.name || peer);
const time = (ts) =>
  new Date(ts * 1000).toLocaleTimeString("ru", {
    hour: "2-digit",
    minute: "2-digit",
  });
const preview = (m) =>
  !m
    ? "Начните разговор"
    : m.type === "text"
      ? m.text
      : {
          image: "Фотография",
          gif: "GIF",
          video: "Видео",
          voice: "Голосовое сообщение",
          file: m.filename || "Файл",
        }[m.type] || "Сообщение";
const messages = (peer) =>
  S.vault.messages.filter((m) => m.peer === peer).sort((a, b) => a.ts - b.ts);
function terms() {
  modal(
    "Ваше общение — ваши правила",
    `<div class="terms"><p>CatChat — мессенджер Tele-phone для личного общения. Версия соглашения 1.1 от 03.12.2026.</p><h3>Аккаунт и безопасность</h3><p>Не менее 8 символов в пароле. Восстановления пароля нет: без него вы потеряете доступ к ключам. Не передавайте пароль другим людям.</p><h3>Что видит сервер</h3><p>Личные сообщения и вложения шифруются в вашем браузере по протоколу CatChat v3. Сервер видит отправителя, получателя, время, размер, открытый профиль и зашифрованную копию ключей. Хеш пароля и защищённые паролем ключи доступны в реестре. Используйте длинный уникальный пароль.</p><p>Истории и профили публичны и не шифруются. Истории показываются 24 часа, но могут храниться на сервере дольше. История чатов хранится зашифрованной в этом браузере; очистка данных браузера удалит её.</p><h3>Условия использования</h3><p>Не распространяйте незаконные материалы, спам или вредоносное ПО, не выдавайте себя за других, не используйте сервис для травли. Вы отвечаете за публикуемое содержимое.</p><p>Сервис предоставляется «как есть», без гарантии бесперебойной работы и доставки. Не используйте его как единственное хранилище важных данных. Права на содержимое остаются у вас. Права на название и код принадлежат Tele-phone; распространение без разрешения не допускается.</p><p>Удаление переписки действует только в вашем браузере. Компания может ограничить доступ при нарушениях и изменить условия, запросив повторное принятие. Несовершеннолетним необходимо согласие законного представителя.</p><p>Контакт: carhigfikolol@gmail.com. Исходный полный текст соглашения находится в main.py (build_terms_text).</p></div>`,
  );
}
function auth(mode = "login") {
  document.title = `CatChat ${A.APP_VERSION} — мессенджер`;
  S.generation++;
  S.blocked = null;
  S.profile = null;
  S.ident = null;
  S.vault = null;
  S.peer = null;
  S.unreadAnchor = null;
  clearTimeout(draftTimer);
  app.className = "";
  app.innerHTML = `<main class="auth-layout"><section class="auth-story"><a class="wordmark" href="/">${logo()} CatChat<span>●</span></a><div class="story-copy"><div class="eyebrow"><span class="live-dot"></span> СООБЩЕНИЯ. ФАЙЛЫ. ГРУППЫ.</div><h1>На связи.<br>Где бы вы<br>ни были.</h1><p>Общайтесь, делитесь новостями и планами.<br>CatChat — в браузере, на Android и Windows.</p><div class="illustration"><div class="orbit o1"></div><div class="orbit o2"></div><div class="cat-portrait">${logo()}</div><div class="float-note note-one">Файл отправлен <span>↗</span><small>только что · ✓✓</small></div><div class="float-note note-two">На связи <span>●</span></div><div class="spark s1">✳</div><div class="spark s2">✧</div></div></div><footer>${icon("shield")} Личное остаётся личным.<span>© 2026 CatChat</span></footer></section>
  <section class="auth-panel"><div class="auth-top"><span>CATСHAT · WEB</span><button id="auth-theme" class="icon-btn" aria-label="Сменить тему">${icon("sun")}</button></div><div class="auth-card"><div class="small-logo">${logo()}</div><div class="eyebrow">CATСHAT · ВЕБ-ВЕРСИЯ</div><h2>${mode === "register" ? "Создать аккаунт" : "Вход в CatChat"}</h2><p class="muted">${mode === "register" ? "Выберите имя пользователя и надёжный пароль." : "Войдите с аккаунтом CatChat."}</p><div class="auth-tabs"><button data-mode="login" class="${mode === "login" ? "active" : ""}">Вход</button><button data-mode="register" class="${mode === "register" ? "active" : ""}">Регистрация</button></div>
  <form id="auth-form">${mode === "register" ? '<label>Как вас называть<input name="name" maxlength="80" autocomplete="nickname" placeholder="Ваше имя" required></label>' : ""}<label>Имя пользователя<div class="input-wrap"><span>@</span><input name="username" minlength="3" maxlength="32" autocomplete="username" pattern="[a-z0-9]{3,32}" placeholder="username" required></div></label><label>Пароль<div class="input-wrap"><input name="password" type="password" minlength="${mode === "register" ? 8 : 1}" maxlength="256" autocomplete="${mode === "register" ? "new-password" : "current-password"}" placeholder="${mode === "register" ? "Не менее 8 символов" : "Ваш надёжный пароль"}" required><button type="button" id="reveal" class="reveal" aria-label="Показать пароль">◉</button></div></label>${mode === "register" ? '<label class="checkbox"><input name="terms" type="checkbox" required><span>Принимаю <button type="button" id="terms">условия использования</button></span></label>' : '<p class="password-note">Пароль открывает ваши ключи. Восстановить его нельзя.</p>'}<p class="form-error" id="auth-error" role="alert"></p><button type="submit" class="primary auth-submit">${mode === "register" ? "Создать аккаунт" : "Войти в CatChat"} <span>↗</span></button></form><div class="secure-note">${icon("lock")} Сквозное шифрование. Никакой рекламы.</div>${S.config.transport === "local" ? '<div class="mode-note">Отдельный веб-сервер: аккаунты и сообщения не связаны с приложениями Android и Windows.</div>' : ""}<p id="admin-auth-note" class="mode-note" role="status" hidden></p>${downloadsHTML()}</div><footer class="auth-bottom"><button id="privacy">О конфиденциальности</button><span>Android · Windows · Web <b>✳</b></span></footer></section></main>`;
  $$("[data-mode]").forEach((b) => (b.onclick = () => auth(b.dataset.mode)));
  updateAuthPolicy();
  $("#privacy").onclick = terms;
  $("#terms")?.addEventListener("click", terms);
  $("#auth-theme").onclick = toggleTheme;
  $("#reveal").onclick = () => {
    const i = $("[name=password]");
    i.type = i.type === "password" ? "text" : "password";
  };
  $("#auth-form").onsubmit = async (e) => {
    e.preventDefault();
    const f = new FormData(e.target),
      b = $(".auth-submit"),
      error = $("#auth-error");
    error.textContent = "";
    b.disabled = true;
    b.innerHTML = '<span class="spinner"></span> Выполняется вход…';
    try {
      if (!crypto.subtle)
        throw Error("Для шифрования нужен HTTPS или localhost");
      const username = f.get("username").trim();
      if (!validNick(username))
        throw Error("Логин: 3–32 строчные латинские буквы или цифры");
      if (directMqtt && username === "admin" && mode === "login") {
        const password = f.get("password");
        $("[name=password]").value = "";
        await openAdmin(password);
        return;
      }
      if (directMqtt) {
        await directMqtt.refreshAdmin();
        if (A.isBanned(directMqtt.adminConfig, username))
          throw Error("Этот аккаунт заблокирован администратором");
        if (mode === "register" && A.RESERVED_NICKS.has(username))
          throw Error("Этот @user зарезервирован");
        if (mode === "register" && !directMqtt.adminConfig.registration_open)
          throw Error("Регистрация временно закрыта администратором");
      }
      let profile, ident;
      if (mode === "register") {
        ({ profile, ident } = await C.createAccount(
          username,
          f.get("name").trim() || username,
          f.get("password"),
        ));
        await post("register", profile);
      } else {
        profile = await api("profile/" + username);
        ident = await C.unlock(profile, f.get("password"));
      }
      const challenge = await post("auth/challenge", { username });
      await post("auth/verify", {
        challenge: challenge.challenge,
        signature: await C.sign(
          ident,
          C.bytes("CatChat Web login|" + challenge.challenge),
        ),
      });
      S.profile = profile;
      S.ident = ident;
      S.key = await C.vaultKey(ident);
      const stored = await disk("readonly", storageKey(username));
      S.vault = stored
        ? await C.unseal(S.key, stored)
        : {
            messages: [],
            contacts: {},
            peers: [],
            groups: {},
            stories: {},
            cursor: 0,
            outbox: [],
            settings: { read: true, typing: true, notifications: false },
          };
      S.vault.drafts ||= {};
      await receivePersonal(profile.personal);
      if (directMqtt) {
        S.vault.cursor = 0; // MQTT event IDs are local to this page connection.
        const peers = [
          ...Object.keys(S.vault.contacts),
          ...Object.values(S.vault.groups).flatMap((g) => g.members),
        ];
        await directMqtt.watchPeers(peers);
        S.config.online = directMqtt.online;
      }
      S.generation++;
      S.peer = null;
      S.filter = "";
      S.tab = "all";
      await save();
      shell();
      applyAdminState();
      if (!S.blocked) await status(true);
      const retained = await api("retained");
      for (const event of retained) await incoming(event);
      poll(S.generation);
    } catch (err) {
      console.error(err);
      error.textContent = err.message;
      b.disabled = false;
      b.innerHTML =
        (mode === "register" ? "Создать аккаунт" : "Войти в CatChat") +
        " <span>↗</span>";
    }
  };
}
function toggleTheme() {
  document.documentElement.classList.toggle("light");
  localStorage.setItem(
    "catchat-theme",
    document.documentElement.classList.contains("light") ? "light" : "dark",
  );
  if(S.vault){toolsState().appearance.theme=document.documentElement.classList.contains('light')?'light':'night';save();}
}
function applyAppearance() {
  const rawAccent = localStorage.getItem("catchat-accent") || "default";
  const accent = rawAccent==='green'?'default':rawAccent;
  document.documentElement.dataset.accent = [
    "default",
    "blue",
    "violet",
    "orange", "pink", "teal",
  ].includes(accent)
    ? accent
    : "default";
  document.documentElement.classList.toggle(
    "logo-tinted",
    localStorage.getItem("catchat-logo-tint") === "true",
  );
}
applyAppearance();
if (localStorage.getItem("catchat-theme") === "light")
  document.documentElement.classList.add("light");
async function getProfile(nick, refresh = false) {
  if (directMqtt && A.isBanned(directMqtt.adminConfig, nick))
    throw Error("Этот пользователь заблокирован администратором");
  if (
    !refresh &&
    Object.hasOwn(S.vault.contacts, nick) &&
    !S.vault.contacts[nick]._backup
  )
    return S.vault.contacts[nick];
  const profile = await api("profile/" + nick);
  if (!(await C.verifyProfile(profile)))
    throw Error("Неверная подпись профиля @" + nick);
  const old = S.vault.contacts[nick];
  if (
    old &&
    (old.sign_pub !== profile.sign_pub || old.enc_pub !== profile.enc_pub)
  )
    throw Error("Ключ @" + nick + " изменился. Обмен сообщениями остановлен.");
  if (old && !canApplyProfile(old, profile)) return old;
  S.vault.contacts[nick] = profile;
  await save();
  return profile;
}
function shell() {
  app.className = "messenger";
  app.innerHTML = `<nav class="rail"><a href="#" class="rail-logo" aria-label="CatChat">${logo()}</a><div class="rail-links">${button("Сообщения", "chat", "rail-btn active", 'id="nav-chats"')}${button("Истории", "sun", "rail-btn", 'id="nav-stories"')}${button("Новая группа", "group", "rail-btn", 'id="nav-group"')}</div><div class="rail-bottom">${button("Настройки", "settings", "rail-btn", 'id="nav-settings"')}<button class="self-avatar" id="my-profile" aria-label="Мой профиль">${avatar(S.profile)}</button></div></nav><aside class="sidebar"><header class="sidebar-head"><div><h1>Сообщения<span id="chat-count"></span></h1><p id="network" class="${S.config.online ? "" : "offline"}">${S.config.online ? "В сети" : "Не в сети"}</p></div>${button("Новый чат", "plus", "new-chat", 'id="new-chat"')}</header><div class="search-box">${icon("search")}<input id="chat-search" placeholder="Поиск в чатах" aria-label="Поиск в чатах"><kbd>⌘ K</kbd></div><div class="story-strip" id="story-strip"></div><div class="list-tabs"><button class="active" data-tab="all">Все чаты <span id="total-count">0</span></button><button data-tab="unread">Непрочитанные <span id="unread-count">0</span></button></div><div class="chat-list" id="chat-list"></div><div class="sidebar-footer">${icon("lock")} Только вы и ваши собеседники <span>✧</span></div></aside><main class="conversation" id="conversation"></main>`;
  $("#new-chat").onclick = newChat;
  $("#nav-group").onclick = newGroup;
  $("#nav-settings").onclick = settings;
  $("#my-profile").onclick = settings;
  $("#nav-stories").onclick = stories;
  $("#nav-chats").onclick = () => {
    stashDraft();
    S.peer = null;
    app.classList.remove("chat-open");
    renderConversation();
  };
  $(".rail-logo").onclick = (e) => {
    e.preventDefault();
    stashDraft();
    S.peer = null;
    renderConversation();
  };
  $("#chat-search").oninput = (e) => {
    S.filter = e.target.value;
    renderList();
  };
  $$("[data-tab]").forEach(
    (b) =>
      (b.onclick = () => {
        S.tab = b.dataset.tab;
        $$("[data-tab]").forEach((x) => x.classList.toggle("active", x === b));
        renderList();
      }),
  );
  applyToolsLook();
  renderList();
  renderStories();
  renderConversation();
  renderAnnouncement();
}
function renderList() {
  if (!$("#chat-list") || !S.vault) return;
  const peers = [...S.vault.peers].sort(
    (a, b) => (messages(b).at(-1)?.ts || 0) - (messages(a).at(-1)?.ts || 0),
  );
  const unread = (peer) =>
    messages(peer).filter((m) => m.from !== S.profile.username && !m.read)
      .length;
  const total = peers.reduce((n, p) => n + unread(p), 0);
  $("#total-count").textContent = peers.length;
  $("#unread-count").textContent = total;
  $("#unread-count").hidden = !total;
  $("#chat-count").textContent = peers.length ? " " + peers.length : "";
  document.title = total
    ? `(${total}) CatChat ${A.APP_VERSION}`
    : `CatChat ${A.APP_VERSION}`;
  const tools = toolsState();
  const filtered = U.filterChats(peers, tools, Object.fromEntries(peers.map(p=>[p,name(p)])),
    Object.fromEntries(peers.map(p=>[p,unread(p)])), Object.fromEntries(peers.map(p=>[p,messages(p).at(-1)?.ts||0])),
    {query:S.filter,mode:S.tab === "unread" ? "unread" : tools.mode || "all",folder:tools.folder||"",sort:tools.sort||"recent"});
  const listHTML =
    filtered
      .map((peer) => {
        const m = messages(peer).at(-1),
          n = Math.max(unread(peer), Number(Boolean(U.chatOptions(tools,peer).unread))),
          banned = directMqtt && A.isBanned(directMqtt.adminConfig, peer);
        const opt=U.chatOptions(tools,peer);
        return `<button class="chat-item ${peer === S.peer ? "selected" : ""}" style="--chat-tag:${/^#[a-f0-9]{6}$/i.test(opt.color||'')?opt.color:'transparent'}" data-peer="${esc(peer)}">${avatar(peer)}<span class="chat-info"><span class="chat-top"><strong>${opt.pinned?'⌁ ':''}${opt.favorite?'☆ ':''}${esc(name(peer))}${opt.muted?' · ◌':''}</strong><time>${m ? time(m.ts) : ""}</time></span><span class="chat-bottom"><span>${m?.from === S.profile.username ? '<span class="ticks">✓✓</span> ' : ""}${esc(banned ? "Заблокирован администратором" : preview(m))}</span>${n ? `<b class="badge">${n}</b>` : ""}</span></span></button>`;
      })
      .join("") ||
    `<div class="list-empty">${icon(S.filter ? "search" : "chat")}<h3>${S.filter ? "Ничего не найдено" : S.tab === "unread" ? "Всё прочитано" : "Здесь начнутся разговоры"}</h3><p>${S.filter ? "Попробуйте другое имя" : S.tab === "unread" ? "Можно выдохнуть и вернуться к своим делам." : "Найдите друга по @user и скажите «привет»."}</p>${!S.filter && S.tab !== "unread" ? '<button class="text-button" id="empty-new">Начать разговор ↗</button>' : ""}</div>`;
  const list = $("#chat-list");
  if (list.dataset.rendered !== listHTML) {
    list.innerHTML = listHTML;
    list.dataset.rendered = listHTML;
  }
  $$("[data-peer]", $("#chat-list")).forEach(
    (b) => (b.onclick = () => openChat(b.dataset.peer)),
  );
  $("#empty-new")?.addEventListener("click", newChat);
}
function renderStories() {
  if (!$("#story-strip")) return;
  const active = Object.values(S.vault.stories).filter(
    (s) =>
      s.ts > Date.now() / 1000 - 86400 &&
      s.author !== S.profile.username &&
      !(directMqtt && A.isBanned(directMqtt.adminConfig, s.author)) &&
      S.vault.contacts[s.author],
  );
  $("#story-strip").innerHTML =
    `<button class="story-add" id="add-story"><span>${icon("plus")}</span><small>Моя история</small></button>` +
    active
      .slice(0, 6)
      .map(
        (s) =>
          `<button class="story-person" data-story="${esc(s.author)}">${avatar(s.author)}<small>${esc(name(s.author).split(" ")[0])}</small></button>`,
      )
      .join("");
  $("#add-story").onclick = createStory;
  $$("[data-story]").forEach(
    (b) => (b.onclick = () => showStory(b.dataset.story)),
  );
}
function newChat() {
  modal(
    "Начните с «привет»",
    `<p class="muted">Введите точный @user вашего собеседника.</p><form id="find-form"><label>Имя пользователя<div class="input-wrap"><span>@</span><input name="nick" pattern="[a-z0-9]{3,32}" required autofocus placeholder="username"></div></label><p id="find-error" class="form-error"></p><button class="primary full">Найти пользователя ${icon("search")}</button></form><div id="find-result"></div>`,
    (d) => {
      $("#find-form", d).onsubmit = async (e) => {
        e.preventDefault();
        const b = $("button[type=submit]", d) || $(".primary", d);
        b.disabled = true;
        try {
          const nick = new FormData(e.target)
            .get("nick")
            .trim()
            .replace(/^@/, "");
          if (nick === S.profile.username)
            throw Error("Это вы! Попробуйте @user друга.");
          const p = await getProfile(nick, true);
          $("#find-result", d).innerHTML =
            `<div class="person-result">${avatar(p)}<div><strong>${esc(p.name)}</strong><small>@${esc(nick)}</small></div><button class="primary" id="start-chat">Написать ↗</button></div>`;
          $("#start-chat", d).onclick = () => {
            if (!S.vault.peers.includes(nick)) S.vault.peers.push(nick);
            save();
            d.close();
            openChat(nick);
          };
          $("#find-error", d).textContent = "";
        } catch (err) {
          $("#find-error", d).textContent = err.message;
        } finally {
          b.disabled = false;
        }
      };
    },
  );
}
async function openChat(peer) {
  if (S.blocked) return;
  stashDraft();
  if (S.peer !== peer) S.historyLimit = 60;
  S.unreadAnchor =
    messages(peer).find((m) => m.from !== S.profile.username && !m.read)?.id ||
    null;
  if (!S.peer && !history.state?.catchatChat) history.pushState({catchatChat:true},'');
  S.peer = peer;
  const tools=toolsState();U.visitChat(tools,peer);U.chatOptions(tools,peer).unread=false;
  applyToolsLook();
  closeNotifications(peer);
  S.reply = null;
  app.classList.add("chat-open");
  renderConversation();
  renderList();
  if (S.unreadAnchor) jumpToUnread();
  if (atBottom()) await markRead(peer);
  updateJumpButton();
  if (!peer.startsWith("#"))
    safe(async () => {
      await getProfile(peer, true);
      renderList();
    })();
}
function renderConversation() {
  const box = $("#conversation");
  if (!box) return;
  if (!S.peer) {
    box.innerHTML = `<div class="welcome"><div class="welcome-art"><div class="welcome-orbit"></div><div class="welcome-cat">${logo()}</div><span class="welcome-star">✳</span><span class="welcome-heart">♡</span></div><span class="eyebrow">СВЯЗЬ, В КОТОРОЙ ЕСТЬ ТЕПЛО</span><h2>Хорошо, что вы здесь.</h2><p>Выберите разговор слева или начните новый.<br>Иногда одно «как ты?» меняет целый день.</p><button class="primary" id="welcome-new">Начать разговор ${icon("plus")}</button><div class="welcome-chips"><span>${icon("lock")} Шифрование</span><span>✧ Без рекламы</span><span>♡ Для своих</span></div></div><div class="conversation-footer"><span class="live-dot"></span> ВАШЕ ЛИЧНОЕ ПРОСТРАНСТВО <span>CATСHAT WEB</span></div>`;
    $("#welcome-new").onclick = newChat;
    return;
  }
  const peer = S.peer;
  if (!$("#composer", box))
    box.innerHTML = `<header class="conversation-head">${button("Назад", "arrow", "icon-btn back", 'id="back"')}<button class="contact-head" id="contact-head">${avatar(peer)}<span><strong>${esc(name(peer))}</strong><small id="peer-status">${statusText(peer)}</small></span></button><div class="head-actions">${button("Поиск в переписке", "search", "icon-btn", 'id="message-search"')}${button("О чате", "more", "icon-btn", 'id="chat-menu"')}</div></header><div class="chat-search-panel" hidden><input id="message-filter" placeholder="Найти сообщение…" aria-label="Найти сообщение">${button("Закрыть поиск", "close", "icon-btn", 'id="close-filter"')}</div><div class="message-area" id="message-area"><div class="encryption-banner">${icon("lock")} Этот разговор виден только его участникам.</div><div id="messages"></div></div><div class="jump-controls"><button id="jump-unread" hidden>К новым сообщениям</button><button id="jump-latest" hidden>↓ Вниз <span id="jump-count"></span></button></div><div id="reply-bar"></div><form class="composer" id="composer">${button("Прикрепить файл", "attach", "icon-btn", 'type="button" id="attach"')}<textarea id="draft" rows="1" maxlength="10000" placeholder="Сообщение…" aria-label="Сообщение"></textarea>${button("Эмодзи", "smile", "icon-btn", 'type="button" id="emoji"')}${button("Записать кружочек", "video", "icon-btn", 'type="button" id="circle-record"')}${button("Голосовое сообщение", "mic", "icon-btn", 'type="button" id="record"')}${button("Отправить", "send", "send-btn", 'type="submit" id="send"')}</form><div class="composer-hint"><span id="draft-counter" aria-label="Символов в черновике"></span> Enter — отправить <span>Shift + Enter — новая строка</span>${icon("lock")}</div><input type="file" id="attachment" hidden>`;
  $("#contact-head").innerHTML =
    `${avatar(peer)}<span><strong>${esc(name(peer))}</strong><small id="peer-status">${statusText(peer)}</small></span>`;
  const draft = Object.hasOwn(S.vault.drafts || {}, peer)
    ? S.vault.drafts[peer]
    : null;
  $("#draft").value =
    typeof draft?.text === "string" ? draft.text.slice(0, 10000) : "";
  S.reply = draft?.reply && validNick(draft.reply.sender) ? draft.reply : null;
  $("#draft").style.height = "auto";
  $("#message-filter").value = "";
  $(".chat-search-panel").hidden = true;
  renderReply();
  $("#back").onclick = () => {leaveChat();if(history.state?.catchatChat)history.back();};
  $("#contact-head").onclick = () => peerInfo(S.peer);
  $("#chat-menu").onclick = () => chatMenu(S.peer);
  $("#message-search").onclick = () => {
    $(".chat-search-panel").hidden = false;
    $("#message-filter").focus();
  };
  $("#close-filter").onclick = () => {
    $(".chat-search-panel").hidden = true;
    $("#message-filter").value = "";
    renderMessages();
  };
  $("#message-filter").oninput = () => renderMessages(false);
  $("#attach").onclick = () => $("#attachment").click();
  $("#attachment").onchange = safe(async (e) => {
    const file = e.target.files[0];
    if (file) await sendFile(file);
    e.target.value = "";
  });
  $("#emoji").onclick = emojiPicker;
  $("#circle-record").onclick = safe(() => X.recordCircle({modal,esc,send:(type,meta,data)=>sendMessage(type,meta,data,peer)}));
  $("#record").onclick = safe(recordVoice);
  $("#composer").onsubmit = safe(async (e) => {
    e.preventDefault();
    await sendText();
  });
  $("#draft").onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      safe(sendText)();
    }
  };
  $("#draft").oninput = (e) => {
    updateDraftCount();
    e.target.style.height = "auto";
    e.target.style.height = Math.min(e.target.scrollHeight, 140) + "px";
    stashDraft();
    sendTyping();
  };
  $("#message-area").onscroll = () => {
    updateJumpButton();
    if (atBottom() && !document.hidden && S.peer && !S.markingRead)
      safe(() => markRead(S.peer))();
  };
  $("#jump-latest").onclick = safe(async () => {
    S.historyLimit = Math.max(S.historyLimit, 60);
    renderMessages(true);
    await markRead(S.peer);
    updateJumpButton();
  });
  $("#jump-unread").onclick = jumpToUnread;
  updateDraftCount();
  renderMessages(!S.unreadAnchor);
}
function statusText(peer) {
  if (directMqtt && A.isBanned(directMqtt.adminConfig, peer))
    return "Заблокирован администратором";
  return peer.startsWith("#")
    ? `${S.vault.groups[peer.slice(1)]?.members.length || 0} участников`
    : S.typing[peer] > Date.now()
      ? "печатает…"
      : S.online[peer]?.online && S.online[peer].ts > C.now() - 90
        ? "в сети"
        : "личный разговор";
}
const urls = new Map();
function mediaURL(m) {
  if (!urls.has(m.id)) {
    const ext = m.filename?.split(".").at(-1)?.toLowerCase();
    const mime =
      {
        jpg: "image/jpeg",
        jpeg: "image/jpeg",
        png: "image/png",
        gif: "image/gif",
        webp: "image/webp",
        mp4: "video/mp4",
        webm: m.type === "voice" ? "audio/webm" : "video/webm",
        ogg: "audio/ogg",
        m4a: "audio/mp4",
        mp3: "audio/mpeg",
      }[ext] || "application/octet-stream";
    urls.set(
      m.id,
      URL.createObjectURL(new Blob([C.un64(m.data)], { type: mime })),
    );
  }
  return urls.get(m.id);
}
function renderMessages(scroll = true) {
  const root = $("#messages");
  if (!root || !S.peer) return;
  const filter = $("#message-filter")?.value.toLowerCase() || "";
  let lastDay = "";
  const area = $("#message-area");
  const all = messages(S.peer).filter(
    (m) =>
      !filter || (m.text || m.filename || "").toLowerCase().includes(filter),
  );
  const visible = filter ? all : all.slice(-S.historyLimit);
  let html =
    visible
      .map((m) => {
        const mine = m.from === S.profile.username,
          day = new Date(m.ts * 1000).toLocaleDateString("ru", {
            day: "numeric",
            month: "long",
          });
        let label = "";
        if (day !== lastDay) {
          lastDay = day;
          label = `<div class="day-label"><span>${esc(day)}</span></div>`;
        }
        if (m.id === S.unreadAnchor)
          label +=
            '<div class="unread-divider" id="unread-divider">Новые сообщения</div>';
        const emojis = m.type === "text" && !m.data ? emojiOnly(m.text) : [];
        let body = emojis.length
          ? `<span class="emoji-message ${S.vault.settings.animateEmoji === false ? "emoji-still" : ""}" role="img" aria-label="${esc(m.text)}">${emojis.map((emoji) => `<span class="animated-emoji emoji-${emojiMotion(emoji)}" aria-hidden="true">${esc(emoji)}</span>`).join("")}</span>`
          : esc(m.text).replace(/\n/g, "<br>");
        if (m.missingFile)
          body += '<p class="muted">Вложение отсутствовало в копии</p>';
        if (m.data) {
          const url = mediaURL(m);
          body =
            m.type === "image" || m.type === "gif"
              ? `<a href="${url}" target="_blank" rel="noopener"><img class="message-image" src="${url}" alt="${esc(m.filename || "Фотография")}" loading="lazy"></a>`
              : m.type === "video"
                ? `<video class="${m.extra?.circle?'circle-video':''}" src="${url}" controls playsinline preload="metadata"></video>`
                : m.type === "voice"
                  ? `<audio data-voice="${m.id}" src="${url}" controls preload="metadata"></audio><button data-voice-speed="${m.id}">${S.vault.voiceRate||1}×</button>`
                  : `<a class="file-card" href="${url}" download="${esc(m.filename || "file")}">${icon("download")}<span>${esc(m.filename || "Файл")}<small>${Math.ceil(C.un64(m.data).length / 1024)} КБ · Скачать</small></span></a>`;
        }
        if(m.extra?.poll)body=X.pollHTML(m,esc);
        if(pinsFor(S.peer)[m.id]?.enabled)body='<small class="pin-badge">⌁ Закреплено</small>'+body;
        if(m.extra?.expires_at)body+='<small class="expiry-badge">Исчезнет '+esc(new Date(m.extra.expires_at*1000).toLocaleString('ru'))+'</small>';
        return (
          label +
          `<div class="message-row ${mine ? "mine" : ""}" data-mid="${m.id}">${!mine && S.peer.startsWith("#") ? avatar(m.from, "tiny") : ""}<div class="bubble">${!mine && S.peer.startsWith("#") ? `<b class="sender-name">${esc(name(m.from))}</b>` : ""}${m.reply ? `<div class="reply-preview" role="button" tabindex="0" data-reply-jump="${esc(m.reply.id)}"><strong>${esc(name(m.reply.sender))}</strong><span>${esc(m.reply.preview)}</span></div>` : ""}${body}<div class="message-meta">${m.imported && m.status === "pending" ? "Импортировано · не отправлено · " : ""}${m.edited ? "изменено · " : ""}${time(m.ts)} ${mine ? `<span class="${m.status === "read" ? "read" : ""}">${m.failed ? "!" : m.status === "pending" ? "◷" : m.status === "sent" ? "✓" : "✓✓"}</span>` : ""}</div>${m.failed ? `<button class="retry-message" data-retry="${m.id}">Повторить отправку</button>` : ""}${
            Object.keys(m.reactions || {}).length
              ? `<div class="reactions">${Object.values(m.reactions)
                  .map(
                    (emoji) =>
                      `<span class="reaction-emoji">${esc(emoji)}</span>`,
                  )
                  .join(" ")}</div>`
              : ""
          }</div><button class="message-options" data-options="${m.id}" title="Действия с сообщением" aria-label="Действия с сообщением">${icon("more")}</button></div>`
        );
      })
      .join("") ||
    `<div class="conversation-empty"><span>✧</span><h3>${filter ? "Ничего не найдено" : "У каждого разговора есть начало."}</h3><p>${filter ? "Попробуйте другой запрос." : "Пусть этим началом будет ваше «привет»."}</p></div>`;
  if (!filter && all.length > visible.length) {
    html =
      `<button id="load-older" class="load-older">Загрузить предыдущие (${all.length - visible.length})</button>` +
      html;
  }
  reconcileMessages(root, html);
  if ($("#load-older")) {
    $("#load-older").onclick = () => {
      const height = area.scrollHeight,
        top = area.scrollTop;
      S.historyLimit += 60;
      renderMessages(false);
      area.scrollTop = top + area.scrollHeight - height;
    };
  }
  $$("[data-options]", root).forEach(
    (b) => (b.onclick = () => messageMenu(b.dataset.options)),
  );
  $$("[data-retry]", root).forEach(
    (button) =>
      (button.onclick = safe(async () => {
        for (const item of S.vault.outbox)
          if (item.env.id === button.dataset.retry) item.lastSent = 0;
        await flushOutbox();
      })),
  );
  $$('[data-vote]',root).forEach(b=>b.onclick=safe(async()=>{const m=S.vault.messages.find(m=>m.id===b.dataset.vote);if(!m?.extra?.poll)return;const stamp=[C.now(),C.id()],option=Number(b.dataset.option);X.vote(m.extra.poll,S.profile.username,option,stamp);await sendControl('feature',{action:'vote',ref:m.id,option},m.peer,stamp);await save();renderMessages(false);}));
  $$('audio[data-voice]',root).forEach(audio=>{const id=audio.dataset.voice;audio.playbackRate=S.vault.voiceRate||1;audio.onloadedmetadata=()=>{const position=S.vault.voicePositions?.[id]||0;if(position&&position<audio.duration-1)audio.currentTime=position;};let last=0;audio.ontimeupdate=()=>{if(Date.now()-last<1500)return;last=Date.now();S.vault.voicePositions||={};S.vault.voicePositions[id]=audio.currentTime;save();};audio.onended=()=>{delete S.vault.voicePositions?.[id];save();};});
  $$('[data-voice-speed]',root).forEach(b=>b.onclick=()=>{const rates=[1,1.5,2];S.vault.voiceRate=rates[(rates.indexOf(S.vault.voiceRate||1)+1)%3];for(const a of $$('audio[data-voice]',root))a.playbackRate=S.vault.voiceRate;for(const button of $$('[data-voice-speed]',root))button.textContent=S.vault.voiceRate+'×';save();});
  $$("[data-reply-jump]",root).forEach(b=>{b.onclick=()=>{const id=b.dataset.replyJump;const all=messages(S.peer),index=all.findIndex(m=>m.id===id);if(index<0)return toast("Сообщение отсутствует на этом устройстве");S.historyLimit=Math.max(S.historyLimit,all.length-index+10);renderMessages(false);const el=$(`[data-mid="${id}"]`);if(el)area.scrollTop+=el.getBoundingClientRect().top-area.getBoundingClientRect().top-40;};b.onkeydown=e=>{if(e.key==='Enter')b.click();};});
  if (scroll) {
    const a = $("#message-area");
    a.scrollTop = a.scrollHeight;
  }
  updateJumpButton();
}
function atBottom() {
  const area = $("#message-area");
  return !area || area.scrollHeight - area.scrollTop - area.clientHeight < 80;
}
function updateJumpButton() {
  if (!$("#jump-latest") || !S.peer) return;
  const unread = messages(S.peer).filter(
    (m) => m.from !== S.profile.username && !m.read,
  );
  $("#jump-latest").hidden = atBottom();
  $("#jump-count").textContent = unread.length ? String(unread.length) : "";
  $("#jump-unread").hidden = !unread.length || atBottom();
}
function jumpToUnread() {
  if (!S.peer) return;
  const all = messages(S.peer);
  const index = all.findIndex((m) => m.id === S.unreadAnchor);
  if (index < 0) return;
  S.historyLimit = Math.max(S.historyLimit, all.length - index + 10);
  renderMessages(false);
  // Scroll only the conversation, never the document or surrounding panels.
  const area = $("#message-area"),
    divider = $("#unread-divider");
  if (area && divider)
    area.scrollTop +=
      divider.getBoundingClientRect().top -
      area.getBoundingClientRect().top -
      area.clientHeight / 2;
  updateJumpButton();
}
function reconcileMessages(root, html) {
  const template = document.createElement("template");
  template.innerHTML = html;
  const byID = new Map(
    [...root.querySelectorAll("[data-mid]")].map((node) => [
      node.dataset.mid,
      node,
    ]),
  );
  const desired = [...template.content.children],
    keep = new Set();
  desired.forEach((next, index) => {
    const current = next.dataset.mid
      ? byID.get(next.dataset.mid)
      : root.children[index];
    const node =
      current && current.outerHTML === next.outerHTML ? current : next;
    keep.add(node);
    if (root.children[index] !== node)
      root.insertBefore(node, root.children[index] || null);
  });
  for (const node of [...root.children]) if (!keep.has(node)) node.remove();
}
async function publish(kind, peer, data) {
  return post("publish", {
    kind,
    peer,
    payload: C.b64(C.bytes(JSON.stringify(data))),
  });
}
async function status(online) {
  if (!S.profile) return;
  try {
    await publish("status", S.profile.username, { online, ts: C.now() });
  } catch {}
}
let lastTyping = 0;
function sendTyping() {
  if (
    !S.vault.settings.typing ||
    S.peer.startsWith("#") ||
    Date.now() - lastTyping < 2500
  )
    return;
  lastTyping = Date.now();
  safe(async () =>
    publish(
      "typing",
      S.peer,
      await C.control(S.ident, S.profile.username, S.peer, "typing"),
    ),
  )();
}
async function sendText() {
  const input = $("#draft"),
    value = input.value.trim(),
    peer = S.peer;
  if (!value || S.busy) return;
  const reply = S.reply;
  input.value = "";
  input.style.height = "auto";
  S.reply = null;
  stashDraft();
  renderReply();
  try {
    await sendMessage(
      "text",
      { text: value, ...(reply ? { reply } : {}) },
      new Uint8Array(),
      peer,
    );
  } catch (error) {
    S.vault.drafts ||= {};
    if (!S.vault.drafts[peer]?.text)
      S.vault.drafts[peer] = { text: value, reply };
    if (S.peer === peer && !input.value) {
      input.value = value;
      S.reply = reply;
      renderReply();
    }
    await save();
    throw error;
  }
}
async function sendFile(file) {
  if (!S.peer) throw Error("Сначала выберите чат");
  if (file.size > 600000)
    throw Error("Максимальный размер вложения — 600 КБ (лимит CatChat).");
  const peer = S.peer,
    generation = S.generation;
  const ext = file.name.split(".").at(-1).toLowerCase();
  const image =
    /^image\/(png|jpeg|webp|gif|bmp|avif)$/.test(file.type) &&
    !["svg", "html"].includes(ext);
  const type = image
    ? ext === "gif"
      ? "gif"
      : "image"
    : /^video\/(mp4|webm|ogg)$/.test(file.type)
      ? "video"
      : "file";
  const url = ["image", "gif", "video"].includes(type)
    ? URL.createObjectURL(file)
    : null;
  modal(
    "Отправить файл",
    `<form id="attachment-preview"><p><strong>${esc(file.name)}</strong></p><p>${Math.ceil(file.size / 1024)} КБ · Получатель: ${esc(name(peer))}</p>${image ? `<img class="attachment-preview" src="${url}" alt="Предпросмотр вложения">` : type === "video" ? `<video class="attachment-preview" src="${url}" controls preload="metadata"></video>` : '<p class="muted">Файл будет отправлен как вложение.</p>'}<progress id="attachment-progress" max="100" value="0" hidden></progress><p id="attachment-stage" role="status"></p><p class="form-error" id="attachment-error"></p><button class="primary full" id="confirm-attachment">Отправить файл</button><button type="button" class="setting-row" id="cancel-attachment">Отмена</button></form>`,
    (d) => {
      const dispose = () => {
        if (url) URL.revokeObjectURL(url);
      };
      d.addEventListener("close", dispose, { once: true });
      const preventCancel = (event) => {
        if (d.dataset.sending === "true") event.preventDefault();
      };
      d.addEventListener("cancel", preventCancel);
      d.addEventListener(
        "close",
        () => {
          delete d.dataset.sending;
          d.removeEventListener("cancel", preventCancel);
        },
        { once: true },
      );
      $("#cancel-attachment", d).onclick = () => d.close();
      $("#attachment-preview", d).onsubmit = async (event) => {
        event.preventDefault();
        const b = $("#confirm-attachment", d);
        b.disabled = true;
        d.dataset.sending = "true";
        $("#cancel-attachment", d).disabled = true;
        $("[data-close]", d).disabled = true;
        const progress = $("#attachment-progress", d);
        progress.hidden = false;
        progress.value = 10;
        $("#attachment-error", d).textContent = "";
        try {
          if (generation !== S.generation || !S.vault)
            throw Error("Сессия изменилась. Выберите файл заново.");
          $("#attachment-stage", d).textContent = "Чтение и шифрование…";
          const bytes = new Uint8Array(await file.arrayBuffer());
          progress.value = 35;
          $("#attachment-stage", d).textContent =
            "Сохранение в очередь и отправка…";
          const message = await sendMessage(
            type,
            { filename: file.name },
            bytes,
            peer,
          );
          progress.value = 100;
          d.close();
          toast(
            message.failed
              ? "Файл сохранён в очереди. Повторите отправку после подключения."
              : "Файл добавлен в отправленные сообщения",
          );
        } catch (error) {
          $("#attachment-error", d).textContent = error.message;
          delete d.dataset.sending;
          $("#cancel-attachment", d).disabled = false;
          $("[data-close]", d).disabled = false;
          b.disabled = false;
        }
      };
    },
  );
}
async function sendMessage(type, meta, data = new Uint8Array(), peer = S.peer, messageId = null) {
  if (S.blocked) throw Error(S.blocked.title);
  if (!peer) throw Error("Сначала выберите чат");
  S.busy = true;
  try {
    const group = peer.startsWith("#") ? S.vault.groups[peer.slice(1)] : null;
    if (group) meta = { ...meta, group: peer.slice(1) };
    const recipients = group
      ? group.members.filter(
          (n) =>
            n !== S.profile.username &&
            !(directMqtt && A.isBanned(directMqtt.adminConfig, n)),
        )
      : [peer];
    if (!recipients.length) throw Error("В группе нет доступных получателей");
    const mid = messageId || C.id();
    const ttl=U.chatOptions(toolsState(),peer).ttl||0;
    if(X.TTLS.includes(ttl)&&ttl)meta={...meta,ttl};
    const extra=X.metadata(meta,C.now());
    const envs = [];
    for (const nick of recipients) {
      const p = await getProfile(nick);
      envs.push({
        peer: nick,
        env: await C.encrypt(
          S.ident,
          S.profile.username,
          nick,
          p.enc_pub,
          type,
          C.frame(meta, data),
          mid,
        ),
      });
    }
    const m = {
      id: mid,
      peer,
      from: S.profile.username,
      type,
      text: meta.text || "",
      filename: meta.filename,
      data: data.length ? C.b64(data) : null,
      ts: C.now(),
      status: "pending",
      read: true,
      reactions: {},
      reply: meta.reply,
      extra,
    };
    S.vault.messages.push(m);
    if (!S.vault.peers.includes(peer)) S.vault.peers.push(peer);
    for (const item of envs) S.vault.outbox.push(item);
    await save();
    renderMessages();
    renderList();
    await flushOutbox();
    return m;
  } finally {
    S.busy = false;
  }
}
let flushing = false;
async function flushOutbox() {
  if (flushing || !S.vault) return;
  flushing = true;
  try {
    for (const item of [...S.vault.outbox]) {
      if (directMqtt && A.isBanned(directMqtt.adminConfig, item.peer)) continue;
      if (directMqtt && item.lastSent && Date.now() - item.lastSent < 60000)
        continue;
      try {
        await publish("inbox", item.peer, item.env);
        const m = S.vault.messages.find((m) => m.id === item.env.id);
        if (m) {
          if (m.status === "pending") m.status = "sent";
          m.failed = false;
        }
        if (directMqtt) item.lastSent = Date.now();
        else S.vault.outbox = S.vault.outbox.filter((i) => i !== item);
        await save();
      } catch (e) {
        const m = S.vault.messages.find((m) => m.id === item.env.id);
        if (m) m.failed = true;
        break;
      }
    }
    renderMessages(false);
  } finally {
    flushing = false;
  }
}
async function sendControl(type, meta, peer = S.peer, stamp = [C.now(),C.id()]) {
  const group = peer.startsWith("#") ? S.vault.groups[peer.slice(1)] : null;
  if (group) meta = { ...meta, group: peer.slice(1) };
  const recipients = group
    ? group.members.filter(
        (n) =>
          n !== S.profile.username &&
          !(directMqtt && A.isBanned(directMqtt.adminConfig, n)),
      )
    : [peer];
  for (const nick of recipients) {
    const p = await getProfile(nick);
    const env = await C.encrypt(
      S.ident,
      S.profile.username,
      nick,
      p.enc_pub,
      type,
      C.frame(meta),
      stamp[1],stamp[0],
    );
    S.vault.outbox.push({ peer: nick, env });
  }
  await save();
  await flushOutbox();
}
async function ack(peer, ref, status) {
  await publish(
    "inbox",
    peer,
    await C.control(S.ident, S.profile.username, peer, "ack", ref, status),
  );
}
async function markRead(peer) {
  if (!S.vault || S.markingRead || document.hidden || S.blocked || S.adminMode)
    return;
  S.markingRead = true;
  try {
    for (const m of messages(peer))
      if (m.from !== S.profile.username && !m.read) {
        m.read = true;
        if (S.vault.settings.read) await ack(m.from, m.id, "read");
      }
    await save();
    renderList();
    updateJumpButton();
  } finally {
    S.markingRead = false;
  }
}
async function incoming(event) {
  if (S.blocked || S.adminMode) return;
  const raw = C.un64(event.body);
  const parts = event.topic.split("/");
  const kind = parts[2],
    nick = parts[3];
  if (kind === "registry") {
    if (!raw.length) return;
    const profile = JSON.parse(C.text.decode(raw));
    if (!(await C.verifyProfile(profile)) || profile.username !== nick) return;
    const old = nick === S.profile.username ? S.profile : S.vault.contacts[nick];
    if (nick===S.profile.username && old?.enc_pub===profile.enc_pub && old?.sign_pub===profile.sign_pub)
      await receivePersonal(profile.personal);
    if (!canApplyProfile(old, profile)) return;
    if (nick === S.profile.username) {
      S.profile = profile;
      if ($("#my-profile")) $("#my-profile").innerHTML = avatar(profile);
      // Refresh just the photo; never overwrite a form the user is typing in.
      const photo = $("#profile-form .profile-edit > .avatar");
      if (photo) photo.outerHTML = avatar(profile, "large");
    } else S.vault.contacts[nick] = profile;
    return;
  }
  if (kind === "status") {
    const s = JSON.parse(C.text.decode(raw));
    S.online[nick] = s;
    return;
  }
  if (kind === "stories") {
    if (!raw.length) {
      delete S.vault.stories[nick];
      return;
    }
    if (directMqtt && A.isBanned(directMqtt.adminConfig, nick)) return;
    // The legacy server exposes public retained stories for all accounts. Do not
    // turn unrelated authors into contacts or crowd friends out of the strip.
    if (nick !== S.profile.username && !Object.hasOwn(S.vault.contacts, nick))
      return;
    try {
      let s, data;
      if (raw[0] === 123) {
        s = JSON.parse(C.text.decode(raw));
        data = new Uint8Array();
      } else {
        ({ meta: s, data } = C.unframe(raw));
      }
      if (
        !["text", "image", "video"].includes(s.kind) ||
        s.author !== nick ||
        s.ts < C.now() - 86400 ||
        s.ts > C.now() + 300 ||
        String(s.text).length > 120 ||
        data.length > 850000
      )
        return;
      const p =
        nick === S.profile.username ? S.profile : await getProfile(nick);
      const sigdata =
        s.kind === "text"
          ? ["CC3S", s.author, s.text, s.color, s.ts]
          : [
              "CC3S2",
              s.author,
              s.kind,
              s.text || "",
              s.color || "",
              s.ts,
              s.sha,
            ];
      if (s.kind !== "text" && (await digest(data)) !== s.sha) return;
      if (await C.verify(p.sign_pub, s.sig, C.bytes(sigdata.join("|"))))
        S.vault.stories[nick] = {
          ...s,
          ...(data.length ? { data: C.b64(data) } : {}),
        };
    } catch {}
    return;
  }
  const env = JSON.parse(C.text.decode(raw));
  if (directMqtt && A.isBanned(directMqtt.adminConfig, env.from)) return;
  if (env.v !== 3 || env.to !== S.profile.username || !validNick(env.from))
    return;
  const p = await getProfile(env.from);
  if (kind === "typing") {
    if (
      (await C.verify(p.sign_pub, env.sig, C.controlData(env))) &&
      Math.abs(C.now() - env.ts) < 10
    )
      S.typing[env.from] = Date.now() + 4000;
    return;
  }
  if (env.type === "ack") {
    if (await C.verify(p.sign_pub, env.sig, C.controlData(env))) {
      const m = S.vault.messages.find(
        (m) =>
          m.id === env.ref &&
          m.from === S.profile.username &&
          (m.peer === env.from ||
            (m.peer.startsWith("#") &&
              S.vault.groups[m.peer.slice(1)]?.members.includes(env.from))),
      );
      if (
        m &&
        ["delivered", "read"].includes(env.status) &&
        m.status !== "read"
      )
        m.status = env.status;
      if (directMqtt && ["delivered", "read"].includes(env.status)) {
        S.vault.outbox = S.vault.outbox.filter(
          (item) => !(item.env.id === env.ref && item.peer === env.from),
        );
      }
    }
    return;
  }
  if (
    !/^[A-Za-z0-9]{8,64}$/.test(env.id) ||
    !Number.isSafeInteger(env.ts) ||
    env.ts < 0
  )
    return;
  if (S.vault.messages.some((m) => m.id === env.id)) {
    await ack(env.from, env.id, "delivered");
    return;
  }
  const { meta, data } = await C.decrypt(S.ident, env, p.sign_pub);
  let peer = env.from;
  if (meta.group) {
    if (typeof meta.group !== "string" || !/^[a-f0-9]{16,32}$/.test(meta.group))
      return;
    peer = "#" + meta.group;
    if (env.type === "group") {
      const gid = meta.group;
      const g = S.vault.groups[gid];
      if (meta.action === "leave") {
        if (g) {
          g.members = g.members.filter((n) => n !== env.from);
          if (g.owner === env.from) g.owner = [...g.members].sort()[0];
        }
      } else if (
        (!g && meta.owner === env.from) ||
        (g &&
          g.owner === env.from &&
          Number(meta.rev || 0) > Number(g.rev || 0))
      ) {
        if (
          !Array.isArray(meta.members) ||
          meta.members.length > 30 ||
          !meta.members.includes(S.profile.username) ||
          !meta.members.includes(env.from) ||
          !meta.members.every(validNick)
        )
          return;
        S.vault.groups[gid] = {
          name: String(meta.name || "Группа").slice(0, 48),
          owner: meta.owner,
          members: meta.members,
          rev: Number(meta.rev || 0),
        };
        if (!S.vault.peers.includes(peer)) S.vault.peers.push(peer);
      }
      await ack(env.from, env.id, "delivered");
      return;
    }
    const g = S.vault.groups[meta.group];
    if (
      !g ||
      !g.members.includes(env.from) ||
      !g.members.includes(S.profile.username)
    )
      return;
  }
  if(env.type==='feature'){
    const target=S.vault.messages.find(m=>m.id===meta.ref&&m.peer===peer);
    if(target){if(meta.action==='vote')X.vote(target.extra?.poll,env.from,meta.option,[env.ts,env.id]);
      if(meta.action==='pin'){const g=peer.startsWith('#')?S.vault.groups[peer.slice(1)]:null;if(!g||g.owner===env.from)X.pin(pinsFor(peer),meta.ref,meta.enabled===true,[env.ts,env.id]);}}
    await ack(env.from,env.id,'delivered');return;
  }
  const extra=X.metadata(meta,env.ts);
  if(X.expired(extra,C.now())){await ack(env.from,env.id,'delivered');return;}
  if (["edit", "del", "react"].includes(env.type)) {
    const m = S.vault.messages.find(
      (m) => m.id === meta.ref && m.peer === peer,
    );
    if (m) {
      if (env.type === "edit" && m.from === env.from && m.type === "text") {
        m.text = String(meta.text).slice(0, 10000);
        m.edited = true;
      }
      if (env.type === "del" && m.from === env.from)
        S.vault.messages = S.vault.messages.filter((x) => x !== m);
      if (env.type === "react") {
        m.reactions ||= {};
        if (REACTIONS.includes(meta.emoji)) m.reactions[env.from] = meta.emoji;
        else delete m.reactions[env.from];
      }
    }
    await ack(env.from, env.id, "delivered");
    return;
  }
  if (
    !["text", "file", "image", "gif", "video", "voice"].includes(env.type) ||
    data.length > 600000
  )
    return;
  const reply =
    meta.reply &&
    typeof meta.reply === "object" &&
    typeof meta.reply.sender === "string"
      ? {
          id: String(meta.reply.id || "").slice(0, 64),
          sender: meta.reply.sender.slice(0, 32),
          preview: String(meta.reply.preview || "").slice(0, 120),
        }
      : null;
  const m = {
    id: env.id,
    peer,
    from: env.from,
    type: env.type,
    text: String(meta.text || "").slice(0, 10000),
    filename: String(meta.filename || "file").slice(0, 160),
    data: data.length ? C.b64(data) : null,
    ts: env.ts,
    status: "delivered",
    read: S.peer === peer && !document.hidden && atBottom(),
    reactions: {},
    reply,
    extra,
  };
  if (!m.read && S.peer === peer && !S.unreadAnchor) S.unreadAnchor = m.id;
  S.vault.messages.push(m);
  if (!S.vault.peers.includes(peer)) S.vault.peers.push(peer);
  await ack(
    env.from,
    env.id,
    m.read && S.vault.settings.read ? "read" : "delivered",
  );
  if (
    !m.read &&
    S.vault.settings.notifications &&
    !U.chatOptions(toolsState(),peer).muted &&
    !P.quietNow(toolsState().quiet) &&
    "Notification" in window &&
    Notification.permission === "granted"
  ) {
    closeNotifications(peer);
    try {
      const notification = new Notification(name(peer), {
        body: "Новое зашифрованное сообщение",
        icon: "/icon.png",
        tag: "catchat-" + peer,
      });
      notification.onclick = () => {
        window.focus();
        if (!S.blocked && !S.adminMode) safe(() => openChat(peer))();
        notification.close();
      };
      S.notifications.set(peer, notification);
    } catch {
      const registration=await navigator.serviceWorker?.getRegistration();
      if(registration)await registration.showNotification('CatChat · '+name(peer),{body:'Новое зашифрованное сообщение',icon:'/icon.png',tag:'catchat-'+peer});
    }
  }
}
async function poll(generation) {
  let cycles = 0;
  while (S.vault && generation === S.generation) {
    try {
      await nextTick();
      const result = await api("events?after=" + S.vault.cursor);
      if (generation !== S.generation) return;
      const wasAtBottom = atBottom();
      for (const event of result.events) {
        try {
          await incoming(event);
        } catch (e) {
          if (e.status >= 500 || e instanceof TypeError) throw e;
          console.warn("Rejected packet", e);
          toast(
            "Не удалось проверить входящее сообщение. Оно не отображено.",
            true,
          );
        }
        S.vault.cursor = event.id;
      }
      if (result.events.length) await save();
      S.config.online = result.online;
      const network = $("#network");
      if (network) {
        network.textContent = result.online ? "В сети" : "Не в сети";
        network.classList.toggle("offline", !result.online);
      }
      if ($("#peer-status")) $("#peer-status").textContent = statusText(S.peer);
      renderList();
      renderStories();
      if (result.events.length) renderMessages(wasAtBottom);
      updateJumpButton();
      if (!S.blocked && cycles++ % 15 === 0) {
        await status(true);
        await flushOutbox();
      }
    } catch (e) {
      if (generation !== S.generation) return;
      if (e.status === 401) {
        toast("Сессия истекла. Войдите ещё раз.", true);
        await closeSession();
        return;
      }
      S.config.online = false;
      if ($("#network")) {
        $("#network").textContent = "Не в сети";
        $("#network").classList.add("offline");
      }
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
}
function renderReply() {
  const r = $("#reply-bar");
  if (!r) return;
  r.innerHTML = S.reply
    ? `<div class="reply-draft"><span><strong>Ответ ${esc(name(S.reply.sender))}</strong><small>${esc(S.reply.preview)}</small></span>${button("Отменить ответ", "close", "icon-btn", 'id="cancel-reply"')}</div>`
    : "";
  $("#cancel-reply")?.addEventListener("click", () => {
    S.reply = null;
    stashDraft();
    renderReply();
  });
}
function messageMenu(mid) {
  const m = S.vault.messages.find((m) => m.id === mid);
  if (!m) return;
  const mine = m.from === S.profile.username;
  modal(
    "Сообщение",
    `<div class="reaction-picker">${REACTIONS.map((e) => `<button data-react="${e}" aria-label="Реакция ${e}" aria-pressed="${m.reactions?.[S.profile.username] === e}">${e}</button>`).join("")}</div><div class="menu-list"><button id="shared-pin-action">Закрепить / открепить для участников</button><button id="bookmark-action">${toolsState().bookmarks.includes(mid)?'★ Убрать из избранного':'☆ В избранное'}</button><button id="details-action">Подробности и реакции</button><button id="quote-action">Копировать цитату с автором</button><button id="workspace-action">Медиа и поиск</button><button id="reply-action">Ответить ↩</button>${m.type === "text" ? '<button id="copy-action">Скопировать текст</button>' : ""}${mine && m.type === "text" ? '<button id="edit-action">Изменить</button>' : ""}${m.failed ? '<button id="retry-action">Повторить отправку</button>' : ""}${mine ? '<button class="danger" id="delete-action">Удалить для всех</button>' : ""}</div>`,
    (d) => {
      d.classList.add("message-sheet");
      $("#shared-pin-action",d).onclick=safe(async()=>{await toggleSharedPin(m);d.close();renderMessages(false);});
      $("#bookmark-action",d).onclick=safe(async()=>{const t=toolsState();t.bookmarks=t.bookmarks.includes(mid)?t.bookmarks.filter(id=>id!==mid):[...t.bookmarks,mid];await save();d.close();});
      $("#details-action",d).onclick=()=>modal("Подробности сообщения",`<dl class="message-details"><dt>Автор</dt><dd>${esc(name(m.from))} · @${esc(m.from)}</dd><dt>Время</dt><dd>${esc(new Date(m.ts*1000).toLocaleString('ru'))}</dd><dt>ID</dt><dd>${esc(m.id)}</dd><dt>Тип / статус</dt><dd>${esc(m.type)} / ${esc(m.status||'')}</dd><dt>Вложение</dt><dd>${esc(m.filename||'—')} · ${m.data?C.un64(m.data).length:0} байт</dd><dt>Реакции</dt><dd>${Object.entries(m.reactions||{}).map(([who,e])=>esc(e+' '+name(who))).join('<br>')||'Нет'}</dd></dl>`);
      $("#quote-action",d).onclick=safe(async()=>{await navigator.clipboard.writeText(U.transcript([m],{[m.from]:name(m.from)}));d.close();toast("Цитата скопирована");});
      $("#workspace-action",d).onclick=()=>mediaLibrary(S.peer);
      $$("[data-react]", d).forEach(
        (b) =>
          (b.onclick = safe(async () => {
            const emoji =
              m.reactions[S.profile.username] === b.dataset.react
                ? ""
                : b.dataset.react;
            await sendControl("react", { ref: mid, emoji });
            if (emoji) m.reactions[S.profile.username] = emoji;
            else delete m.reactions[S.profile.username];
            await save();
            renderMessages(false);
            d.close();
          })),
      );
      $("#reply-action", d).onclick = () => {
        S.reply = {
          id: mid,
          sender: m.from,
          preview: preview(m).slice(0, 120),
        };
        d.close();
        stashDraft();
        renderReply();
        $("#draft").focus();
      };
      $("#copy-action", d)?.addEventListener(
        "click",
        safe(async () => {
          await navigator.clipboard.writeText(m.text);
          d.close();
          toast("Текст скопирован");
        }),
      );
      $("#edit-action", d)?.addEventListener("click", () => {
        d.close();
        modal(
          "Изменить сообщение",
          `<form id="edit-form"><textarea name="text" maxlength="10000" required>${esc(m.text)}</textarea><button class="primary full">Сохранить</button></form>`,
          (d) => {
            $("#edit-form", d).onsubmit = safe(async (e) => {
              e.preventDefault();
              const value = new FormData(e.target).get("text").trim();
              if (!value) return;
              await sendControl("edit", { ref: mid, text: value });
              m.text = value;
              m.edited = true;
              await save();
              d.close();
              renderMessages(false);
              renderList();
            });
          },
        );
      });
      $("#retry-action", d)?.addEventListener(
        "click",
        safe(async () => {
          await flushOutbox();
          d.close();
        }),
      );
      $("#delete-action", d)?.addEventListener(
        "click",
        safe(async () => {
          await sendControl("del", { ref: mid });
          S.vault.messages = S.vault.messages.filter((x) => x.id !== mid);
          await save();
          renderMessages(false);
          renderList();
          d.close();
        }),
      );
    },
  );
}
function emojiPicker() {
  modal(
    "Добавьте немного эмоций",
    `<div class="emoji-grid">${"😀 😃 😄 😁 😆 😅 😂 🤣 🥹 🙂 🙃 😉 😊 😇 🥰 😍 🤩 😘 😋 😛 🤗 🤔 🤫 😎 🥳 😏 😒 😔 😢 😭 😤 😡 😱 😴 🤯 🤦 🫶 👍 👎 👏 🙌 🤝 🙏 💪 ❤️ 🧡 💛 💚 💙 💜 🖤 🤍 🔥 ✨ 🌟 ☀️ 🌙 🌈 🍀 🌸 🌻 🐱 🐈 🐾 ☕ 🍕 🎂 🎉 🎁 💌 💯 ✅"
      .split(" ")
      .map((e) => `<button>${e}</button>`)
      .join("")}</div>`,
    (d) => {
      $$(".emoji-grid button", d).forEach(
        (b) =>
          (b.onclick = () => {
            const input = $("#draft");
            input.value += b.textContent;
            stashDraft();
            d.close();
            input.focus();
          }),
      );
    },
  );
}
async function recordVoice() {
  if (S.recording) {
    S.recording.recorder.stop();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder)
    throw Error(
      "Этот браузер не поддерживает запись голоса. Используйте HTTPS и современный браузер.",
    );
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const recorder = new MediaRecorder(stream);
  const chunks = [];
  const peer = S.peer;
  let bytes = 0;
  const started = Date.now();
  recorder.ondataavailable = (e) => {
    if (e.data.size) {
      chunks.push(e.data);
      bytes += e.data.size;
      if (bytes > 550000 && recorder.state === "recording") recorder.stop();
    }
  };
  recorder.onstop = safe(async () => {
    stream.getTracks().forEach((t) => t.stop());
    clearTimeout(S.recording?.timer);
    S.recording = null;
    $("#record")?.classList.remove("recording");
    const blob = new Blob(chunks, { type: recorder.mimeType });
    if (blob.size > 600000)
      throw Error(
        "Запись превышает 600 КБ. Запишите более короткое сообщение.",
      );
    const ext = recorder.mimeType.includes("mp4")
      ? "m4a"
      : recorder.mimeType.includes("ogg")
        ? "ogg"
        : "webm";
    await sendMessage(
      "voice",
      {
        filename: "voice." + ext,
        dur: Math.round((Date.now() - started) / 1000),
      },
      new Uint8Array(await blob.arrayBuffer()),
      peer,
    );
  });
  recorder.start(1000);
  S.recording = {
    recorder,
    timer: setTimeout(() => {
      if (recorder.state === "recording") recorder.stop();
    }, 120000),
  };
  $("#record").classList.add("recording");
  toast("Идёт запись. Нажмите микрофон ещё раз, чтобы отправить.");
}
function peerInfo(peer) {
  if (peer.startsWith("#")) {
    const g = S.vault.groups[peer.slice(1)];
    modal(
      g.name,
      `<p class="muted">Группа · ${g.members.length} участников</p><div class="member-list">${g.members.map((n) => `<div>${avatar(n)}<span>${esc(name(n))}<small>@${esc(n)}${n === g.owner ? " · создатель" : ""}</small></span></div>`).join("")}</div>`,
    );
    return;
  }
  safe(async () => {
    const p = await getProfile(peer, true);
    const fp = await C.fingerprint(p);
    modal(
      "Профиль",
      `<div class="profile-card">${avatar(p, "large")}<h2>${esc(p.name)}</h2><p>@${esc(peer)}</p><p>${esc(p.bio || "Нет описания")}</p></div><div class="security-card">${icon("shield")}<div><strong>Ключ безопасности</strong><p>Сравните код с собеседником по другому каналу.</p><code>${fp}</code></div></div>`,
    );
  })();
}
function chatMenu(peer) {
  modal(
    "О разговоре",
    `<div class="menu-list"><button id="show-peer">${peer.startsWith("#") ? "Участники группы" : "Профиль и ключ безопасности"}</button><button id="chat-media">Медиа и файлы</button><button id="chat-note">Заметка и папка</button><button id="chat-mute">${U.chatOptions(toolsState(),peer).muted?'Включить уведомления':'Без уведомлений'}</button>${peer.startsWith('#')?'<button id="extra-poll">Создать опрос</button>':''}<button id="extra-schedule">Отложить сообщение</button><button id="chat-pins">Закреплённые сообщения</button><button id="export-chat">Скачать историю (JSON, без шифрования)</button><button class="danger" id="clear-chat">Очистить историю в этом браузере</button><button class="danger" id="remove-chat">${peer.startsWith("#") ? "Покинуть группу" : "Удалить чат из списка"}</button></div>`,
    (d) => {
      $("#show-peer", d).onclick = () => peerInfo(peer);
      $("#chat-media",d).onclick=()=>mediaLibrary(peer);
      $("#chat-note",d).onclick=()=>editChatNote(peer);
      $("#chat-mute",d).onclick=safe(async()=>{const o=U.chatOptions(toolsState(),peer);o.muted=!o.muted;await save();d.close();});
      $("#extra-poll",d)?.addEventListener('click',()=>createPoll(peer));
      $("#extra-schedule",d).onclick=()=>scheduleMessage(peer);
      $("#chat-pins",d).onclick=()=>modal('Закреплённые сообщения',`<div class="menu-list">${messages(peer).filter(m=>pinsFor(peer)[m.id]?.enabled).map(m=>`<button data-pinned-jump="${esc(m.id)}">${esc(m.text||preview(m))}</button>`).join('')||'<p class="muted">Пока пусто</p>'}</div>`,d=>{for(const b of $$('[data-pinned-jump]',d))b.onclick=()=>{d.close();jumpExact(b.dataset.pinnedJump);};});
      $("#export-chat", d).onclick = () =>
        download(
          "catchat-" + peer + ".json",
          JSON.stringify(messages(peer), null, 2),
          "application/json",
        );
      $("#clear-chat", d).onclick = safe(async () => {
        if (
          !confirm(
            "Удалить историю только в этом браузере? Это нельзя отменить.",
          )
        )
          return;
        const ids = new Set(messages(peer).map((m) => m.id));
        S.vault.messages = S.vault.messages.filter((m) => m.peer !== peer);
        S.vault.outbox = S.vault.outbox.filter((o) => !ids.has(o.env.id));
        await save();
        d.close();
        renderMessages();
        renderList();
      });
      $("#remove-chat", d).onclick = safe(async () => {
        if (!confirm("Удалить чат из списка?")) return;
        if (peer.startsWith("#")) {
          await sendControl("group", { action: "leave" });
          delete S.vault.groups[peer.slice(1)];
        }
        S.vault.peers = S.vault.peers.filter((p) => p !== peer);
        await save();
        S.peer = null;
        d.close();
        app.classList.remove("chat-open");
        renderList();
        renderConversation();
      });
    },
  );
}
function download(filename, data, type) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function historyTransfer() {
  stashDraft();
  modal(
    "Перенос истории",
    `<p class="muted">Защищённый файл .ccbak совместим с Android, Windows и веб-версией. Это ручной перенос, не постоянная облачная синхронизация. На обоих устройствах войдите в один аккаунт.</p><form id="transfer-form"><label>Действие<select id="transfer-mode" name="mode"><option value="export">Скачать копию для другого устройства</option><option value="import">Объединить историю из копии</option></select></label><label id="transfer-file-label" hidden>Файл копии<input id="transfer-file" type="file" accept=".ccbak"></label><label>Пароль файла копии<input name="password" type="password" autocomplete="new-password" minlength="12" maxlength="256" required></label><label id="transfer-repeat-label">Повторите пароль<input name="repeat" type="password" autocomplete="new-password" maxlength="256" required></label><p class="tiny-note">Придумайте отдельный длинный пароль и передайте его другим способом. Без пароля файл не восстановить. Сам файл не содержит приватных ключей аккаунта. Передавайте только своим устройствам.</p><p id="transfer-status" role="status"></p><p id="transfer-error" class="form-error"></p><button class="primary full" id="transfer-submit">Создать защищённую копию</button></form>`,
    (d) => {
      $("#transfer-mode", d).onchange = (event) => {
        const importing = event.target.value === "import";
        $("#transfer-file-label", d).hidden = !importing;
        $("#transfer-repeat-label", d).hidden = importing;
        $("[name=repeat]", d).required = !importing;
        $("#transfer-file", d).required = importing;
        $("[name=password]", d).minLength = importing ? 1 : 12;
        $("[name=password]", d).autocomplete = importing
          ? "current-password"
          : "new-password";
        $("#transfer-submit", d).textContent = importing
          ? "Проверить и объединить"
          : "Создать защищённую копию";
      };
      $("#transfer-form", d).onsubmit = async (event) => {
        event.preventDefault();
        const form = new FormData(event.target),
          password = form.get("password"),
          exporting = form.get("mode") === "export";
        const owner = S.profile.username,
          generation = S.generation;
        const b = $("#transfer-submit", d);
        b.disabled = true;
        $("#transfer-error", d).textContent = "";
        $("#transfer-status", d).textContent = exporting
          ? "Шифрование копии…"
          : "Проверка и расшифровка…";
        try {
          if (S.blocked || S.adminMode)
            throw Error("Перенос сейчас недоступен");
          if (exporting) {
            if (password !== form.get("repeat"))
              throw Error("Пароли не совпадают");
            await save();
            const snapshot = H.exportHistory(S.vault, owner, A.APP_VERSION);
            const bytes = await H.encodeBackup(
              snapshot.data,
              snapshot.files,
              password,
            );
            if (S.generation !== generation || S.blocked)
              throw Error("Сессия изменилась");
            download(
              `CatChat-${owner}-${new Date().toISOString().slice(0, 10)}.ccbak`,
              bytes,
              "application/octet-stream",
            );
            $("#transfer-status", d).textContent =
              "Копия создана. На другом устройстве выберите импорт копии и введите этот пароль.";
          } else {
            const file = $("#transfer-file", d).files[0];
            if (!file || file.size > 50_000_000)
              throw Error("Выберите файл .ccbak размером до 50 МБ");
            const imported = await H.decodeBackup(
              new Uint8Array(await file.arrayBuffer()),
              password,
              owner,
            );
            if (S.generation !== generation || S.blocked)
              throw Error("Сессия изменилась");
            const result = H.mergeHistory(S.vault, imported, owner);
            if (
              !confirm(
                `Добавить сообщений: ${result.added}. Уже есть: ${result.duplicates}. Отсутствует вложений: ${result.missingFiles}. Текущие сообщения не перезаписываются. Продолжить?`,
              )
            ) {
              $("#transfer-status", d).textContent =
                "Импорт отменён. История не изменена.";
              return;
            }
            S.vault = result.vault;
            await save();
            // Restoring a local file does not require the broker to be online.
            directMqtt
              ?.watchPeers(Object.keys(S.vault.contacts))
              .catch(() => {});
            S.peer = null;
            S.unreadAnchor = null;
            shell();
            applyAdminState();
            d.close();
            toast(
              `Перенесено сообщений: ${result.added}. Дубли пропущены: ${result.duplicates}.`,
            );
          }
          $("[name=password]", d).value = "";
          $("[name=repeat]", d).value = "";
        } catch (error) {
          $("#transfer-error", d).textContent = error.message;
          $("#transfer-status", d).textContent = "";
        } finally {
          b.disabled = false;
        }
      };
    },
  );
}
function settings() {
  const p = S.profile;
  modal(
    "Настройки",
    `<form id="profile-form"><div class="profile-edit">${avatar(p, "large")}<div><strong>@${esc(p.username)}</strong><label class="text-button">Изменить фото<input type="file" id="avatar-file" accept="image/jpeg,image/png,image/webp" hidden></label></div></div><div class="profile-actions"><button type="button" id="refresh-own-profile">Обновить с другого устройства</button><button type="button" id="remove-own-avatar">Убрать фото</button></div><label>Имя<input name="name" value="${esc(p.name)}" maxlength="80" required></label><label>О себе<textarea name="bio" maxlength="300" placeholder="Пару слов о вас…">${esc(p.bio || "")}</textarea></label><button class="primary full">Сохранить профиль</button><p class="form-error" id="profile-error"></p></form><div class="settings-section"><h3>Как вам удобно</h3><label class="setting-row"><span>Отправлять отметки о прочтении</span><input id="read-setting" type="checkbox" ${S.vault.settings.read ? "checked" : ""}></label><label class="setting-row"><span>Показывать «печатает»</span><input id="typing-setting" type="checkbox" ${S.vault.settings.typing ? "checked" : ""}></label><label class="setting-row"><span>Уведомления в браузере</span><input id="notification-setting" type="checkbox" ${S.vault.settings.notifications ? "checked" : ""}></label><label class="setting-row"><span>Анимированные смайлики</span><input id="emoji-animation-setting" type="checkbox" ${S.vault.settings.animateEmoji !== false ? "checked" : ""}></label><button class="setting-row" id="theme-setting"><span>Сменить светлую / тёмную тему</span>${icon("sun")}</button><label class="setting-row"><span>Цвет оформления</span><select id="accent-setting"><option value="default">Зелёный</option><option value="blue">Синий</option><option value="violet">Фиолетовый</option><option value="orange">Оранжевый</option><option value="pink">Розовый</option><option value="teal">Бирюзовый</option></select></label><label class="setting-row"><span>Логотип в цвет темы</span><input id="logo-tint-setting" type="checkbox"></label><button id="test-notification" class="setting-row">Проверить уведомления</button></div><div class="menu-list"><button id="backup">${icon("download")} Скачать зашифрованную копию</button><label class="import-label">Импортировать копию<input id="restore" type="file" accept=".json" hidden></label><button id="legacy-chat-settings">Дополнительные настройки чатов</button><button id="transfer-history">Перенос истории — Android / Windows / Web</button><button id="terms-setting">Конфиденциальность и условия</button><button id="logout" class="danger">${icon("logout")} Выйти из аккаунта</button></div>${downloadsHTML()}<p class="tiny-note"><button type="button" id="web-version">CatChat ${A.APP_VERSION} Web</button><br>Ключи открыты только в памяти вкладки. История зашифрована в этом браузере. При выходе она сохраняется.</p>`,
    (d) => {
      let avatarData = p.avatar_b64;
      $("#refresh-own-profile", d).onclick = safe(async () => {
        const next = await api("profile/" + S.profile.username);
        if (!(await C.verifyProfile(next)) || !canApplyProfile(S.profile, next)) throw Error("Профиль не прошёл проверку");
        S.profile = next;
        $("#my-profile").innerHTML = avatar(next);
        settings();
        toast("Профиль обновлён с другого устройства");
      });
      $("#remove-own-avatar", d).onclick = () => {
        avatarData = null;
        toast("Фото будет удалено после сохранения профиля");
      };
      $("#avatar-file", d).onchange = safe(async (e) => {
        const f = e.target.files[0];
        if (!f) return;
        if (f.size > 8e6) throw Error("Выберите изображение до 8 МБ");
        const bitmap = await createImageBitmap(f);
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 256;
        const ctx = canvas.getContext("2d"),
          side = Math.min(bitmap.width, bitmap.height);
        ctx.drawImage(
          bitmap,
          (bitmap.width - side) / 2,
          (bitmap.height - side) / 2,
          side,
          side,
          0,
          0,
          256,
          256,
        );
        avatarData = canvas.toDataURL("image/jpeg", 0.8).split(",")[1];
        bitmap.close();
        toast("Фото выбрано. Нажмите «Сохранить профиль».");
      });
      $("#profile-form", d).onsubmit = async (e) => {
        e.preventDefault();
        const b = $(".primary", d);
        b.disabled = true;
        try {
          if (S.profile.name !== p.name || S.profile.bio !== p.bio || S.profile.avatar_b64 !== p.avatar_b64) throw Error("Профиль изменён на другом устройстве. Откройте настройки заново перед сохранением.");
          const f = new FormData(e.target);
          const profile = await C.signProfile(
            {
              ...S.profile,
              name: f.get("name").trim() || p.username,
              bio: f.get("bio").trim(),
              avatar_b64: avatarData || null,
              ts: C.now(),
              profile_rev: Math.max(Date.now(), Number(S.profile.profile_rev || S.profile.ts * 1000 || 0) + 1),
            },
            S.ident,
          );
          await api("profile", {
            method: "PUT",
            body: JSON.stringify(profile),
          });
          S.profile = profile;
          await save();
          $("#my-profile").innerHTML = avatar(profile);
          toast("Профиль обновлён");
          d.close();
        } catch (e) {
          $("#profile-error", d).textContent = e.message;
        } finally {
          b.disabled = false;
        }
      };
      $("#read-setting", d).onchange = (e) => {
        S.vault.settings.read = e.target.checked;
        save();
      };
      $("#typing-setting", d).onchange = (e) => {
        S.vault.settings.typing = e.target.checked;
        save();
      };
      $("#notification-setting", d).onchange = safe(async (e) => {
        if (e.target.checked) {
          if (!("Notification" in window))
            throw Error("Уведомления не поддерживаются");
          const result = await Notification.requestPermission();
          if (result !== "granted") {
            e.target.checked = false;
            throw Error("Разрешите уведомления в настройках браузера");
          }
        }
        S.vault.settings.notifications = e.target.checked;
        await save();
      });
      $("#emoji-animation-setting", d).onchange = safe(async (event) => {
        S.vault.settings.animateEmoji = event.target.checked;
        renderMessages(false);
        await save();
      });
      $("#legacy-chat-settings",d).onclick=()=>workspace(S.peer);
      $("#theme-setting", d).onclick = toggleTheme;
      $("#accent-setting", d).value =
        localStorage.getItem("catchat-accent") || "default";
      $("#accent-setting", d).onchange = (event) => {
        localStorage.setItem("catchat-accent", event.target.value);
        applyAppearance();
        toolsState().appearance.accent=event.target.value;save();
      };
      $("#logo-tint-setting", d).checked =
        localStorage.getItem("catchat-logo-tint") === "true";
      $("#logo-tint-setting", d).onchange = (event) => {
        localStorage.setItem("catchat-logo-tint", String(event.target.checked));
        applyAppearance();
      };
      $("#test-notification", d).onclick = safe(async () => {
        if (!("Notification" in window))
          throw Error("Этот браузер не поддерживает системные уведомления");
        const permission = await Notification.requestPermission();
        if (permission !== "granted")
          throw Error("Разрешите уведомления в настройках браузера");
        try {
          new Notification("CatChat", {
            body: "Уведомления включены",
            icon: "/icon.png",
            tag: "catchat-test",
          });
        } catch {
          throw Error(
            "Браузер не поддерживает уведомления из вкладки. На телефоне используйте APK; уведомления при закрытом сайте не гарантируются.",
          );
        }
      });
      let taps = 0,
        lastTap = 0;
      $("#web-version", d).onclick = () => {
        if (!directMqtt) return;
        if (Date.now() - lastTap > 2500) taps = 0;
        lastTap = Date.now();
        if (++taps >= 7) askAdminPassword();
      };
      $("#transfer-history", d).onclick = historyTransfer;
      $("#terms-setting", d).onclick = terms;
      $("#backup", d).onclick = safe(async () => {
        const backup = {
          format: "catchat-web-v1",
          owner: S.profile.username,
          vault: await C.seal(S.key, S.vault),
        };
        download(
          "catchat-web-" + S.profile.username + ".json",
          JSON.stringify(backup),
          "application/json",
        );
        toast("Копия зашифрована ключом вашего аккаунта");
      });
      $("#restore", d).onchange = safe(async (e) => {
        const f = e.target.files[0];
        if (!f) return;
        if (f.size > 50e6)
          throw Error("Слишком большая копия (максимум 50 МБ)");
        const backup = JSON.parse(await f.text());
        if (
          backup.format !== "catchat-web-v1" ||
          backup.owner !== S.profile.username
        )
          throw Error(
            "Копия принадлежит другому аккаунту или имеет другой формат",
          );
        const vault = await C.unseal(S.key, backup.vault);
        if (
          !Array.isArray(vault.messages) ||
          !Array.isArray(vault.peers) ||
          !vault.contacts ||
          !vault.groups ||
          !Array.isArray(vault.outbox)
        )
          throw Error("Повреждённая копия");
        if (!confirm("Заменить историю в этом браузере данными из копии?"))
          return;
        S.vault = vault;
        if (directMqtt) {
          S.vault.cursor = 0;
          await directMqtt.watchPeers(Object.keys(S.vault.contacts));
        }
        await save();
        d.close();
        S.peer = null;
        shell();
        applyAdminState();
        toast("История восстановлена");
      });
      $("#logout", d).onclick = safe(async () => {
        if (!confirm("Выйти? История останется зашифрованной в этом браузере."))
          return;
        await status(false);
        await post("logout", {});
        d.close();
        await closeSession();
      });
    },
  );
}
async function closeSession() {
  clearTimeout(personalTimer);personalDirty=false;
  stashDraft();
  clearTimeout(draftTimer);
  if (S.vault) await save();
  S.generation++;
  closeNotifications();
  await saving.catch(() => {});
  if (S.recording) {
    S.recording.recorder.onstop = null;
    S.recording.recorder.stream.getTracks().forEach((t) => t.stop());
    S.recording.recorder.stop();
    clearTimeout(S.recording.timer);
    S.recording = null;
  }
  for (const url of urls.values()) URL.revokeObjectURL(url);
  urls.clear();
  S.key = null;
  S.ident = null;
  S.vault = null;
  auth();
}
async function digest(data) {
  return Array.from(
    new Uint8Array(await crypto.subtle.digest("SHA-256", data)),
    (x) => x.toString(16).padStart(2, "0"),
  ).join("");
}
function createStory() {
  modal(
    "Один маленький момент",
    `<p class="muted">Истории публичны и видны 24 часа. Не публикуйте секреты.</p><form id="story-form"><textarea name="text" maxlength="120" rows="4" placeholder="Что хорошего сегодня?"></textarea><label>Фото или видео до 850 КБ<input type="file" name="media" accept="image/jpeg,image/png,image/webp,video/mp4,video/webm"></label><label>Цвет истории<input type="color" name="color" value="#6b7e55"></label><button class="primary full">Поделиться моментом ↗</button></form>`,
    (d) => {
      $("#story-form", d).onsubmit = safe(async (e) => {
        e.preventDefault();
        const f = new FormData(e.target),
          file = f.get("media");
        const hasFile = file && file.size > 0;
        if (!hasFile && !f.get("text").trim())
          throw Error("Добавьте текст, фото или видео");
        if (hasFile && file.size > 850000)
          throw Error("Лимит истории — 850 КБ");
        if (
          hasFile &&
          ![
            "image/jpeg",
            "image/png",
            "image/webp",
            "video/mp4",
            "video/webm",
          ].includes(file.type)
        )
          throw Error("Поддерживаются JPEG, PNG, WebP, MP4 и WebM");
        const s = {
          author: S.profile.username,
          text: f.get("text"),
          color: hasFile ? "" : f.get("color"),
          time: time(C.now()),
          ts: C.now(),
          kind: hasFile
            ? file.type.startsWith("image/")
              ? "image"
              : "video"
            : "text",
        };
        let data = new Uint8Array(),
          raw;
        if (hasFile) {
          data = new Uint8Array(await file.arrayBuffer());
          s.ext = file.type.split("/")[1];
          s.sha = await digest(data);
          s.sig = await C.sign(
            S.ident,
            C.bytes(
              ["CC3S2", s.author, s.kind, s.text, s.color, s.ts, s.sha].join(
                "|",
              ),
            ),
          );
          raw = C.frame(s, data);
        } else {
          s.sig = await C.sign(
            S.ident,
            C.bytes(["CC3S", s.author, s.text, s.color, s.ts].join("|")),
          );
          raw = C.bytes(JSON.stringify(s));
        }
        await post("publish", {
          kind: "stories",
          peer: S.profile.username,
          payload: C.b64(raw),
        });
        S.vault.stories[s.author] = {
          ...s,
          ...(hasFile ? { data: C.b64(data) } : {}),
        };
        await save();
        d.close();
        renderStories();
        toast("Моментом поделились");
      });
    },
  );
}
function stories() {
  const active = Object.values(S.vault.stories).filter(
    (s) =>
      s.ts > C.now() - 86400 &&
      (s.author === S.profile.username || S.vault.contacts[s.author]),
  );
  modal(
    "Моменты ваших людей",
    `<div class="menu-list"><button id="new-story">＋ Поделиться своим моментом</button>${active.map((s) => `<button data-view="${esc(s.author)}">${avatar(s.author)} ${esc(name(s.author))}<small>${time(s.ts)}</small></button>`).join("") || '<p class="muted">Пока тихо. Поделитесь первым моментом.</p>'}</div>`,
    (d) => {
      $("#new-story", d).onclick = createStory;
      $$("[data-view]", d).forEach(
        (b) => (b.onclick = () => showStory(b.dataset.view)),
      );
    },
  );
}
function showStory(nick) {
  const s = S.vault.stories[nick];
  if (!s) return;
  let media = "";
  if (s.data) {
    const url = mediaURL({
      id: "story" + nick + s.ts,
      data: s.data,
      filename: "story." + (s.ext || "jpg"),
      type: s.kind,
    });
    media =
      s.kind === "video"
        ? `<video src="${url}" controls playsinline></video>`
        : `<img src="${url}" alt="История ${esc(name(nick))}">`;
  }
  modal(
    name(nick),
    `<div class="story-view" style="background:${/^#[0-9a-f]{6}$/i.test(s.color) ? s.color : "#526649"}"><div class="story-progress"></div>${media}<p>${esc(s.text)}</p><small>${time(s.ts)} · исчезнет через ${Math.max(1, Math.ceil((s.ts + 86400 - C.now()) / 3600))} ч.</small></div>`,
  );
}
function newGroup() {
  modal(
    "Соберите своих",
    `<p class="muted">До 30 участников. Введите @user через запятую.</p><form id="group-form"><label>Название<input name="name" maxlength="48" required placeholder="Например, наши выходные"></label><label>Участники<textarea name="members" required placeholder="alice, bob"></textarea></label><p id="group-error" class="form-error"></p><button class="primary full">Создать группу ${icon("group")}</button></form>`,
    (d) => {
      $("#group-form", d).onsubmit = async (e) => {
        e.preventDefault();
        const b = $(".primary", d);
        b.disabled = true;
        try {
          const f = new FormData(e.target);
          const members = [
            ...new Set([
              S.profile.username,
              ...f
                .get("members")
                .split(/[,\s]+/)
                .map((s) => s.replace(/^@/, "").trim())
                .filter(Boolean),
            ]),
          ];
          if (
            members.length < 2 ||
            members.length > 30 ||
            !members.every(validNick)
          )
            throw Error("Укажите от 1 до 29 корректных @user");
          for (const n of members)
            if (n !== S.profile.username) await getProfile(n, true);
          const gid = C.id();
          const g = {
            name: f.get("name").trim() || "Группа",
            owner: S.profile.username,
            members,
            rev: 1,
          };
          S.vault.groups[gid] = g;
          const peer = "#" + gid;
          await sendControl("group", { action: "sync", ...g }, peer);
          S.vault.peers.push(peer);
          await save();
          d.close();
          openChat(peer);
        } catch (e) {
          $("#group-error", d).textContent = e.message;
        } finally {
          b.disabled = false;
        }
      };
    },
  );
}
function closeNotifications(peer) {
  if (peer) {
    S.notifications.get(peer)?.close();
    S.notifications.delete(peer);
  } else {
    for (const n of S.notifications.values()) n.close();
    S.notifications.clear();
  }
}
function updateAuthPolicy() {
  const note = $("#admin-auth-note");
  if (!note || !directMqtt) return;
  const cfg = directMqtt.adminConfig;
  note.textContent = [
    cfg.maintenance ? "Сейчас проводятся технические работы." : "",
    !cfg.registration_open ? "Регистрация временно закрыта." : "",
  ]
    .filter(Boolean)
    .join(" ");
  note.hidden = !note.textContent;
}
function renderAnnouncement() {
  if (S.adminMode || S.blocked || !S.vault) return;
  let root = $("#announcement");
  if (!root && $(".sidebar-head")) {
    $(".sidebar-head").insertAdjacentHTML(
      "afterend",
      '<section id="announcement" class="announcement" aria-label="Объявление администратора" hidden></section>',
    );
    root = $("#announcement");
  }
  if (!root) return;
  const ann = directMqtt?.adminConfig.announce;
  root.hidden = !ann || S.vault.settings.announceSeen === ann.id;
  if (root.hidden) return;
  root.innerHTML = `<strong>${esc(ann.title)}</strong><p>${esc(ann.text)}</p><button id="dismiss-announcement" aria-label="Закрыть объявление">×</button>`;
  $("#dismiss-announcement").onclick = () => {
    S.vault.settings.announceSeen = ann.id;
    save();
    root.hidden = true;
  };
}
function applyAdminState() {
  if (!directMqtt || S.adminMode) return;
  updateAuthPolicy();
  if (!S.profile || !S.vault) return;
  const reason = A.blockedReason(directMqtt.adminConfig, S.profile.username);
  if (reason) {
    const changed = JSON.stringify(S.blocked) !== JSON.stringify(reason);
    S.blocked = reason;
    if (!changed) return;
    $("#modal").close();
    closeNotifications();
    if (S.recording) {
      S.recording.recorder.onstop = null;
      S.recording.recorder.stream.getTracks().forEach((t) => t.stop());
      S.recording.recorder.stop();
      clearTimeout(S.recording.timer);
      S.recording = null;
    }
    S.peer = null;
    S.reply = null;
    app.className = "blocked-layout";
    app.innerHTML = `<main class="blocked-card" id="blocked-screen"><div class="small-logo">${logo()}</div><h1>${esc(reason.title)}</h1><p>${esc(reason.text)}</p><p class="muted">Изменения статуса применяются автоматически, пока вкладка открыта.</p><button id="blocked-logout" class="primary">Выйти из аккаунта</button><button id="blocked-admin" class="setting-row">Режим разработчика</button>${reason.kind === "update" ? '<button id="blocked-reload" class="setting-row">Проверить обновление сайта</button>' + downloadsHTML() : ""}</main>`;
    $("#blocked-logout").onclick = safe(async () => {
      await post("logout", {});
      await closeSession();
    });
    $("#blocked-admin").onclick = askAdminPassword;
    $("#blocked-reload")?.addEventListener("click", () => location.reload());
  } else {
    if (S.blocked) {
      S.blocked = null;
      shell();
    }
    renderAnnouncement();
    renderList();
    renderStories();
    if ($("#peer-status") && S.peer)
      $("#peer-status").textContent = statusText(S.peer);
  }
}
function askAdminPassword() {
  modal(
    "Режим разработчика",
    '<form id="admin-password-form"><label>Пароль администратора<input name="password" type="password" autocomplete="off" required></label><p class="form-error" id="admin-password-error"></p><button class="primary full">Открыть панель</button></form>',
    (d) => {
      $("#admin-password-form", d).onsubmit = async (e) => {
        e.preventDefault();
        const b = $(".primary", d);
        b.disabled = true;
        const password = new FormData(e.target).get("password");
        e.target.reset();
        try {
          await openAdmin(password);
          d.close();
        } catch (error) {
          $("#admin-password-error", d).textContent = error.message;
          b.disabled = false;
        }
      };
    },
  );
}
async function openAdmin(password) {
  if (!directMqtt) throw Error("Админ-панель доступна в основной веб-версии");
  const ident = await A.adminIdentity(password);
  stashDraft();
  await save();
  S.generation++;
  await status(false);
  S.adminMode = true;
  try {
    await directMqtt.enterAdmin(ident);
  } catch (error) {
    await restoreAfterAdmin();
    toast(error.message, true);
    throw error;
  }
  $("#modal").close();
  closeNotifications();
  mountAdmin({ root: app, transport: directMqtt, onExit: restoreAfterAdmin });
}
async function restoreAfterAdmin() {
  S.adminMode = false;
  if (!S.profile) {
    auth();
    return;
  }
  try {
    await directMqtt.start(S.profile.username);
    await directMqtt.watchPeers(Object.keys(S.vault.contacts));
    S.vault.cursor = 0;
    S.blocked = null;
    shell();
    applyAdminState();
    if (!S.blocked) await status(true);
    poll(++S.generation);
  } catch (error) {
    await closeSession();
    toast(error.message, true);
  }
}
directMqtt?.onChange(applyAdminState);

window.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === "k") {
    e.preventDefault();
    $("#chat-search")?.focus();
  }
});
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    stashDraft();
    if (S.vault) save();
  } else if (S.peer && S.vault && atBottom()) safe(() => markRead(S.peer))();
});
initSiteFeatures({
  beforeReload: async () => {
    stashDraft();
    clearTimeout(draftTimer);
    if (S.vault) await save();
    await saving;
  },
  notify: toast,
});
window.addEventListener("pagehide", () => {
  stashDraft();
  if (S.vault) save();
});
(async () => {
  try {
    S.config = await api("config");
    auth();
  } catch (e) {
    app.innerHTML = `<div class="loading"><h1>Не удалось связаться с CatChat</h1><p>${esc(e.message)}</p><button id="reload" class="primary">Попробовать снова</button></div>`;
    $("#reload").onclick = () => location.reload();
  }
})();
