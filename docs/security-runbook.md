# Security Runbook

## Secret Handling
- freee Client Secret, access token, refresh token, Slack token はチャットに貼らない。
- MCP snapshot に secret が写る画面では、可能な限り Agent 操作を止めて人間が保存する。
- token 保存先は repo 外にする。
  - 推奨: `~/.config/invoice-ops/freee-token.json`
  - repo 配下への token 保存は CLI が拒否する。
- `.env.local` は gitignore 済みだが、長期運用では macOS Keychain を優先する。

## freee App Settings
- app name: any local/private name, for example `Invoice Ops Automation`
- callback URL: `http://localhost:8765/freee/oauth/callback`
- app type: private
- permissions:
  - `[会計] 事業所`: read
  - `[会計] 取引先`: read
  - `[freee請求書] 見積書・請求書・納品書・領収書`: read/write

## Client Secret Rotation Policy
Client Secret が画面共有、MCP snapshot、ログ、チャットなどに表示された可能性がある場合は、refresh token を発行する前に再生成する。

運用判断:
- ローカル PoC と read-only 確認だけなら、このまま進めてもよい。
- 本運用で refresh token を発行する前には、Client Secret を再生成するのが望ましい。

再生成する場合:
1. Agent は freee アプリ詳細画面まで移動して止まる。
2. 人間が Client Secret を再生成する。
3. 人間が新しい Secret を repo 外の `.env.local` または Keychain に保存する。
4. Agent は Secret が画面に出ていない状態で作業を再開する。

Agent がやらないこと:
- 新しい Client Secret の読み取り
- 新しい Client Secret のチャット転記
- token の stdout 表示
- freee 送付、確定、削除、既存請求書更新

## OAuth Token Storage
初回 OAuth 後の token response は次のように repo 外へ保存する。

```bash
PYTHONPATH=src python3 -m invoice_ops.cli freee oauth-login \
  --output ~/.config/invoice-ops/freee-token.json
```

手動で認可コードを交換する場合:

```bash
PYTHONPATH=src python3 -m invoice_ops.cli freee exchange-code \
  --code "<callback code>" \
  --output ~/.config/invoice-ops/freee-token.json
```

保存ファイルは mode `600` にする。

## Monthly Automation

`launchd` job は `tools/run-monthly-launchd.sh` 経由で `.env.local` を読み込む。`.env.local` は gitignore 済みだが、長期運用では Keychain など repo 外の secret store へ移す。

月次 job は `--refresh-freee-token` を付けるため、`~/.config/invoice-ops/freee-token.json` に refresh token がある場合は実行前に token を更新し、同じファイルへ mode `600` で保存する。

Slack は Chrome Canary のログイン済みセッションを使う。`tools/slack-browser-export.mjs` は Chrome DevTools Protocol 経由で Slack web client の token/cookie を一時的に読み、read-only search API 呼び出しにだけ使う。token/cookie はファイル保存しない、stdout に出さない、証跡にも含めない。

Agent がやらないことは変わらない:
- token の stdout 表示
- secret のチャット転記
- freee 送付、確定、削除、既存請求書更新
