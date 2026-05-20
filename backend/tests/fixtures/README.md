# Test fixtures

The real-demo integration test
(`tests/integration/test_parser_real_demo.py`) looks for a CS2 `.dem` file
at `backend/tests/fixtures/sample.dem`.

If the file isn't present, the test is **skipped** — the rest of the suite
still runs without it.

## Getting a demo

You have a few options:

1. **Use one of your own Premier demos.** Place it as `sample.dem`. Steam
   stores recent Premier demos at the path printed by Console:
   `record_demo_url` in the CS2 client, or you can simply download from
   `csstats.gg` / `Allstar.gg` / Leetify share links.

2. **Use a professional match demo from HLTV.** HLTV's
   "Download GOTV demo" links on every match page produce a small `.dem`
   file (~30–80 MB compressed). Pick a recent CS2 match and drop the file
   here.

3. **Use the awpy library's bundled fixtures.** awpy's test suite includes
   small CS2 demos; you can copy one out of the installed package after
   `pip install awpy`:

       python -c "import importlib.resources, shutil; \
                  pkg = importlib.resources.files('awpy').joinpath('tests/data'); \
                  print(list(pkg.iterdir()))"

   (Inspect the actual filename, then copy it into this directory and
   rename to `sample.dem`.)

## Why this isn't checked in

CS2 demos are 30–200 MB; git doesn't love them. We `.gitignore` `*.dem`
to keep the repo small. The fixture is a local-only file.

## Running the test

Once you have a demo here:

```bash
make test                       # runs everything; the real-demo test now runs
make test -- -k real_demo       # only the real-demo test
```

If the test fails with "missing column X" errors, awpy has changed its
schema. Update the per-event mappers in
`backend/app/analysis/persistence.py` accordingly.
