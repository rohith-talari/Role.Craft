/* Rolecraft 2.0 Career Hub JS — strictly XSS-safe DOM creation */
(function () {
  'use strict';

  function el(tag, cls, txt) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (txt !== undefined && txt !== null) n.textContent = String(txt);
    return n;
  }

  function currentDraftProfile() {
    try {
      var raw = localStorage.getItem('rolecraft_draft_v3');
      if (raw) return JSON.parse(raw);
    } catch (e) {}
    return null;
  }

  function postJson(url, body) {
    return fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); });
  }

  function makeCopyBtn(label, textToCopy) {
    var b = el('button', 'btn btn-xs', label);
    b.type = 'button';
    b.addEventListener('click', function () {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(String(textToCopy || '')).then(function () {
          if (window.showToast) window.showToast('Copied to clipboard!', 'success');
        });
      }
    });
    return b;
  }

  /* Career Hub Quick-Jump Navigation (opens collapsed accordions) */
  var hubLinks = Array.prototype.slice.call(document.querySelectorAll('.career-hub-nav a'));
  hubLinks.forEach(function (link) {
    link.addEventListener('click', function () {
      var id = (link.getAttribute('href') || '').replace('#', '');
      var target = id ? document.getElementById(id) : null;
      if (target && target.tagName === 'DETAILS') target.open = true;
      hubLinks.forEach(function (a) { a.classList.remove('is-active'); });
      link.classList.add('is-active');
    });
  });

  /* 01: Resume Truth Engine */
  var btnTruth = document.getElementById('btn-run-truth');
  if (btnTruth) {
    btnTruth.addEventListener('click', function () {
      var txt = document.getElementById('truth-text').value.trim();
      var out = document.getElementById('truth-output');
      postJson('/api/truth-check', { resume_text: txt, profile: currentDraftProfile() }).then(function (res) {
        out.hidden = false;
        out.replaceChildren();
        if (!res.ok) { out.append(el('div', 'nb-alert nb-alert-error', res.body.error || 'Error')); return; }
        var d = res.body;
        out.append(el('span', 'badge ' + (d.trust_score >= 80 ? 'badge-green' : 'badge-yellow'), 'Truth Score: ' + d.trust_score + '/100'));
        var ul = el('ul', 'tips-list');
        (d.results || []).forEach(function (r) {
          var li = el('li', r.status === 'supported' ? 'tip-ok' : '');
          var badge = el('span', 'badge ' + (r.status === 'supported' ? 'badge-green' : (r.status === 'contradictory' ? 'badge-pink' : 'badge-yellow')), r.status.replace('_', ' '));
          var box = el('div');
          box.append(el('strong', '', r.claim), el('div', 'hint', (r.reasons || []).join(' ')));
          li.append(badge, box);
          ul.append(li);
        });
        out.append(ul, el('p', 'hint mt-xs', d.disclaimer || ''));
      });
    });
  }

  /* 02: Project Enhancer */
  var btnPe = document.getElementById('btn-run-pe');
  if (btnPe) {
    btnPe.addEventListener('click', function () {
      var out = document.getElementById('pe-output');
      postJson('/api/project-enhance', {
        name: document.getElementById('pe-name').value,
        technologies: document.getElementById('pe-tech').value,
        github_link: document.getElementById('pe-github').value,
        demo_link: document.getElementById('pe-demo').value,
        objective: document.getElementById('pe-obj').value,
        implementation: document.getElementById('pe-impl').value,
        challenges: document.getElementById('pe-chal').value,
        results: document.getElementById('pe-res').value
      }).then(function (res) {
        out.hidden = false;
        out.replaceChildren();
        if (!res.ok) { out.append(el('div', 'nb-alert nb-alert-error', res.body.error || 'Error')); return; }
        var d = res.body;
        out.append(el('strong', '', d.professional_title), el('p', 'hint mt-xs', d.summary));
        var ul = el('ul', 'rp-bullets mt-xs');
        (d.bullets || []).forEach(function (b) { ul.append(el('li', '', b)); });
        var copyRow = el('div', 'action-bar mt-xs');
        copyRow.append(makeCopyBtn('Copy Bullets', (d.bullets || []).map(function (b) { return '- ' + b; }).join('\n')));
        out.append(ul, copyRow, el('p', 'hint mt-xs', d.factuality_note || ''));
      });
    });
  }

  /* 03: Recruiter Perspective Simulator */
  var btnRec = document.getElementById('btn-run-recruiter');
  if (btnRec) {
    btnRec.addEventListener('click', function () {
      var out = document.getElementById('recruiter-output');
      postJson('/api/recruiter-simulate', { profile: currentDraftProfile() }).then(function (res) {
        out.hidden = false;
        out.replaceChildren();
        var grid = el('div', 'intel-grid');
        [['Recruiter View', res.body.recruiter], ['Technical Interviewer', res.body.technical_interviewer], ['ATS Parser', res.body.ats_parser]].forEach(function (pair) {
          var box = el('div', 'intel-box');
          box.append(el('div', 'intel-box-title', pair[0] + ' (' + pair[1].score + '/100)'));
          box.append(el('div', 'hint mb-xs', pair[1].focus));
          var ul = el('ul', 'rp-bullets');
          (pair[1].findings || []).forEach(function (f) { ul.append(el('li', '', f)); });
          box.append(ul);
          grid.append(box);
        });
        out.append(grid);
      });
    });
  }

  /* 04: LinkedIn Optimizer */
  var btnLi = document.getElementById('btn-run-li');
  if (btnLi) {
    btnLi.addEventListener('click', function () {
      var out = document.getElementById('li-output');
      postJson('/api/linkedin-optimize', { profile: currentDraftProfile(), target_role: document.getElementById('li-role').value }).then(function (res) {
        out.hidden = false;
        out.replaceChildren();
        var d = res.body;
        out.append(el('span', 'badge badge-green', 'Completeness: ' + d.completeness_score + '/100'));
        var hBox = el('div', 'intel-box mt-xs');
        var hHead = el('div', 'flex flex-between items-center mb-xs');
        hHead.append(el('div', 'intel-box-title', 'Suggested Headline'), makeCopyBtn('Copy', d.headline));
        hBox.append(hHead, el('strong', '', d.headline));
        var aBox = el('div', 'intel-box mt-xs');
        var aHead = el('div', 'flex flex-between items-center mb-xs');
        aHead.append(el('div', 'intel-box-title', 'Suggested About Section'), makeCopyBtn('Copy', d.about));
        aBox.append(aHead, el('p', '', d.about));
        out.append(hBox, aBox, el('p', 'hint mt-xs', d.note || ''));
      });
    });
  }

  /* 05: GitHub Analyzer */
  var btnGh = document.getElementById('btn-run-gh');
  if (btnGh) {
    btnGh.addEventListener('click', function () {
      var out = document.getElementById('gh-output');
      btnGh.disabled = true;
      btnGh.textContent = 'Checking...';
      postJson('/api/github-analyze', { github_url: document.getElementById('gh-url').value }).then(function (res) {
        out.hidden = false;
        out.replaceChildren();
        if (!res.ok) { out.append(el('div', 'nb-alert nb-alert-error', res.body.error || 'Error')); return; }
        var d = res.body;
        out.append(el('strong', '', d.name + ' (@' + d.username + ') — ' + d.public_repos + ' public repos, ' + d.followers + ' followers'));
        var lBox = el('div', 'intel-box mt-xs');
        lBox.append(el('div', 'intel-box-title', 'Languages (' + d.described_ratio + ' repos described)'), el('p', '', (d.languages || []).join(', ') || 'None detected'));
        out.append(lBox);
        var ul = el('ul', 'tips-list mt-xs');
        (d.recommendations || []).forEach(function (r) { var li = el('li'); li.append(el('span', '', '!'), el('span', '', r)); ul.append(li); });
        out.append(ul, el('p', 'hint mt-xs', d.note || ''));
      }).finally(function () {
        btnGh.disabled = false;
        btnGh.textContent = 'Analyze Profile';
      });
    });
  }

  /* 06: Career Gap Analyzer */
  var btnGap = document.getElementById('btn-run-gap');
  if (btnGap) {
    btnGap.addEventListener('click', function () {
      var out = document.getElementById('gap-output');
      postJson('/api/career-gap', {
        profile: currentDraftProfile(),
        target_role: document.getElementById('gap-role').value,
        job_description: document.getElementById('gap-jd').value
      }).then(function (res) {
        out.hidden = false;
        out.replaceChildren();
        var d = res.body;
        out.append(el('span', 'badge badge-blue', 'Readiness: ' + d.readiness_pct + '% for ' + d.target_role));
        var grid = el('div', 'intel-grid mt-xs');
        (d.roadmap || []).forEach(function (item) {
          var box = el('div', 'intel-box');
          box.append(el('div', 'intel-box-title', item.skill + ' (' + item.effort + ')'));
          box.append(el('div', 'hint', 'Topics: ' + item.topics));
          box.append(el('div', 'hint', 'Project: ' + item.suggested_project));
          box.append(el('div', 'hint', 'Resource: ' + item.resources));
          grid.append(box);
        });
        out.append(grid);
        if (!(d.roadmap || []).length) out.append(el('p', 'hint mt-xs', 'No major skill gaps detected for this role!'));
      });
    });
  }

  /* 07: AI Interview Simulator */
  var currentQuestions = [];
  var roleInput = document.getElementById('iv-role');
  var presetBtns = Array.prototype.slice.call(document.querySelectorAll('.role-preset-btn'));
  presetBtns.forEach(function (btn) {
    btn.addEventListener('click', function () {
      var roleName = btn.getAttribute('data-role-preset') || '';
      if (roleInput) roleInput.value = roleName;
      presetBtns.forEach(function (b) { b.classList.remove('is-active'); });
      btn.classList.add('is-active');
    });
  });

  var btnGenIv = document.getElementById('btn-gen-iv');
  if (btnGenIv) {
    btnGenIv.addEventListener('click', function () {
      var wrap = document.getElementById('iv-questions-wrap');
      var eo = document.getElementById('iv-eval-output');
      var trackLbl = document.getElementById('iv-track-label');
      var qCountEl = document.getElementById('iv-count');
      var jdEl = document.getElementById('iv-jd');
      btnGenIv.disabled = true;
      btnGenIv.textContent = 'Generating...';
      postJson('/api/interview/questions', {
        role_title: roleInput ? roleInput.value : 'Software Engineer',
        company: document.getElementById('iv-company').value,
        experience_level: document.getElementById('iv-level').value,
        interview_type: document.getElementById('iv-type').value,
        count: qCountEl ? parseInt(qCountEl.value, 10) : 8,
        job_description: jdEl ? jdEl.value : '',
        profile: currentDraftProfile()
      }).then(function (res) {
        currentQuestions = res.body.questions || [];
        if (eo) { eo.hidden = true; eo.replaceChildren(); }
        wrap.hidden = false;
        wrap.replaceChildren();
        if (trackLbl && currentQuestions.length) {
          trackLbl.textContent = 'Track: ' + (currentQuestions[0].role_track || 'General') + ' \u2022 ' + currentQuestions.length + ' questions ready';
        }
        currentQuestions.forEach(function (q, idx) {
          var card = el('div', 'iv-q-card');
          var meta = el('div', 'iv-q-meta');
          meta.append(el('span', 'badge badge-black', 'Q' + (idx + 1)));
          if (q.focus) meta.append(el('span', 'badge badge-blue', q.focus));
          if (q.difficulty) {
            var dCls = q.difficulty === 'Hard' ? 'badge-pink' : (q.difficulty === 'Easy' ? 'badge-green' : 'badge-yellow');
            meta.append(el('span', 'badge ' + dCls, q.difficulty));
          }
          var wcBadge = el('span', 'hint', '0 words');
          wcBadge.style.marginLeft = 'auto';
          meta.append(wcBadge);

          var lbl = el('label', 'nb-label', q.question);
          lbl.setAttribute('for', 'iv-ans-' + idx);
          lbl.style.display = 'block';
          lbl.style.marginBottom = '0.45rem';

          var ta = el('textarea', 'nb-textarea');
          ta.id = 'iv-ans-' + idx;
          ta.rows = 3;
          ta.dataset.qIdx = String(idx);
          ta.placeholder = 'Write your structured answer (aim for 40\u2013120 words with a real example)...';
          ta.addEventListener('input', function () {
            var words = ta.value.trim() ? ta.value.trim().split(/\s+/).length : 0;
            wcBadge.textContent = words + (words === 1 ? ' word' : ' words');
          });

          card.append(meta, lbl, ta);
          if (q.prep_tip) {
            var tip = el('details', 'iv-q-tip');
            tip.append(el('summary', '', 'What interviewers look for (prep tip)'), el('p', '', q.prep_tip));
            card.append(tip);
          }
          wrap.append(card);
        });
        var evalBtn = el('button', 'btn btn-green', 'Evaluate All Answers');
        evalBtn.type = 'button';
        evalBtn.addEventListener('click', function () {
          var pairs = currentQuestions.map(function (q, idx) {
            var ta = wrap.querySelector('[data-q-idx="' + idx + '"]');
            return { question: q.question, answer: ta ? ta.value : '' };
          });
          evalBtn.disabled = true;
          evalBtn.textContent = 'Evaluating...';
          postJson('/api/interview/evaluate', {
            role_title: roleInput ? roleInput.value : 'Software Engineer',
            company: document.getElementById('iv-company').value,
            experience_level: document.getElementById('iv-level').value,
            interview_type: document.getElementById('iv-type').value,
            qa_pairs: pairs
          }).then(function (er) {
            eo.hidden = false;
            eo.replaceChildren();
            eo.append(el('span', 'badge ' + (er.body.overall_score >= 75 ? 'badge-green' : 'badge-yellow'), 'Overall Practice Score: ' + er.body.overall_score + '/100'));
            var ul = el('ul', 'tips-list mt-xs');
            (er.body.evaluations || []).forEach(function (ev, i) {
              var li = el('li', ev.score >= 80 ? 'tip-ok' : '');
              li.append(el('span', 'badge', 'Q' + (i + 1) + ': ' + ev.score + '%'), el('span', '', ev.feedback + ' (' + ev.word_count + ' words)'));
              ul.append(li);
            });
            eo.append(ul, el('p', 'hint mt-xs', er.body.disclaimer || ''));
            eo.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }).finally(function () {
            evalBtn.disabled = false;
            evalBtn.textContent = 'Evaluate All Answers';
          });
        });
        wrap.append(evalBtn);
      }).finally(function () {
        btnGenIv.disabled = false;
        btnGenIv.textContent = 'Generate Questions';
      });
    });
  }

  /* 08: Job Application Tracker */
  function refreshApps() {
    var listEl = document.getElementById('app-list');
    var statsEl = document.getElementById('app-stats');
    if (!listEl) return;
    fetch('/api/applications').then(function (r) { return r.ok ? r.json() : null; }).then(function (data) {
      if (!data) return;
      statsEl.replaceChildren();
      statsEl.append(el('span', 'badge badge-blue', 'Total: ' + data.stats.total));
      listEl.replaceChildren();
      if (!data.applications.length) {
        listEl.append(el('span', 'hint', 'No applications tracked yet.'));
        return;
      }
      data.applications.forEach(function (a) {
        var row = el('div', 'version-item');
        var info = el('div');
        info.append(el('strong', '', a.job_title + ' @ ' + a.company));
        info.append(el('div', 'version-meta', a.status + (a.notes ? ' \u2022 ' + a.notes : '')));
        var actions = el('div', 'flex items-center');
        var sel = el('select', 'nb-select');
        sel.style.minHeight = '34px';
        sel.style.padding = '0.25rem 2rem 0.25rem 0.55rem';
        sel.style.fontSize = '0.78rem';
        sel.style.width = 'auto';
        ['Interested', 'Applied', 'Assessment', 'Interview Scheduled', 'Interview Completed', 'Offer Received', 'Rejected', 'Withdrawn'].forEach(function (st) {
          var opt = el('option', '', st);
          opt.value = st;
          if (st === a.status) opt.selected = true;
          sel.append(opt);
        });
        sel.addEventListener('change', function () {
          fetch('/api/applications/' + a.id, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: sel.value })
          }).then(refreshApps);
        });
        var del = el('button', 'btn btn-xs btn-pink', 'Delete');
        del.type = 'button';
        del.addEventListener('click', function () {
          fetch('/api/applications/' + a.id, { method: 'DELETE' }).then(refreshApps);
        });
        actions.append(sel, del);
        row.append(info, actions);
        listEl.append(row);
      });
    });
  }

  var btnAddApp = document.getElementById('btn-add-app');
  if (btnAddApp) {
    btnAddApp.addEventListener('click', function () {
      postJson('/api/applications', {
        company: document.getElementById('app-company').value,
        job_title: document.getElementById('app-title').value,
        status: document.getElementById('app-status').value,
        application_url: document.getElementById('app-url').value,
        notes: document.getElementById('app-notes').value
      }).then(function (res) {
        if (!res.ok) { if (window.showToast) window.showToast(res.body.error || 'Error', 'error'); return; }
        document.getElementById('app-company').value = '';
        document.getElementById('app-title').value = '';
        document.getElementById('app-notes').value = '';
        refreshApps();
        if (window.showToast) window.showToast('Application tracked!', 'success');
      });
    });
  }

  refreshApps();
})();
