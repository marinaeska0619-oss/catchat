import * as A from "./admin-protocol.js";
import * as C from "./crypto.js";

const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );

// The signing identity stays in transport memory for this session only.
export function mountAdmin({ root, transport: t, onExit }) {
  let tab = "users",
    filter = "",
    disposed = false;
  document.title = `CatChat ${A.APP_VERSION} — Управление`;
  root.className = "admin-layout";
  root.innerHTML = `<header class="admin-header"><div><h1>Управление CatChat</h1><p>Веб-версия ${A.APP_VERSION} · <span id="admin-network"></span></p></div><button id="admin-exit" class="primary">Выйти из режима администратора</button></header><p class="tiny-note">Команды подписываются в этом браузере тем же ключом, что в APK/EXE. Это клиентская модерация, не замена ACL брокера. Статусы присутствия не подписаны. Список содержит публичные профили, не переписку.</p><div class="auth-tabs admin-tabs"><button data-admin-tab="users">Пользователи</button><button data-admin-tab="announce">Объявление</button><button data-admin-tab="control">Управление</button></div><p id="admin-feedback" role="status"></p><p id="admin-stats"></p><section id="admin-body"></section>`;
  const $ = (selector) => root.querySelector(selector);
  const report = (message, error = false) => {
    $("#admin-feedback").textContent = message;
    $("#admin-feedback").className = error ? "form-error" : "muted";
  };
  const run = (fn) => async (event) => {
    event?.preventDefault();
    const button = event?.currentTarget;
    if (button) button.disabled = true;
    try {
      await fn(event);
      report("Команда подтверждена брокером");
    } catch (error) {
      report(error.message, true);
    } finally {
      if (button) button.disabled = false;
      if (tab !== "detail") update();
    }
  };
  const refreshStats = () => {
    if (disposed) return;
    $("#admin-network").textContent = t.online
      ? "В сети"
      : "Нет связи — переподключение…";
    const online = [...t.adminStatus.values()].filter(
      (s) => s?.online && s.ts > C.now() - 90,
    ).length;
    $("#admin-stats").textContent =
      `Профили: ${t.adminUsers.size} · В сети: ${online} · Истории в реестре: ${t.adminStories.size} · Баны: ${Object.keys(t.adminConfig.bans).length} · Ревизия: ${t.adminConfig.rev}`;
    if (tab === "users") renderUsers();
  };
  function renderUsers() {
    const list = $("#admin-users");
    if (!list) return;
    const nicks = [
      ...new Set([...t.adminUsers.keys(), ...Object.keys(t.adminConfig.bans)]),
    ]
      .sort()
      .filter((nick) =>
        (nick + " " + (t.adminUsers.get(nick)?.name || ""))
          .toLowerCase()
          .includes(filter),
      );
    list.innerHTML =
      nicks
        .map((nick) => {
          const p = t.adminUsers.get(nick),
            banned = A.isBanned(t.adminConfig, nick);
          return `<button class="admin-user" data-admin-user="${esc(nick)}"><strong>${esc(p?.name || nick)} <small>@${esc(nick)}</small></strong><span>${banned ? "Заблокирован" : t.adminStatus.get(nick)?.online && t.adminStatus.get(nick).ts > C.now() - 90 ? "В сети" : "Не в сети"}${p?.valid === false ? " · Неверная подпись" : ""}</span></button>`;
        })
        .join("") ||
      '<p class="muted">Нет профилей. Для списка необходима подписка registry/+ на брокере.</p>';
    list
      .querySelectorAll("[data-admin-user]")
      .forEach(
        (button) =>
          (button.onclick = () => userDetails(button.dataset.adminUser)),
      );
  }
  function update() {
    if (disposed) return;
    root
      .querySelectorAll("[data-admin-tab]")
      .forEach((button) =>
        button.classList.toggle("active", button.dataset.adminTab === tab),
      );
    const cfg = t.adminConfig;
    if (tab === "users") {
      $("#admin-body").innerHTML =
        `<label>Поиск пользователей<input id="admin-search" placeholder="Имя или @user" value="${esc(filter)}"></label><div id="admin-users"></div>`;
      $("#admin-search").oninput = (event) => {
        filter = event.target.value.toLowerCase();
        renderUsers();
      };
    } else if (tab === "announce") {
      $("#admin-body").innerHTML =
        `<form id="admin-announce"><label>Заголовок<input name="title" maxlength="80" value="${esc(cfg.announce?.title)}"></label><label>Текст объявления<textarea name="text" maxlength="1000" rows="5">${esc(cfg.announce?.text)}</textarea></label><button class="primary">Опубликовать для всех</button></form><button id="admin-remove-announce" class="setting-row">Снять объявление</button>`;
      $("#admin-announce").onsubmit = run(async (event) => {
        const f = new FormData(event.target),
          title = f.get("title").trim(),
          text = f.get("text").trim();
        if (!title && !text) throw Error("Введите заголовок или текст");
        await t.updateAdmin((c) => {
          c.announce = { id: C.id().slice(0, 12), title, text, ts: C.now() };
        });
      });
      $("#admin-remove-announce").onclick = run(() =>
        t.updateAdmin((c) => {
          c.announce = null;
        }),
      );
    } else {
      $("#admin-body").innerHTML =
        `<form id="admin-control"><label class="setting-row"><span>Технические работы</span><input name="maintenance" type="checkbox" ${cfg.maintenance ? "checked" : ""}></label><label class="setting-row"><span>Регистрация открыта</span><input name="registration_open" type="checkbox" ${cfg.registration_open ? "checked" : ""}></label><label>Текст техработ<textarea name="maintenance_text" maxlength="300">${esc(cfg.maintenance_text)}</textarea></label><label>Минимальная версия<input name="min_version" placeholder="0.9.1 или пусто" value="${esc(cfg.min_version)}" pattern="[0-9]+(\\.[0-9]+){0,2}"></label><button class="primary">Сохранить и разослать</button></form><div class="settings-section"><h3>Удаление данных</h3><button id="admin-clear-stories" class="setting-row danger">Удалить все истории</button><p class="tiny-note">Удаление профиля освобождает ник, но не удаляет чужие локальные копии. Без бана клиент может опубликовать профиль снова.</p></div>`;
      $("#admin-control").onsubmit = run(async (event) => {
        const f = new FormData(event.target),
          min = f.get("min_version").trim();
        if (min && !/^\d+(\.\d+){0,2}$/.test(min))
          throw Error("Версия в формате 1.2.3");
        await t.updateAdmin((c) =>
          Object.assign(c, {
            maintenance: f.has("maintenance"),
            registration_open: f.has("registration_open"),
            maintenance_text: f.get("maintenance_text").trim(),
            min_version: min,
          }),
        );
      });
      $("#admin-clear-stories").onclick = run(async () => {
        if (!confirm("Удалить все истории с брокера?")) return;
        for (const nick of [...t.adminStories])
          await t.clearAdminData("stories", nick);
      });
    }
    refreshStats();
  }
  async function userDetails(nick) {
    tab = "detail";
    const p = t.adminUsers.get(nick),
      banned = A.isBanned(t.adminConfig, nick);
    let fp = "";
    try {
      if (p?.enc_pub && p?.sign_pub) fp = await C.fingerprint(p);
    } catch {}
    if (disposed || tab !== "detail") return;
    $("#admin-body").innerHTML =
      `<button id="admin-back" class="setting-row">← К списку</button><h2>@${esc(nick)}</h2><p>${esc(p?.name)}</p><p>${esc(p?.bio)}</p><p>${p?.valid === false ? "Подпись профиля недействительна" : p ? "Подпись профиля проверена" : "Профиля нет в реестре"}</p><code class="admin-fingerprint">${esc(fp)}</code><p>${banned ? "Причина бана: " + esc(t.adminConfig.bans[nick]?.reason) : ""}</p><label>Причина блокировки<input id="admin-ban-reason" maxlength="200" placeholder="Нарушение правил"></label><div class="menu-list"><button id="admin-ban">${banned ? "Разблокировать" : "Заблокировать"}</button><button id="admin-clear-story">Удалить историю</button><button id="admin-delete-user" class="danger">Удалить из реестра</button></div>`;
    $("#admin-back").onclick = () => {
      tab = "users";
      update();
    };
    $("#admin-ban").onclick = run(async () => {
      const reason = $("#admin-ban-reason").value.trim() || "нарушение правил";
      await t.updateAdmin((c) => {
        if (banned) delete c.bans[nick];
        else c.bans[nick] = { reason, ts: C.now() };
      });
      tab = "users";
    });
    $("#admin-clear-story").onclick = run(async () => {
      if (confirm(`Удалить историю @${nick}?`))
        await t.clearAdminData("stories", nick);
      tab = "users";
    });
    $("#admin-delete-user").onclick = run(async () => {
      if (
        !confirm(`Удалить @${nick} из реестра? Ник освободится. Это не бан.`)
      ) {
        tab = "users";
        return;
      }
      for (const kind of ["registry", "status", "stories"])
        await t.clearAdminData(kind, nick);
      tab = "users";
    });
  }
  root.querySelectorAll("[data-admin-tab]").forEach(
    (button) =>
      (button.onclick = () => {
        tab = button.dataset.adminTab;
        update();
      }),
  );
  const unsubscribe = t.onChange(refreshStats);
  const timer = setInterval(refreshStats, 3000);
  $("#admin-exit").onclick = async () => {
    if (disposed) return;
    disposed = true;
    clearInterval(timer);
    unsubscribe();
    await t.leaveAdmin();
    await onExit();
  };
  update();
}
