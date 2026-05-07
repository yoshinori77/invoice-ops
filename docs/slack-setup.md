# Slack Setup

## Recommended Connection
月次自動化の既定は Chrome Canary のログイン済み Slack セッションを使う `chrome_cdp` です。

理由:
- 外部 workspace に guest として参加している場合でも使いやすい
- Slack App install や owner/admin 承認に依存しにくい
- Slack token をファイル保存しない

Fallback として Slack App token を使う `slack_api` も残しています。client 側で App install が許可され、長期運用で UI 依存を減らしたい場合だけ使います。

## Chrome Canary / CDP
`Google Chrome Canary` を専用 profile と remote debugging port 付きで起動し、Slack にログインしておきます。

`tools/run-monthly-launchd.sh` は次の順で Chrome を用意します。

1. `open-chrome-mcp` があれば使う。
2. なければ `/Applications/Google Chrome Canary.app` を `--remote-debugging-port=9223` と専用 profile で起動する。

月次実行時は `tools/slack-browser-export.mjs` が Chrome DevTools Protocol 経由で対象 Slack workspace を開き、Slack web client の認証状態を一時的に使って read-only search API を呼びます。

token/cookie は:
- ファイル保存しない
- stdout に出さない
- 証跡 JSON/CSV に含めない

## Project Config
`config/projects.json` で `slack_source` を `chrome_cdp` にします。

```json
{
  "slack_workspaces": {
    "client_a": {
      "token_env": "SLACK_TOKEN_CLIENT_A",
      "team_domain": "client-a"
    }
  },
  "projects": {
    "client_a_data": {
      "display_name": "Client A Data Platform",
      "slack_workspace": "client_a",
      "slack_source": "chrome_cdp",
      "slack_team_id": "T0123456789",
      "slack_channel_id": "C0123456789",
      "slack_channel_name": "times-example",
      "slack_search_query": "in:#{channel_name} \"稼働時間\" after:{month_start} before:{month_end}",
      "report_keywords": ["勤務報告", "稼働"],
      "hour_pattern": "(?P<hours>[0-9]+(?:\\.[0-9]+)?)\\s*(?:h|時間)",
      "date_pattern": "(?P<date>20[0-9]{2}[-/][0-9]{1,2}[-/][0-9]{1,2})"
    }
  }
}
```

`slack_search_query` では次の placeholder を使えます。

- `{channel_name}`
- `{channel_id}`
- `{month_start}`
- `{month_end}`
- `{keyword}`

## Slack API Fallback
Slack App token を使う場合は `slack_source` を `slack_api` にします。

必要 scope の目安:
- `channels:history`: public channel を読む
- `groups:history`: private channel を読む場合だけ
- `channels:read`: channel metadata が必要な場合
- `groups:read`: private channel metadata が必要な場合

`chat:write` は不要です。token は repo に保存せず、環境変数で渡します。

## Evidence
取得した Slack message は `data/evidence/<project>/<YYYY-MM>/raw_slack_messages.jsonl` に保存します。

必ず残すもの:
- `channel_id`
- `ts`
- `user`
- `text`
- `permalink`
- `text_sha256`

## Stop Lines
- Slack token の発行/更新は人間が行う。
- Slack への投稿、編集、リアクションは実行しない。
- 90日超や複数 workspace 横断の大量取得は事前確認する。
