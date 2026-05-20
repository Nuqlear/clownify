// server.js — process entry point. Loads env, builds the gc client (or
// runs in no-login mode), mounts the express app from app.js, listens.
// All HTTP wiring lives in app.js; all Steam-protocol concerns in gc-client.js.

import path from "node:path";
import { fileURLToPath } from "node:url";

import dotenv from "dotenv";
import pino from "pino";

import { createApp } from "./app.js";
import { GCClient } from "./gc-client.js";

// Load project-root .env (and .env.local override) for host-run dev. Mirrors
// the Python side's pydantic-settings layered loader. In Docker these files
// aren't on the container's filesystem at this path — that's fine, dotenv
// silently no-ops on ENOENT and docker-compose's `env_file:` has already
// injected the values into process.env before we run.
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const projectRoot = path.resolve(__dirname, "..", "..");
dotenv.config({ path: path.join(projectRoot, ".env"), quiet: true });
dotenv.config({ path: path.join(projectRoot, ".env.local"), override: true, quiet: true });

const log = pino({
  level: process.env.LOG_LEVEL || "info",
});

const PORT = parseInt(process.env.PORT || "9001", 10);
const username = process.env.STEAM_BOT_USERNAME;
const password = process.env.STEAM_BOT_PASSWORD;
const sharedSecret = process.env.STEAM_BOT_SHARED_SECRET;

// Run in "no-login" mode if any credential is missing: /health still works,
// /match-info returns 503. This keeps the full docker-compose stack able to
// boot for frontend / API development without forcing a throwaway Steam
// account to be configured first.
let gc = null;
if (username && password && sharedSecret) {
  gc = new GCClient({ username, password, sharedSecret, log });
  gc.start();
} else {
  log.warn(
    { hasUsername: !!username, hasPassword: !!password, hasSharedSecret: !!sharedSecret },
    "no-login mode: Steam bot credentials missing; /match-info will return 503"
  );
}

const app = createApp({ gc, log });
const server = app.listen(PORT, "0.0.0.0", () => {
  log.info({ port: PORT }, "gc-bridge listening");
});

// Graceful shutdown so docker-compose stop / SIGTERM doesn't strand the GC.
function shutdown(signal) {
  log.info({ signal }, "shutdown requested");
  server.close(() => {
    log.info("http closed");
    process.exit(0);
  });
}
process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
