import { canApplyProfile } from "./profile-sync.js";
/** Direct CatChat v3 transport for static hosts. No HTTP API or private server.
 * MQTT credentials are deliberately PUBLIC client credentials in this build.
 * Account passwords and unwrapped private keys are never passed to this module.
 */
import mqtt from "mqtt";
import * as C from "./crypto.js";
import * as A from "./admin-protocol.js";

const ROOT = "catchat/v3";
const validNick = (n) => typeof n === "string" && /^[a-z0-9]{3,32}$/.test(n);
const fail = (message, status = 503) =>
  Object.assign(new Error(message), { status });
const timeout = (promise, ms, message) => {
  let timer;
  return Promise.race([
    promise,
    new Promise((_, reject) => {
      timer = setTimeout(() => reject(fail(message)), ms);
    }),
  ]).finally(() => clearTimeout(timer));
};

export class MqttTransport {
  constructor(config) {
    this.config = { ...config };
    this.adminConfig = A.defaults();
    this.adminIdentity = null;
    this.adminUsers = new Map();
    this.adminStatus = new Map();
    this.adminStories = new Set();
    this.listeners = new Set();
    this.configLoaded = false;
    this.receiving = Promise.resolve();
    this.client = null;
    this.nick = null;
    this.ready = false;
    this.profiles = new Map();
    this.lookups = new Map();
    this.challenges = new Map();
    this.watched = new Set();
    this.retained = new Map();
    this.queue = [];
    this.sequence = 0;
    this.waiters = new Set();
    this.device =
      localStorage.getItem("catchat-mqtt-device-v1") || C.id().slice(0, 16);
    localStorage.setItem("catchat-mqtt-device-v1", this.device);
    this.tab =
      sessionStorage.getItem("catchat-mqtt-tab-v1") || C.id().slice(0, 8);
    sessionStorage.setItem("catchat-mqtt-tab-v1", this.tab);
  }

  get online() {
    return Boolean(this.ready && this.client?.connected);
  }
  storageKey(nick) {
    return `mqtt:${this.config.url}|${nick}`;
  }

  async start(nick = null) {
    if (this.client) await this.stop();
    await this.loadAdminCache();
    const url = new URL(this.config.url);
    const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
    if (
      url.protocol !== "wss:" &&
      !(this.config.testOnly && local && url.protocol === "ws:")
    ) {
      throw fail("Требуется защищённое подключение к серверу", 400);
    }
    if (url.username || url.password)
      throw fail("Не указывайте пароль в URL брокера", 400);
    this.nick = nick;
    this.ready = false;
    const client = mqtt.connect(url.href, {
      username: this.config.username || undefined,
      password: this.config.password || undefined,
      protocolVersion: 4,
      clientId: nick
        ? `catchat_v3_${nick}_web${this.device}${this.tab}`
        : `catchat_web_auth_${C.id()}`,
      clean: !nick,
      keepalive: 30,
      connectTimeout: 12000,
      reconnectPeriod: 3000,
      resubscribe: true,
      queueQoSZero: false,
      ...(nick
        ? {
            will: {
              topic: `${ROOT}/status/${nick}`,
              payload: C.bytes(JSON.stringify({ online: false, ts: C.now() })),
              qos: 1,
              retain: true,
            },
          }
        : {}),
    });
    this.client = client;
    client.on("connect", async () => {
      if (this.client !== client) return;
      try {
        const topics = nick
          ? [
              `${ROOT}/inbox/${nick}`,
              `${ROOT}/typing/${nick}`,
              `${ROOT}/registry/${nick}`,
              `${ROOT}/stories/${nick}`,
              `${ROOT}/status/${nick}`,
              ...[...this.watched].flatMap((peer) => this.peerTopics(peer)),
            ]
          : [];
        topics.push(A.ADMIN_TOPIC);
        if (this.adminIdentity)
          topics.push(
            `${ROOT}/registry/+`,
            `${ROOT}/status/+`,
            `${ROOT}/stories/+`,
          );
        if (topics.length) await this.subscribe(topics, client);
        if (this.client !== client) return;
        this.ready = true;
        for (const waiter of this.waiters) waiter.resolve();
        this.waiters.clear();
        this.changed();
      } catch {
        this.rejectWaiters(
          fail("Брокер не разрешил подписку на топики CatChat. Проверьте ACL."),
        );
      }
    });
    client.on("message", (topic, payload) => {
      if (this.client === client) {
        // Preserve revision/profile order even while asynchronous verification runs.
        this.receiving = this.receiving
          .then(
            () =>
              this.client === client &&
              this.receive(topic, new Uint8Array(payload)),
          )
          .catch(() => {});
      }
    });
    client.on("error", (error) => {
      // Never display broker passwords, raw connection options or URL credentials.
      const denied = /not authorized|bad user|refused/i.test(error.message);
      if (denied)
        this.rejectWaiters(
          fail(
            "Сервер отклонил подключение. Обратитесь к администратору CatChat.",
          ),
        );
    });
    for (const event of ["offline", "close", "disconnect"])
      client.on(event, () => {
        if (this.client === client) {
          this.ready = false;
          this.changed();
        }
      });
    await this.waitOnline();
  }

