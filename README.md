# aws-digest

AWS公式RSS（What's New / Security / Architecture / Management & Governance / ML）を
毎朝取得して、新着一覧ページを生成する仕組み。運用費0円。
まずはPrivateリポジトリで試し、中身を確認してからPublic化とGitHub Pages公開を判断する。

## 動かし方（ローカル）
```bash
python3 fetch.py        # site/index.html が生成される
open site/index.html    # ブラウザで確認（Windowsは start）
```

## GitHubでの進め方
1. GitHubに新しいリポジトリ `aws-digest` を作る（まずはPrivate）
2. このフォルダの中身をpushする
3. Actionsタブから daily-digest を手動実行して確認する
4. 生成された `aws-digest-site` Artifactをダウンロードし、`index.html` を確認する
5. 以後、毎朝7:30ごろに自動生成される
6. Public化を決めたら、リポジトリをPublicに変更し、Settings → Pages → Source を「GitHub Actions」にして、ワークフローをPages用デプロイへ切り替える

## 育て方のアイデア（勉強ロードマップ）
- [ ] feeds.json に情報源を追加する（JAWS-UG、DevelopersIOなど）
- [ ] KEYWORDS を自分の観点に合わせて調整する
- [ ] 前日との差分だけ表示する（items.json を前回分と比較）
- [ ] ローカルLLM（Ollama）で要約を付ける
- [ ] 要約が元記事と矛盾していないか検証するチェックを入れる
- [ ] Astro/Hugoなど静的サイト生成に移行して見た目を整える
