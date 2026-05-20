# gc-bridge

Tiny HTTP sidecar that wraps [node-globaloffensive](https://github.com/DoctorMcKay/node-globaloffensive)
and exposes the CS Game Coordinator to the Python backend. This is the only
service in clownify that speaks the Steam GC protocol; isolating it here
means Steam-side churn never reaches the Python code.

## Endpoints

```
GET  /health            { status, logged_in, gc_ready, uptime_seconds }
POST /match-info        request body: { share_code }
                        response:     { match_id, share_code, demo_url,
                                        played_at_unix, map, match_type }
```

`match_type` is one of `premier`, `competitive`, `wingman`, `unknown`.

## Environment

```
STEAM_BOT_USERNAME         throwaway Steam account login
STEAM_BOT_PASSWORD         throwaway Steam account password
STEAM_BOT_SHARED_SECRET    base64 TOTP secret extracted via steamguard-cli
PORT                       listen port (default 9001)
LOG_LEVEL                  pino level (default "info")
```

## Why a sidecar at all

The Python ecosystem has no actively maintained CS2 Game Coordinator
client (the `csgo` PyPI package is from 2021 and pre-dates CS2). The Node
side has DoctorMcKay's `node-globaloffensive`, which IS actively maintained
and used in production by tools like cs-demo-manager and cs-demo-downloader.

Rather than vendor + maintain protobufs ourselves, we accept one extra
runtime in the stack and isolate the volatile bit (Steam protocol) behind
an HTTP boundary.