  rejectWaiters(error) {
    for (const waiter of this.waiters) waiter.reject(error);
    this.waiters.clear();
  }

  async waitOnline() {
    if (this.online) return;
    let waiter;
    const pending = new Promise((resolve, reject) => {
      waiter = { resolve, reject };
      this.waiters.add(waiter);
    });
    try {
      await timeout(
        pending,
        16000,
        "Не удалось подключиться к CatChat. Проверьте интернет или повторите попытку позже.",
      );
    } finally {
      this.waiters.delete(waiter);
    }
  }

  async ensureConnected() {
    if (!this.client) await this.start(this.nick);
    else await this.waitOnline();
  }

  async subscribe(topics, client = this.client) {
    // Force a real SUBSCRIBE when refreshing profiles: MQTT.js otherwise skips
    // already-known subscriptions, so the broker would not resend retained data.
    const subscriptions = { resubscribe: true };
    for (const topic of new Set(topics)) subscriptions[topic] = { qos: 1 };
    const grants = await timeout(
      client.subscribeAsync(subscriptions, { qos: 1 }),
      10000,
      "Брокер не подтвердил подписку",
    );
    if (grants.some((g) => g.qos === 128))
      throw fail(
        "Сервер ограничил подключение. Обратитесь к администратору CatChat.",
      );
  }

  peerTopics(nick) {
    return [
      `${ROOT}/status/${nick}`,
      `${ROOT}/stories/${nick}`,
      `${ROOT}/registry/${nick}`,
    ];
  }

  async watchPeers(peers) {
    const fresh = [...new Set(peers)].filter(
      (peer) =>
        validNick(peer) && peer !== this.nick && !this.watched.has(peer),
    );
    if (!fresh.length) return;
    await this.ensureConnected();
    for (const peer of fresh) this.watched.add(peer);
    try {
      await this.subscribe(fresh.flatMap((peer) => this.peerTopics(peer)));
    } catch (error) {
      for (const peer of fresh) this.watched.delete(peer);
      throw error;
    }
  }

