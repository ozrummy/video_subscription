# Prime Video 音質・画質カタログ（日本版）

日本の Amazon Prime Video 配信作品について、**Dolby Atmos / 5.1ch / Dolby Vision / HDR / UHD (4K)** や **Prime見放題・レンタル・購入・追加チャンネル**、**シーズン別の仕様差**を横断検索できる静的Webサイト＋データ収集パイプラインです。

---

## 構成

```text
prime-atmos-catalog/
├── site/                         # そのまま公開できる静的サイト（ビルド不要）
│   ├── index.html                # メイン検索・絞り込みUI＋作品詳細モーダル
│   ├── guide.html                # Dolby Atmos再生ガイド（SEO・審査向け解説記事）
│   ├── privacy.html              # プライバシーポリシー・PR表記・免責事項
│   ├── css/style.css             # レスポンシブ対応ダークシネマUI
│   ├── js/config.js              # AmazonアソシエイトID・PR枠・AdSense設定
│   ├── js/app.js                 # クライアント側検索・絞り込み・マイリスト保存
│   └── data/catalog.json         # パイプラインが生成するカタログJSON
├── scripts/                      # Pythonデータ収集＆JSON生成パイプライン
│   ├── db.py                     # SQLiteキャッシュ層
│   ├── fetch_tmdb.py             # TMDB APIから日本Prime Video候補作品を取得
│   ├── fetch_amazon_specs.py     # amazon.co.jp詳細ページから画質・音響バッジ収集
│   ├── import_csv.py             # CSVからの一括登録（TMDBなしの独自運用にも利用可能）
│   ├── build_catalog.py          # SQLite -> site/data/catalog.json (+ sitemap.xml)
│   ├── sample_seed.csv           # 初期動作確認用の25作品（36版/シーズン）シード
│   └── test_pipeline.py          # パーサー・集計ロジックの自動テスト
└── .github/workflows/
    └── deploy-pages.yml          # GitHub Pages自動デプロイ設定
```

---

## 1. ローカルでの動作確認

`site/` は静的ファイルのみで構成されているため、ローカルサーバーを1行で起動して確認できます。

```bash
python3 -m http.server 8080 --directory site
```

---

## 2. データ収集パイプラインの使い方

### 準備

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r scripts/requirements.txt
cp .env.example .env
```

### パターンA：TMDB非依存・商用安全モード（収益化サイトにおすすめ）

TMDB無料APIは非商用限定のため、広告収益化サイトでは **Amazon詳細ページからの直接収集** または **CSV運用** が安全です。

```bash
# 1) 気になる作品のASIN / Amazon URLから直接収集（タイトル・公開年・ジャンル・画質/音響・他シーズンまで自動取得）
python3 scripts/fetch_amazon_specs.py --asin B0CL428K5H --discover-seasons

# 2) ASIN/URL一覧ファイルからまとめて収集（例：30件ずつ安全に実行）
python3 scripts/fetch_amazon_specs.py --asin-file my_asins.txt --discover-seasons --limit 30

# 3) DB内の古い情報を週次更新（7日以上経過したもののみ）
python3 scripts/fetch_amazon_specs.py --from-db --limit 30 --stale-days 7 --discover-seasons

# 4) 静的JSONとサイトマップを生成
python3 scripts/build_catalog.py --base-url https://your-domain.example
```

> **重要（ボット判定・アクセス間隔について）**
> - GitHub ActionsなどのデータセンターIPからAmazonへ大量アクセスすると高確率でボット確認（CAPTCHA）になります。**自宅PCのローカル環境から `--limit 20〜50` 程度で分割実行**し、`site/data/catalog.json` だけコミット＆プッシュするのが最も安定します。
> - `fetch_amazon_specs.py` はCAPTCHA等を検知すると進捗を保存して安全に停止します（回避処理は行いません）。
> - JS描画が必要なページには Playwright モード（`pip install playwright && playwright install chromium` のうえ `--playwright`）も利用可能です。

### パターンB：CSV手動管理 / TMDB併用（非商用・ライセンス契約時）

```bash
# CSVからの一括登録
python3 scripts/import_csv.py scripts/sample_seed.csv
python3 scripts/build_catalog.py --base-url https://your-domain.example
```

TMDB APIを併用する場合（非商用、またはTMDB商用ライセンス契約済みの場合）は `.env` に `TMDB_ACCESS_TOKEN` を設定し `python3 scripts/fetch_tmdb.py` を実行したうえで、`site/js/config.js` の `showTmdbAttribution` を `true` にしてください。

---

## 3. 公開＆収益化ステップ（Cloudflare Pages推奨）

### Step 1：設定ファイルの書き換え（`site/js/config.js`）
- `siteName` / `siteUrl` / `operatorName` / `contactLabel` / `contactUrl` をご自身の情報へ変更します（全5ページへ自動反映されます）。
- `site/robots.txt` の `Sitemap:` URLをご自身のドメインへ変更します。

### Step 2：Cloudflare Pages で無料公開（商用・広告OK）
1. このプロジェクトを GitHub リポジトリへプッシュします。
2. [Cloudflare Pages](https://pages.cloudflare.com/) で「Gitに接続」→ リポジトリを選択し、以下を設定してデプロイします：
   - **ビルドコマンド**：空欄
   - **ビルド出力ディレクトリ**：`site`
3. 取得した独自ドメイン（年額1,500円前後〜、Cloudflare Registrar / お名前.com等）を Cloudflare Pages の「カスタムドメイン」に紐づけます。
   - ※ GitHub Pages を使う場合は `.github/workflows/deploy-pages.yml` がそのまま動作しますが、商用・広告サイト運用では無料枠で商用明示許可の Cloudflare Pages を推奨します。

### Step 3：収益化プログラムの有効化（すべて `site/js/config.js` で管理）
1. **Amazonアソシエイト（最優先・成約しやすい）**
   - 登録後、トラッキングID（例：`myid-22`）を `amazonAssociateTag` に入力します。
   - 全作品の「視聴」「Amazonで視聴する」リンク、PRカード、および [devices.html](site/devices.html) のおすすめ機器（Fire TV Stick 4K Max / Apple TV 4K / サウンドバー等）へ自動でタグが付与されます。
2. **ASPアフィリエイト（A8.net / もしもアフィリエイト等）**
   - `prCards` 配列に U-NEXT / Disney+ / オーディオ機器等のアフィリエイトリンクを追加できます。
3. **Google AdSense（独自ドメイン取得後）**
   - 公開後、まずは `guide.html` / `devices.html` のような実体験・解説記事を充実させて審査申請します。
   - 通過後、`site/ads.txt` にパブリッシャーIDを記載し、`site/js/config.js` の `adsense.enabled = true`・`clientId`・`topSlotId` / `bottomSlotId` を設定してください。

### 公開前チェックリスト
- [ ] `site/js/config.js` の運営者名・連絡先・ドメインを更新済み
- [ ] `site/robots.txt` と `sitemap.xml` のURLを独自ドメインに更新済み
- [ ] 商用利用時は `showTmdbAttribution: false`（TMDB非依存データ）になっている
- [ ] Amazonアソシエイト表記・PR表記（景品表示法対応）が維持されている

---

## 4. テスト実行

```bash
python3 scripts/test_pipeline.py -v
```
