/** Direct CatChat v3 transport for static hosts. No HTTP API or private server.
 * MQTT credentials are deliberately PUBLIC client credentials in this build.
 * Account passwords and unwrapped private keys are never passed to this module.
 */
import mqtt from "mqtt";
import * as C from "./crypto.js";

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
    const url = new URL(this.config.url);
    const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
    if (
      url.protocol !== "wss:" &&
      !(this.config.testOnly && local && url.protocol === "ws:")
    ) {
      throw fail("Для MQTT требуется защищённый адрес wss://", 400);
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
        if (topics.length) await this.subscribe(topics, client);
        if (this.client !== client) return;
        this.ready = true;
        for (const waiter of this.waiters) waiter.resolve();
        this.waiters.clear();
      } catch {
        this.rejectWaiters(
          fail("Брокер не разрешил подписку на топики CatChat. Проверьте ACL."),
        );
      }
    });
    client.on("message", (topic, payload) => {
      if (this.client === client)
        this.receive(topic, new Uint8Array(payload)).catch(() => {});
    });
    client.on("error", (error) => {
      // Never display broker passwords, raw connection options or URL credentials.
      const denied = /not authorized|bad user|refused/i.test(error.message);
      if (denied)
        this.rejectWaiters(
          fail(
            "Брокер отклонил MQTT-логин или пароль. Проверьте настройки подключения.",
          ),
        );
    });
    for (const event of ["offline", "close", "disconnect"])
      client.on(event, () => {
        if (this.client === client) this.ready = false;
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
        "Нет соединения с MQTT. Проверьте интернет, адрес WSS, порт 8084 и путь /mqtt.",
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
      throw fail("Нет прав на подписку MQTT. Проверьте ACL.");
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
    const [, , kind, nick, extra] = topic.split("/");
    if (!validNick(nick) || extra) return;
    if (kind === "registry") {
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
        this.profiles.set(nick, profile);
        lookup?.resolve(profile);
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
    if (raw.length > 1000000) throw fail("Слишком большой MQTT-пакет", 413);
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
        version: "0.7.0-web-surge",
        max_file: 600000,
        terms_version: "1.1",
      };
    if (path.startsWith("profile/"))
      return this.profile(decodeURIComponent(path.slice(8)));
    if (path === "register") {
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
    if (path === "profile" && method === "PUT") {
      const old = this.profiles.get(this.nick);
      if (
        body.username !== this.nick ||
        body.sign_pub !== old.sign_pub ||
        body.enc_pub !== old.enc_pub ||
        !(await C.verifyProfile(body))
      )
        throw fail("Неверный профиль", 400);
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
    throw fail("Неизвестная операция MQTT", 404);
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
  }
}
