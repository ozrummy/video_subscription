/* Prime Video Japan Audio/Video Spec Catalog — Interactive Client App */
(function () {
  "use strict";

  const CONFIG = window.SITE_CONFIG || {
    amazonAssociateTag: "",
    pageSize: 40,
    showTmdbAttribution: true,
    adsense: { enabled: false },
    prCards: [],
  };

  const WATCHLIST_KEY = "prime_atmos_watchlist_v1";

  const TIER_LABELS = {
    prime: { text: "Prime見放題", cls: "badge--prime" },
    paid: { text: "有料のみ", cls: "badge--paid" },
    partial: { text: "一部無料", cls: "badge--partial" },
    unknown: { text: "区分未判定", cls: "badge--neutral" },
  };

  const METHOD_LABELS = {
    prime: "Prime見放題",
    rent: "レンタル",
    buy: "購入",
    channel: "追加チャンネル",
  };

  // Curated genre color pairs for typographic slate art (when no backdrop image URL is set)
  const SLATE_PALETTES = {
    アクション: ["#1c2d42", "#0d1724"],
    サイエンスフィクション: ["#142c3c", "#0a1622"],
    ファンタジー: ["#232b3d", "#101622"],
    ホラー: ["#2e1c24", "#120c11"],
    アニメーション: ["#1b2f38", "#0c1820"],
    ドキュメンタリー: ["#1b2f28", "#0b1714"],
    コメディ: ["#2c2a1e", "#14140e"],
    ドラマ: ["#1d2735", "#0d131c"],
  };

  const state = {
    catalog: null,
    titles: [],
    query: "",
    mediaType: "all",
    genre: "all",
    year: "all",
    sort: "title",
    viewingTier: "all",
    methods: new Set(),
    videoFormats: new Set(),
    audioFormats: new Set(),
    accessibility: new Set(),
    watchlistOnly: false,
    watchlist: loadWatchlist(),
    visibleCount: CONFIG.pageSize || 40,
  };

  const els = {
    updatedAt: document.getElementById("catalog-updated-at"),
    statsGrid: document.getElementById("stats-grid"),
    searchInput: document.getElementById("search-input"),
    mediaSelect: document.getElementById("filter-media"),
    genreSelect: document.getElementById("filter-genre"),
    yearSelect: document.getElementById("filter-year"),
    sortSelect: document.getElementById("filter-sort"),
    watchlistToggle: document.getElementById("btn-watchlist-only"),
    clearBtn: document.getElementById("btn-clear-filters"),
    resultsCount: document.getElementById("results-count"),
    tbody: document.getElementById("catalog-tbody"),
    emptyState: document.getElementById("empty-state"),
    loadMoreWrap: document.getElementById("load-more-wrap"),
    loadMoreBtn: document.getElementById("btn-load-more"),
    modalBackdrop: document.getElementById("detail-modal"),
    modalBody: document.getElementById("modal-body"),
    modalClose: document.getElementById("modal-close"),
    tmdbNotice: document.getElementById("tmdb-notice"),
    topAdSlot: document.getElementById("ad-slot-top"),
    bottomAdSlot: document.getElementById("ad-slot-bottom"),
  };

  function loadWatchlist() {
    try {
      const raw = localStorage.getItem(WATCHLIST_KEY);
      const arr = raw ? JSON.parse(raw) : [];
      return new Set(Array.isArray(arr) ? arr : []);
    } catch {
      return new Set();
    }
  }

  function saveWatchlist() {
    try {
      localStorage.setItem(WATCHLIST_KEY, JSON.stringify([...state.watchlist]));
    } catch {
      // Ignore storage quota errors in private browsing
    }
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function buildAmazonUrl(rawUrl) {
    if (!rawUrl) return "#";
    const tag = (CONFIG.amazonAssociateTag || "").trim();
    if (!tag) return rawUrl;
    try {
      const u = new URL(rawUrl);
      u.searchParams.set("tag", tag);
      return u.toString();
    } catch {
      return rawUrl;
    }
  }

  function renderThumbnail(item, extraClass = "") {
    if (item.backdrop_url) {
      return `
        <div class="${extraClass || "thumb-box"}">
          <img src="${escapeHtml(item.backdrop_url)}" alt="${escapeHtml(item.title_ja)}" loading="lazy" decoding="async" />
        </div>
      `;
    }
    const primaryGenre = (item.genres && item.genres[0]) || "ドラマ";
    const palette = SLATE_PALETTES[primaryGenre] || SLATE_PALETTES["ドラマ"];
    const hasAtmos = (item.audio_formats || []).includes("Dolby Atmos");
    const hasDv = (item.video_formats || []).includes("Dolby Vision");
    const hasUhd = (item.video_formats || []).includes("UHD");
    const topBadge = hasAtmos
      ? `<span class="thumb-slate-tag thumb-slate-tag--atmos">ATMOS</span>`
      : hasUhd
      ? `<span class="thumb-slate-tag">UHD</span>`
      : `<span class="thumb-slate-tag">${item.media_type === "series" ? "SERIES" : "MOVIE"}</span>`;
    const rightBadge = hasDv
      ? `<span class="thumb-slate-tag">DV</span>`
      : item.release_year
      ? `<span class="thumb-slate-tag">${item.release_year}</span>`
      : "";

    return `
      <div class="${extraClass || "thumb-box"}">
        <div class="thumb-slate" style="--slate-a:${palette[0]}; --slate-b:${palette[1]};">
          <div class="thumb-slate-top">${topBadge}${rightBadge}</div>
          <div class="thumb-slate-title">${escapeHtml(item.title_ja)}</div>
        </div>
      </div>
    `;
  }

  function renderTierBadges(item) {
    const badges = [];
    const tierInfo = TIER_LABELS[item.viewing_tier] || TIER_LABELS.unknown;
    badges.push(`<span class="badge ${tierInfo.cls}">${tierInfo.text}</span>`);

    (item.access_methods || []).forEach((m) => {
      if (m === "prime" && item.viewing_tier === "prime") return;
      const label = METHOD_LABELS[m];
      if (label) {
        badges.push(`<span class="badge badge--neutral">${escapeHtml(label)}</span>`);
      }
    });

    (item.channels || []).forEach((ch) => {
      badges.push(`<span class="badge badge--neutral">${escapeHtml(ch)}</span>`);
    });

    return `<div class="badge-stack">${badges.join("")}</div>`;
  }

  function renderVideoBadges(formats) {
    if (!formats || formats.length === 0) return `<span class="dash-empty">—</span>`;
    return `<div class="badge-stack">${formats
      .map((f) => {
        const cls = f === "Dolby Vision" ? "badge--dv" : "badge--neutral";
        return `<span class="badge ${cls}">${escapeHtml(f)}</span>`;
      })
      .join("")}</div>`;
  }

  function renderAudioBadges(audioFormats, accessibility) {
    const all = [...(audioFormats || []), ...(accessibility || [])];
    if (all.length === 0) return `<span class="dash-empty">—</span>`;
    return `<div class="badge-stack">${all
      .map((a) => {
        const cls = a === "Dolby Atmos" ? "badge--atmos" : "badge--neutral";
        return `<span class="badge ${cls}">${escapeHtml(a)}</span>`;
      })
      .join("")}</div>`;
  }

  function populateDynamicSelects(titles) {
    // Genres with counts
    const genreCounts = new Map();
    const yearCounts = new Map();
    titles.forEach((t) => {
      (t.genres || []).forEach((g) => genreCounts.set(g, (genreCounts.get(g) || 0) + 1));
      if (t.release_year) {
        yearCounts.set(t.release_year, (yearCounts.get(t.release_year) || 0) + 1);
      }
    });

    const sortedGenres = [...genreCounts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "ja"));
    els.genreSelect.innerHTML =
      `<option value="all">すべてのジャンル</option>` +
      sortedGenres
        .map(([g, c]) => `<option value="${escapeHtml(g)}">${escapeHtml(g)}（${c}）</option>`)
        .join("");

    const sortedYears = [...yearCounts.entries()].sort((a, b) => b[0] - a[0]);
    els.yearSelect.innerHTML =
      `<option value="all">すべての公開年</option>` +
      sortedYears
        .map(([y, c]) => `<option value="${y}">${y}年（${c}）</option>`)
        .join("");
  }

  function renderStats(stats) {
    const cards = [
      { key: "all", label: "全作品", value: stats.total || 0 },
      { key: "prime", label: "Prime見放題", value: stats.prime_included || 0 },
      { key: "uhd", label: "UHD (4K)", value: stats.uhd || 0 },
      { key: "dv", label: "Dolby Vision", value: stats.dolby_vision || 0 },
      { key: "atmos", label: "Dolby Atmos", value: stats.dolby_atmos || 0 },
      { key: "51", label: "5.1ch", value: stats.surround_51 || 0 },
    ];
    els.statsGrid.innerHTML = cards
      .map(
        (c) => `
        <button type="button" class="stat-card" data-quick="${c.key}">
          <span class="stat-label">${c.label}</span>
          <span class="stat-value">${c.value.toLocaleString("ja-JP")}</span>
        </button>`
      )
      .join("");
  }

  function getFilteredTitles() {
    const q = state.query.trim().toLowerCase();

    const filtered = state.titles.filter((t) => {
      if (state.mediaType !== "all" && t.media_type !== state.mediaType) return false;
      if (state.genre !== "all" && !(t.genres || []).includes(state.genre)) return false;
      if (state.year !== "all" && String(t.release_year) !== state.year) return false;
      if (state.viewingTier !== "all" && t.viewing_tier !== state.viewingTier) return false;
      if (state.watchlistOnly && !state.watchlist.has(t.id)) return false;

      for (const m of state.methods) {
        if (!(t.access_methods || []).includes(m)) return false;
      }
      for (const v of state.videoFormats) {
        if (!(t.video_formats || []).includes(v)) return false;
      }
      for (const a of state.audioFormats) {
        if (!(t.audio_formats || []).includes(a)) return false;
      }
      for (const acc of state.accessibility) {
        if (!(t.accessibility || []).includes(acc)) return false;
      }

      if (q) {
        const haystack = [
          t.title_ja,
          t.title_en,
          ...(t.genres || []),
          ...(t.channels || []),
          t.primary_asin,
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });

    filtered.sort((a, b) => {
      if (state.sort === "year_desc") {
        return (b.release_year || 0) - (a.release_year || 0) || a.title_ja.localeCompare(b.title_ja, "ja");
      }
      if (state.sort === "year_asc") {
        return (a.release_year || 9999) - (b.release_year || 9999) || a.title_ja.localeCompare(b.title_ja, "ja");
      }
      if (state.sort === "rating_desc") {
        return (b.vote_average || 0) - (a.vote_average || 0) || a.title_ja.localeCompare(b.title_ja, "ja");
      }
      return a.title_ja.localeCompare(b.title_ja, "ja");
    });

    return filtered;
  }

  function renderTable() {
    const filtered = getFilteredTitles();
    const total = state.titles.length;
    const shown = filtered.slice(0, state.visibleCount);

    els.resultsCount.innerHTML =
      `表示 <strong>${shown.length.toLocaleString("ja-JP")}</strong> / ` +
      `絞り込み結果 <strong>${filtered.length.toLocaleString("ja-JP")}</strong> / ` +
      `全 ${total.toLocaleString("ja-JP")} 件`;

    if (shown.length === 0) {
      els.tbody.innerHTML = "";
      els.emptyState.hidden = false;
      els.loadMoreWrap.hidden = true;
      return;
    }

    els.emptyState.hidden = true;
    const prCards = Array.isArray(CONFIG.prCards) ? CONFIG.prCards : [];
    const rowsHtml = [];

    shown.forEach((item, index) => {
      const isSaved = state.watchlist.has(item.id);
      const mediaLabel = item.media_type === "series" ? "シリーズ" : "映画";
      const yearPart = item.release_year ? `${item.release_year}・${mediaLabel}` : mediaLabel;
      const seasonNote =
        item.editions && item.editions.length > 1 ? `・全${item.editions.length}版/シーズン` : "";
      const scoreHtml = item.vote_average
        ? `<span class="score-pill" title="評価スコア">★ ${Number(item.vote_average).toFixed(1)}</span>`
        : "";
      const watchUrl = buildAmazonUrl(item.amazon_url);

      rowsHtml.push(`
        <tr>
          <td>${renderThumbnail(item)}</td>
          <td>
            <h3 class="title-ja">${escapeHtml(item.title_ja)}</h3>
            ${item.title_en ? `<p class="title-en">${escapeHtml(item.title_en)}</p>` : ""}
            <div class="title-meta">
              <span>${escapeHtml(yearPart + seasonNote)}</span>
              ${scoreHtml}
            </div>
            ${
              item.genres && item.genres.length
                ? `<div class="title-genres">${escapeHtml(item.genres.join(" ／ "))}</div>`
                : ""
            }
          </td>
          <td data-label="視聴条件">${renderTierBadges(item)}</td>
          <td data-label="画質">${renderVideoBadges(item.video_formats)}</td>
          <td data-label="音響・字幕">${renderAudioBadges(item.audio_formats, item.accessibility)}</td>
          <td>
            <div class="action-col">
              <div class="action-top-row">
                <a class="btn btn--primary" href="${escapeHtml(watchUrl)}" target="_blank" rel="noopener noreferrer sponsored">視聴</a>
                <button type="button" class="btn btn--star" data-action="star" data-id="${escapeHtml(item.id)}" aria-pressed="${isSaved}" title="マイリストに保存">★</button>
              </div>
              <button type="button" class="btn btn--secondary" data-action="detail" data-id="${escapeHtml(item.id)}">詳細</button>
            </div>
          </td>
        </tr>
      `);

      // Optional inline PR banner row from config.js
      prCards
        .filter((card) => card.afterIndex === index + 1)
        .forEach((card) => {
          const prHref = card.appendAmazonTag ? buildAmazonUrl(card.url) : card.url;
          rowsHtml.push(`
            <tr class="pr-row">
              <td colspan="6">
                <div class="pr-banner">
                  <div>
                    <span class="pr-tag">${escapeHtml(card.label || "PR")}</span>
                    <strong>${escapeHtml(card.title)}</strong>
                    <span class="pr-banner-desc">${escapeHtml(card.description || "")}</span>
                  </div>
                  <a class="btn btn--secondary" href="${escapeHtml(prHref)}" target="_blank" rel="noopener noreferrer sponsored">${escapeHtml(card.ctaText || "詳細を見る")}</a>
                </div>
              </td>
            </tr>
          `);
        });
    });

    els.tbody.innerHTML = rowsHtml.join("");
    els.loadMoreWrap.hidden = shown.length >= filtered.length;
    syncActiveQuickStat();
  }

  function syncActiveQuickStat() {
    const cards = els.statsGrid.querySelectorAll(".stat-card");
    cards.forEach((card) => {
      const key = card.getAttribute("data-quick");
      let active = false;
      if (key === "all") {
        active =
          state.viewingTier === "all" &&
          state.videoFormats.size === 0 &&
          state.audioFormats.size === 0 &&
          state.methods.size === 0 &&
          state.accessibility.size === 0 &&
          !state.watchlistOnly;
      } else if (key === "prime") {
        active = state.viewingTier === "prime";
      } else if (key === "uhd") {
        active = state.videoFormats.has("UHD");
      } else if (key === "dv") {
        active = state.videoFormats.has("Dolby Vision");
      } else if (key === "atmos") {
        active = state.audioFormats.has("Dolby Atmos");
      } else if (key === "51") {
        active = state.audioFormats.has("5.1ch");
      }
      card.classList.toggle("is-active", active);
    });
  }

  function syncPillUi() {
    document.querySelectorAll("[data-tier]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.getAttribute("data-tier") === state.viewingTier));
    });
    document.querySelectorAll("[data-method]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(state.methods.has(btn.getAttribute("data-method"))));
    });
    document.querySelectorAll("[data-video]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(state.videoFormats.has(btn.getAttribute("data-video"))));
    });
    document.querySelectorAll("[data-audio]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(state.audioFormats.has(btn.getAttribute("data-audio"))));
    });
    document.querySelectorAll("[data-access]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(state.accessibility.has(btn.getAttribute("data-access"))));
    });
    els.watchlistToggle.setAttribute("aria-pressed", String(state.watchlistOnly));
    els.watchlistToggle.textContent = `★ マイリスト（${state.watchlist.size}）`;
  }

  function openDetailModal(titleId) {
    const item = state.titles.find((t) => t.id === titleId);
    if (!item) return;

    const mediaLabel = item.media_type === "series" ? "シリーズ" : "映画";
    const watchUrl = buildAmazonUrl(item.amazon_url);
    const isSaved = state.watchlist.has(item.id);
    const editions = item.editions && item.editions.length ? item.editions : [];

    const editionsHtml = editions.length
      ? `
        <h3 class="edition-heading">商品ID・シーズン別の確認情報</h3>
        <div class="edition-table-wrap">
          <table class="edition-table">
            <thead>
              <tr>
                <th>版・シーズン</th>
                <th>視聴区分</th>
                <th>チャンネル</th>
                <th>画質</th>
                <th>音響・字幕</th>
                <th>視聴</th>
              </tr>
            </thead>
            <tbody>
              ${editions
                .map((ed) => {
                  const tierInfo = TIER_LABELS[ed.viewing_tier] || TIER_LABELS.unknown;
                  const edUrl = buildAmazonUrl(ed.amazon_url);
                  return `
                    <tr>
                      <td><strong>${escapeHtml(ed.label)}</strong><div style="font-size:0.72rem;color:var(--text-muted);">${escapeHtml(ed.asin)}</div></td>
                      <td><span class="badge ${tierInfo.cls}">${tierInfo.text}</span></td>
                      <td>${ed.channel ? escapeHtml(ed.channel) : '<span class="dash-empty">—</span>'}</td>
                      <td>${renderVideoBadges(ed.video_formats)}</td>
                      <td>${renderAudioBadges(ed.audio_formats, ed.accessibility)}</td>
                      <td><a class="btn btn--secondary" href="${escapeHtml(edUrl)}" target="_blank" rel="noopener noreferrer sponsored">視聴</a></td>
                    </tr>
                  `;
                })
                .join("")}
            </tbody>
          </table>
        </div>
      `
      : "";

    els.modalBody.innerHTML = `
      <div class="modal-top">
        ${renderThumbnail(item, "modal-thumb")}
        <div>
          <h3 class="modal-title-ja">${escapeHtml(item.title_ja)}</h3>
          ${item.title_en ? `<p class="modal-title-en">${escapeHtml(item.title_en)}</p>` : ""}
          <div class="title-meta" style="margin-bottom:10px;">
            <span>${item.release_year ? `${item.release_year}年・` : ""}${mediaLabel}</span>
            ${item.vote_average ? `<span class="score-pill">★ ${Number(item.vote_average).toFixed(1)}</span>` : ""}
            ${item.last_checked ? `<span>最終確認: ${escapeHtml(item.last_checked)}</span>` : ""}
          </div>
          ${
            item.genres && item.genres.length
              ? `<div class="title-genres" style="margin-bottom:12px;">${escapeHtml(item.genres.join(" ／ "))}</div>`
              : ""
          }
          <div class="badge-stack">
            ${renderTierBadges(item)}
          </div>
        </div>
      </div>
      ${item.overview ? `<p class="modal-overview">${escapeHtml(item.overview)}</p>` : ""}
      <div class="modal-actions">
        <a class="btn btn--primary" style="flex:0 0 auto; padding:9px 18px;" href="${escapeHtml(watchUrl)}" target="_blank" rel="noopener noreferrer sponsored">Amazon Prime Videoで視聴する</a>
        <button type="button" class="btn btn--secondary" id="modal-star-btn" data-id="${escapeHtml(item.id)}" aria-pressed="${isSaved}">
          ${isSaved ? "★ マイリスト登録済み" : "☆ マイリストに追加"}
        </button>
      </div>
      ${editionsHtml}
    `;

    els.modalBackdrop.hidden = false;
    document.body.style.overflow = "hidden";
    els.modalClose.focus();
  }

  function closeDetailModal() {
    els.modalBackdrop.hidden = true;
    document.body.style.overflow = "";
  }

  function clearFilters() {
    state.query = "";
    state.mediaType = "all";
    state.genre = "all";
    state.year = "all";
    state.sort = "title";
    state.viewingTier = "all";
    state.methods.clear();
    state.videoFormats.clear();
    state.audioFormats.clear();
    state.accessibility.clear();
    state.watchlistOnly = false;
    state.visibleCount = CONFIG.pageSize || 40;

    els.searchInput.value = "";
    els.mediaSelect.value = "all";
    els.genreSelect.value = "all";
    els.yearSelect.value = "all";
    els.sortSelect.value = "title";
    syncPillUi();
    renderTable();
  }

  function bindEvents() {
    els.searchInput.addEventListener("input", (e) => {
      state.query = e.target.value;
      state.visibleCount = CONFIG.pageSize || 40;
      renderTable();
    });

    els.mediaSelect.addEventListener("change", (e) => {
      state.mediaType = e.target.value;
      state.visibleCount = CONFIG.pageSize || 40;
      renderTable();
    });

    els.genreSelect.addEventListener("change", (e) => {
      state.genre = e.target.value;
      state.visibleCount = CONFIG.pageSize || 40;
      renderTable();
    });

    els.yearSelect.addEventListener("change", (e) => {
      state.year = e.target.value;
      state.visibleCount = CONFIG.pageSize || 40;
      renderTable();
    });

    els.sortSelect.addEventListener("change", (e) => {
      state.sort = e.target.value;
      renderTable();
    });

    document.querySelectorAll("[data-tier]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.viewingTier = btn.getAttribute("data-tier");
        state.visibleCount = CONFIG.pageSize || 40;
        syncPillUi();
        renderTable();
      });
    });

    const toggleSet = (set, val) => {
      if (set.has(val)) set.delete(val);
      else set.add(val);
      state.visibleCount = CONFIG.pageSize || 40;
      syncPillUi();
      renderTable();
    };

    document.querySelectorAll("[data-method]").forEach((btn) => {
      btn.addEventListener("click", () => toggleSet(state.methods, btn.getAttribute("data-method")));
    });
    document.querySelectorAll("[data-video]").forEach((btn) => {
      btn.addEventListener("click", () => toggleSet(state.videoFormats, btn.getAttribute("data-video")));
    });
    document.querySelectorAll("[data-audio]").forEach((btn) => {
      btn.addEventListener("click", () => toggleSet(state.audioFormats, btn.getAttribute("data-audio")));
    });
    document.querySelectorAll("[data-access]").forEach((btn) => {
      btn.addEventListener("click", () => toggleSet(state.accessibility, btn.getAttribute("data-access")));
    });

    els.watchlistToggle.addEventListener("click", () => {
      state.watchlistOnly = !state.watchlistOnly;
      state.visibleCount = CONFIG.pageSize || 40;
      syncPillUi();
      renderTable();
    });

    els.clearBtn.addEventListener("click", clearFilters);

    els.statsGrid.addEventListener("click", (e) => {
      const card = e.target.closest(".stat-card");
      if (!card) return;
      const key = card.getAttribute("data-quick");
      clearFilters();
      if (key === "prime") state.viewingTier = "prime";
      else if (key === "uhd") state.videoFormats.add("UHD");
      else if (key === "dv") state.videoFormats.add("Dolby Vision");
      else if (key === "atmos") state.audioFormats.add("Dolby Atmos");
      else if (key === "51") state.audioFormats.add("5.1ch");
      syncPillUi();
      renderTable();
    });

    els.tbody.addEventListener("click", (e) => {
      const detailBtn = e.target.closest('[data-action="detail"]');
      if (detailBtn) {
        openDetailModal(detailBtn.getAttribute("data-id"));
        return;
      }
      const starBtn = e.target.closest('[data-action="star"]');
      if (starBtn) {
        const id = starBtn.getAttribute("data-id");
        if (state.watchlist.has(id)) state.watchlist.delete(id);
        else state.watchlist.add(id);
        saveWatchlist();
        syncPillUi();
        renderTable();
      }
    });

    els.loadMoreBtn.addEventListener("click", () => {
      state.visibleCount += CONFIG.pageSize || 40;
      renderTable();
    });

    els.modalClose.addEventListener("click", closeDetailModal);
    els.modalBackdrop.addEventListener("click", (e) => {
      if (e.target === els.modalBackdrop) closeDetailModal();
      const modalStar = e.target.closest("#modal-star-btn");
      if (modalStar) {
        const id = modalStar.getAttribute("data-id");
        if (state.watchlist.has(id)) state.watchlist.delete(id);
        else state.watchlist.add(id);
        saveWatchlist();
        syncPillUi();
        renderTable();
        openDetailModal(id);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !els.modalBackdrop.hidden) closeDetailModal();
    });
  }

  function applyConfigUi() {
    if (els.tmdbNotice) {
      els.tmdbNotice.hidden = !CONFIG.showTmdbAttribution;
    }
    if (CONFIG.adsense && CONFIG.adsense.enabled) {
      if (els.topAdSlot && CONFIG.adsense.topSlotId) els.topAdSlot.hidden = false;
      if (els.bottomAdSlot && CONFIG.adsense.bottomSlotId) els.bottomAdSlot.hidden = false;
    }
  }

  async function init() {
    applyConfigUi();
    bindEvents();
    try {
      const res = await fetch("./data/catalog.json", { cache: "no-cache" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      state.catalog = data;
      state.titles = Array.isArray(data.titles) ? data.titles : [];

      if (els.updatedAt && data.generated_at) {
        els.updatedAt.textContent = `データ更新日: ${data.generated_at.slice(0, 10)}`;
      }
      renderStats(data.stats || {});
      populateDynamicSelects(state.titles);
      syncPillUi();
      renderTable();
    } catch (err) {
      els.tbody.innerHTML = "";
      els.emptyState.hidden = false;
      els.emptyState.innerHTML = `<p>カタログデータ（<code>data/catalog.json</code>）の読み込みに失敗しました。ローカルサーバー経由で開いてください。（${escapeHtml(err.message)}）</p>`;
    }
  }

  init();
})();
