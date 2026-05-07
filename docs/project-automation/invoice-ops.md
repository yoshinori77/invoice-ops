# Invoice Ops Automation Method

## Monthly Flow
1. project config を確認する。
2. Chrome Canary のログイン済み Slack セッション、または fallback の read-only token で対象月の勤務報告を取得する。
3. raw message と permalink を JSONL 保存する。
4. parser で日付、時間、内容を抽出する。
5. 月次 summary と freee draft payload を dry-run 作成する。
6. freee の過去請求書・テンプレートを read-only 取得し、payload schema を確認する。
7. ユーザーが payload を確認する。
8. 承認後に freee ドラフト作成だけを実行する。
9. freee invoice ID / URL / response を証跡保存する。

## launchd

月初の無人実行は macOS `launchd` で行う。

- Label: `dev.codex.invoice-ops-monthly`
- Schedule: 毎月2日 09:00
- Script: `tools/run-monthly-launchd.sh`
- Logs:
  - `~/Library/Logs/invoice-ops/monthly.out.log`
  - `~/Library/Logs/invoice-ops/monthly.err.log`
- Notification: success/failure を macOS notification で表示する。

Install:

```bash
sed "s#/Users/YOUR_USER#$HOME#g" docs/dev.codex.invoice-ops-monthly.plist > ~/Library/LaunchAgents/dev.codex.invoice-ops-monthly.plist
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/dev.codex.invoice-ops-monthly.plist
```

Manual smoke test:

```bash
PYTHONPATH=src python3 -m invoice_ops.cli --config config/projects.json monthly run \
  --month previous \
  --projects all
```

Draft creation requires all of the following:

- `--create-draft`
- `INVOICE_OPS_ALLOW_FREEE_WRITE=1`
- `FREEE_COMPANY_ID`
- `~/.config/invoice-ops/freee-token.json`
- project config: `slack_source=chrome_cdp`
- project config: `freee.payload_verified=true`
- project config: `freee.partner_id`

`tools/run-monthly-launchd.sh` sources `.env.local` when present, but `.env.local` must stay gitignored.

Slack は原則として token env ではなく Chrome Canary のログイン済みセッションを使う。`slack_source=chrome_cdp` の project は `tools/slack-browser-export.mjs` が Chrome DevTools Protocol で Slack web client の認証状態を一時利用し、`search.messages` を read-only に呼ぶ。Slack token/cookie はログ出力・保存しない。

## Incident Handling
- Slack取得失敗: API error、channel、token scope、対象期間を確認する。
- parser失敗: raw_slack_messages.jsonl を見て project config の regex/keywords を更新する。
- freee 401/403: token expiry、scope、事業所選択、アプリ権限を確認する。token refresh は承認後のみ。
- freee schema error: 過去請求書 API response とテンプレートを再取得し、payload builder を修正する。

## Setup References
- Slack: `docs/slack-setup.md`
- Secret handling: `docs/security-runbook.md`
- freee onboarding: `README.md` の `freee onboarding`

## Stale Sweep
- refresh token は90日で期限切れになる前提で、月次運用時に token metadata を確認する。
- token や secret は repo 内には置かない。
