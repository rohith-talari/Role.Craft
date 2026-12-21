/* Rolecraft Resume Audit & ATS Intelligence UI Logic (strictly XSS-safe DOM builders) */
(function () {
  'use strict';

  var form = document.getElementById('audit-form');
  if (!form) return;

  var currentReport = null;
  var lastOptimized = null;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function tierClass(score) {
    if (score >= 78) return 'is-strong';
    if (score >= 50) return 'is-mid';
    return 'is-low';
  }

  function makeChipBox(title, items, chipCls, emptyText) {
    var box = el('div', 'intel-box');
    box.append(el('div', 'intel-box-title', title + ' (' + items.length + ')'));
    if (!items.length) {
      box.append(el('span', 'hint', emptyText || 'None'));
      return box;
    }
    var grp = el('div', 'jd-kw-group');
    items.forEach(function (txt) {
      grp.append(el('span', 'kw-chip ' + chipCls, txt));
    });
    box.append(grp);
    return box;
  }

  function renderReport(report, shouldScroll) {
    currentReport = report;
    document.getElementById('audit-empty-state').hidden = true;
    document.getElementById('audit-results').hidden = false;

    // Header metadata + View File / Open in Builder / Extracted Text
    var rTitle = document.getElementById('audit-report-title');
    var rSub = document.getElementById('audit-report-sub');
    var fileBtn = document.getElementById('audit-open-file-btn');
    var builderBtn = document.getElementById('audit-open-builder-btn');
    var extDetails = document.getElementById('audit-extracted-details');
    var extText = document.getElementById('audit-extracted-text');
    if (rTitle) rTitle.textContent = report.resume_label || ('Audit Report #' + report.id);
    if (rSub) {
      var dateStr = report.created_at ? String(report.created_at).slice(0, 10) : '';
      rSub.textContent = 'Source: ' + (report.resume_source || 'upload') + (dateStr ? ' \u2022 ' + dateStr : '') + (report.storage_object_key ? ' \u2022 File stored privately' : '');
    }
    if (fileBtn) {
      if (report.storage_object_key || report.resume_text) {
        fileBtn.href = '/api/audit/reports/' + report.id + '/file';
        fileBtn.textContent = report.storage_object_key ? 'Open Original File' : 'View Extracted Text';
        fileBtn.hidden = false;
      } else {
        fileBtn.hidden = true;
      }
    }
    if (builderBtn) {
      var linkedVerId = report.optimized_version_id || report.resume_version_id;
      if (linkedVerId) {
        builderBtn.href = '/?version=' + linkedVerId;
        builderBtn.hidden = false;
      } else {
        builderBtn.hidden = true;
      }
    }
    if (extDetails && extText) {
      if (report.resume_text && report.resume_text.trim()) {
        extText.textContent = report.resume_text;
        extDetails.open = false;
        extDetails.hidden = false;
      } else {
        extText.textContent = '';
        extDetails.hidden = true;
      }
    }

    var jd = report.jd_compatibility || {};
    var ats = report.ats_validation || {};
    var hasJd = Array.isArray(jd.breakdown) && jd.breakdown.length > 0;

    // Score 1: JD Compatibility
    var jdBox = document.getElementById('audit-jd-box');
    var jdScore = hasJd ? Math.round(jd.score || 0) : 0;
    jdBox.className = 'score-box ' + (hasJd ? tierClass(jdScore) : 'is-mid');
    document.getElementById('audit-jd-num').textContent = hasJd ? String(jdScore) : 'N/A';
    document.getElementById('audit-jd-label').textContent = jd.label || (hasJd ? 'Evaluated' : 'No JD');
    document.getElementById('audit-jd-disclaimer').textContent = jd.disclaimer || '';

    // Score 2: ATS Compatibility
    var atsBox = document.getElementById('audit-ats-box');
    var atsScore = Math.round(ats.score || 0);
    atsBox.className = 'score-box ' + tierClass(atsScore);
    document.getElementById('audit-ats-num').textContent = String(atsScore);
    document.getElementById('audit-ats-label').textContent = ats.label || 'Evaluated';
    var confPct = Math.round(((ats.extraction_confidence !== undefined ? ats.extraction_confidence : 0.9) * 100));
    document.getElementById('audit-ats-confidence').textContent = 'Extraction confidence: ' + confPct + '%';

    // OCR Alert for scanned PDFs
    var ocrAlert = document.getElementById('audit-ocr-alert');
    if (ats.ocr_needed) {
      ocrAlert.hidden = false;
      ocrAlert.textContent = 'OCR Required: This PDF appears scanned or image-based (extraction confidence ' + confPct + '%). Export as a text-selectable PDF or DOCX for accurate auditing.';
    } else {
      ocrAlert.hidden = true;
    }

    // JD Details Card
    var jdDetails = document.getElementById('audit-jd-details');
    if (hasJd) {
      jdDetails.hidden = false;
      var bdWrap = document.getElementById('audit-jd-breakdown');
      bdWrap.replaceChildren();
      jd.breakdown.forEach(function (dim) {
        var pct = dim.max ? Math.round((dim.score / dim.max) * 100) : 0;
        var row = el('div', 'ats-dim-row');
        var top = el('div', 'flex flex-between items-center');
        top.append(el('strong', '', dim.label), el('span', 'font-mono', dim.score + '/' + dim.max));
        var track = el('div', 'ats-dim-track');
        var bar = el('div', 'ats-dim-fill' + (pct >= 75 ? ' is-strong' : (pct < 45 ? ' is-low' : '')));
        bar.style.width = pct + '%';
        track.append(bar);
        row.append(top, track, el('div', 'hint', dim.explanation));
        bdWrap.append(row);
      });

      var buckets = document.getElementById('audit-skill-buckets');
      buckets.replaceChildren();
      buckets.append(makeChipBox('Matched Skills', jd.matched_skills || [], 'kw-match', 'None detected'));
      var semLabels = (jd.semantic_matches || []).map(function (m) {
        return m.candidate_skill + ' \u2192 ' + m.jd_skill;
      });
      buckets.append(makeChipBox('Partially Matched (Related)', semLabels, 'kw-sem', 'None'));
      buckets.append(makeChipBox('Not Detected in Resume', jd.missing_skills || [], 'kw-miss', 'None'));
      var prefLabels = (jd.preferred_skills || []).map(function (p) {
        return (p.status === 'exact' ? '\u2713 ' : '') + p.skill;
      });
      buckets.append(makeChipBox('Preferred Skills', prefLabels, 'kw-sem', 'None'));

      var weakWrap = document.getElementById('audit-weak-sections');
      weakWrap.replaceChildren();
      if (jd.weak_sections && jd.weak_sections.length) {
        weakWrap.append(el('div', 'intel-box-title', 'Weak Resume Sections'));
        var ul = el('ul', 'tips-list');
        jd.weak_sections.forEach(function (w) {
          var li = el('li');
          li.append(el('span', '', '!'), el('span', '', w));
          ul.append(li);
        });
        weakWrap.append(ul);
      }
    } else {
      jdDetails.hidden = true;
    }

    // ATS Validation Breakdown
    var catWrap = document.getElementById('audit-ats-categories');
    catWrap.replaceChildren();
    (ats.categories || []).forEach(function (cat) {
      var pct = cat.max ? Math.round((cat.score / cat.max) * 100) : 0;
      var row = el('div', 'ats-dim-row');
      var top = el('div', 'flex flex-between items-center');
      top.append(el('strong', '', cat.label), el('span', 'font-mono', cat.score + '/' + cat.max));
      var track = el('div', 'ats-dim-track');
      var bar = el('div', 'ats-dim-fill' + (pct >= 75 ? ' is-strong' : (pct < 45 ? ' is-low' : '')));
      bar.style.width = pct + '%';
      track.append(bar);
      row.append(top, track);
      catWrap.append(row);
    });

    var issuesWrap = document.getElementById('audit-issues-wrap');
    issuesWrap.replaceChildren();
    var allIssues = ats.issues || [];
    if (allIssues.length) {
      issuesWrap.append(el('div', 'intel-box-title', 'Detected Issues (' + allIssues.length + ')'));
      var iul = el('ul', 'tips-list');
      allIssues.forEach(function (iss) {
        var li = el('li');
        var badge = el('span', 'badge ' + (iss.severity === 'critical' ? 'badge-pink' : 'badge-yellow'), iss.severity);
        li.append(badge, el('span', '', iss.category + ': ' + iss.message));
        iul.append(li);
      });
      issuesWrap.append(iul);
    } else {
      var ok = el('div', 'nb-alert nb-alert-ok');
      ok.textContent = 'No critical ATS parsing or formatting issues detected.';
      issuesWrap.append(ok);
    }
    document.getElementById('audit-ats-disclaimer').textContent = ats.disclaimer || '';

    // Selectable Recommendations Checklist
    var recsWrap = document.getElementById('audit-recs-list');
    recsWrap.replaceChildren();
    var recs = report.recommendations || [];
    if (!recs.length) {
      recsWrap.append(el('span', 'hint', 'No additional recommendations flagged.'));
    } else {
      recs.forEach(function (rec) {
        var label = el('label', 'version-item');
        label.style.cursor = 'pointer';
        var left = el('div', 'flex items-center');
        var cb = el('input');
        cb.type = 'checkbox';
        cb.value = rec.id;
        cb.checked = Boolean(rec.selected);
        cb.dataset.recId = rec.id;
        var textWrap = el('div');
        textWrap.append(el('strong', '', rec.title), el('div', 'hint', rec.action));
        left.append(cb, textWrap);
        var sev = el('span', 'badge ' + (rec.severity === 'critical' ? 'badge-pink' : (rec.severity === 'high' ? 'badge-yellow' : 'badge-blue')), rec.category);
        label.append(left, sev);
        recsWrap.append(label);
      });
    }
    if (shouldScroll) {
      var anchor = document.getElementById('audit-results-anchor');
      if (anchor) anchor.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function refreshHistory() {
    var listEl = document.getElementById('audit-report-list');
    fetch('/api/audit/reports')
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        var reports = data.reports || [];
        listEl.replaceChildren();
        if (!reports.length) {
          listEl.append(el('span', 'hint', 'No saved audit reports yet.'));
          return;
        }
        reports.forEach(function (rep) {
          var row = el('div', 'version-item');
          var info = el('div');
          info.append(el('strong', '', rep.resume_label));
          info.append(el('div', 'version-meta',
            'JD: ' + Math.round(rep.jd_match_score || 0) + '/100 \u2022 ATS: ' +
            Math.round(rep.ats_score || 0) + '/100 \u2022 ' + rep.resume_source
          ));
          var actions = el('div', 'flex flex-wrap');
          var viewBtn = el('button', 'btn btn-xs btn-blue', 'View');
          viewBtn.type = 'button';
          viewBtn.addEventListener('click', function () {
            viewBtn.disabled = true;
            viewBtn.textContent = 'Loading...';
            fetch('/api/audit/reports/' + rep.id)
              .then(safeParseJsonResp)
              .then(function (res) {
                if (res.ok && res.body && res.body.report) {
                  document.getElementById('audit-compare-card').hidden = true;
                  renderReport(res.body.report, true);
                  if (window.showToast) window.showToast('Loaded audit report #' + rep.id, 'info');
                } else {
                  if (window.showToast) window.showToast((res.body && res.body.error) || 'Could not load audit report.', 'error');
                }
              })
              .catch(function () {
                if (window.showToast) window.showToast('Network error loading audit report.', 'error');
              })
              .finally(function () {
                viewBtn.disabled = false;
                viewBtn.textContent = 'View';
              });
          });
          if (rep.storage_object_key || rep.resume_source === 'upload') {
            var fileLink = el('a', 'btn btn-xs btn-yellow', 'File');
            fileLink.href = '/api/audit/reports/' + rep.id + '/file';
            fileLink.target = '_blank';
            fileLink.rel = 'noopener noreferrer';
            actions.append(viewBtn, fileLink);
          } else {
            actions.append(viewBtn);
          }
          var verLinkId = rep.optimized_version_id || rep.resume_version_id;
          if (verLinkId) {
            var bLink = el('a', 'btn btn-xs btn-green', 'Builder');
            bLink.href = '/?version=' + verLinkId;
            actions.append(bLink);
          }
          var delBtn = el('button', 'btn btn-xs btn-pink', 'Delete');
          delBtn.type = 'button';
          delBtn.addEventListener('click', function () {
            delBtn.disabled = true;
            fetch('/api/audit/reports/' + rep.id, { method: 'DELETE' })
              .then(function (r) {
                if (r.ok) {
                  if (currentReport && currentReport.id === rep.id) {
                    currentReport = null;
                    document.getElementById('audit-results').hidden = true;
                    document.getElementById('audit-compare-card').hidden = true;
                    document.getElementById('audit-empty-state').hidden = false;
                  }
                  if (window.showToast) window.showToast('Audit report deleted.', 'info');
                } else {
                  if (window.showToast) window.showToast('Could not delete audit report.', 'error');
                }
                refreshHistory();
              });
          });
          actions.append(delBtn);
          row.append(info, actions);
          listEl.append(row);
        });
      })
      .catch(function () {});
  }

  // Keep uploaded file and saved resume selector mutually exclusive
  var fileEl = document.getElementById('resume_file');
  var savedSelEl = document.getElementById('saved_resume_select');
  if (fileEl && savedSelEl) {
    fileEl.addEventListener('change', function () {
      if (fileEl.files && fileEl.files.length > 0) savedSelEl.value = '';
    });
    savedSelEl.addEventListener('change', function () {
      if (savedSelEl.value) fileEl.value = '';
    });
  }

  function safeParseJsonResp(r) {
    return r.text().then(function (txt) {
      var parsed = {};
      try { parsed = txt ? JSON.parse(txt) : {}; } catch (e) { parsed = { error: 'Server error (HTTP ' + r.status + '). Please try again.' }; }
      return { ok: r.ok, status: r.status, body: parsed };
    });
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var fileInput = document.getElementById('resume_file');
    var savedSelect = document.getElementById('saved_resume_select').value;
    var jdText = document.getElementById('audit_jd').value.trim();
    var jdId = document.getElementById('saved_jd_select').value;
    var btn = document.getElementById('btn-run-audit');

    var hasFile = fileInput.files && fileInput.files.length > 0;
    if (!hasFile && !savedSelect) {
      if (window.showToast) window.showToast('Upload a PDF/DOCX file or select a saved resume.', 'error');
      return;
    }

    btn.disabled = true;
    btn.textContent = 'Analyzing...';
    document.getElementById('audit-compare-card').hidden = true;

    var reqPromise;
    if (hasFile) {
      var fd = new FormData();
      fd.append('resume_file', fileInput.files[0]);
      fd.append('job_description', jdText);
      if (jdId) fd.append('jd_id', jdId);
      reqPromise = fetch('/api/audit/analyze', { method: 'POST', body: fd });
    } else {
      var payload = { job_description: jdText, jd_id: jdId || null };
      if (savedSelect === 'master') payload.use_master = true;
      else if (savedSelect.startsWith('ver:')) payload.resume_version_id = parseInt(savedSelect.slice(4), 10);
      reqPromise = fetch('/api/audit/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
    }

    reqPromise
      .then(safeParseJsonResp)
      .then(function (res) {
        if (!res.ok) {
          if (res.status !== 402 && window.showToast) window.showToast(res.body.error || 'Audit failed.', 'error');
          return;
        }
        renderReport(res.body.report);
        refreshHistory();
        if (window.showToast) window.showToast('Resume Audit complete!', 'success');
      })
      .catch(function () {
        if (window.showToast) window.showToast('Audit request failed.', 'error');
      })
      .finally(function () {
        btn.disabled = false;
        btn.textContent = 'Analyze Resume';
      });
  });

  document.getElementById('btn-reset-audit').addEventListener('click', function () {
    form.reset();
    document.getElementById('audit-results').hidden = true;
    document.getElementById('audit-compare-card').hidden = true;
    document.getElementById('audit-empty-state').hidden = false;
    currentReport = null;
    lastOptimized = null;
  });

  function fillExportForm(profile) {
    document.getElementById('opt_exp_template').value = profile.template || 'executive';
    document.getElementById('opt_exp_accent').value = profile.accent || 'yellow';
    document.getElementById('opt_exp_name').value = profile.name || '';
    document.getElementById('opt_exp_title').value = profile.title || '';
    document.getElementById('opt_exp_email').value = profile.email || '';
    document.getElementById('opt_exp_phone').value = profile.phone || '';
    document.getElementById('opt_exp_location').value = profile.location || '';
    document.getElementById('opt_exp_linkedin').value = profile.linkedin || '';
    document.getElementById('opt_exp_portfolio').value = profile.portfolio || '';
    document.getElementById('opt_exp_summary').value = profile.summary || '';
    document.getElementById('opt_exp_skills').value = Array.isArray(profile.skills) ? profile.skills.join(', ') : (profile.skills || '');
    document.getElementById('opt_exp_experience_json').value = JSON.stringify(profile.experience || []);
    document.getElementById('opt_exp_education_json').value = JSON.stringify(profile.education || []);
    document.getElementById('opt_exp_projects_json').value = JSON.stringify(profile.projects || []);
    document.getElementById('opt_exp_certifications').value = profile.certifications || '';
    document.getElementById('opt_exp_languages').value = profile.languages || '';
  }

  document.getElementById('btn-optimize-audit').addEventListener('click', function () {
    if (!currentReport) return;
    var btn = document.getElementById('btn-optimize-audit');
    var selected = Array.prototype.map.call(
      document.querySelectorAll('#audit-recs-list input[type="checkbox"]:checked'),
      function (cb) { return cb.value; }
    );
    btn.disabled = true;
    btn.textContent = 'Optimizing...';

    fetch('/api/audit/optimize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ report_id: currentReport.id, selected_recommendations: selected })
    })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
      .then(function (res) {
        if (!res.ok) {
          if (window.showToast) window.showToast(res.body.error || 'Optimization failed.', 'error');
          return;
        }
        lastOptimized = res.body;
        var before = res.body.before_report;
        var after = res.body.after_report;

        document.getElementById('audit-compare-card').hidden = false;
        document.getElementById('audit-compare-mode').textContent = res.body.optimization_mode || 'deterministic';
        document.getElementById('cmp-jd-delta').textContent =
          Math.round(before.jd_match_score || 0) + ' \u2192 ' + Math.round(after.jd_match_score || 0) + ' / 100';
        document.getElementById('cmp-ats-delta').textContent =
          Math.round(before.ats_score || 0) + ' \u2192 ' + Math.round(after.ats_score || 0) + ' / 100';

        var notesEl = document.getElementById('audit-opt-notes');
        notesEl.replaceChildren();
        (res.body.optimization_notes || []).forEach(function (n) {
          var li = el('li', 'tip-ok');
          li.append(el('span', '', '\u2713'), el('span', '', n));
          notesEl.append(li);
        });

        refreshHistory();
        if (window.showToast) window.showToast('Saved new optimized version! Original untouched.', 'success');
      })
      .catch(function () {
        if (window.showToast) window.showToast('Optimization request failed.', 'error');
      })
      .finally(function () {
        btn.disabled = false;
        btn.textContent = 'Optimize My Resume';
      });
  });

  document.getElementById('btn-export-opt-pdf').addEventListener('click', function () {
    if (!lastOptimized || !lastOptimized.optimized_profile) return;
    fillExportForm(lastOptimized.optimized_profile);
    var ef = document.getElementById('opt-export-form');
    ef.action = '/generate_pdf';
    ef.submit();
  });

  document.getElementById('btn-export-opt-docx').addEventListener('click', function () {
    if (!lastOptimized || !lastOptimized.optimized_profile) return;
    fillExportForm(lastOptimized.optimized_profile);
    var ef = document.getElementById('opt-export-form');
    ef.action = '/generate_docx';
    ef.submit();
  });

  document.getElementById('btn-reaudit-opt').addEventListener('click', function () {
    if (!lastOptimized || !lastOptimized.after_report) return;
    renderReport(lastOptimized.after_report);
    if (window.showToast) window.showToast('Displaying full audit of optimized version.', 'info');
  });

  refreshHistory();

  // Support deep-linking from Account page: /resume-audit?report=<id>
  try {
    var rpId = new URLSearchParams(window.location.search).get('report');
    if (rpId && /^\d+$/.test(rpId)) {
      fetch('/api/audit/reports/' + rpId)
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (res) {
          if (res && res.report) {
            renderReport(res.report);
            if (window.showToast) window.showToast('Loaded audit report #' + rpId, 'info');
          }
        })
        .catch(function () {});
    }
  } catch (e) {}
})();
