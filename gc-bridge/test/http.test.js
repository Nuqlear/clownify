// HTTP-route tests for createApp. Spins the express app on an ephemeral
// port, hits it with fetch, asserts on status + body. No Steam, no GC — the
// gc client is a hand-rolled stub passed into createApp.

import { after, before, describe, test } from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";

import pino from "pino";

import { createApp } from "../src/app.js";

const silentLog = pino({ level: "silent" });

async function startApp(gc) {
  const app = createApp({ gc, log: silentLog });
  const server = app.listen(0, "127.0.0.1");
  await once(server, "listening");
  const { port } = server.address();
  return {
    base: `http://127.0.0.1:${port}`,
    close: () => new Promise((resolve) => server.close(resolve)),
  };
}

async function postJson(base, body) {
  return await fetch(`${base}/match-info`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
}

describe("GET /health", () => {
  test("no-login mode reports mode + flags + uptime", async () => {
    const ctx = await startApp(null);
    try {
      const res = await fetch(`${ctx.base}/health`);
      assert.equal(res.status, 200);
      const body = await res.json();
      assert.equal(body.status, "ok");
      assert.equal(body.logged_in, false);
      assert.equal(body.gc_ready, false);
      assert.equal(body.mode, "no-login");
      assert.equal(typeof body.uptime_seconds, "number");
      assert.ok(body.uptime_seconds >= 0);
    } finally {
      await ctx.close();
    }
  });

  test("with gc, /health proxies gc.status() verbatim", async () => {
    const stub = {
      status: () => ({ status: "ok", logged_in: true, gc_ready: true, uptime_seconds: 42 }),
    };
    const ctx = await startApp(stub);
    try {
      const res = await fetch(`${ctx.base}/health`);
      assert.equal(res.status, 200);
      const body = await res.json();
      assert.deepEqual(body, { status: "ok", logged_in: true, gc_ready: true, uptime_seconds: 42 });
    } finally {
      await ctx.close();
    }
  });
});

describe("POST /match-info", () => {
  test("no-login mode → 503", async () => {
    const ctx = await startApp(null);
    try {
      const res = await postJson(ctx.base, { share_code: "CSGO-X" });
      assert.equal(res.status, 503);
      const body = await res.json();
      assert.match(body.error, /no-login/);
    } finally {
      await ctx.close();
    }
  });

  test("missing share_code → 400", async () => {
    const stub = { status: () => ({}), getMatch: async () => null };
    const ctx = await startApp(stub);
    try {
      const res = await postJson(ctx.base, {});
      assert.equal(res.status, 400);
      const body = await res.json();
      assert.match(body.error, /share_code required/);
    } finally {
      await ctx.close();
    }
  });

  test("empty-string share_code → 400", async () => {
    const stub = { status: () => ({}), getMatch: async () => null };
    const ctx = await startApp(stub);
    try {
      const res = await postJson(ctx.base, { share_code: "" });
      assert.equal(res.status, 400);
    } finally {
      await ctx.close();
    }
  });

  test("non-string share_code → 400", async () => {
    const stub = { status: () => ({}), getMatch: async () => null };
    const ctx = await startApp(stub);
    try {
      const res = await postJson(ctx.base, { share_code: 42 });
      assert.equal(res.status, 400);
    } finally {
      await ctx.close();
    }
  });

  test("gc returns null match → 404", async () => {
    const stub = { status: () => ({}), getMatch: async () => null };
    const ctx = await startApp(stub);
    try {
      const res = await postJson(ctx.base, { share_code: "CSGO-X" });
      assert.equal(res.status, 404);
    } finally {
      await ctx.close();
    }
  });

  test("gc returns a match → 200 + extracted shape", async () => {
    const fakeMatch = {
      matchid: 88,
      matchtime: 1700000000,
      roundstatsall: [
        {
          map: "de_anubis",
          b_switched_teams: true,
          reservation: { account_ids: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] },
        },
        { map: "https://example.com/demo.dem.bz2" },
      ],
    };
    let capturedShareCode = null;
    const stub = {
      status: () => ({}),
      getMatch: async (sc) => {
        capturedShareCode = sc;
        return fakeMatch;
      },
    };
    const ctx = await startApp(stub);
    try {
      const res = await postJson(ctx.base, { share_code: "CSGO-XYZ" });
      assert.equal(res.status, 200);
      const body = await res.json();
      assert.equal(capturedShareCode, "CSGO-XYZ");
      assert.equal(body.match_id, "88");
      assert.equal(body.share_code, "CSGO-XYZ");
      assert.equal(body.match_type, "premier");
      assert.equal(body.map, "de_anubis");
      assert.equal(body.demo_url, "https://example.com/demo.dem.bz2");
    } finally {
      await ctx.close();
    }
  });

  test("gc throws 'GC not ready' → 503 (not 500)", async () => {
    const stub = {
      status: () => ({}),
      getMatch: async () => {
        throw new Error("GC not ready");
      },
    };
    const ctx = await startApp(stub);
    try {
      const res = await postJson(ctx.base, { share_code: "CSGO-X" });
      assert.equal(res.status, 503);
      const body = await res.json();
      assert.match(body.error, /gc not ready/i);
    } finally {
      await ctx.close();
    }
  });

  test("gc throws unrelated error → 500", async () => {
    const stub = {
      status: () => ({}),
      getMatch: async () => {
        throw new Error("kaboom");
      },
    };
    const ctx = await startApp(stub);
    try {
      const res = await postJson(ctx.base, { share_code: "CSGO-X" });
      assert.equal(res.status, 500);
      const body = await res.json();
      assert.equal(body.error, "kaboom");
    } finally {
      await ctx.close();
    }
  });
});
