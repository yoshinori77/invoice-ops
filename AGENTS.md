## 全般
日本語で回答してください。

## Project Scope
この repo は、Slack の勤務報告を証跡として保存し、freee 請求書ドラフト作成に必要な月次データを作るローカル運用ツールです。

請求書の正本は freee、稼働証跡の正本は `data/evidence/` 配下の JSON/CSV と Slack permalink です。

## Autonomy
- 既定は L3 です。
- 実装、ローカル検証、dry-run payload 作成までは進めてよいです。
- freee へのドラフト作成は `--execute` と明示承認がある場合のみ実行します。

## Stop Lines
次はユーザーの明示承認なしに実行しないでください。

- freee の送付、確定、削除、既存請求書更新
- freee の Client Secret 再生成、OAuth 認可、token 更新
- Slack への投稿、リアクション、編集
- credential の表示、チャット転記、repo 内保存
- 高コストまたは大量履歴の Slack 取得

## Secrets
- `Client Secret`、refresh token、Slack token は repo 内へ保存しないでください。
- `.env.local` は git 管理外です。
- コマンド出力に secret を表示しないでください。
- 証跡ファイルには OAuth token や API secret を含めないでください。

## Validation
- 変更時は `docs/project-validation/invoice-ops.md` に従って検証します。
- 外部 API 書き込みは dry-run を先に保存して、人間承認後に実行します。