  async receive(topic, payload) {
    if (payload.length > 1200000 || !topic.startsWith(ROOT + "/")) return;
    if (topic === A.ADMIN_TOPIC) {
      if (payload.length) {
        try {
          await this.acceptAdmin(JSON.parse(C.text.decode(payload)));
        } catch {
          /* Ignore malformed/untrusted configuration. */
        }
      }
      return;
    }
    const [, , kind, nick, extra] = topic.split("/");
    if (!validNick(nick) || extra) return;
    if (this.adminIdentity && ["status", "stories"].includes(kind)) {
      if (kind === "stories")
        payload.length
          ? this.adminStories.add(nick)
          : this.adminStories.delete(nick);
      else if (!payload.length) this.adminStatus.delete(nick);
      else {
        try {
          this.adminStatus.set(nick, JSON.parse(C.text.decode(payload)));
        } catch {}
      }
      this.changed();
    }
    if (kind === "registry") {
      if (this.adminIdentity) {
        if (!payload.length) this.adminUsers.delete(nick);
        else {
          try {
            const profile = JSON.parse(C.text.decode(payload));
            this.adminUsers.set(nick, {
              username: nick,
              name: String(profile.name || nick),
              bio: String(profile.bio || ""),
              enc_pub: profile.enc_pub,
              sign_pub: profile.sign_pub,
              ts: profile.ts,
              valid:
                profile.username === nick && (await C.verifyProfile(profile)),
            });
          } catch {
            this.adminUsers.set(nick, {
              username: nick,
              name: nick,
              valid: false,
            });
          }
        }
        this.changed();
        return;
      }
      const lookup = this.lookups.get(nick);
      try {
        const profile = JSON.parse(C.text.decode(payload));
        if (profile.username !== nick || !(await C.verifyProfile(profile)))
          throw fail("Неверная подпись профиля @" + nick, 400);
        if (
          typeof profile.name !== "string" ||
          profile.name.length > 80 ||
          typeof profile.enc_pub !== "string" ||
          C.un64(profile.enc_pub).length !== 32
        )
          throw fail("Повреждённый профиль @" + nick, 400);
        const old = this.profiles.get(nick);
        if (
          old &&
          (old.sign_pub !== profile.sign_pub || old.enc_pub !== profile.enc_pub)
        )
          throw fail(
            "Ключ @" + nick + " изменился. Подмена заблокирована.",
            409,
          );
        if (old && !canApplyProfile(old, profile)) {
          lookup?.resolve(old);
          if(this.nick===nick && profile.personal)this.queue.push({id:++this.sequence,topic,body:C.b64(payload)});
          return;
        }
        this.profiles.set(nick, profile);
        lookup?.resolve(profile);
        if (this.nick && (nick === this.nick || this.watched.has(nick))) {
          const event = { id: ++this.sequence, topic, body: C.b64(payload) };
          this.retained.set(topic, event);
          this.queue.push(event);
        }
      } catch (error) {
        lookup?.reject(
          error.status
            ? error
            : fail("Профиль @" + nick + " повреждён или удалён", 400),
        );
      }
      return;
    }
    if (!this.nick) return;
    if ((kind === "inbox" || kind === "typing") && nick !== this.nick) return;
    if (!["inbox", "typing", "status", "stories"].includes(kind)) return;
    if (
      (kind === "status" || kind === "stories") &&
      nick !== this.nick &&
      !this.watched.has(nick)
    )
      return;
    const event = { id: ++this.sequence, topic, body: C.b64(payload) };
    if (kind === "status" || kind === "stories")
      this.retained.set(topic, event);
    this.queue.push(event);
  }

  async profile(nick, allowMissing = false) {
    if (!validNick(nick))
      throw fail("Логин: 3–32 строчные латинские буквы или цифры", 400);
    await this.ensureConnected();
    if (this.lookups.has(nick)) {
      const result = await this.lookups.get(nick).promise;
      if (!result && !allowMissing) throw fail("Пользователь не найден", 404);
      return result;
    }
    let resolve, reject, timer;
    const promise = new Promise((yes, no) => {
      resolve = yes;
      reject = no;
    });
    this.lookups.set(nick, { resolve, reject, promise });
    // Retained payload may arrive before SUBACK: register the waiter first.
    const subscription = this.subscribe([`${ROOT}/registry/${nick}`]);
    subscription.then(() => {
      timer = setTimeout(() => {
        if (!this.online)
          reject(fail("Соединение потеряно при поиске профиля"));
        else resolve(null);
      }, 2500);
    }, reject);
    try {
      const result = await promise;
      await subscription;
      if (!result && !allowMissing) throw fail("Пользователь не найден", 404);
      if (result && this.nick && nick !== this.nick)
        await this.watchPeers([nick]);
      return result;
    } finally {
      clearTimeout(timer);
      this.lookups.delete(nick);
    }
  }

  async send(topic, raw, retain = false) {
    await this.ensureConnected();
    if (raw.length > 1000000) throw fail("Слишком большой пакет данных", 413);
    await timeout(
      this.client.publishAsync(topic, raw, { qos: 1, retain }),
      10000,
      "Брокер не подтвердил отправку. Сообщение останется в очереди.",
    );
  }

