/* Rolecraft AI Resume Studio — strictly XSS-safe DOM rendering */
(function () {
  'use strict';

  var state = {
    jdId: null,
    optimizedProfile: null,
    masterProfile: null,
    versions: []
  };

  function $(id) { return document.getElementById(id); }

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === 'className') node.className = attrs[k];
        else if (k === 'style') node.setAttribute('style', attrs[k]);
        else node.setAttribute(k, attrs[k]);
      });
    }
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function setStatus(msg, isError) {
    var box = $('ai-status-msg');
    if (!box) return;
    box.textContent = msg || '';
    box.style.color = isError ? 'var(--pink)' : '';
  }

  function toast(msg, type) {
    if (typeof window.showToast === 'function') window.showToast(msg, type);
  }

  function jdPayload() {
    return {
      job_description: ($('ai-jd-text') ? $('ai-jd-text').value : '').trim(),
      company: ($('ai-company') ? $('ai-company').value : '').trim(),
      target_role: ($('ai-target-role') ? $('ai-target-role').value : '').trim(),
      career_stage: ($('ai-career-stage') ? $('ai-career-stage').value : 'fresher'),
      version_name: ($('ai-version-name') ? $('ai-version-name').value : '').trim(),
      jd_id: state.jdId
    };
  }

  function readWeights() {
    return {
      technical_skills: parseFloat(($('w-skills') || {}).value) || 35,
      experience: parseFloat(($('w-exp') || {}).value) || 25,
      responsibilities: parseFloat(($('w-resp') || {}).value) || 15,
      education_certifications: parseFloat(($('w-edu') || {}).value) || 10,
      projects: parseFloat(($('w-proj') || {}).value) || 10,
      role_keywords: parseFloat(($('w-kw') || {}).value) || 5
    };
  }

  function chipGroup(title, items, badgeClass, emptyText) {
    var wrap = el('div', { className: 'ai-subcard' });
    wrap.appendChild(el('div', { className: 'nb-label' }, title + ' (' + (items ? items.length : 0) + ')'));
    var row = el('div', { className: 'ai-chip-row' });
    if (!items || !items.length) {
      row.appendChild(el('span', { className: 'hint' }, emptyText || 'None detected'));
    } else {
      items.forEach(function (it) {
        row.appendChild(el('span', { className: 'badge ' + badgeClass }, it));
      });
    }
    wrap.appendChild(row);
    return wrap;
  }

  async function postJson(url, body, btn) {
    var origText = btn ? btn.textContent : '';
    if (btn) {
      btn.disabled = true;
      btn.setAttribute('aria-busy', 'true');
      btn.textContent = 'Working...';
    }
    try {
      var res = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      var data = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        if (res.status !== 402) {
          toast(data.error || ('Request failed (' + res.status + ')'), 'error');
        }
        setStatus(data.error || 'Request failed.', true);
        return null;
      }
      return data;
    } catch (e) {
      toast('Network error. Please retry.', 'error');
      setStatus('Network error. Please retry.', true);
      return null;
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.setAttribute('aria-busy', 'false');
        btn.textContent = origText;
      }
    }
  }

  function friendlyMode(raw) {
    var s = String(raw || '').toLowerCase();
    if (s.indexOf('ai:') === 0 || s.indexOf('embeddings:') === 0 || s === 'hybrid' || s === 'ai') return 'Rolecraft AI';
    if (s === 'lexical_cosine') return 'Semantic Engine';
    return 'Local Smart Engine';
  }

  function renderAnalysis(data) {
    var out = $('ai-analysis-output');
    var empty = $('ai-analysis-empty');
    if (!out) return;
    if (empty) empty.hidden = true;
    out.hidden = false;
    clear(out);

    var jd = data.parsed_jd || {};
    var tiers = data.skill_tiers || {};
    var sem = data.semantic_ats || {};

    var head = el('div', { style: 'display:flex; flex-wrap:wrap; gap:0.5rem; align-items:center; margin-bottom:0.85rem;' });
    head.appendChild(el('span', { className: 'badge badge-black' }, 'Role: ' + (jd.job_title || 'General Role')));
    if (jd.company) head.appendChild(el('span', { className: 'badge badge-yellow' }, jd.company));
    head.appendChild(el('span', { className: 'badge badge-green' }, 'Engine: ' + friendlyMode(data.mode)));
    if (data.truncated) head.appendChild(el('span', { className: 'badge badge-orange' }, 'Long JD Trimmed'));
    out.appendChild(head);

    var grid = el('div', { className: 'ai-compare-grid' });
    grid.appendChild(chipGroup('Core Skills Requested', tiers.mandatory || jd.mandatory_skills || [], 'badge-pink', 'None flagged'));
    grid.appendChild(chipGroup('Bonus & Preferred Skills', (tiers.preferred || []).concat(tiers.bonus || []), 'badge-purple', 'None flagged'));
    grid.appendChild(chipGroup('Your Verified Matches', sem.matched_skills || [], 'badge-green', 'Add your skills in Builder to see matches shine!'));
    grid.appendChild(chipGroup('Growth Opportunities', sem.missing_mandatory || [], 'badge-orange', 'Awesome — every core skill is covered!'));
    out.appendChild(grid);

    if (jd.experience_requirements || jd.education_requirements) {
      var reqCard = el('div', { className: 'ai-subcard', style: 'margin-top:0.8rem;' });
      if (jd.experience_requirements) {
        reqCard.appendChild(el('div', { className: 'hint' }, 'Experience: ' + (Array.isArray(jd.experience_requirements) ? jd.experience_requirements.join('; ') : jd.experience_requirements)));
      }
      if (jd.education_requirements) {
        reqCard.appendChild(el('div', { className: 'hint' }, 'Education: ' + (Array.isArray(jd.education_requirements) ? jd.education_requirements.join('; ') : jd.education_requirements)));
      }
      out.appendChild(reqCard);
    }

    if (data.semantic_ats) renderAts(data.semantic_ats);
  }

  function renderAts(report) {
    var out = $('ai-ats-output');
    if (!out || !report) return;
    clear(out);

    var top = el('div', { style: 'display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:0.75rem; margin-bottom:0.85rem;' });
    var scoreBox = el('div', { style: 'display:flex; align-items:center; gap:0.75rem;' });
    var num = el('span', { className: 'badge badge-yellow', style: 'font-size:1.35rem; padding:0.4rem 0.75rem;' }, Math.round(report.overall_score || 0) + ' / 100');
    var info = el('div');
    info.appendChild(el('div', { className: 'nb-label' }, report.label || 'Compatibility Estimate'));
    info.appendChild(el('div', { className: 'hint' }, 'Stage: ' + (report.career_stage || 'fresher') + ' · Similarity: ' + friendlyMode(report.similarity_mode) + ' (' + (report.semantic_similarity || 0) + '%)'));
    scoreBox.append(num, info);
    top.appendChild(scoreBox);
    out.appendChild(top);

    (report.breakdown || []).forEach(function (dim) {
      var row = el('div', { className: 'ai-dim-row' });
      var head = el('div', { className: 'ai-dim-head' });
      head.appendChild(el('span', null, dim.label));
      head.appendChild(el('span', null, dim.score + ' / ' + dim.max));
      row.appendChild(head);

      var pct = dim.max > 0 ? Math.min(100, Math.round((dim.score / dim.max) * 100)) : 0;
      var track = el('div', {
        className: 'ats-dim-track',
        role: 'progressbar',
        'aria-label': dim.label,
        'aria-valuemin': '0',
        'aria-valuemax': '100',
        'aria-valuenow': String(pct)
      });
      var fill = el('div', { className: 'ats-dim-fill' });
      fill.style.width = pct + '%';
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el('div', { className: 'hint' }, dim.explanation));
      out.appendChild(row);
    });

    if (report.evidence && report.evidence.length) {
      out.appendChild(el('div', { className: 'nb-label', style: 'margin-top:0.85rem;' }, 'Verified Skill Evidence'));
      var evList = el('div', { className: 'ai-evidence-list' });
      report.evidence.slice(0, 12).forEach(function (ev) {
        evList.appendChild(el('div', { className: 'ai-evidence-item' }, ev.skill + ' [' + ev.source + ']: ' + ev.snippet));
      });
      out.appendChild(evList);
    }

    if (report.recommendations && report.recommendations.length) {
      var recBox = el('div', { className: 'ai-subcard', style: 'margin-top:0.85rem;' });
      recBox.appendChild(el('div', { className: 'nb-label' }, 'Actionable Recommendations'));
      var ul = el('ul', { style: 'margin:0.35rem 0 0 1.2rem; line-height:1.5;' });
      report.recommendations.forEach(function (r) { ul.appendChild(el('li', { className: 'hint' }, r)); });
      recBox.appendChild(ul);
      out.appendChild(recBox);
    }

    if (report.disclaimer) {
      out.appendChild(el('div', { className: 'hint', style: 'margin-top:0.65rem; font-style:italic;' }, report.disclaimer));
    }
  }

  function renderFactBadge(issues) {
    var count = issues ? issues.length : 0;
    return el(
      'span',
      { className: 'badge ' + (count === 0 ? 'badge-green' : 'badge-yellow') },
      count === 0 ? 'Fact Guard: 100% Verified & Grounded' : 'Fact Guard: Kept honest by skipping ' + count + ' unverified item(s)'
    );
  }

  function renderOptimizerResult(title, beforeContent, afterContent, mode, blockedIssues, extraNode) {
    var out = $('ai-optimizer-output');
    if (!out) return;
    out.hidden = false;
    clear(out);

    var head = el('div', { style: 'display:flex; flex-wrap:wrap; gap:0.5rem; align-items:center; margin-bottom:0.55rem;' });
    head.appendChild(el('span', { className: 'badge badge-yellow' }, title));
    head.appendChild(el('span', { className: 'badge badge-black' }, 'Mode: ' + friendlyMode(mode)));
    head.appendChild(renderFactBadge(blockedIssues));
    out.appendChild(head);

    var grid = el('div', { className: 'ai-compare-grid' });
    var bCard = el('div', { className: 'ai-subcard' });
    bCard.appendChild(el('div', { className: 'nb-label' }, 'Before (Master Profile)'));
    bCard.appendChild(el('pre', { style: 'white-space:pre-wrap; font-family:inherit; font-size:0.86rem; margin-top:0.35rem;' }, beforeContent || '—'));
    var aCard = el('div', { className: 'ai-subcard' });
    aCard.appendChild(el('div', { className: 'nb-label' }, 'After (Tailored & Verified)'));
    aCard.appendChild(el('pre', { style: 'white-space:pre-wrap; font-family:inherit; font-size:0.86rem; margin-top:0.35rem;' }, afterContent || '—'));
    grid.append(bCard, aCard);
    out.appendChild(grid);

    if (blockedIssues && blockedIssues.length) {
      var bBox = el('div', { className: 'nb-alert nb-alert-warn', style: 'margin-top:0.75rem;' });
      bBox.appendChild(el('strong', null, 'Blocked unverified additions: '));
      bBox.appendChild(document.createTextNode(blockedIssues.map(function (i) { return i.message; }).join(' | ')));
      out.appendChild(bBox);
    }
    if (extraNode) out.appendChild(extraNode);

    if (state.optimizedProfile && $('ai-save-reviewed-bar')) {
      $('ai-save-reviewed-bar').hidden = false;
    }
  }

  function formatItems(items, mode) {
    if (!Array.isArray(items) || !items.length) return 'None listed.';
    return items.map(function (it) {
      if (mode === 'exp') {
        return (it.role || 'Role') + ' — ' + (it.company || '') + ' (' + (it.dates || '') + ')\n' + (it.highlights || '');
      }
      return (it.name || 'Project') + (it.tech ? ' [' + it.tech + ']' : '') + '\n' + (it.highlights || '');
    }).join('\n\n');
  }

  async function ensureMasterProfile() {
    if (state.masterProfile) return state.masterProfile;
    try {
      var res = await fetch('/api/profile');
      var data = await res.json();
      if (data && data.exists && data.profile) state.masterProfile = data.profile;
    } catch (e) {}
    return state.masterProfile;
  }

  async function loadVersions() {
    var box = $('ai-versions-list');
    if (!box) return;
    try {
      var res = await fetch('/api/resume-versions');
      var data = await res.json();
      state.versions = (data && data.versions) || [];
    } catch (e) {
      state.versions = [];
    }
    clear(box);
    if (!state.versions.length) {
      box.appendChild(el('div', { className: 'hint' }, 'No targeted resume versions saved yet. Click "Generate & Save Version" above to create one without touching your Master Profile.'));
      return;
    }
    state.versions.forEach(function (v) {
      var row = el('div', { className: 'ai-version-row' });
      var meta = el('div');
      meta.appendChild(el('div', { className: 'nb-label' }, v.version_name || 'Untitled Version'));
      var sub = (v.target_job_title || 'General') + (v.company ? ' · ' + v.company : '') + ' · ATS ' + Math.round(v.ats_score || 0) + '/100 · ' + friendlyMode(v.optimization_mode);
      meta.appendChild(el('div', { className: 'hint' }, sub));
      row.appendChild(meta);

      var actions = el('div', { className: 'ai-btn-row' });
      var cmpBtn = el('button', { type: 'button', className: 'btn btn-xs btn-blue' }, 'Compare vs Master');
      cmpBtn.addEventListener('click', function () { compareVersion(v.id); });
      var openLink = el('a', { href: '/?version=' + encodeURIComponent(v.id), className: 'btn btn-xs btn-yellow' }, 'Open in Builder');
      var delBtn = el('button', { type: 'button', className: 'btn btn-xs btn-pink' }, 'Delete');
      delBtn.addEventListener('click', function () { deleteVersion(v.id); });
      actions.append(cmpBtn, openLink, delBtn);
      row.appendChild(actions);
      box.appendChild(row);
    });
  }

  async function compareVersion(versionId) {
    var box = $('ai-version-compare');
    if (!box) return;
    await ensureMasterProfile();
    try {
      var res = await fetch('/api/resume-versions/' + encodeURIComponent(versionId));
      var data = await res.json();
      if (!res.ok || !data.version) {
        toast('Could not load version details.', 'error');
        return;
      }
      var v = data.version;
      var vc = v.content || {};
      var mp = state.masterProfile || {};
      box.hidden = false;
      clear(box);

      box.appendChild(el('div', { className: 'nb-label', style: 'margin-top:0.85rem;' }, 'Side-by-Side Comparison: Master Profile vs ' + v.version_name));
      var grid = el('div', { className: 'ai-compare-grid' });
      var mCard = el('div', { className: 'ai-subcard' });
      mCard.appendChild(el('div', { className: 'nb-label' }, 'Master Profile (Original)'));
      mCard.appendChild(el('div', { className: 'hint', style: 'margin-top:0.35rem;' }, 'Summary: ' + (mp.summary || 'Not saved yet')));
      mCard.appendChild(el('div', { className: 'hint', style: 'margin-top:0.35rem;' }, 'Skills: ' + ((mp.skills || []).join(', ') || 'None')));
      mCard.appendChild(el('div', { className: 'hint', style: 'margin-top:0.35rem;' }, 'Projects: ' + ((mp.projects || []).map(function (p) { return p.name; }).filter(Boolean).join(', ') || 'None')));

      var vCard = el('div', { className: 'ai-subcard' });
      vCard.appendChild(el('div', { className: 'nb-label' }, v.version_name));
      vCard.appendChild(el('div', { className: 'hint', style: 'margin-top:0.35rem;' }, 'Summary: ' + (vc.summary || 'Empty')));
      vCard.appendChild(el('div', { className: 'hint', style: 'margin-top:0.35rem;' }, 'Skills: ' + ((vc.skills || []).join(', ') || 'None')));
      vCard.appendChild(el('div', { className: 'hint', style: 'margin-top:0.35rem;' }, 'Projects: ' + ((vc.projects || []).map(function (p) { return p.name; }).filter(Boolean).join(', ') || 'None')));

      grid.append(mCard, vCard);
      box.appendChild(grid);
    } catch (e) {
      toast('Comparison failed.', 'error');
    }
  }

  async function deleteVersion(versionId) {
    if (!window.confirm('Delete this resume version? Your Master Profile will not be affected.')) return;
    try {
      var res = await fetch('/api/resume-versions/' + encodeURIComponent(versionId), { method: 'DELETE' });
      if (res.ok) {
        toast('Version deleted.', 'success');
        if ($('ai-version-compare')) $('ai-version-compare').hidden = true;
        loadVersions();
      } else {
        toast('Could not delete version.', 'error');
      }
    } catch (e) {
      toast('Delete failed.', 'error');
    }
  }

  var COACH_STORE_KEY = 'rolecraft_coach_history_v1';
  var coachHistory = [];

  function saveCoachHistory() {
    try {
      sessionStorage.setItem(COACH_STORE_KEY, JSON.stringify(coachHistory.slice(-12)));
    } catch (e) {}
  }

  function loadCoachHistory() {
    try {
      var raw = sessionStorage.getItem(COACH_STORE_KEY);
      if (!raw) return;
      var arr = JSON.parse(raw);
      if (!Array.isArray(arr) || !arr.length) return;
      coachHistory = arr.slice(-12);
      coachHistory.forEach(function (item) {
        if (item.role === 'user') {
          appendCoachMessage('user', item.content);
        } else {
          appendCoachMessage('coach', item.content, item.action_steps || [], item.mode || '', item.example_snippet || '', []);
        }
      });
    } catch (e) {
      coachHistory = [];
    }
  }

  function appendCoachMessage(role, text, actionSteps, modeLabel, exampleSnippet, followUps) {
    var thread = $('ai-coach-thread');
    if (!thread) return;
    var msg = el('div', { className: 'ai-msg ' + (role === 'user' ? 'ai-msg-user' : 'ai-msg-coach') });
    if (modeLabel) {
      var badgeCls = modeLabel.indexOf('ai:') === 0 ? 'badge-green' : 'badge-black';
      var niceLabel = modeLabel.indexOf('ai:') === 0 ? 'Rolecraft AI' : 'Local Smart Coach';
      msg.appendChild(el('span', { className: 'badge ' + badgeCls, style: 'margin-bottom:0.4rem; display:inline-block;' }, niceLabel));
    }
    msg.appendChild(el('div', null, text));
    if (Array.isArray(actionSteps) && actionSteps.length) {
      var ul = el('ul', { style: 'margin:0.45rem 0 0 1.2rem; font-size:0.86rem; line-height:1.5;' });
      actionSteps.forEach(function (st) { ul.appendChild(el('li', null, st)); });
      msg.appendChild(ul);
    }
    if (exampleSnippet) {
      var snipWrap = el('div', { className: 'ai-coach-snippet' });
      var snipHead = el('div', { className: 'ai-coach-snippet-head' });
      snipHead.appendChild(el('span', { className: 'hint', style: 'font-weight:700;' }, 'Copy-ready snippet'));
      var copyBtn = el('button', { type: 'button', className: 'btn btn-xs btn-yellow' }, 'Copy');
      copyBtn.addEventListener('click', function () {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(exampleSnippet).then(function () {
            copyBtn.textContent = 'Copied!';
            setTimeout(function () { copyBtn.textContent = 'Copy'; }, 1500);
          }).catch(function () { toast('Select and copy snippet manually.', 'info'); });
        } else {
          toast('Select and copy snippet manually.', 'info');
        }
      });
      snipHead.appendChild(copyBtn);
      snipWrap.appendChild(snipHead);
      snipWrap.appendChild(el('pre', { className: 'ai-coach-snippet-body' }, exampleSnippet));
      msg.appendChild(snipWrap);
    }
    if (Array.isArray(followUps) && followUps.length) {
      var fuRow = el('div', { className: 'ai-chip-row', style: 'margin-top:0.55rem;' });
      followUps.forEach(function (fp) {
        var chip = el('button', { type: 'button', className: 'btn btn-xs' }, fp);
        chip.addEventListener('click', function () { sendCoach(fp); });
        fuRow.appendChild(chip);
      });
      msg.appendChild(fuRow);
    }
    thread.appendChild(msg);
    thread.scrollTop = thread.scrollHeight;
    return msg;
  }

  async function sendCoach(question) {
    var q = (question || '').trim();
    if (!q) return;
    appendCoachMessage('user', q);
    if ($('ai-coach-input')) $('ai-coach-input').value = '';

    var thread = $('ai-coach-thread');
    var thinking = el('div', { className: 'ai-msg ai-msg-coach ai-msg-thinking', 'aria-live': 'polite' }, 'Thinking with your profile & JD...');
    if (thread) {
      thread.appendChild(thinking);
      thread.scrollTop = thread.scrollHeight;
    }

    var historySnapshot = coachHistory.map(function (h) {
      return { role: h.role, content: h.content };
    });

    var p = jdPayload();
    var data = await postJson('/api/ai/career-coach', {
      question: q,
      job_description: p.job_description,
      target_role: p.target_role,
      company: p.company,
      career_stage: p.career_stage,
      history: historySnapshot
    }, $('btn-ai-coach-send'));

    if (thinking && thinking.parentNode) thinking.parentNode.removeChild(thinking);

    if (data && data.reply) {
      coachHistory.push({ role: 'user', content: q });
      coachHistory.push({
        role: 'assistant',
        content: data.reply,
        action_steps: data.action_steps || [],
        example_snippet: data.example_snippet || '',
        mode: data.mode || 'deterministic'
      });
      saveCoachHistory();
      appendCoachMessage(
        'coach',
        data.reply,
        data.action_steps || [],
        data.mode || 'deterministic',
        data.example_snippet || '',
        data.follow_up_prompts || []
      );
    }
  }

  function bindEvents() {
    var jdSelect = $('ai-saved-jd-select');
    if (jdSelect) {
      jdSelect.addEventListener('change', function () {
        state.jdId = jdSelect.value ? parseInt(jdSelect.value, 10) : null;
      });
    }

    if ($('btn-ai-sample-jd')) {
      $('btn-ai-sample-jd').addEventListener('click', function () {
        if ($('ai-target-role')) $('ai-target-role').value = 'Software Engineer (Backend / Full Stack)';
        if ($('ai-company')) $('ai-company').value = 'Rolecraft Demo Co.';
        if ($('ai-version-name')) $('ai-version-name').value = 'Backend SWE — Tailored Draft';
        if ($('ai-jd-text')) {
          $('ai-jd-text').value =
            'Software Engineer (Backend / Full Stack) at Rolecraft Demo Co.\n\n' +
            'Responsibilities:\n' +
            '- Build and maintain clean RESTful APIs using Python and Flask.\n' +
            '- Design relational SQL schemas and write fast, reliable queries.\n' +
            '- Collaborate with frontend developers using JavaScript, React, and Git.\n\n' +
            'Required Skills:\n' +
            '- Proficiency in Python, Flask, SQL, JavaScript, and Git.\n' +
            '- Experience building end-to-end web projects or APIs.\n\n' +
            'Preferred / Bonus:\n' +
            '- Nice to have: PostgreSQL, Docker, automated testing, cloud deployment.';
        }
        setStatus('Sample JD loaded! Press Analyze Job Description (or Ctrl+Enter) to explore your matches.');
        toast('Sample JD loaded — ready to analyze!', 'success');
      });
    }

    if ($('ai-jd-text')) {
      $('ai-jd-text').addEventListener('keydown', function (e) {
        if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && $('btn-ai-analyze-jd')) {
          e.preventDefault();
          $('btn-ai-analyze-jd').click();
        }
      });
    }

    if ($('btn-ai-clear-jd')) {
      $('btn-ai-clear-jd').addEventListener('click', function () {
        ['ai-jd-text', 'ai-target-role', 'ai-company', 'ai-version-name'].forEach(function (id) {
          if ($(id)) $(id).value = '';
        });
        state.jdId = null;
        setStatus('Cleared.');
      });
    }

    if ($('btn-ai-analyze-jd')) {
      $('btn-ai-analyze-jd').addEventListener('click', async function () {
        var data = await postJson('/api/ai/analyze-job', jdPayload(), $('btn-ai-analyze-jd'));
        if (!data) return;
        state.jdId = data.jd_id || state.jdId;
        renderAnalysis(data);
        setStatus('Job description analyzed and saved.');
        toast('JD analysis complete.', 'success');
      });
    }

    if ($('btn-ai-optimize-full')) {
      $('btn-ai-optimize-full').addEventListener('click', async function () {
        await ensureMasterProfile();
        var data = await postJson('/api/ai/optimize-resume', jdPayload(), $('btn-ai-optimize-full'));
        if (!data) return;
        state.jdId = data.jd_id || state.jdId;
        state.optimizedProfile = data.optimized_profile || null;
        var beforeSum = (state.masterProfile && state.masterProfile.summary) || 'Master profile summary';
        var afterSum = (data.optimized_profile && data.optimized_profile.summary) || '';
        var deltaBox = el('div', { className: 'ai-subcard', style: 'margin-top:0.75rem;' });
        deltaBox.appendChild(el('div', { className: 'nb-label' }, 'ATS Score Delta'));
        deltaBox.appendChild(el('div', { className: 'hint' },
          'ATS: ' + (data.ats_before ? data.ats_before.total_score : 0) + ' → ' + (data.ats_after ? data.ats_after.total_score : 0) +
          ' | Semantic: ' + (data.semantic_before ? data.semantic_before.overall_score : 0) + ' → ' + (data.semantic_after ? data.semantic_after.overall_score : 0)
        ));
        renderOptimizerResult(
          'Full Resume Optimization',
          beforeSum,
          afterSum,
          data.optimization_mode,
          (data.fact_validation && data.fact_validation.issues) || [],
          deltaBox
        );
        if (data.semantic_after) renderAts(data.semantic_after);
        setStatus('Optimization complete. Review before saving as a new version.');
        toast('Resume optimized without touching Master Profile.', 'success');
      });
    }

    if ($('btn-ai-save-version')) {
      $('btn-ai-save-version').addEventListener('click', async function () {
        var data = await postJson('/api/ai/generate-version', jdPayload(), $('btn-ai-save-version'));
        if (!data || !data.version) return;
        toast('Saved new version: ' + data.version.version_name, 'success');
        setStatus('Saved independent resume version #' + data.version.id + '.');
        loadVersions();
      });
    }

    if ($('btn-save-reviewed-version')) {
      $('btn-save-reviewed-version').addEventListener('click', async function () {
        if (!state.optimizedProfile) return;
        var p = jdPayload();
        p.content = state.optimizedProfile;
        var data = await postJson('/api/ai/generate-version', p, $('btn-save-reviewed-version'));
        if (!data || !data.version) return;
        toast('Reviewed changes saved as "' + data.version.version_name + '".', 'success');
        loadVersions();
      });
    }

    if ($('btn-rw-summary')) {
      $('btn-rw-summary').addEventListener('click', async function () {
        var data = await postJson('/api/ai/rewrite-summary', jdPayload(), $('btn-rw-summary'));
        if (!data) return;
        await ensureMasterProfile();
        state.optimizedProfile = Object.assign({}, state.masterProfile || {}, { summary: data.after });
        renderOptimizerResult('Summary Rewrite', data.before, data.after, data.mode, data.blocked_issues || []);
      });
    }

    if ($('btn-rw-experience')) {
      $('btn-rw-experience').addEventListener('click', async function () {
        var data = await postJson('/api/ai/rewrite-experience', jdPayload(), $('btn-rw-experience'));
        if (!data) return;
        await ensureMasterProfile();
        state.optimizedProfile = Object.assign({}, state.masterProfile || {}, { experience: data.after });
        renderOptimizerResult('Experience Rewrite', formatItems(data.before, 'exp'), formatItems(data.after, 'exp'), data.mode, data.blocked_issues || []);
      });
    }

    if ($('btn-rw-projects')) {
      $('btn-rw-projects').addEventListener('click', async function () {
        var data = await postJson('/api/ai/optimize-projects', jdPayload(), $('btn-rw-projects'));
        if (!data) return;
        await ensureMasterProfile();
        state.optimizedProfile = Object.assign({}, state.masterProfile || {}, { projects: data.after });
        renderOptimizerResult('Project Optimization', formatItems(data.before, 'proj'), formatItems(data.after, 'proj'), data.mode, data.blocked_issues || []);
      });
    }

    if ($('btn-rw-skills')) {
      $('btn-rw-skills').addEventListener('click', async function () {
        var data = await postJson('/api/ai/optimize-skills', jdPayload(), $('btn-rw-skills'));
        if (!data) return;
        await ensureMasterProfile();
        state.optimizedProfile = Object.assign({}, state.masterProfile || {}, { skills: data.prioritized_skills || [] });
        var catBox = el('div', { className: 'ai-compare-grid', style: 'margin-top:0.75rem;' });
        var cats = data.categorized || {};
        catBox.appendChild(chipGroup('Languages', cats.programming_languages || [], 'badge-yellow', 'None'));
        catBox.appendChild(chipGroup('Frameworks & Libraries', cats.frameworks_libraries || [], 'badge-blue', 'None'));
        catBox.appendChild(chipGroup('Databases & Tools', cats.databases_and_tools || [], 'badge-green', 'None'));
        catBox.appendChild(chipGroup('Soft & Other', cats.soft_and_other || [], 'badge-purple', 'None'));
        renderOptimizerResult(
          'Skills Optimization',
          (data.before || []).join(', '),
          (data.prioritized_skills || []).join(', '),
          data.mode,
          [],
          catBox
        );
      });
    }

    if ($('btn-ai-run-ats')) {
      $('btn-ai-run-ats').addEventListener('click', async function () {
        var p = jdPayload();
        p.weights = readWeights();
        var data = await postJson('/api/ai/ats-analysis', p, $('btn-ai-run-ats'));
        if (!data) return;
        renderAts(data);
        toast('Semantic ATS report updated.', 'success');
      });
    }

    if ($('btn-refresh-versions')) {
      $('btn-refresh-versions').addEventListener('click', loadVersions);
    }

    if ($('ai-coach-form')) {
      $('ai-coach-form').addEventListener('submit', function (e) {
        e.preventDefault();
        sendCoach(($('ai-coach-input') || {}).value);
      });
    }

    if ($('btn-ai-coach-clear')) {
      $('btn-ai-coach-clear').addEventListener('click', function () {
        coachHistory = [];
        try { sessionStorage.removeItem(COACH_STORE_KEY); } catch (e) {}
        var thread = $('ai-coach-thread');
        if (thread) {
          clear(thread);
          thread.appendChild(el('div', { className: 'ai-msg ai-msg-coach' }, 'Fresh chat started! Ask about your strengths, rewrite a bullet, practice an interview question, draft a cold DM, or build a 7-day plan.'));
        }
        toast('Career Coach chat cleared.', 'info');
      });
    }

    document.querySelectorAll('.ai-coach-prompt').forEach(function (chip) {
      chip.addEventListener('click', function () {
        sendCoach(chip.getAttribute('data-q'));
      });
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    bindEvents();
    loadCoachHistory();
    ensureMasterProfile();
    loadVersions();
  });
})();
