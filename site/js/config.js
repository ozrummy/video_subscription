/**
 * ============================================================================
 * サイト公開・収益化の一元設定ファイル（公開前にここだけ編集すれば全ページ反映）
 * ============================================================================
 *
 * 【収益化スタート手順】
 * 1. siteUrl / operatorName / contactLabel / contactUrl をご自身の情報に変更
 * 2. Amazonアソシエイト審査通過後、amazonAssociateTag に "yourid-22" を設定
 *    → 全作品の「視聴」リンク＆おすすめ機器リンクに自動で ?tag=yourid-22 が付与されます
 * 3. Google AdSense審査通過後、adsense.enabled = true と clientId / slotId を設定し、
 *    site/ads.txt にご自身のパブリッシャーIDを記載
 * 4. ASPアフィリエイト（U-NEXT / Disney+ 等）を使う場合は prCards のコメントを外してURLを設定
 *
 * 【商用利用とTMDB規約について】
 * 広告収益化する場合は TMDB 無料APIを使わず、Amazon詳細ページ収集（fetch_amazon_specs.py）
 * または CSV運用（import_csv.py）で運用し、showTmdbAttribution は false のままにしてください。
 */
window.SITE_CONFIG = {
  siteName: "Prime Video 音質・画質カタログ",
  siteUrl: "https://video-subscription.pages.dev",
  operatorName: "Prime AV Lab（運営者名を記載）",
  contactLabel: "お問い合わせフォーム / メールアドレスを設定",
  contactUrl: "mailto:contact@example.com",

  // Amazonアソシエイト トラッキングID（例: "primeavlab-22"）
  amazonAssociateTag: "",

  pageSize: 40,

  // TMDB APIを使わない商用構成では false（デフォルト）
  showTmdbAttribution: false,

  // Google AdSense 設定（審査通過後に enabled: true に変更）
  adsense: {
    enabled: false,
    clientId: "", // 例: "ca-pub-1234567890123456"
    topSlotId: "", // 例: "1111111111"
    bottomSlotId: "", // 例: "2222222222"
  },

  // 一覧テーブル内に挿入するPR枠（ASPアフィリエイトやPrime体験リンク等）
  prCards: [
    {
      afterIndex: 6,
      label: "PR",
      title: "Amazon Prime 30日間無料体験＋広告なしオプションでDolby Atmos視聴",
      description:
        "Dolby Vision・Dolby Atmos作品をフルスペックで楽しむための公式プラン確認はこちら",
      ctaText: "Prime Videoを確認",
      url: "https://www.amazon.co.jp/gp/video/storefront/",
      appendAmazonTag: true,
    },
  ],

  // おすすめ視聴機器（devices.html・index.htmlに表示。amazonAssociateTagが自動付与されます）
  recommendedGear: [
    {
      category: "ストリーミング端末（定番）",
      name: "Amazon Fire TV Stick 4K Max",
      specs: "4K UHD / Dolby Vision / HDR10+ / Dolby Atmos / Wi-Fi 6E",
      summary:
        "Prime VideoのDolby Atmos・Dolby Vision再生で最もコストパフォーマンスが高く、動作も軽快な定番ストリーミング端末。",
      url: "https://www.amazon.co.jp/s?k=Fire+TV+Stick+4K+Max",
      ctaText: "Amazonで価格を見る",
    },
    {
      category: "ストリーミング端末（上位機）",
      name: "Apple TV 4K（Wi-Fi + Ethernet）",
      specs: "4K UHD / Dolby Vision / HDR10+ / Dolby Atmos / 有線LAN",
      summary:
        "Prime Video以外のNetflix・Apple TV+・Disney+もまとめて高画質・高音質で再生したいホームシアター派の最有力機。",
      url: "https://www.amazon.co.jp/s?k=Apple+TV+4K",
      ctaText: "Amazonで価格を見る",
    },
    {
      category: "サウンドバー（Atmos入門〜中級）",
      name: "Dolby Atmos対応サウンドバー（eARC対応）",
      specs: "HDMI eARC / Dolby Atmos / 上向きイネーブルドスピーカー",
      summary:
        "テレビのHDMI eARC端子にケーブル1本で接続するだけで、頭上からの立体音響を手軽に体感できます。",
      url: "https://www.amazon.co.jp/s?k=Dolby+Atmos+%E3%82%B5%E3%82%A6%E3%83%B3%E3%83%89%E3%83%90%E3%83%BC+eARC",
      ctaText: "Amazonで人気モデルを見る",
    },
    {
      category: "接続アクセサリー",
      name: "ウルトラハイスピード HDMI 2.1 認証ケーブル",
      specs: "48Gbps / 4K120Hz / Dolby Vision / eARC対応",
      summary:
        "古いHDMIケーブルが原因でDolby VisionやeARCのAtmos出力が不安定になるケースを防ぐ認証ケーブル。",
      url: "https://www.amazon.co.jp/s?k=%E3%82%A6%E3%83%AB%E3%83%88%E3%83%A9%E3%83%8F%E3%82%A4%E3%82%B9%E3%83%94%E3%83%BC%E3%83%89+HDMI+2.1+%E8%AA%8D%E8%A8%BC",
      ctaText: "Amazonで探す",
    },
  ],
};
