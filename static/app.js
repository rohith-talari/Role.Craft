/* Shared UI logic for Rolecraft */
(function () {
  'use strict';

  /* --- Toast Notification Helper --- */
  window.showToast = function (message, type) {
    var container = document.getElementById('toast-container');
    if (!container) return;
    var toast = document.createElement('div');
    toast.className = 'nb-toast' + (type ? ' nb-toast-' + type : '');

    var text = document.createElement('span');
    text.textContent = message;

    var dismiss = document.createElement('button');
    dismiss.type = 'button';
    dismiss.className = 'nb-toast-dismiss';
    dismiss.setAttribute('aria-label', 'Dismiss notification');
    dismiss.textContent = '\u00D7';
    dismiss.addEventListener('click', function () {
      toast.remove();
    });

    toast.append(text, dismiss);
    container.appendChild(toast);

    setTimeout(function () {
      if (toast.parentNode) toast.remove();
    }, 3500);
  };

  /* --- Two-state Theme Toggle (<meta name="color-scheme"> + localStorage) --- */
  var meta = document.querySelector('meta[name="color-scheme"]');
  var themeBtn = document.getElementById('theme-toggle');
  var mqDark = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

  function systemScheme() {
    return mqDark && mqDark.matches ? 'dark' : 'light';
  }

  function currentStored() {
    try {
      var val = localStorage.getItem('color-scheme');
      return (val === 'dark' || val === 'light') ? val : null;
    } catch (e) {
      return null;
    }
  }

  function renderedScheme() {
    return currentStored() || systemScheme();
  }

  function applyScheme(stored) {
    var content = stored || 'light dark';
    if (meta) meta.content = content;
    var resolved = stored || systemScheme();
    document.documentElement.setAttribute('data-theme', resolved);
    if (themeBtn) {
      themeBtn.setAttribute('aria-pressed', resolved === 'dark' ? 'true' : 'false');
      themeBtn.setAttribute('aria-label', resolved === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
    }
  }

  if (themeBtn) {
    applyScheme(currentStored());
    themeBtn.addEventListener('click', function () {
      var target = renderedScheme() === 'dark' ? 'light' : 'dark';
      var nextStored = target === systemScheme() ? null : target;
      try {
        if (nextStored) {
          localStorage.setItem('color-scheme', nextStored);
        } else {
          localStorage.removeItem('color-scheme');
        }
      } catch (e) {}
      applyScheme(nextStored);
    });
  }

  window.addEventListener('storage', function (e) {
    if (e.key === 'color-scheme') {
      applyScheme(currentStored());
    }
  });

  if (mqDark && mqDark.addEventListener) {
    mqDark.addEventListener('change', function () {
      if (!currentStored()) applyScheme(null);
    });
  }

  /* --- Nav Scroll Shadow & Reading Progress --- */
  var nav = document.querySelector('.nav');
  var progressBar = document.getElementById('reading-progress');
  var ticking = false;

  function onScroll() {
    var scrollTop = window.scrollY || document.documentElement.scrollTop;
    var docHeight = document.documentElement.scrollHeight - window.innerHeight;
    var pct = docHeight > 0 ? Math.min(100, Math.max(0, (scrollTop / docHeight) * 100)) : 0;
    if (nav) nav.classList.toggle('is-scrolled', scrollTop > 10);
    if (progressBar) progressBar.style.width = pct + '%';
    ticking = false;
  }

  window.addEventListener('scroll', function () {
    if (!ticking) {
      window.requestAnimationFrame(onScroll);
      ticking = true;
    }
  }, { passive: true });
  onScroll();

  /* --- Print Preview Button (preview page) --- */
  var printSheetBtn = document.getElementById('btn-print-sheet');
  if (printSheetBtn) {
    printSheetBtn.addEventListener('click', function () {
      window.print();
    });
  }

  /* --- Accessible Mobile Navigation Drawer (iOS & Android) --- */
  var menuBtn = document.getElementById('mobile-menu-toggle');
  var navLinks = document.getElementById('nav-links');

  function setMenuOpen(open) {
    if (!menuBtn || !navLinks) return;
    navLinks.classList.toggle('is-open', open);
    menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    menuBtn.setAttribute('aria-label', open ? 'Close navigation menu' : 'Open navigation menu');
    menuBtn.textContent = open ? 'CLOSE' : 'MENU';
  }

  if (menuBtn && navLinks) {
    menuBtn.addEventListener('click', function (e) {
      e.stopPropagation();
      setMenuOpen(!navLinks.classList.contains('is-open'));
    });

    navLinks.querySelectorAll('a').forEach(function (link) {
      link.addEventListener('click', function () {
        setMenuOpen(false);
      });
    });

    document.addEventListener('click', function (e) {
      if (navLinks.classList.contains('is-open') && !navLinks.contains(e.target) && !menuBtn.contains(e.target)) {
        setMenuOpen(false);
      }
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && navLinks.classList.contains('is-open')) {
        setMenuOpen(false);
        menuBtn.focus();
      }
    });
  }

  /* --- Mark body when a mobile bottom dock exists --- */
  if (document.querySelector('.mobile-dock')) {
    document.body.classList.add('has-mobile-dock');
  }

  /* --- Global Upgrade Plan Modal (auto-shown on HTTP 402 limit exhaustion) --- */
  function closeUpgradeModal() {
    var existing = document.getElementById('rc-upgrade-modal');
    if (existing) existing.remove();
  }

  window.showUpgradeModal = function (info) {
    info = info || {};
    closeUpgradeModal();
    var overlay = document.createElement('div');
    overlay.id = 'rc-upgrade-modal';
    overlay.className = 'rc-modal-overlay';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-labelledby', 'rc-upgrade-title');

    var box = document.createElement('div');
    box.className = 'rc-modal-box';

    var header = document.createElement('div');
    header.className = 'rc-modal-header';
    var badge = document.createElement('span');
    badge.className = 'badge badge-pink';
    badge.textContent = 'Limit Reached';
    var closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn btn-xs';
    closeBtn.setAttribute('aria-label', 'Close upgrade prompt');
    closeBtn.textContent = '\u00D7';
    closeBtn.addEventListener('click', closeUpgradeModal);
    header.append(badge, closeBtn);

    var title = document.createElement('h2');
    title.id = 'rc-upgrade-title';
    title.className = 'rc-modal-title';
    title.textContent = 'Upgrade Your Plan to Continue';

    var msg = document.createElement('p');
    msg.className = 'rc-modal-msg';
    msg.textContent = info.error || 'You have exhausted your current plan limit. Choose a plan below to keep going immediately.';

    var plansRow = document.createElement('div');
    plansRow.className = 'rc-modal-plans';
    [
      { code: 'daily_pass', name: 'Daily Pass', price: '\u20B950 / day', note: '24-hour basic essentials', cls: 'btn-yellow' },
      { code: 'pro', name: 'Pro Plan', price: '\u20B9199 / mo', note: 'Full optimization suite', cls: 'btn-green' },
      { code: 'career_elite', name: 'Career Elite', price: '\u20B9399 / mo', note: 'Unlimited prep & tools', cls: 'btn-blue' }
    ].forEach(function (pl) {
      var a = document.createElement('a');
      a.href = '/pricing?plan=' + encodeURIComponent(pl.code);
      a.className = 'btn ' + pl.cls + ' rc-modal-plan-btn';
      var strong = document.createElement('strong');
      strong.textContent = pl.name + ' \u2014 ' + pl.price;
      var small = document.createElement('span');
      small.className = 'rc-modal-plan-note';
      small.textContent = pl.note;
      a.append(strong, small);
      plansRow.appendChild(a);
    });

    var foot = document.createElement('div');
    foot.className = 'rc-modal-foot';
    var later = document.createElement('button');
    later.type = 'button';
    later.className = 'btn btn-sm';
    later.textContent = 'Maybe Later';
    later.addEventListener('click', closeUpgradeModal);
    foot.appendChild(later);

    box.append(header, title, msg, plansRow, foot);
    overlay.appendChild(box);
    overlay.addEventListener('click', function (e) {
      if (e.target === overlay) closeUpgradeModal();
    });
    document.body.appendChild(overlay);
    closeBtn.focus();
  };

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && document.getElementById('rc-upgrade-modal')) {
      closeUpgradeModal();
    }
  });

  if (window.fetch) {
    var nativeFetch = window.fetch.bind(window);
    window.fetch = function () {
      return nativeFetch.apply(null, arguments).then(function (resp) {
        if (resp && resp.status === 402) {
          try {
            resp.clone().json().then(function (body) {
              if (body && body.upgrade_required) {
                window.showUpgradeModal(body);
              }
            }).catch(function () {});
          } catch (e) {}
        }
        return resp;
      });
    };
  }
})();
