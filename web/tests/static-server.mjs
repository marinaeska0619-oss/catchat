// Local static preview. Optional test broker is never included in surge-dist/.
import http from "node:http";
import net from "node:net";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
const root = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
  process.env.CATCHAT_STATIC_TEST === "1" ? ".data/surge-test" : "surge-dist",
);
const port = Number(process.env.PORT || 8002);
let broker, tcp, wsServer, websocketHttp;
const server = http.createServer(async (req, res) => {
  try {
    const pathname = decodeURIComponent(
      new URL(req.url, "http://localhost").pathname,
    );
    const filename = path.resolve(
      root,
      "." + (pathname === "/" ? "/index.html" : pathname),
    );
    if (!filename.startsWith(root + path.sep)) {
      res.writeHead(403);
      res.end();
      return;
    }
    const data = await fs.readFile(filename);
    const ext = path.extname(filename);
    res.writeHead(200, {
      "Content-Type":
        {
          ".html": "text/html; charset=utf-8",
          ".js": "application/javascript; charset=utf-8",
          ".css": "text/css",
          ".png": "image/png",
          ".txt": "text/plain",
          ".json": "application/json",
          ".webmanifest": "application/manifest+json",
        }[ext] || "application/octet-stream",
      "Cache-Control": "no-store",
    });
    res.end(data);
  } catch {
    res.writeHead(404);
    res.end("Not found");
  }
});
if (process.env.CATCHAT_STATIC_TEST === "1") {
  const { Aedes } = await import("aedes");
  const { WebSocketServer, createWebSocketStream } = await import("ws");
  broker = await Aedes.createBroker({
    maxClientsIdLength: 128,
    authenticate(client, username, password, callback) {
      callback(
        null,
        username === "test-client" &&
          password?.toString() === "test-client-only",
      );
    },
  });
  tcp = net.createServer(broker.handle);
  tcp.listen(18830, "0.0.0.0");
  websocketHttp = http.createServer();
  wsServer = new WebSocketServer({ server: websocketHttp, path: "/mqtt" });
  wsServer.on("connection", (socket, req) =>
    broker.handle(createWebSocketStream(socket), req),
  );
  websocketHttp.listen(9001, "0.0.0.0");
}
server.listen(port, "0.0.0.0", () =>
  console.log(
    `Static CatChat preview listening on ${port}${broker ? " with isolated MQTT test broker on 9001 / TCP 18830" : ""}`,
  ),
);
for (const signal of ["SIGTERM", "SIGINT"])
  process.on(signal, async () => {
    server.close();
    server.closeAllConnections();
    if (wsServer) {
      for (const socket of wsServer.clients) socket.terminate();
      wsServer.close();
      websocketHttp.close();
    }
    if (broker) await broker.close();
    tcp?.close();
  });
