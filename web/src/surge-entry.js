import { MqttTransport } from "./mqtt-transport.js";

// This is a public client configuration, not a server-side secret store.
// Do not place account passwords, private keys or EMQX management API keys here.
globalThis.CATCHAT_STATIC_TRANSPORT = new MqttTransport(
  globalThis.CATCHAT_MQTT_CONFIG || {},
);
import("./app.js");
