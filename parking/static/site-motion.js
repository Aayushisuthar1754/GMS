(function () {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  function applySpotlight(target) {
    target.classList.add("motion-spotlight");
    target.addEventListener("pointermove", (event) => {
      const rect = target.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      target.style.setProperty("--spot-x", x + "px");
      target.style.setProperty("--spot-y", y + "px");
    });
  }

  function registerSiteMotion() {
    if (reduceMotion.matches) {
      document.documentElement.classList.remove("js-motion");
      return;
    }

    const groups = [
      { selector: ".theme-nav, .landing-nav", variant: "nav", immediate: true },
      { selector: ".landing-hero-copy-card, .dashboard-showcase, .search-hero-panel, .booking-hero-card", variant: "left", immediate: true },
      { selector: ".landing-hero-media, .parking-detail-showcase-card, .dashboard-card--tenure, .parking-detail-form-shell", variant: "right", immediate: true },
      { selector: ".landing-filter-bar, .landing-map-panel, .landing-cta-section, .search-filter-card, .dashboard-workspace__rail, .dashboard-workspace__topbar", variant: "up" },
      { selector: ".search-shell, .search-filter-box, .dashboard-workspace__search, .dashboard-workspace__user-chip, .max-w-md > .rounded-3xl", variant: "zoom" },
      {
        selector: ".landing-media-card, .landing-testimonial-card, .search-summary-card, .search-type-summary-card, .search-result-card, .dashboard-card, .dashboard-activity-item, .dashboard-simple-list__item, .dashboard-info-field, .booking-section-card, .booking-summary-card, .parking-detail-light-card, .parking-detail-helper-card, .parking-detail-accent-card, .parking-detail-type-item, .message-popup-card, main [class*='rounded-2xl'][class*='bg-white/5'], main [class*='rounded-xl'][class*='bg-white/5'], main [class*='rounded-3xl'][class*='bg-white/5'], main [class*='rounded-2xl'][class*='bg-gradient-to-br']",
        variants: ["up", "zoom", "left", "right", "tilt"],
      },
    ];

    const hoverCardSelector = ".landing-media-card, .landing-testimonial-card, .search-summary-card, .search-type-summary-card, .search-result-card, .dashboard-card, .dashboard-activity-item, .dashboard-simple-list__item, .parking-detail-light-card, .booking-section-card, .booking-summary-card, .parking-detail-type-item, .max-w-md > .rounded-3xl, main [class*='rounded-2xl'][class*='bg-white/5'], main [class*='rounded-xl'][class*='bg-white/5'], main [class*='rounded-2xl'][class*='bg-gradient-to-br']";
    const sheenSelector = "a[href], button, .theme-primary-action, .landing-button, .search-action-button, .dashboard-showcase__button, .parking-detail-top-cta, .parking-detail-secondary-button, .booking-cta-button";
    const spotlightSelector = ".landing-hero-media, .dashboard-showcase, .search-hero-panel, .booking-hero-card, .parking-detail-showcase-card, .landing-cta-section";

    const seen = new WeakSet();
    const motionNodes = [];
    let order = 0;

    groups.forEach((group) => {
      const variants = group.variants || [group.variant];
      document.querySelectorAll(group.selector).forEach((node, index) => {
        if (seen.has(node)) return;
        const rect = node.getBoundingClientRect();
        if (rect.width < 110 || rect.height < 56) return;
        seen.add(node);

        node.dataset.motion = variants[(order + index) % variants.length];
        node.style.setProperty("--motion-delay", Math.min(order * 50, 360) + "ms");
        if (group.immediate) node.dataset.motionImmediate = "true";
        motionNodes.push(node);
        order += 1;
      });
    });

    document.querySelectorAll(hoverCardSelector).forEach((node) => node.classList.add("motion-hover-card"));
    document.querySelectorAll(sheenSelector).forEach((node) => {
      if (!node.closest("#message-popup-overlay")) node.classList.add("motion-sheen");
    });
    document.querySelectorAll(spotlightSelector).forEach(applySpotlight);

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        });
      },
      {
        threshold: 0.14,
        rootMargin: "0px 0px -12% 0px",
      }
    );

    motionNodes.forEach((node, index) => {
      const rect = node.getBoundingClientRect();
      const shouldShowImmediately =
        node.dataset.motionImmediate === "true" ||
        index < 5 ||
        rect.top < window.innerHeight * 0.9;

      if (shouldShowImmediately) {
        requestAnimationFrame(() => node.classList.add("is-visible"));
      } else {
        observer.observe(node);
      }
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", registerSiteMotion, { once: true });
  } else {
    registerSiteMotion();
  }
})();
