/**
 * プラットフォーム × プラン × 視聴デバイスごとの画質・音響対応マトリクス
 *
 * 将来的に Netflix / Disney+ / U-NEXT / Apple TV+ を追加する場合も、
 * このファイルにプラットフォーム定義を追加するだけで自動グレーアウトとフィルタが連動します。
 */
window.AV_CAPABILITIES = {
  platforms: {
    prime_video: {
      id: "prime_video",
      name: "Amazon Prime Video",
      shortName: "Prime Video",
      available: true,
      plans: {
        ad_free: {
          id: "ad_free",
          label: "広告なしオプション加入（フルスペック）",
          video: ["UHD", "HDR", "Dolby Vision"],
          audio: ["Dolby Atmos", "5.1ch"],
          note: "配信作品が対応していれば最高画質・最高音質（UHD / Dolby Vision / Dolby Atmos）で再生可能です。",
        },
        standard_ads: {
          id: "standard_ads",
          label: "通常プライム会員（広告あり）",
          video: ["UHD", "HDR"],
          audio: ["5.1ch"],
          note: "通常プラン（広告あり）では Dolby Vision・Dolby Atmos は非対応となり、HDR・5.1chまでとなります。",
        },
      },
      devices: {
        all: {
          id: "all",
          label: "指定なし（全仕様）",
          video: ["UHD", "HDR", "Dolby Vision"],
          audio: ["Dolby Atmos", "5.1ch"],
          summary: "作品本来の対応仕様をすべて選択できます。",
          needsUpgrade: false,
        },
        fire_tv_4k: {
          id: "fire_tv_4k",
          label: "Fire TV Stick 4K Max / Cube",
          video: ["UHD", "HDR", "Dolby Vision"],
          audio: ["Dolby Atmos", "5.1ch"],
          summary: "Prime Videoの4K UHD・Dolby Vision・Dolby Atmosすべてにフル対応しています（要対応テレビ・音響機器）。",
          needsUpgrade: false,
        },
        apple_tv_4k: {
          id: "apple_tv_4k",
          label: "Apple TV 4K",
          video: ["UHD", "HDR", "Dolby Vision"],
          audio: ["Dolby Atmos", "5.1ch"],
          summary: "Prime Videoの4K UHD・Dolby Vision・Dolby Atmosすべてにフル対応しています。",
          needsUpgrade: false,
        },
        smart_tv_4k: {
          id: "smart_tv_4k",
          label: "4KスマートTV（内蔵アプリ）",
          video: ["UHD", "HDR", "Dolby Vision"],
          audio: ["Dolby Atmos", "5.1ch"],
          summary: "4K UHD・HDR・Dolby Vision・Dolby Atmos対応（※テレビ本体の仕様やeARC接続機器に依存します）。",
          needsUpgrade: false,
        },
        xbox_series: {
          id: "xbox_series",
          label: "Xbox Series X|S",
          video: ["UHD", "HDR", "Dolby Vision"],
          audio: ["Dolby Atmos", "5.1ch"],
          summary: "UHD・HDR・Dolby Vision・Dolby Atmos（Dolby Accessアプリ設定時）に対応しています。",
          needsUpgrade: false,
        },
        ps5: {
          id: "ps5",
          label: "PlayStation 5 (PS5)",
          video: ["UHD", "HDR"],
          audio: ["5.1ch"],
          summary: "PS5版Prime Videoアプリは4K UHD・HDR10・5.1chまで。Dolby VisionおよびDolby Atmosは非対応です。",
          needsUpgrade: true,
        },
        android: {
          id: "android",
          label: "Android スマホ・タブレット",
          video: ["UHD", "HDR"],
          audio: ["Dolby Atmos", "5.1ch"],
          summary: "Android版Prime Videoは最大UHD・HDR・5.1ch・Dolby Atmos対応（Dolby Visionは非対応・端末依存あり）。",
          needsUpgrade: false,
        },
        ios: {
          id: "ios",
          label: "iOS（iPhone / iPad）",
          video: [],
          audio: [],
          summary: "iOS版Prime Videoアプリは公式仕様上「HD画質・ステレオ音声」までの対応です（4K UHD / Dolby Vision / Dolby Atmos / 5.1chは非対応）。",
          needsUpgrade: true,
        },
        pc_browser: {
          id: "pc_browser",
          label: "PCブラウザ・Windowsアプリ",
          video: [],
          audio: [],
          summary: "PCブラウザおよびWindows版Prime Videoアプリは「HD画質・ステレオ音声」までに制限されます。",
          needsUpgrade: true,
        },
        meta_quest: {
          id: "meta_quest",
          label: "Meta Quest",
          video: [],
          audio: ["5.1ch"],
          summary: "Meta Quest版Prime Videoは「HD画質・最大5.1ch」までの対応です（UHD / Dolby Vision / Dolby Atmosは非対応）。",
          needsUpgrade: true,
        },
      },
    },
    // 将来拡張用の枠（UI上では「準備中」として表示し、将来の多サービス統合に対応）
    netflix: {
      id: "netflix",
      name: "Netflix（準備中）",
      shortName: "Netflix",
      available: false,
      plans: {},
      devices: {},
    },
    disney_plus: {
      id: "disney_plus",
      name: "Disney+（準備中）",
      shortName: "Disney+",
      available: false,
      plans: {},
      devices: {},
    },
    unext: {
      id: "unext",
      name: "U-NEXT（準備中）",
      shortName: "U-NEXT",
      available: false,
      plans: {},
      devices: {},
    },
  },
};
