(function () {
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  function parseMetricValue(rawValue) {
    const source = (rawValue || "").trim();
    const numeric = Number.parseFloat(source.replace(/[^0-9.]/g, "")) || 0;
    const hasPercent = source.includes("%");
    const hasK = /k/i.test(source);
    const hasPlus = source.includes("+");
    const decimals = ((source.match(/\.(\d+)/) || [])[1] || "").length;

    return {
      value: numeric,
      format(nextValue) {
        const rounded = decimals ? nextValue.toFixed(decimals) : Math.round(nextValue).toString();
        let output = rounded;
        if (hasK) output += "K";
        if (hasPlus) output += "+";
        if (hasPercent) output += "%";
        return output;
      },
    };
  }

  function animateMetric(node) {
    if (!node || node.dataset.metricAnimated === "true") return;
    node.dataset.metricAnimated = "true";

    const metric = parseMetricValue(node.dataset.homeMetric || node.textContent);
    if (!metric.value || reduceMotion.matches) {
      node.textContent = metric.format(metric.value);
      return;
    }

    const duration = 1400;
    const start = performance.now();

    function tick(now) {
      const elapsed = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - elapsed, 3);
      node.textContent = metric.format(metric.value * eased);
      if (elapsed < 1) window.requestAnimationFrame(tick);
    }

    window.requestAnimationFrame(tick);
  }

  function initHomeReveal() {
    const nodes = Array.from(document.querySelectorAll("[data-home-reveal]"));
    if (!nodes.length) return;

    const metricNodes = Array.from(document.querySelectorAll("[data-home-metric]"));

    if (reduceMotion.matches) {
      nodes.forEach((node) => node.classList.add("is-home-visible"));
      metricNodes.forEach(animateMetric);
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-home-visible");
          entry.target.querySelectorAll("[data-home-metric]").forEach(animateMetric);
          if (entry.target.matches("[data-home-metric]")) animateMetric(entry.target);
          observer.unobserve(entry.target);
        });
      },
      {
        threshold: 0.16,
        rootMargin: "0px 0px -10% 0px",
      }
    );

    nodes.forEach((node, index) => {
      node.style.setProperty("--home-delay", Math.min(index * 45, 220) + "ms");
      const rect = node.getBoundingClientRect();
      if (index < 2 || rect.top < window.innerHeight * 0.88) {
        node.classList.add("is-home-visible");
        node.querySelectorAll("[data-home-metric]").forEach(animateMetric);
      } else {
        observer.observe(node);
      }
    });
  }

  function initLandingHero() {
    const hero = document.querySelector("[data-hero-rotator]");
    if (!hero) return;

    const images = Array.from(hero.querySelectorAll("[data-hero-image]"));
    if (!images.length) return;

    const note = hero.querySelector("[data-hero-note]");
    const noteLabel = hero.querySelector("[data-hero-note-label]");
    const noteValue = hero.querySelector("[data-hero-note-value]");
    const noteMeta = hero.querySelector("[data-hero-note-meta]");
    const cardName = hero.querySelector("[data-hero-card-name]");
    const cardAddress = hero.querySelector("[data-hero-card-address]");
    const cardPrice = hero.querySelector("[data-hero-card-price]");
    const cardRating = hero.querySelector("[data-hero-card-rating]");
    const cardSlots = hero.querySelector("[data-hero-card-slots]");
    const cardType = hero.querySelector("[data-hero-card-type]");
    const reserveItems = Array.from(hero.querySelectorAll("[data-hero-item-url]"));
    const dots = Array.from(hero.querySelectorAll("[data-hero-dot]"));
    const interval = Number(hero.dataset.heroInterval || 1000);

    let activeIndex = Math.max(
      0,
      images.findIndex((image) => image.classList.contains("is-active"))
    );
    let timerId = null;

    function syncHero(index) {
      activeIndex = index;

      images.forEach((image, imageIndex) => {
        const isActive = imageIndex === activeIndex;
        image.classList.toggle("is-active", isActive);
        image.setAttribute("aria-hidden", isActive ? "false" : "true");
      });

      dots.forEach((dot, dotIndex) => {
        dot.classList.toggle("is-active", dotIndex === activeIndex);
      });

      const activeImage = images[activeIndex];
      if (!activeImage || !note) return;

      note.href = activeImage.dataset.heroUrl || "#";
      if (noteLabel) noteLabel.textContent = activeImage.dataset.heroType || "";
      if (noteValue) noteValue.textContent = activeImage.dataset.heroName || "";
      if (noteMeta) noteMeta.textContent = activeImage.dataset.heroMeta || "";
      if (cardName) cardName.textContent = activeImage.dataset.heroName || "";
      if (cardAddress) cardAddress.textContent = activeImage.dataset.heroAddress || "";
      if (cardPrice) cardPrice.textContent = activeImage.dataset.heroPrice || "";
      if (cardRating) cardRating.textContent = activeImage.dataset.heroRating ? activeImage.dataset.heroRating + " / 5" : "";
      if (cardSlots) cardSlots.textContent = activeImage.dataset.heroSlots || "";
      if (cardType) cardType.textContent = activeImage.dataset.heroType || "";

      reserveItems.forEach((item) => {
        item.classList.toggle("is-active", item.dataset.heroItemUrl === activeImage.dataset.heroUrl);
      });
    }

    function stopRotation() {
      if (!timerId) return;
      window.clearInterval(timerId);
      timerId = null;
    }

    function startRotation() {
      stopRotation();
      if (reduceMotion.matches || images.length < 2) return;
      timerId = window.setInterval(() => {
        syncHero((activeIndex + 1) % images.length);
      }, interval);
    }

    dots.forEach((dot) => {
      dot.addEventListener("click", () => {
        const nextIndex = Number(dot.dataset.heroDot || 0);
        syncHero(nextIndex);
        startRotation();
      });
    });

    if (!reduceMotion.matches && hero.hasAttribute("data-hero-parallax")) {
      const updateParallax = (event) => {
        const rect = hero.getBoundingClientRect();
        const x = (event.clientX - rect.left) / rect.width - 0.5;
        const y = (event.clientY - rect.top) / rect.height - 0.5;
        hero.style.setProperty("--hero-shift-x", x * 22 + "px");
        hero.style.setProperty("--hero-shift-y", y * 18 + "px");
      };

      hero.addEventListener("pointermove", updateParallax);
      hero.addEventListener("pointerleave", () => {
        hero.style.setProperty("--hero-shift-x", "0px");
        hero.style.setProperty("--hero-shift-y", "0px");
      });
    }

    hero.addEventListener("mouseenter", stopRotation);
    hero.addEventListener("mouseleave", startRotation);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        stopRotation();
      } else {
        startRotation();
      }
    });

    syncHero(activeIndex);
    startRotation();
  }

  if (document.readyState === "loading") {
    document.addEventListener(
      "DOMContentLoaded",
      () => {
        initLandingHero();
        initHomeReveal();
      },
      { once: true }
    );
  } else {
    initLandingHero();
    initHomeReveal();
  }
})();
