/* Shared monetization, operator metadata, AdSense loader, and gear renderer across all pages */
(function () {
  "use strict";

  const CONFIG = window.SITE_CONFIG || {};

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function appendAmazonTag(rawUrl) {
    if (!rawUrl) return "#";
    const tag = (CONFIG.amazonAssociateTag || "").trim();
    if (!tag) return rawUrl;
    try {
      const u = new URL(rawUrl);
      if (u.hostname.endsWith("amazon.co.jp") || u.hostname.endsWith("amazon.com")) {
        u.searchParams.set("tag", tag);
      }
      return u.toString();
    } catch {
      return rawUrl;
    }
  }

  window.SiteHelpers = { escapeHtml, appendAmazonTag };

  function hydrateOperatorMeta() {
    document.querySelectorAll("[data-site-operator]").forEach((el) => {
      el.textContent = CONFIG.operatorName || "運営者";
    });
    document.querySelectorAll("[data-site-contact]").forEach((el) => {
      el.textContent = CONFIG.contactLabel || "お問い合わせ";
      if (el.tagName === "A" && CONFIG.contactUrl) {
        el.setAttribute("href", CONFIG.contactUrl);
      }
    });
    document.querySelectorAll("a[data-amazon-link]").forEach((el) => {
      el.setAttribute("href", appendAmazonTag(el.getAttribute("href")));
    });
    const tmdbNotice = document.getElementById("tmdb-notice");
    if (tmdbNotice) {
      tmdbNotice.hidden = !CONFIG.showTmdbAttribution;
    }
  }

  function renderGearGrid() {
    const container = document.getElementById("gear-grid");
    if (!container || !Array.isArray(CONFIG.recommendedGear)) return;

    container.innerHTML = CONFIG.recommendedGear
      .map((item) => {
        const href = appendAmazonTag(item.url);
        return `
          <article class="gear-card">
            <div class="gear-card-top">
              <span class="gear-category">${escapeHtml(item.category)}</span>
              <span class="pr-tag" style="margin:0;">PR</span>
            </div>
            <h3>${escapeHtml(item.name)}</h3>
            <p class="gear-specs">${escapeHtml(item.specs)}</p>
            <p class="gear-summary">${escapeHtml(item.summary)}</p>
            <div class="gear-footer">
              <a class="btn btn--primary" href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer sponsored">
                ${escapeHtml(item.ctaText || "Amazonで見る")}
              </a>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function initAdSense() {
    const ad = CONFIG.adsense;
    if (!ad || !ad.enabled || !ad.clientId) return;

    // Inject AdSense script once
    if (!document.querySelector('script[src*="adsbygoogle.js"]')) {
      const s = document.createElement("script");
      s.async = true;
      s.src = `https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${encodeURIComponent(ad.clientId)}`;
      s.crossOrigin = "anonymous";
      document.head.appendChild(s);
    }

    const mountSlot = (elId, slotId) => {
      const el = document.getElementById(elId);
      if (!el || !slotId) return;
      el.hidden = false;
      el.innerHTML = `
        <div class="ad-label">スポンサーリンク</div>
        <ins class="adsbygoogle"
             style="display:block"
             data-ad-client="${escapeHtml(ad.clientId)}"
             data-ad-slot="${escapeHtml(slotId)}"
             data-ad-format="auto"
             data-full-width-responsive="true"></ins>
      `;
      try {
        (window.adsbygoogle = window.adsbygoogle || []).push({});
      } catch {
        // AdSense script will initialize asynchronously
      }
    };

    mountSlot("ad-slot-top", ad.topSlotId);
    mountSlot("ad-slot-bottom", ad.bottomSlotId);
  }

  document.addEventListener("DOMContentLoaded", () => {
    hydrateOperatorMeta();
    renderGearGrid();
    initAdSense();
  });
})();
