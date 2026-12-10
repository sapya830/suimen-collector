# 外部データ・ライブラリのライセンス記録（2026-12-10）

| 名前 | 使い方 | ライセンス | requirements |
|---|---|---|---|
| Boatrace Open API（github.com/BoatraceOpenAPI/api, api-archive） | 日付ごとの静的JSONを urllib で取得（`fetch_openapi.py`） | ソースコードは MIT。配信データは公式サイトの公開情報が元で MIT の対象外、権利は元データの権利者（README に明記） | 追加なし（標準ライブラリのみ） |
| pyjpboatrace 0.5.0（hmasdev） | 比較のため WSL の別 venv（~/evalvenv）で1レースだけ試験。本番 .venv には入れていない | MIT | 追加なし |
| metaboatrace.scrapers 3.7.0 | 同上 | PyPI 上のライセンス表記なし（要確認） | 追加なし |

- 自動投票の機能（pyjpboatrace の bet 系）は使っていない。
- 採用する場合も、取り込みは標準ライブラリで足りるため requirements の変更は不要。