  async api(path, options = {}) {
    const body = options.body ? JSON.parse(options.body) : {};
    const method = options.method || "GET";
    if (path === "config")
      return {
        transport: "mqtt-direct",
        online: this.online,
        version: A.APP_VERSION + "-web-surge",
        max_file: 600000,
        terms_version: "1.1",
      };
    if (path.startsWith("profile/"))
      return this.profile(decodeURIComponent(path.slice(8)));
    if (path === "register") {
      await this.refreshAdmin();
      if (A.RESERVED_NICKS.has(body.username))
        throw fail("Этот @user зарезервирован", 403);
      if (!this.adminConfig.registration_open)
        throw fail("Регистрация временно закрыта администратором", 403);
      if (A.isBanned(this.adminConfig, body.username))
        throw fail("Этот аккаунт заблокирован администратором", 403);
      if (!(await C.verifyProfile(body)) || !validNick(body.username))
        throw fail("Неверный профиль", 400);
      if (await this.profile(body.username, true))
        throw fail("Этот @user уже занят. Используйте «Вход».", 409);
      await this.send(
        `${ROOT}/registry/${body.username}`,
        C.bytes(JSON.stringify(body)),
        true,
      );
      this.profiles.set(body.username, body);
      return { ok: true };
    }
    if (path === "auth/challenge") {
      await this.refreshAdmin();
      if (A.isBanned(this.adminConfig, body.username))
        throw fail("Этот аккаунт заблокирован администратором", 403);
      await this.profile(body.username);
      const challenge = C.b64(C.random(32));
      this.challenges.clear();
      this.challenges.set(challenge, {
        nick: body.username,
        expires: Date.now() + 60000,
      });
      return { challenge };
    }
    if (path === "auth/verify") {
      const record = this.challenges.get(body.challenge);
      this.challenges.delete(body.challenge);
      const profile = record && this.profiles.get(record.nick);
      if (
        !record ||
        record.expires < Date.now() ||
        !(await C.verify(
          profile.sign_pub,
          body.signature,
          C.bytes("CatChat Web login|" + body.challenge),
        ))
      )
        throw fail("Неверная подпись входа", 401);
      if (A.isBanned(this.adminConfig, record.nick))
        throw fail("Этот аккаунт заблокирован администратором", 403);
      await this.start(record.nick);
      return { username: record.nick };
    }
    if (path === "logout") {
      await this.stop();
      this.nick = null;
      this.watched.clear();
      this.queue = [];
      this.retained.clear();
      this.challenges.clear();
      return { ok: true };
    }
    if (!this.nick) throw fail("Войдите в аккаунт", 401);
    if (path === "publish" || path === "profile") {
      const blocked = A.blockedReason(this.adminConfig, this.nick);
      if (blocked) throw fail(blocked.title + ": " + blocked.text, 403);
      if (
        ["inbox", "typing"].includes(body.kind) &&
        A.isBanned(this.adminConfig, body.peer)
      )
        throw fail("Получатель заблокирован администратором", 403);
    }
    if (path === "profile" && method === "PUT") {
      const old = this.profiles.get(this.nick);
      if (
        body.username !== this.nick ||
        body.sign_pub !== old.sign_pub ||
        body.enc_pub !== old.enc_pub ||
        !(await C.verifyProfile(body))
      )
        throw fail("Неверный профиль", 400);
      if (!canApplyProfile(old, body)) throw fail("Уже существует более новый профиль", 409);
      await this.send(
        `${ROOT}/registry/${this.nick}`,
        C.bytes(JSON.stringify(body)),
        true,
      );
      this.profiles.set(this.nick, body);
      return { ok: true };
    }
    if (path === "publish") {
      if (
        !["inbox", "typing", "status", "stories"].includes(body.kind) ||
        !validNick(body.peer)
      )
        throw fail("Неверный топик", 400);
      if (["status", "stories"].includes(body.kind) && body.peer !== this.nick)
        throw fail("Неверный отправитель", 400);
      const raw = C.un64(body.payload);
      if (["inbox", "typing"].includes(body.kind)) {
        const packet = JSON.parse(C.text.decode(raw));
        if (packet.from !== this.nick || packet.to !== body.peer)
          throw fail("Неверный отправитель", 400);
      }
      await this.send(
        `${ROOT}/${body.kind}/${body.peer}`,
        raw,
        ["status", "stories"].includes(body.kind),
      );
      return { ok: true };
    }
    if (path === "retained") return [...this.retained.values()];
    if (path.startsWith("events?")) {
      const after =
        Number(new URLSearchParams(path.split("?")[1]).get("after")) || 0;
      this.queue = this.queue.filter((event) => event.id > after);
      return { events: this.queue.slice(0, 150), online: this.online };
    }
    throw fail("Неизвестная операция подключения", 404);
  }

