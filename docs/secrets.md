# API keys: one place

Every key lives once in **`~/.config/paststudies/secrets.env`** on the VM
(chmod 600, never in git). Each tool's `.env` is *generated* from it, so the
tools themselves read keys the same way they always have.

| File | What it is |
|---|---|
| `~/.config/paststudies/secrets.env` | The keys. Edit this. |
| `config/secrets-map.toml` | Which tool gets which key, under which name. No secrets. |
| `scripts/secrets_sync.py` | Generates the per-tool `.env` files. |
| `<tool>/.env` | Generated. Don't edit by hand. |

Key names in the central file: no prefix = shared by every tool
(`SHOPIFY_SHOP`, `IG_*`, `R2_*`, ...). `STORIES_`, `INVOICE_`, `BAG_` and
`PHOTOEDITOR_` = belongs to one tool (each has its own Shopify app and
Anthropic key).

## Everyday use

```sh
cd ~/workspace/hot-girl-shopify
python3 scripts/secrets_sync.py set GEMINI_API_KEY   # paste value, Enter (keeps it out of shell history)
python3 scripts/secrets_sync.py check                # what's out of sync?
python3 scripts/secrets_sync.py apply                # regenerate every tool's .env
```

Restart a service after its keys change, e.g. `sudo systemctl restart stories-review`.

## New tool

1. Add a `[files."<folder>/.env"]` block to `config/secrets-map.toml`.
2. `set` any keys it needs that aren't in the central file yet.
3. `apply`.

## When a tool writes its own .env

`scripts/refresh-ig-token.mjs` and `japanese-invoice-transcriber/shopify_oauth.py`
write new tokens into their `.env` and then run `secrets_sync.py absorb`
themselves, which saves the change centrally and passes it on to every other
tool that shares that key. If anything else edits a `.env`, `apply` refuses to
overwrite it and tells you to run `absorb`.

## Mac (Capture One pipelines)

Copy the central file over once, then run the same script there:

```sh
scp paststudies-vm:.config/paststudies/secrets.env ~/.config/paststudies/secrets.env
chmod 600 ~/.config/paststudies/secrets.env
```
