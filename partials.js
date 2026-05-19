// PickBench shared chrome: masthead, nav, footer.
(function () {
  const today = new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });

  const masthead = `
<header class="masthead">
  <div class="wrap">
    <div class="date">${today}</div>
    <h1 class="brand"><a href="index.html">PickBench<span class="tag">independent gadget reviews</span></a></h1>
    <div class="right-tools">
      <a href="search.html" class="search-pill">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
        <span>Search reviews</span>
      </a>
    </div>
  </div>
</header>`;

  const navItems = [
    ["index.html", "Today"],
    ["browse.html", "Browse"],
    ["top10.html", "Rankings"],
    ["compare.html", "Compare"],
    ["review.html", "Long Reads"],
    ["guides.html", "Buying Guides"],
    ["how-we-test.html", "How We Test"],
    ["search.html", "Search"],
  ];

  const buildNav = (active) => `
<nav class="nav">
  <div class="wrap">
    ${navItems.map(([href, label]) => `<a href="${href}" ${href === active ? 'class="active"' : ''}>${label}</a>`).join("")}
    <span class="nav-issue">Updated hourly</span>
  </div>
</nav>`;

  const foot = `
<footer class="foot">
  <div class="wrap">
    <div>
      <div class="brand-line">PickBench</div>
      <p class="legal">PickBench is reader-supported. When you buy through links on our site, we may earn an affiliate commission. We never let advertisers influence our reviews.</p>
      <p class="legal mono" style="font-size:10px; letter-spacing:.1em; text-transform:uppercase;">(c) 2026 PickBench Media, Inc.</p>
    </div>
    <div>
      <h5>Categories</h5>
      <ul><li><a href="browse.html">Headphones</a></li><li><a href="browse.html">Laptops</a></li><li><a href="browse.html">Monitors</a></li><li><a href="browse.html">Cameras</a></li><li><a href="browse.html">Smart Home</a></li></ul>
    </div>
    <div>
      <h5>About</h5>
      <ul><li><a href="how-we-test.html">How we test</a></li><li><a href="how-we-test.html#methodology">Methodology</a></li><li><a href="about.html#standards">Editorial standards</a></li><li><a href="about.html#contact">Contact</a></li><li><a href="about.html#affiliate">Affiliate disclosure</a></li></ul>
    </div>
    <div>
      <h5>Follow</h5>
      <ul><li><a href="#">Newsletter</a></li><li><a href="#">RSS</a></li><li><a href="#">YouTube</a></li><li><a href="#">Mastodon</a></li></ul>
    </div>
  </div>
</footer>`;

  document.addEventListener('DOMContentLoaded', () => {
    // productImage() auto-generates an inline SVG product card when p.image
    // is empty. To use real product photos, assign p.image = "https://..."
    // (or local path) per product.
    console.log('[PickBench] Loaded', (window.PRODUCTS||[]).length, 'products');
    const chrome = document.querySelector('[data-chrome]');
    const active = (document.body.dataset.page || '');
    if (chrome) chrome.innerHTML = masthead + buildNav(active);
    const footEl = document.querySelector('[data-foot]');
    if (footEl) footEl.innerHTML = foot;
  });
})();