  async stop() {
    const client = this.client;
    this.client = null;
    this.ready = false;
    this.rejectWaiters(fail("Подключение закрыто"));
    for (const lookup of this.lookups.values())
      lookup.reject(fail("Подключение закрыто"));
    if (client) await client.endAsync(true);
  }

  async configure(config) {
    if (this.nick) throw fail("Сначала выйдите из аккаунта", 400);
    await this.stop();
    this.config = { ...this.config, ...config };
    this.profiles.clear();
    this.adminConfig = A.defaults();
    this.configLoaded = false;
    await this.loadAdminCache();
    this.changed();
  }

  onChange(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
  changed() {
    for (const listener of this.listeners) {
      try {
        listener();
      } catch {}
    }
  }
  adminCacheKey() {
    return "catchat-admin-config-v1:" + this.config.url;
  }
  async loadAdminCache() {
    if (this.configLoaded) return;
    this.configLoaded = true;
    try {
      await this.acceptAdmin(
        JSON.parse(localStorage.getItem(this.adminCacheKey())),
      );
    } catch {}
  }
  async acceptAdmin(config) {
    if (config?.rev <= this.adminConfig.rev || !(await A.verifyConfig(config)))
      return false;
    if (config.rev <= this.adminConfig.rev) return false;
    this.adminConfig = A.normalize(config);
    try {
      localStorage.setItem(this.adminCacheKey(), JSON.stringify(config));
    } catch {}
    this.changed();
    return true;
  }
  async refreshAdmin() {
    await this.ensureConnected();
    await this.subscribe([A.ADMIN_TOPIC]);
    // Retained messages may arrive after SUBACK; cache covers reconnect/offline use.
    await new Promise((resolve) => setTimeout(resolve, 1200));
    await this.receiving;
    return this.adminConfig;
  }
  async enterAdmin(ident) {
    const proof = C.bytes("CatChat admin session");
    if (
      !ident ||
      !(await C.verify(A.ADMIN_PUBLIC_KEY, await C.sign(ident, proof), proof))
    )
      throw fail("Неверный ключ администратора", 403);
    this.adminIdentity = ident;
    this.adminUsers.clear();
    this.adminStatus.clear();
    this.adminStories.clear();
    try {
      await this.start();
      await this.refreshAdmin();
    } catch (error) {
      this.adminIdentity = null;
      await this.stop();
      throw error;
    }
  }
  async leaveAdmin() {
    this.adminIdentity = null;
    this.adminUsers.clear();
    this.adminStatus.clear();
    this.adminStories.clear();
    await this.stop();
  }
  async updateAdmin(mutate) {
    if (!this.adminIdentity) throw fail("Нужен ключ администратора", 403);
    if (this.updatingAdmin) throw fail("Дождитесь предыдущей команды", 409);
    this.updatingAdmin = true;
    try {
      await this.refreshAdmin();
      const next = JSON.parse(JSON.stringify(A.bodyOf(this.adminConfig)));
      mutate(next);
      next.rev = Math.max(this.adminConfig.rev + 1, Date.now());
      next.ts = C.now();
      const signed = await A.signConfig(next, this.adminIdentity);
      await this.send(A.ADMIN_TOPIC, C.bytes(JSON.stringify(signed)), true);
      await this.acceptAdmin(signed);
    } finally {
      this.updatingAdmin = false;
    }
  }
  async clearAdminData(kind, nick) {
    if (
      !this.adminIdentity ||
      !["registry", "status", "stories"].includes(kind) ||
      !validNick(nick)
    )
      throw fail("Недопустимая команда", 403);
    await this.send(`${ROOT}/${kind}/${nick}`, new Uint8Array(), true);
    if (kind === "registry") this.adminUsers.delete(nick);
    if (kind === "stories") this.adminStories.delete(nick);
    if (kind === "status") this.adminStatus.delete(nick);
    this.changed();
  }
}
