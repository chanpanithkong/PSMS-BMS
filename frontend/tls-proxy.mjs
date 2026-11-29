// HTTPS front door for PSMS (NFR-SEC-005): TLS 1.2+ only with modern ciphers, HSTS on every response, plain HTTP
// redirected to HTTPS. Runs on the frontend image (`docker compose --profile tls up -d`) so no extra image is needed;
// any other TLS terminator (nginx, Caddy, a cloud load balancer) can be used instead.
//
//   TLS_CERT / TLS_KEY   PEM files (default /certs/tls.crt, /certs/tls.key)
//   UPSTREAM             where the web app listens (default http://frontend:3000)
//   HTTPS_PORT / HTTP_PORT   listening ports inside the container (default 8443 / 8080)
//   HSTS_MAX_AGE         seconds (default 31536000 = one year)
import fs from "node:fs";
import http from "node:http";
import https from "node:https";

const cert = process.env.TLS_CERT || "/certs/tls.crt";
const key = process.env.TLS_KEY || "/certs/tls.key";
const upstream = new URL(process.env.UPSTREAM || "http://frontend:3000");
const httpsPort = Number(process.env.HTTPS_PORT || 8443);
const httpPort = Number(process.env.HTTP_PORT || 8080);
const hsts = `max-age=${Number(process.env.HSTS_MAX_AGE || 31536000)}; includeSubDomains`;
const publicPort = process.env.PUBLIC_HTTPS_PORT || "";

const HOP = new Set(["connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade"]);

function forward(req, res) {
  const headers = {};
  for (const [k, v] of Object.entries(req.headers)) if (!HOP.has(k.toLowerCase())) headers[k] = v;
  const ip = req.socket.remoteAddress || "";
  headers["x-forwarded-for"] = req.headers["x-forwarded-for"] ? `${req.headers["x-forwarded-for"]}, ${ip}` : ip;
  headers["x-forwarded-proto"] = "https";
  headers["x-forwarded-host"] = req.headers.host || "";
  const up = http.request({ hostname: upstream.hostname, port: upstream.port || 80, method: req.method, path: req.url, headers }, (r) => {
    const out = {};
    for (const [k, v] of Object.entries(r.headers)) if (!HOP.has(k.toLowerCase())) out[k] = v;
    out["strict-transport-security"] = hsts;
    res.writeHead(r.statusCode || 502, out);
    r.pipe(res);
  });
  up.on("error", () => { if (!res.headersSent) res.writeHead(502, { "content-type": "text/plain", "strict-transport-security": hsts }); res.end("PSMS is starting or unavailable. Try again shortly."); });
  req.pipe(up);
}

const server = https.createServer({
  cert: fs.readFileSync(cert), key: fs.readFileSync(key),
  minVersion: "TLSv1.2",
  ciphers: ["TLS_AES_128_GCM_SHA256", "TLS_AES_256_GCM_SHA384", "TLS_CHACHA20_POLY1305_SHA256",
    "ECDHE-ECDSA-AES128-GCM-SHA256", "ECDHE-RSA-AES128-GCM-SHA256", "ECDHE-ECDSA-AES256-GCM-SHA384",
    "ECDHE-RSA-AES256-GCM-SHA384", "ECDHE-ECDSA-CHACHA20-POLY1305", "ECDHE-RSA-CHACHA20-POLY1305"].join(":"),
  honorCipherOrder: true,
}, forward);
server.listen(httpsPort, () => console.log(`PSMS TLS proxy on :${httpsPort} → ${upstream.origin}`));

http.createServer((req, res) => {
  const host = (req.headers.host || "localhost").replace(/:\d+$/, "");
  res.writeHead(308, { location: `https://${host}${publicPort ? ":" + publicPort : ""}${req.url || "/"}` });
  res.end();
}).listen(httpPort);
