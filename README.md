# invoice-ops

Slack の勤務報告を月次で集計し、freee 請求書ドラフト作成に必要な証跡と payload を作るローカル CLI です。

## Safety
- Slack は read-only で取得します。
- freee への書き込みは明示フラグと `INVOICE_OPS_ALLOW_FREEE_WRITE=1` が両方ある時だけ実行されます。
- freee の送付、確定、削除、既存請求書更新は実装しません。
- secret は repo に保存しません。
- secret 運用は [docs/security-runbook.md](docs/security-runbook.md) を参照してください。

## Setup
```bash
cd ~/Dev/tools/invoice-ops
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
cp config/projects.example.json config/projects.json
```

secret は `.env.local` など repo 外管理にしてください。`.env.local` は gitignore 済みですが、可能なら macOS Keychain を使います。

## freee onboarding

freee への接続には、各利用者の freee アカウントで API アプリを作成し、OAuth token を repo 外に保存する必要があります。

### 1. Create a freee API app

freee のアプリ管理画面で新規 API アプリを作成します。

- App type: private / internal use
- Callback URL: `http://localhost:8765/freee/oauth/callback`
- Redirect URI: `config/projects.json` の `defaults.freee_redirect_uri` と同じ値
- Required permissions:
  - `[会計] 事業所`: read
  - `[会計] 取引先`: read
  - `[freee請求書] 見積書・請求書・納品書・領収書`: read/write

write 権限は請求書ドラフト作成に必要です。この tool は送付、確定、削除、既存請求書更新を実装していません。

### 2. Store app credentials outside git

作成した app の Client ID / Client Secret は `.env.local` や Keychain など repo 外に保存します。チャット、README、`config/projects.json` には貼りません。

```bash
FREEE_CLIENT_ID=
FREEE_CLIENT_SECRET=
FREEE_COMPANY_ID=
```

`.env.local` は `.gitignore` 済みですが、長期運用では Keychain などの secret store を推奨します。

### 3. Create a freee token file

freee にログイン済みのブラウザで OAuth 認可 URL を開き、token response を repo 外へ保存します。

```bash
PYTHONPATH=src python3 -m invoice_ops.cli freee oauth-login \
  --output ~/.config/invoice-ops/freee-token.json
```

CLI は token を stdout に表示せず、保存ファイルを mode `600` にします。repo 配下への token 保存は拒否します。

### 4. Confirm company and invoice format

初回 project では、過去請求書・テンプレートを read-only で取得して、payload schema と請求書フォーマットを確認します。

```bash
PYTHONPATH=src python3 -m invoice_ops.cli freee save-reference \
  --token-file ~/.config/invoice-ops/freee-token.json \
  --output-dir data/freee_reference
```

`data/freee_reference/` は gitignored です。過去請求書には取引先名、金額、請求 ID などが含まれるため commit しません。

確認後、`config/projects.json` の `projects.<project_key>.freee` に `partner_id`、件名、明細名、単価、税率などを設定します。過去請求書でフォーマット確認済みの project だけ `payload_verified: true` にしてください。

## Project config

`config/projects.json` はローカル専用の設定ファイルです。公開 repo には commit せず、`config/projects.example.json` をコピーして作成します。

```bash
cp config/projects.example.json config/projects.json
```

`config/projects.json` には Slack workspace/channel ID、freee 取引先 ID、請求単価、請求書フォーマットを入れます。token や Client Secret は入れません。

トップレベルの構成:

```json
{
  "defaults": {},
  "slack_workspaces": {},
  "projects": {}
}
```

`defaults`:

- `timezone`: 月次処理で使う timezone。通常は `Asia/Tokyo`
- `evidence_dir`: 証跡保存先。通常は `data/evidence`
- `freee_redirect_uri`: freee OAuth callback URL
- `freee_company_id`: freee 事業所 ID。公開 repo では `null` にし、実運用では `.env.local` の `FREEE_COMPANY_ID` で渡すのが安全

`slack_workspaces`:

- key: project から参照する任意名
- `team_domain`: `https://<team_domain>.slack.com` の `<team_domain>`
- `token_env`: Slack API token を使う fallback 用。Chrome Canary 方式だけなら実運用では未使用

`projects.<project_key>`:

- `display_name`: 証跡や memo に使う表示名
- `slack_workspace`: `slack_workspaces` の key
- `slack_source`: 月次自動化では `chrome_cdp` を推奨。Slack App token を使う場合だけ `slack_api`
- `slack_team_id`: Slack workspace ID。Chrome Canary で対象 workspace を開くために使う
- `slack_channel_id`: 対象 channel ID
- `slack_channel_name`: Slack 検索 query に使う channel 名
- `slack_search_query`: 月次検索 query template。`{month_start}` と `{month_end}` は自動置換される
- `report_keywords`: parser が勤務報告候補として扱うキーワード
- `hour_pattern`: 稼働時間を抽出する正規表現。`(?P<hours>...)` group が必須
- `hour_divisor`: Slack 上の値が分単位の場合に使う除数。例: `480` 分を `8` 時間にするなら `60`
- `date_pattern`: 本文内の日付抽出用の正規表現。なければ Slack timestamp を使う

`projects.<project_key>.freee`:

- `partner_id`: freee 取引先 ID。公開 repo には実値を置かない
- `invoice_template_id`: 必要な場合だけ指定
- `payload_verified`: 過去請求書でフォーマット確認済みなら `true`。`true` でない project は自動ドラフト作成を止める
- `line_item_mode`: `summary` なら月次1行、`daily` なら稼働日ごとの明細行
- `subject`: 請求書件名
- `line_item_name`: `summary` の明細名、または fallback 明細名
- `unit`: 通常は `時間`
- `unit_price`: 時間単価
- `tax_rate`: 消費税率。例: `0.1`
- `payment_due_days`: 請求日からの入金期日
- `payment_due_day`: 対象月の翌月固定日。例: 翌月25日なら `25`
- `payment_date`: 特定日を明示する場合だけ指定
- `remarks`: 備考。`{service_year}`、`{service_month}`、`{service_month_padded}` を使える

`projects.<project_key>.automation`:

- `min_entries`: 月次処理で最低限期待する勤務報告件数。下回ると作成を止める
- `min_hours`: 最低稼働時間。下回ると作成を止める

実クライアント名、Slack team/channel ID、freee partner ID は secret ではありませんが、業務上の個別情報です。public repo では `config/projects.json`、`data/evidence/`、`tmp/` を commit しないでください。

## Commands
```bash
PYTHONPATH=src python3 -m invoice_ops.cli freee oauth-login \
  --output ~/.config/invoice-ops/freee-token.json
PYTHONPATH=src python3 -m invoice_ops.cli freee save-reference \
  --token-file ~/.config/invoice-ops/freee-token.json
PYTHONPATH=src python3 -m invoice_ops.cli slack export --project example --month 2026-05
PYTHONPATH=src python3 -m invoice_ops.cli worklog summarize --project example --month 2026-05
PYTHONPATH=src python3 -m invoice_ops.cli freee build-draft --project example --month 2026-05
```

`oauth-login --output` と `exchange-code --output` は repo 配下への保存を拒否し、保存ファイルを mode `600` にします。

freee write は承認後のみです。

```bash
INVOICE_OPS_ALLOW_FREEE_WRITE=1 \
PYTHONPATH=src python3 -m invoice_ops.cli freee create-draft --project example --month 2026-05 --execute
```

月次コマンド経由のドラフト作成では、`monthly run --create-draft` と `INVOICE_OPS_ALLOW_FREEE_WRITE=1` の両方が必要です。

## Monthly launchd job

毎月2日 09:00 に前月分を処理する launchd job を使います。

```bash
sed "s#/Users/YOUR_USER#$HOME#g" docs/dev.codex.invoice-ops-monthly.plist > ~/Library/LaunchAgents/dev.codex.invoice-ops-monthly.plist
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/dev.codex.invoice-ops-monthly.plist
launchctl print "gui/$(id -u)/dev.codex.invoice-ops-monthly"
```

job は [tools/run-monthly-launchd.sh](tools/run-monthly-launchd.sh) を実行します。作成後または失敗時は macOS notification で通知されます。

公開版のデフォルトは dry-run です。前月分の freee ドラフト作成まで自動実行したい場合は `.env.local` に次を設定します。

```bash
INVOICE_OPS_CREATE_DRAFT=1
INVOICE_OPS_REFRESH_FREEE_TOKEN=1
INVOICE_OPS_ALLOW_FREEE_WRITE=1
```

必要な secret は repo に commit しません。ローカルでは `.env.local` または外部 secret store から読み込みます。

```bash
FREEE_CLIENT_ID=
FREEE_CLIENT_SECRET=
FREEE_COMPANY_ID=
```

freee token は repo 外に保存します。

```bash
PYTHONPATH=src python3 -m invoice_ops.cli freee oauth-login \
  --output ~/.config/invoice-ops/freee-token.json
```

Slack は Chrome Canary のログイン済みセッションを使います。`tools/run-monthly-launchd.sh` は `open-chrome-mcp` があればそれを使い、なければ `Google Chrome Canary` を `--remote-debugging-port=9223` 付きで起動します。`tools/slack-browser-export.mjs` はブラウザ内の Slack 認証状態を一時的に使って read-only 検索します。Slack token はファイル保存しません。

自動ドラフト作成対象は、project config で `slack_source=chrome_cdp`、`freee.payload_verified=true`、`freee.partner_id` が設定されている project だけです。未確認 project は失敗として止まり、通知されます。

## Chrome MCP fallback
Slack App token が使いづらい外部 workspace では、Canary の snapshot を証跡化します。

本線は DOM 抽出です。Canary 上の対象 Slack スレッドで [tools/extract-slack-dom.js](tools/extract-slack-dom.js) を `evaluate_script` し、返却JSONを `tmp/*.dom.json` に保存して取り込みます。

```bash
PYTHONPATH=src python3 -m invoice_ops.cli chrome import-dom \
  --project example \
  --month 2026-04 \
  --input tmp/example-thread.dom.json

PYTHONPATH=src python3 -m invoice_ops.cli chrome import-snapshot \
  --project example \
  --month 2026-04 \
  --snapshot tmp/example-thread.snapshot.txt

PYTHONPATH=src python3 -m invoice_ops.cli --config config/projects.json \
  worklog summarize --project example --month 2026-04
```

この方式は可視UIベースなので、月全体は Slack 検索またはスレッドごとの DOM capture を複数取得してカバーします。snapshot importer は DOM 抽出が壊れた場合の fallback です。

## License

MIT. See [LICENSE](LICENSE).
