# Invoice Ops Validation

## Change Lanes
- Slack read adapter
- worklog parser and monthly aggregation
- freee OAuth/API adapter
- evidence writer
- CLI guardrails
- docs/config

## Mandatory Checks
```bash
python3 -m compileall src tests
PYTHONPATH=src python3 -m unittest discover -s tests
PYTHONPATH=src python3 -m invoice_ops.cli --help
```

## Manual Checks
- freee write 前に `freee_draft_payload.json` を確認する。
- 初回 project は `data/freee_reference/` の過去請求書・テンプレートで payload schema を確認する。
- Slack 証跡には permalink、channel_id、ts、text hash が含まれることを確認する。
- secret が `git diff`、stdout、証跡ファイルに出ていないことを確認する。

## Done Criteria
- dry-run で Slack 取得、正規化、月次集計、freee payload 生成ができる。
- freee write は明示フラグと環境変数 guard がない限り実行されない。
  - direct: `freee create-draft --execute`
  - monthly: `monthly run --create-draft`
- 送付/確定/削除/既存請求書更新の自動実行経路がない。

## Stop Lines
- OAuth 認可、token refresh、freee write はユーザー承認が必要。
- 請求書 payload schema が過去請求書から確認できていない場合、freee write は行わない。
