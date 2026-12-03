// Local-only workspace tools; persist through the caller's encrypted vault.
export const FEATURES = ["Закрепление чатов", "Любимые чаты", "Архивирование чатов", "Фильтр архива", "Фильтр любимых", "Фильтр закреплённых", "Фильтр групп", "Фильтр личных чатов", "Пометка непрочитанным", "Без звука для чата", "Локальные названия чатов", "Личные заметки к чату", "Цветовая метка чата", "Папка чата", "Фильтр по папке", "Сортировка по имени", "Сортировка по непрочитанным", "Старые чаты первыми", "Недавно открытые чаты", "Избранные сообщения", "Поиск по избранным", "Галерея фотографий", "Галерея видео", "Список голосовых", "Каталог документов", "Каталог ссылок", "Фильтр типа сообщения", "Фильтр отправителя", "Поиск от даты", "Поиск до даты", "Расширенный поиск текста и имён файлов", "Переход к результату", "Копировать цитату с автором", "Кто поставил реакции", "Подробности сообщения", "Выбор нескольких сообщений", "Копировать выбранное", "Экспорт выбранного в TXT", "Удаление выбранного только здесь", "Экспорт чата в TXT", "Сохранение быстрых ответов", "Вставка быстрых ответов", "Статистика переписки", "Плотность интерфейса", "Размер текста для чата", "Ширина сообщений", "Скрытие аватарок в переписке", "Режим фокуса", "Уменьшение анимаций", "Счётчик черновика"];
export function ensureTools(value) {
  const t = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  for (const [key, fallback] of Object.entries({chats:{},bookmarks:[],templates:[],recent:[],appearance:{}}))
    if (!t[key] || typeof t[key] !== 'object' || Array.isArray(t[key]) !== Array.isArray(fallback)) t[key] = fallback;
  return t;
}
export function chatOptions(t, peer) {
  ensureTools(t);
  if (!Object.hasOwn(t.chats,peer) || !t.chats[peer] || typeof t.chats[peer] !== 'object')
    Object.defineProperty(t.chats,peer,{value:{},enumerable:true,configurable:true,writable:true});
  return t.chats[peer];
}
export function visitChat(t, peer) { t.recent = [peer,...t.recent.filter(p=>p!==peer)].slice(0,12); }
export function filterChats(peers,t,names,unread,latest,{query='',mode='all',folder='',sort='recent'}={}) {
  return peers.filter(p=>{
    const o=chatOptions(t,p);
    return `${names[p]||p} ${p} ${o.alias||''}`.toLowerCase().includes(query.toLowerCase()) &&
      Boolean(o.archived)===(mode==='archive') &&
      (mode!=='favorites'||o.favorite) && (mode!=='pinned'||o.pinned) &&
      (mode!=='groups'||p.startsWith('#')) && (mode!=='direct'||!p.startsWith('#')) &&
      (mode!=='unread'||unread[p]||o.unread) && (!folder||o.folder?.toLowerCase()===folder.toLowerCase());
  }).sort((a,b)=>{
    const x=chatOptions(t,a),y=chatOptions(t,b);
    if (Boolean(x.pinned)!==Boolean(y.pinned)) return x.pinned?-1:1;
    if (sort==='name') return (x.alias||names[a]||a).localeCompare(y.alias||names[b]||b,'ru');
    if (sort==='unread') return Math.max(unread[b]||0,Number(!!y.unread))-Math.max(unread[a]||0,Number(!!x.unread));
    return sort==='oldest'?(latest[a]||0)-(latest[b]||0):(latest[b]||0)-(latest[a]||0);
  });
}
export const senderOf = m=>m.from||m.sender||'';
export const linksOf = m=>(m.text||'').match(/https?:\/\/[^\s<>"']+/g)?.slice(0,50)||[];
const dayOf = ts=>{const d=new Date(ts*1000);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
export function filterMessages(rows,t,{query='',kind='all',sender='',after='',before=''}={}) {
  return rows.filter(m=>`${m.text||''} ${m.filename||''}`.toLowerCase().includes(query.toLowerCase()) &&
    (!sender||senderOf(m).toLowerCase().includes(sender.toLowerCase().replace(/^@/,''))) &&
    (!after||dayOf(m.ts)>=after) && (!before||dayOf(m.ts)<=before) &&
    (kind==='all'||kind==='bookmarks'&&t.bookmarks.includes(m.id)||kind==='links'&&linksOf(m).length||
      kind==='image'&&['image','gif'].includes(m.type)||kind===m.type));
}
export function transcript(rows,names={}) {
  return rows.map(m=>`[${new Date(m.ts*1000).toLocaleString('ru')}] ${names[senderOf(m)]||senderOf(m)}: ${m.text||`[${m.type}] ${m.filename||''}`}`).join('\n\n');
}
export function chatStats(rows) {
  return {messages:rows.length,media:rows.filter(m=>['image','gif','video','voice','file'].includes(m.type)).length,
    links:rows.reduce((n,m)=>n+linksOf(m).length,0),senders:new Set(rows.map(senderOf)).size};
}
export function mountWorkspace(ctx) {
  const {t,peers,rows,names,peer,modal,esc,save,refresh,jump,insert,remove,download,mediaURL}=ctx;
  let selected = new Set(), results=[], position=-1;
  const options = chatOptions(t,peer||'');
  const optionTags=(values,current)=>values.map(([v,label])=>`<option value="${esc(v)}" ${v===current?'selected':''}>${esc(label)}</option>`).join('');
  modal(peer?'Пространство чата':'Мои чаты',`<div class="workspace" id="workspace">
    <p class="muted">Заметки, папки и оформление синхронизируются зашифрованно. История и очередь отправки — отдельно.</p>
    <div class="workspace-tabs" role="tablist"><button data-pane="organize">Чаты</button><button data-pane="find">Медиа и поиск</button><button data-pane="look">Вид и ответы</button></div>
    <section data-section="organize"><div class="tools-grid">
      <label>Показывать<select id="tools-list-mode">${optionTags([['all','Все, кроме архива'],['archive','Архив'],['favorites','Любимые'],['pinned','Закреплённые'],['groups','Группы'],['direct','Личные'],['unread','Непрочитанные']],t.mode||'all')}</select></label>
      <label>Порядок<select id="tools-sort">${optionTags([['recent','Новые сверху'],['oldest','Старые сверху'],['name','По имени'],['unread','Непрочитанные сверху']],t.sort||'recent')}</select></label>
      <label>Папка-фильтр<input id="tools-folder-filter" value="${esc(t.folder||'')}" maxlength="40" placeholder="Все папки"></label>
      <label>Недавние чаты<select id="tools-recent"><option value="">Выбрать чат</option>${t.recent.filter(p=>peers.includes(p)).map(p=>`<option value="${esc(p)}">${esc(names[p]||p)}</option>`).join('')}</select></label></div>
      ${peer?`<h3>${esc(names[peer]||peer)}</h3><div class="tools-switches">${[['pinned','Закрепить'],['favorite','Любимый'],['archived','В архиве'],['unread','Пометить непрочитанным'],['muted','Без уведомлений']].map(([key,label])=>`<label><input type="checkbox" data-chat-pref="${key}" ${options[key]?'checked':''}>${label}</label>`).join('')}</div>
      <div class="tools-grid"><label>Личное название<input id="tools-alias" maxlength="80" value="${esc(options.alias||'')}"></label><label>Папка<input id="tools-folder" maxlength="40" value="${esc(options.folder||'')}"></label><label>Цвет метки<select id="tools-color">${optionTags([['','Без метки'],['#78b79c','Зелёный'],['#779edb','Синий'],['#b68dd4','Фиолетовый'],['#dfac68','Оранжевый']],options.color||'')}</select></label></div>
      <label>Личные заметки<textarea id="tools-note" maxlength="4000" rows="4">${esc(options.note||'')}</textarea></label>`:''}
      <button class="primary" id="tools-save-organize">Сохранить организацию</button></section>
    <section data-section="find" hidden><div class="tools-grid"><label>Текст или имя файла<input id="tools-query" maxlength="200" placeholder="Поиск по всей локальной истории"></label>
      <label>Раздел<select id="tools-kind">${optionTags([['all','Все сообщения'],['bookmarks','Избранные'],['image','Фотографии / GIF'],['video','Видео'],['voice','Голосовые'],['file','Документы'],['links','Ссылки'],['text','Текст']],'all')}</select></label>
      <label>Отправитель<input id="tools-sender" placeholder="@user" maxlength="32"></label><label>С даты<input id="tools-after" type="date"></label><label>До даты<input id="tools-before" type="date"></label></div>
      <div class="tools-actions"><button id="tools-find">Найти</button><button id="tools-prev">← Результат</button><button id="tools-next">Результат →</button><button id="tools-select-all">Выбрать найденные</button></div>
      <p id="tools-stats" class="muted"></p><div class="tools-actions"><button id="tools-copy">Копировать выбранное</button><button id="tools-export">Выбранное в TXT</button><button id="tools-export-chat">Чат в TXT</button><button class="danger" id="tools-delete">Удалить выбранное здесь</button></div><div id="tools-results" class="tools-results"></div></section>
    <section data-section="look" hidden><div class="tools-grid"><label>Плотность<select id="tools-density">${optionTags([['normal','Обычная'],['compact','Компактная'],['relaxed','Просторная']],t.appearance.density||'normal')}</select></label><label>Текст чата<select id="tools-font">${optionTags([['14','Мелкий'],['16','Обычный'],['18','Крупный'],['20','Очень крупный']],String(options.font||16))}</select></label><label>Ширина сообщений<select id="tools-width">${optionTags([['65','Узкая'],['78','Обычная'],['92','Широкая']],String(t.appearance.width||78))}</select></label></div>
      <div class="tools-switches">${[['hideAvatars','Скрыть аватарки в переписке'],['focus','Фокус: скрыть список на ПК'],['reduceMotion','Уменьшить анимации']].map(([key,label])=>`<label><input type="checkbox" data-look-pref="${key}" ${t.appearance[key]?'checked':''}>${label}</label>`).join('')}</div><button class="primary" id="tools-save-look">Применить вид</button>
      <h3>Быстрые ответы</h3><label>Новый ответ<input id="tools-template" maxlength="500" placeholder="Например: Буду через 10 минут"></label><button id="tools-template-add">Сохранить ответ</button><div id="tools-templates"></div><p class="muted">Вставка не отправляет сообщение.</p></section></div>`,d=>{
    const $=s=>d.querySelector(s),$$=s=>[...d.querySelectorAll(s)];
    for(const b of $$('[data-pane]')) b.onclick=()=>{for(const s of $$('[data-section]'))s.hidden=s.dataset.section!==b.dataset.pane;for(const x of $$('[data-pane]'))x.classList.toggle('active',x===b);};
    $('[data-pane=organize]').click();
    const persist=async()=>{await save();refresh();};
    $('#tools-save-organize').onclick=async()=>{
      t.mode=$('#tools-list-mode').value;t.sort=$('#tools-sort').value;t.folder=$('#tools-folder-filter').value.trim();
      if(peer){for(const el of $$('[data-chat-pref]'))options[el.dataset.chatPref]=el.checked;
        options.alias=$('#tools-alias').value.trim();options.folder=$('#tools-folder').value.trim();options.color=$('#tools-color').value;options.note=$('#tools-note').value;}
      await persist();d.close();
    };
    $('#tools-recent').onchange=e=>{if(e.target.value){d.close();jump(null,e.target.value);}};
    $('#tools-save-look').onclick=async()=>{t.appearance.density=$('#tools-density').value;t.appearance.width=Number($('#tools-width').value);if(peer)options.font=Number($('#tools-font').value);for(const el of $$('[data-look-pref]'))t.appearance[el.dataset.lookPref]=el.checked;await persist();d.close();};
    const showTemplates=()=>{$('#tools-templates').innerHTML=t.templates.map((text,i)=>`<div class="template-item"><button data-insert="${i}">${esc(text)}</button><button data-remove-template="${i}" aria-label="Убрать ответ">×</button></div>`).join('');for(const b of $$('[data-insert]'))b.onclick=()=>{if(!peer)return;insert(t.templates[Number(b.dataset.insert)]);d.close();};for(const b of $$('[data-remove-template]'))b.onclick=async()=>{t.templates.splice(Number(b.dataset.removeTemplate),1);await persist();showTemplates();};};
    showTemplates();$('#tools-template-add').onclick=async()=>{const text=$('#tools-template').value.trim();if(text&&t.templates.length<30&&!t.templates.includes(text)){t.templates.push(text);await persist();$('#tools-template').value='';showTemplates();}};
    const find=()=>{results=filterMessages(rows,t,{query:$('#tools-query').value,kind:$('#tools-kind').value,sender:$('#tools-sender').value,after:$('#tools-after').value,before:$('#tools-before').value});position=-1;selected=new Set();const stats=chatStats(rows);$('#tools-stats').textContent=`Найдено: ${results.length} · Всего: ${stats.messages} · Медиа: ${stats.media} · Ссылок: ${stats.links} · Участников: ${stats.senders}`;showResults();};
    const showResults=()=>{$('#tools-results').innerHTML=results.slice(0,500).map(m=>`<article class="tool-result"><input type="checkbox" data-select="${esc(m.id)}" aria-label="Выбрать сообщение" ${selected.has(m.id)?'checked':''}><div>${m.data&&['image','gif'].includes(m.type)?`<img src="${mediaURL(m)}" alt="${esc(m.filename||'Фото')}" loading="lazy">`:''}<small>${esc(names[senderOf(m)]||senderOf(m))} · ${esc(new Date(m.ts*1000).toLocaleString('ru'))}</small><p>${esc(m.text||m.filename||m.type)}</p>${linksOf(m).map(url=>`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(url)}</a>`).join('')}<button data-jump="${esc(m.id)}">К сообщению</button><button data-star="${esc(m.id)}">${t.bookmarks.includes(m.id)?'★ Убрать':'☆ В избранное'}</button></div></article>`).join('')+(results.length>500?'<p>Показаны первые 500 результатов. Уточните фильтр; экспорт включает все выбранные.</p>':'');for(const c of $$('[data-select]'))c.onchange=()=>c.checked?selected.add(c.dataset.select):selected.delete(c.dataset.select);for(const b of $$('[data-jump]'))b.onclick=()=>{const m=rows.find(x=>x.id===b.dataset.jump);d.close();jump(m.id,m.peer);};for(const b of $$('[data-star]'))b.onclick=async()=>{const id=b.dataset.star;t.bookmarks=t.bookmarks.includes(id)?t.bookmarks.filter(x=>x!==id):[...t.bookmarks,id];await persist();showResults();};};
    $('#tools-find').onclick=find;$('#tools-kind').onchange=find;
    for(const dir of ['prev','next'])$('#tools-'+dir).onclick=()=>{if(!results.length)return;position=(position+(dir==='next'?1:-1)+results.length)%results.length;const m=results[position];d.close();jump(m.id,m.peer);};
    $('#tools-select-all').onclick=()=>{selected=new Set(results.map(m=>m.id));showResults();};
    const picked=()=>rows.filter(m=>selected.has(m.id));
    $('#tools-copy').onclick=()=>navigator.clipboard.writeText(transcript(picked(),names)).catch(()=>{});
    const exportRows=(r)=>{if(r.length&&confirm('TXT содержит открытый текст. Сохранить на своём устройстве?'))download('CatChat-history.txt',transcript(r,names));};
    $('#tools-export').onclick=()=>exportRows(picked());$('#tools-export-chat').onclick=()=>exportRows(rows);
    $('#tools-delete').onclick=async()=>{if(selected.size&&confirm(`Удалить ${selected.size} сообщений только на этом устройстве? Получатели сохранят свои копии.`)){await remove([...selected]);selected.clear();d.close();}};
    find();
  });
}
