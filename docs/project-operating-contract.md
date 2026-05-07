# Project Operating Contract

## Purpose
Slack 勤務報告を元に、プロジェクトごとの稼働集計、証跡保存、freee 請求書ドラフト作成を半自動化する。

## Source Of Truth
- 請求書: freee
- 稼働証跡: Slack permalink と `data/evidence/<project>/<YYYY-MM>/`
- プロジェクト設定: `config/projects.json`
- secret: repo 外の `.env.local` または macOS Keychain

## Environments
- local: 開発、dry-run、証跡生成
- freee sandbox/test: 任意。使う場合のみ手動で接続
- freee production account: ドラフト作成のみ。送付/確定は人間が freee 画面で行う

## Default Autonomy
L3。ローカル実装、ローカル検証、dry-run 生成まで自律実行可。

## Protected Operations
以下は明示承認必須。

- freee API write: 請求書ドラフト作成のみ
- freee credential operation: Client Secret 再生成、OAuth 認可、token refresh
- Slack write: 投稿、編集、リアクション
- 大量データ取得: 90日超、複数 workspace 横断、月次以外の広範囲取得

## Execution Route
- Slack は Chrome Canary のログイン済みセッション、または fallback の read-only token で取得する。
- freee は OAuth Authorization Code Flow を使う。
- freee write は CLI の明示フラグと `INVOICE_OPS_ALLOW_FREEE_WRITE=1` の両方がある時だけ実行可能。
  - direct: `freee create-draft --execute`
  - monthly: `monthly run --create-draft`
- 送付、確定、既存請求書更新、削除は CLI では実装しない。

## Evidence
各月の証跡は以下へ保存する。

```text
data/evidence/<project>/<YYYY-MM>/
  raw_slack_messages.jsonl
  normalized_worklog.csv
  monthly_summary.json
  freee_draft_payload.json
  freee_response.json
  audit_manifest.json
```

## Rollback
- freee ドラフト作成後に誤りがあった場合は、freee 画面で人間が確認し、削除または修正する。
- CLI は既存請求書の自動更新/削除を行わない。
