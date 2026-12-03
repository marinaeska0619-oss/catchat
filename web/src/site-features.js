// Static-host PWA installation and explicit, non-destructive site updates.
export function initSiteFeatures({ beforeReload, notify }) {
  const build = globalThis.CATCHAT_BUILD;
  if (!build || !("serviceWorker" in navigator)) return;
  let prompt = null,
    registration = null,
    available = false,
    applying = false;
  const panel = document.createElement("aside");
  panel.className = "site-tools";
  panel.setAttribute("aria-label", "Приложение и обновления");
  panel.innerHTML =
    '<button id="install-app" hidden>Установить CatChat</button><button id="check-update">Проверить обновления</button><div id="site-update" role="status" hidden><span>Доступна новая версия сайта</span><button id="apply-update">Обновить</button><button id="dismiss-update" aria-label="Напомнить позже">×</button></div>';
  document.body.append(panel);
  const $ = (selector) => panel.querySelector(selector);
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    prompt = event;
    $("#install-app").hidden = false;
  });
  window.addEventListener("appinstalled", () => {
    prompt = null;
    $("#install-app").hidden = true;
  });
  $("#install-app").onclick = async () => {
    if (!prompt) return;
    const event = prompt;
    prompt = null;
    await event.prompt();
    await event.userChoice;
    $("#install-app").hidden = true;
  };
  const showUpdate = () => {
    available = true;
    $("#site-update").hidden = false;
  };
  navigator.serviceWorker
    .register("/sw.js", { updateViaCache: "none" })
    .then((reg) => {
      registration = reg;
      if (reg.waiting) showUpdate();
      reg.addEventListener("updatefound", () => {
        const worker = reg.installing;
        worker?.addEventListener("statechange", () => {
          if (
            worker.state === "installed" &&
            navigator.serviceWorker.controller
          )
            showUpdate();
        });
      });
    })
    .catch(() => {
      /* Browser mode still works if installation is unavailable. */
    });
  const check = async (manual = false) => {
    try {
      const response = await fetch("/version.json", {
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (
        !response.ok ||
        !response.headers.get("content-type")?.includes("application/json")
      )
        throw Error("Нет сведений об обновлении");
      const next = await response.json();
      if (typeof next.build !== "string" || !/^[a-f0-9]{24}$/.test(next.build))
        throw Error("Неверный формат обновления");
      if (next.build !== build.build) showUpdate();
      else if (manual && !available)
        notify("Установлена актуальная версия сайта");
      await registration?.update().catch(() => {});
    } catch {
      if (manual)
        notify("Не удалось проверить обновления. Проверьте интернет.", true);
    }
  };
  $("#check-update").onclick = () => check(true);
  $("#dismiss-update").onclick = () => {
    $("#site-update").hidden = true;
  };
  $("#apply-update").onclick = async () => {
    if (applying) return;
    applying = true;
    $("#apply-update").disabled = true;
    try {
      await beforeReload();
      if (registration?.waiting) {
        const worker = registration.waiting;
        await new Promise((resolve, reject) => {
          const timer = setTimeout(() => {
            navigator.serviceWorker.removeEventListener(
              "controllerchange",
              done,
            );
            reject(Error("Повторите обновление страницы"));
          }, 12000);
          const done = () => {
            clearTimeout(timer);
            navigator.serviceWorker.removeEventListener(
              "controllerchange",
              done,
            );
            resolve();
          };
          navigator.serviceWorker.addEventListener("controllerchange", done);
          worker.postMessage({ type: "ACTIVATE_UPDATE" });
        });
      }
      location.reload();
    } catch (error) {
      notify(error.message, true);
      applying = false;
      $("#apply-update").disabled = false;
    }
  };
  setTimeout(() => check(), 3000);
  setInterval(() => {
    if (!document.hidden) check();
  }, 300000);
  window.addEventListener("online", () => check());
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) check();
  });
}
