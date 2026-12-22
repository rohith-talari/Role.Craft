/* Rolecraft Interactive Builder: Live Preview, Draft Auto-Save, ATS Audit & Accessible Validation */
(function () {
  'use strict';

  var form = document.getElementById('resume-form');
  if (!form) return;

  var STORAGE_KEY = 'rolecraft_draft_v3';

  var ACCENT_HEX = {
    yellow: '#FFD23F',
    pink: '#FF6B6B',
    blue: '#74B9FF',
    green: '#88D498',
    purple: '#B8A9FA',
    orange: '#FFA552'
  };

  var SAMPLE_DATA = {
    template: 'executive',
    accent: 'yellow',
    name: 'Rohith',
    title: 'Student Software Engineer (AIML)',
    email: 'rohith@example.com',
    phone: '+91 9876543210',
    location: 'Hyderabad, Telangana',
    linkedin: 'linkedin.com/in/rohith',
    portfolio: 'github.com/rohith',
    summary: 'Student Software Engineer pursuing B.Tech in Computer Science Engineering (AIML) with strong skills in Python, C++, Java, and Machine Learning. Experienced in building scalable AI/ML systems using PyTorch, FastAPI, Docker, SQL, and Git with strong foundations in DSA, algorithm design, and data preprocessing.',
    skills: [
      'Python', 'C++', 'Java', 'PyTorch', 'FastAPI', 'Docker',
      'Machine Learning', 'Data Preprocessing', 'Model Evaluation',
      'PostgreSQL', 'SQL', 'LangChain', 'React', 'TypeScript',
      'Git', 'DSA', 'Algorithm Design', 'Problem Solving', 'Communication'
    ],
    certifications: 'AWS Certified Machine Learning – Specialty (Sample)\nDeepLearning.AI Machine Learning Specialization (Coursera)\nGoogle Cloud Professional Data Engineer Certificate (Sample)\nTensorFlow Developer Certificate (DeepLearning.AI)',
    languages: 'English (Fluent), Hindi (Conversational), Telugu (Native)',
    job_description: 'Seeking a Software Engineer Intern / AI-ML Developer with hands-on skills in Python, C++, Java, Machine Learning, PyTorch, FastAPI, Docker, SQL, PostgreSQL, React, TypeScript, LangChain, Git, DSA, Data Preprocessing, Model Evaluation, Problem Solving, and Communication.',
    experience: [
      {
        role: 'Python & Data Automation Intern',
        company: 'BrightPath Systems',
        location: 'Hyderabad, Telangana',
        dates: 'May 2025 - Jul 2025',
        highlights: 'Developed Python scripts and SQL queries using Git version control to parse, clean, and preprocess 50k+ daily CSV and JSON records.\nAutomated validation checks and model evaluation reports, reducing manual data review time by 40%.'
      },
      {
        role: 'Student Technical Coordinator',
        company: 'AI & Coding Club, SRMIST',
        location: 'Tiruchirappalli, Tamil Nadu',
        dates: 'Aug 2024 - Present',
        highlights: 'Led 12+ hands-on peer workshops on Python, C++, DSA, Java fundamentals, and Machine Learning with PyTorch.\nReviewed 150+ student code submissions on Git and mentored teams on algorithm design and communication.'
      }
    ],
    education: [
      {
        degree: 'B.Tech in Computer Science Engineering (Specialization in Artificial Intelligence and Machine Learning)',
        school: 'SRM Institute of Science and Technology, Tiruchirappalli, Tamil Nadu, India',
        dates: '2024 - Present',
        details: 'Relevant Coursework: Data Structures & Algorithms, Operating Systems, Machine Learning, SQL'
      }
    ],
    projects: [
      {
        name: 'Distributed Log Anomaly Detection Engine',
        tech: 'Python, PyTorch, Apache Kafka, FastAPI, Docker',
        link: 'github.com/rohith/log-anomaly-engine',
        highlights: 'Architected a real-time streaming pipeline ingesting 100k+ structured service logs per minute to detect anomalous latency spikes using an autoencoder model.\nContainerized inference APIs with FastAPI and Docker, cutting incident triage time by 45% across simulated microservice workloads.'
      },
      {
        name: 'Adaptive RAG Research Copilot',
        tech: 'Python, LangChain, PostgreSQL, React, TypeScript',
        link: 'github.com/rohith/rag-research-copilot',
        highlights: 'Built a hybrid retrieval-augmented generation assistant combining lexical search with dense vector embeddings for cited answers over technical PDFs.\nImplemented automated model evaluation tracking faithfulness and recall@k across 500+ benchmark queries.'
      },
      {
        name: 'Autonomous Traffic Flow Optimizer',
        tech: 'C++, Python, Reinforcement Learning, OpenCV',
        link: 'github.com/rohith/traffic-flow-rl',
        highlights: 'Designed a multi-agent reinforcement learning simulation that dynamically tunes intersection signal timing based on computer-vision vehicle density estimates.\nReduced average simulated intersection wait times by 28% compared with fixed-cycle baseline controllers.'
      }
    ]
  };

  /* --- DOM Helpers (strictly safe textContent creation) --- */
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function splitBullets(text) {
    if (!text) return [];
    return String(text)
      .split(/\r?\n/)
      .map(function (l) { return l.replace(/^\s*[-•*]\s*/, '').trim(); })
      .filter(Boolean);
  }

  /* --- Skill Chips State --- */
  var skills = [];
  var skillInput = document.getElementById('skill-input');
  var skillTagsWrap = document.getElementById('skill-tags');
  var skillsHidden = document.getElementById('skills_hidden');
  var skillsCountBadge = document.getElementById('skills-count-badge');

  function syncSkillsField() {
    skillsHidden.value = skills.join(', ');
    skillsCountBadge.textContent = skills.length + (skills.length === 1 ? ' skill' : ' skills');
    skillTagsWrap.replaceChildren();
    skills.forEach(function (skill, idx) {
      var chip = el('span', 'skill-chip');
      chip.append(document.createTextNode(skill + ' '));
      var btn = el('button', '', '\u00D7');
      btn.type = 'button';
      btn.setAttribute('aria-label', 'Remove ' + skill);
      btn.addEventListener('click', function () {
        skills.splice(idx, 1);
        syncSkillsField();
        scheduleUpdate();
      });
      chip.append(btn);
      skillTagsWrap.append(chip);
    });
  }

  function addSkillsFromString(raw) {
    if (!raw) return false;
    var added = false;
    raw.split(/[,;\n]+/).forEach(function (part) {
      var s = part.trim();
      if (!s) return;
      var exists = skills.some(function (k) { return k.toLowerCase() === s.toLowerCase(); });
      if (!exists) {
        skills.push(s);
        added = true;
      }
    });
    if (added) {
      syncSkillsField();
      scheduleUpdate();
    }
    return added;
  }

  document.getElementById('btn-add-skill').addEventListener('click', function () {
    if (addSkillsFromString(skillInput.value)) {
      skillInput.value = '';
    }
    skillInput.focus();
  });

  skillInput.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.isComposing) {
      e.preventDefault();
      if (addSkillsFromString(skillInput.value)) {
        skillInput.value = '';
      }
    }
  });

  document.querySelectorAll('[data-add-skill]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var sk = btn.getAttribute('data-add-skill');
      if (addSkillsFromString(sk) && window.showToast) {
        window.showToast('Added ' + sk, 'success');
      }
    });
  });

  /* --- Dynamic Repeatable Entries --- */
  var expList = document.getElementById('experience-list');
  var eduList = document.getElementById('education-list');
  var projList = document.getElementById('project-list');

  function createField(labelText, inputTag, placeholder, value, rows) {
    var wrap = el('div', 'field');
    var label = el('label', 'nb-label', labelText);
    var ctrl = document.createElement(inputTag);
    ctrl.className = inputTag === 'textarea' ? 'nb-textarea' : 'nb-input';
    if (inputTag === 'input') ctrl.type = 'text';
    if (inputTag === 'textarea') ctrl.rows = rows || 3;
    ctrl.placeholder = placeholder || '';
    ctrl.value = value || '';
    var id = 'dyn_' + Math.random().toString(36).slice(2, 9);
    ctrl.id = id;
    label.htmlFor = id;
    ctrl.addEventListener('input', scheduleUpdate);
    wrap.append(label, ctrl);
    return { wrap: wrap, ctrl: ctrl };
  }

  function addEntryCard(container, labelText, fieldsConfig, values) {
    var card = el('div', 'entry-card');
    var top = el('div', 'entry-card-top');
    top.append(el('span', 'entry-card-label', labelText));

    var removeBtn = el('button', 'btn btn-xs btn-pink', 'Remove');
    removeBtn.type = 'button';
    removeBtn.addEventListener('click', function () {
      card.remove();
      scheduleUpdate();
    });
    top.append(removeBtn);
    card.append(top);

    var grid = el('div', 'field-grid-2');
    var refs = {};
    fieldsConfig.forEach(function (cfg) {
      var f = createField(cfg.label, cfg.tag || 'input', cfg.placeholder, (values && values[cfg.key]) || '', cfg.rows);
      f.ctrl.dataset.field = cfg.key;
      refs[cfg.key] = f.ctrl;
      if (cfg.full) {
        card.append(f.wrap);
      } else {
        grid.append(f.wrap);
      }
    });
    if (grid.children.length > 0) {
      card.insertBefore(grid, card.children[1] || null);
    }
    container.append(card);
    return card;
  }

  function addExperience(val) {
    addEntryCard(expList, 'Experience Role', [
      { key: 'role', label: 'Role / Title', placeholder: 'Your Job Title' },
      { key: 'company', label: 'Company', placeholder: 'Company Name' },
      { key: 'location', label: 'Location', placeholder: 'City / Remote' },
      { key: 'dates', label: 'Dates', placeholder: 'YYYY - Present' },
      { key: 'highlights', label: 'Key Achievements (one per line)', tag: 'textarea', rows: 3, full: true, placeholder: 'Describe your achievement with action verbs and measurable impact.' }
    ], val);
  }

  function addEducation(val) {
    addEntryCard(eduList, 'Education', [
      { key: 'degree', label: 'Degree / Program', placeholder: 'Your Degree / Program' },
      { key: 'school', label: 'Institution', placeholder: 'University / College Name' },
      { key: 'dates', label: 'Years', placeholder: 'YYYY - YYYY' },
      { key: 'details', label: 'GPA / Honors / Activities', placeholder: 'GPA, honors, or relevant coursework' }
    ], val);
  }

  function addProject(val) {
    addEntryCard(projList, 'Project', [
      { key: 'name', label: 'Project Name', placeholder: 'Project Title' },
      { key: 'tech', label: 'Tech Stack', placeholder: 'Technologies Used' },
      { key: 'link', label: 'Repo / Live Link', placeholder: 'github.com/yourusername/project', full: true },
      { key: 'highlights', label: 'What You Built & Impact (one per line)', tag: 'textarea', rows: 2, full: true, placeholder: 'Describe what you built and its outcome.' }
    ], val);
  }

  document.getElementById('add-experience').addEventListener('click', function () {
    addExperience();
    scheduleUpdate();
  });
  document.getElementById('add-education').addEventListener('click', function () {
    addEducation();
    scheduleUpdate();
  });
  document.getElementById('add-project').addEventListener('click', function () {
    addProject();
    scheduleUpdate();
  });

  function readEntries(container, keys) {
    return Array.prototype.map.call(container.querySelectorAll('.entry-card'), function (card) {
      var obj = {};
      keys.forEach(function (k) {
        var input = card.querySelector('[data-field="' + k + '"]');
        obj[k] = input ? input.value.trim() : '';
      });
      return obj;
    }).filter(function (obj) {
      return keys.some(function (k) { return Boolean(obj[k]); });
    });
  }

  function getTypoCss(fontKey) {
    var sel = document.getElementById('font_family');
    if (!sel) return '';
    var opt = sel.querySelector('option[value="' + (fontKey || 'default') + '"]');
    return opt ? (opt.getAttribute('data-css') || '') : '';
  }

  function collectState() {
    var templateEl = form.querySelector('input[name="template"]:checked');
    var accentEl = form.querySelector('input[name="accent"]:checked');
    var exp = readEntries(expList, ['role', 'company', 'location', 'dates', 'highlights']);
    var edu = readEntries(eduList, ['degree', 'school', 'dates', 'details']);
    var proj = readEntries(projList, ['name', 'tech', 'link', 'highlights']);
    var ffEl = document.getElementById('font_family');
    var fsEl = document.getElementById('font_size');
    var lhEl = document.getElementById('line_height');
    var bhCb = document.getElementById('bold_headings_cb');
    var brCb = document.getElementById('bold_roles_cb');
    var bbCb = document.getElementById('bold_body_cb');
    var uhCb = document.getElementById('uppercase_headings_cb');

    return {
      template: templateEl ? templateEl.value : 'neubrutalist',
      accent: accentEl ? accentEl.value : 'yellow',
      font_family: ffEl ? ffEl.value : 'default',
      font_size: fsEl ? fsEl.value : '10.5',
      line_height: lhEl ? lhEl.value : '1.42',
      bold_headings: bhCb ? bhCb.checked : true,
      bold_roles: brCb ? brCb.checked : true,
      bold_body: bbCb ? bbCb.checked : false,
      uppercase_headings: uhCb ? uhCb.checked : true,
      name: document.getElementById('name').value.trim(),
      title: document.getElementById('title').value.trim(),
      email: document.getElementById('email').value.trim(),
      phone: document.getElementById('phone').value.trim(),
      location: document.getElementById('location').value.trim(),
      linkedin: document.getElementById('linkedin').value.trim(),
      portfolio: document.getElementById('portfolio').value.trim(),
      summary: document.getElementById('summary').value.trim(),
      certifications: document.getElementById('certifications').value.trim(),
      languages: document.getElementById('languages').value.trim(),
      job_description: document.getElementById('job_description').value.trim(),
      skills: skills.slice(),
      experience: exp,
      education: edu,
      projects: proj
    };
  }

  function syncHiddenInputs(state) {
    document.getElementById('experience_json').value = JSON.stringify(state.experience);
    document.getElementById('education_json').value = JSON.stringify(state.education);
    document.getElementById('projects_json').value = JSON.stringify(state.projects);
    document.getElementById('experience_fallback').value = state.experience
      .map(function (e) { return [e.role, e.company, e.dates, e.highlights].filter(Boolean).join(' - '); })
      .join('\n');
    document.getElementById('education_fallback').value = state.education
      .map(function (e) { return [e.degree, e.school, e.dates, e.details].filter(Boolean).join(' - '); })
      .join('\n');
    document.getElementById('projects_fallback').value = state.projects
      .map(function (p) { return [p.name, p.tech, p.highlights].filter(Boolean).join(' - '); })
      .join('\n');
    skillsHidden.value = state.skills.join(', ');
    var bhH = document.getElementById('bold_headings_hidden');
    var brH = document.getElementById('bold_roles_hidden');
    var bbH = document.getElementById('bold_body_hidden');
    var uhH = document.getElementById('uppercase_headings_hidden');
    if (bhH) bhH.value = state.bold_headings ? '1' : '0';
    if (brH) brH.value = state.bold_roles ? '1' : '0';
    if (bbH) bbH.value = state.bold_body ? '1' : '0';
    if (uhH) uhH.value = state.uppercase_headings ? '1' : '0';
  }

  /* --- Render Instant Live A4 Preview (100% XSS-safe) --- */
  var previewRoot = document.getElementById('live-preview');

  function renderItemBlock(title, dates, subtitle, bulletsOrText) {
    var item = el('div', 'rp-item');
    var head = el('div', 'rp-item-head');
    head.append(el('span', '', title || ''), el('span', 'rp-item-dates', dates || ''));
    item.append(head);
    if (subtitle) item.append(el('div', 'rp-item-sub', subtitle));
    var bullets = splitBullets(bulletsOrText);
    if (bullets.length > 0) {
      var ul = el('ul', 'rp-bullets');
      bullets.forEach(function (b) { ul.append(el('li', '', b)); });
      item.append(ul);
    }
    return item;
  }

  function applyTypographyPreview(state) {
    var fontCss = getTypoCss(state.font_family);
    var ptSize = parseFloat(state.font_size) || 10.5;
    var lh = parseFloat(state.line_height) || 1.42;
    var headWeight = state.bold_headings ? '700' : '400';
    var roleWeight = state.bold_roles ? '700' : '400';
    var bodyWeight = state.bold_body ? '600' : '400';
    var headTransform = state.uppercase_headings ? 'uppercase' : 'none';

    if (fontCss) previewRoot.style.setProperty('--rp-font', fontCss);
    else previewRoot.style.removeProperty('--rp-font');
    previewRoot.style.setProperty('--rp-size', (ptSize * 1.08).toFixed(1) + 'px');
    previewRoot.style.setProperty('--rp-lh', String(lh));
    previewRoot.style.setProperty('--rp-head-weight', headWeight);
    previewRoot.style.setProperty('--rp-role-weight', roleWeight);
    previewRoot.style.setProperty('--rp-body-weight', bodyWeight);
    previewRoot.style.setProperty('--rp-head-transform', headTransform);

    var sampleBox = document.getElementById('typo-preview-box');
    var sampleHead = document.getElementById('typo-preview-head');
    var sampleRole = document.getElementById('typo-preview-role');
    var sampleBody = document.getElementById('typo-preview-body');
    if (sampleBox) {
      sampleBox.style.fontFamily = fontCss || 'inherit';
      sampleBox.style.lineHeight = String(lh);
    }
    if (sampleHead) {
      sampleHead.style.fontWeight = headWeight;
      sampleHead.style.textTransform = headTransform;
    }
    if (sampleRole) sampleRole.style.fontWeight = roleWeight;
    if (sampleBody) {
      sampleBody.style.fontWeight = bodyWeight;
      sampleBody.style.fontSize = (ptSize * 0.92).toFixed(1) + 'px';
    }
  }

  function renderPreview(state) {
    var hex = ACCENT_HEX[state.accent] || ACCENT_HEX.yellow;
    document.documentElement.style.setProperty('--accent', hex);
    previewRoot.style.setProperty('--accent', hex);
    previewRoot.className = 'resume-paper rp-' + state.template + ' has-custom-typo';
    applyTypographyPreview(state);
    previewRoot.replaceChildren();

    var contactParts = [state.email, state.phone, state.location, state.linkedin, state.portfolio].filter(Boolean);
    var langs = state.languages ? state.languages.split(',').map(function (s) { return s.trim(); }).filter(Boolean) : [];
    var certs = splitBullets(state.certifications);

    if (state.template === 'modern') {
      var side = el('div', 'rp-side');
      side.append(el('div', 'rp-name', state.name || 'Your Name'));
      if (state.title) side.append(el('div', 'rp-role', state.title));

      var cSec = el('div', 'rp-side-sec');
      cSec.append(el('div', 'rp-side-title', 'Contact'));
      (contactParts.length ? contactParts : ['you@example.com']).forEach(function (p) {
        cSec.append(el('div', 'rp-contact-item', p));
      });
      side.append(cSec);

      if (state.skills.length) {
        var sSec = el('div', 'rp-side-sec');
        sSec.append(el('div', 'rp-side-title', 'Skills'));
        state.skills.forEach(function (sk) { sSec.append(el('span', 'rp-skill', sk)); });
        side.append(sSec);
      }
      if (langs.length) {
        var lSec = el('div', 'rp-side-sec');
        lSec.append(el('div', 'rp-side-title', 'Languages'));
        lSec.append(el('div', 'rp-contact-item', langs.join(', ')));
        side.append(lSec);
      }
      if (certs.length) {
        var certSec = el('div', 'rp-side-sec');
        certSec.append(el('div', 'rp-side-title', 'Certifications'));
        certs.forEach(function (c) { certSec.append(el('div', 'rp-contact-item', '\u2022 ' + c)); });
        side.append(certSec);
      }

      var main = el('div', 'rp-main');
      if (state.summary) {
        var pSec = el('div', 'rp-section');
        pSec.append(el('div', 'rp-sec-title', 'Profile'), el('div', '', state.summary));
        main.append(pSec);
      }
      if (state.experience.length) {
        var eSec = el('div', 'rp-section');
        eSec.append(el('div', 'rp-sec-title', 'Experience'));
        state.experience.forEach(function (e) {
          var sub = [e.company, e.location].filter(Boolean).join(' \u2022 ');
          eSec.append(renderItemBlock(e.role || e.company, e.dates, sub, e.highlights));
        });
        main.append(eSec);
      }
      if (state.projects.length) {
        var prSec = el('div', 'rp-section');
        prSec.append(el('div', 'rp-sec-title', 'Projects'));
        state.projects.forEach(function (p) {
          prSec.append(renderItemBlock(p.name, p.link, p.tech ? 'Stack: ' + p.tech : '', p.highlights));
        });
        main.append(prSec);
      }
      if (state.education.length) {
        var edSec = el('div', 'rp-section');
        edSec.append(el('div', 'rp-sec-title', 'Education'));
        state.education.forEach(function (ed) {
          var subEd = [ed.school, ed.details].filter(Boolean).join(' \u2014 ');
          edSec.append(renderItemBlock(ed.degree, ed.dates, subEd, ''));
        });
        main.append(edSec);
      }
      if (!main.children.length) {
        main.append(el('p', 'rp-empty', 'Start filling the form on the left to see your live resume build here.'));
      }
      previewRoot.append(side, main);
      return;
    }

    // Neubrutalist & single-column ATS templates share header + body structure
    var header = el('div', 'rp-header');
    header.append(el('div', 'rp-name', state.name || 'Your Name'));
    if (state.title) header.append(el('div', 'rp-role', state.title));
    var contact = el('div', 'rp-contact');
    if (state.template === 'neubrutalist') {
      (contactParts.length ? contactParts : ['you@example.com']).forEach(function (c) {
        contact.append(el('span', '', c));
      });
    } else {
      var sep = (state.template === 'minimal' || state.template === 'academic') ? '  \u2022  ' : '  |  ';
      contact.textContent = contactParts.join(sep) || ('you@example.com' + sep + '+91 XXXXX XXXXX');
    }
    header.append(contact);

    var sectionBuilders = {
      summary: function () {
        if (!state.summary) return null;
        var s = el('div', 'rp-section');
        s.append(el('div', 'rp-sec-title', state.template === 'executive' ? 'Professional Summary' : (state.template === 'academic' ? 'Objective & Summary' : 'Profile')), el('div', '', state.summary));
        return s;
      },
      skills: function () {
        if (!state.skills.length) return null;
        var s = el('div', 'rp-section');
        s.append(el('div', 'rp-sec-title', state.template === 'technical' ? 'Technical Skills' : (state.template === 'executive' ? 'Core Skills' : 'Skills')));
        var w = el('div');
        state.skills.forEach(function (sk) { w.append(el('span', 'rp-skill', sk)); });
        s.append(w);
        return s;
      },
      experience: function () {
        if (!state.experience.length) return null;
        var s = el('div', 'rp-section');
        s.append(el('div', 'rp-sec-title', 'Experience'));
        state.experience.forEach(function (e) {
          var sub = [e.company, e.location].filter(Boolean).join(' \u2022 ');
          s.append(renderItemBlock(e.role || e.company, e.dates, sub, e.highlights));
        });
        return s;
      },
      projects: function () {
        if (!state.projects.length) return null;
        var s = el('div', 'rp-section');
        s.append(el('div', 'rp-sec-title', state.template === 'academic' ? 'Selected Projects' : 'Projects'));
        state.projects.forEach(function (p) {
          s.append(renderItemBlock(p.name, p.link, p.tech ? 'Stack: ' + p.tech : '', p.highlights));
        });
        return s;
      },
      education: function () {
        if (!state.education.length) return null;
        var s = el('div', 'rp-section');
        s.append(el('div', 'rp-sec-title', 'Education'));
        state.education.forEach(function (ed) {
          var subEdu = [ed.school, ed.details].filter(Boolean).join(' \u2014 ');
          s.append(renderItemBlock(ed.degree, ed.dates, subEdu, ''));
        });
        return s;
      },
      certifications: function () {
        if (!certs.length) return null;
        var s = el('div', 'rp-section');
        s.append(el('div', 'rp-sec-title', state.template === 'academic' ? 'Certifications & Honors' : 'Certifications'));
        var cul = el('ul', 'rp-bullets');
        certs.forEach(function (c) { cul.append(el('li', '', c)); });
        s.append(cul);
        return s;
      },
      languages: function () {
        if (!langs.length) return null;
        var s = el('div', 'rp-section');
        s.append(el('div', 'rp-sec-title', 'Languages'), el('div', '', langs.join(', ')));
        return s;
      }
    };

    var orderMap = {
      technical: ['summary', 'skills', 'experience', 'projects', 'education', 'certifications', 'languages'],
      compact: ['summary', 'skills', 'experience', 'projects', 'education', 'certifications', 'languages'],
      academic: ['summary', 'education', 'experience', 'projects', 'skills', 'certifications', 'languages'],
      executive: ['summary', 'experience', 'projects', 'education', 'skills', 'certifications', 'languages'],
      minimal: ['summary', 'experience', 'projects', 'skills', 'education', 'certifications', 'languages'],
      neubrutalist: ['summary', 'experience', 'projects', 'skills', 'education', 'certifications', 'languages']
    };
    var order = orderMap[state.template] || orderMap.neubrutalist;

    var body = el('div', 'rp-body');
    order.forEach(function (secKey) {
      var node = sectionBuilders[secKey]();
      if (node) body.append(node);
    });
    if (!body.children.length) {
      body.append(el('p', 'rp-empty', 'Start filling the form or click "Load Sample" to preview your resume live.'));
    }
    previewRoot.append(header, body);
  }

  /* --- Live ATS Effectiveness Audit (/api/analyze) --- */
  var analyzeTimer = null;
  var analyzeController = null;
  var lastAnalyzeKey = '';
  function runAnalysis(state) {
    var payload = {
      name: state.name,
      title: state.title,
      email: state.email,
      phone: state.phone,
      location: state.location,
      linkedin: state.linkedin,
      portfolio: state.portfolio,
      summary: state.summary,
      skills: state.skills.join(', '),
      experience_json: JSON.stringify(state.experience),
      education_json: JSON.stringify(state.education),
      projects_json: JSON.stringify(state.projects),
      job_description: state.job_description
    };

    var payloadKey = JSON.stringify(payload);
    if (payloadKey === lastAnalyzeKey) return;
    lastAnalyzeKey = payloadKey;

    if (analyzeController && typeof analyzeController.abort === 'function') {
      analyzeController.abort();
    }
    analyzeController = (typeof AbortController === 'function') ? new AbortController() : null;

    fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: payloadKey,
      signal: analyzeController ? analyzeController.signal : undefined
    })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (res) {
        if (!res) return;
        renderAnalysis(res);
      })
      .catch(function (err) {
        if (err && err.name === 'AbortError') return;
        lastAnalyzeKey = '';
      });
  }

  function renderAnalysis(res) {
    var score = res.score || 0;
    var tier = score >= 80 ? 'is-strong' : (score >= 55 ? 'is-mid' : 'is-low');

    var box = document.getElementById('score-box');
    box.className = 'score-box ' + tier;
    document.getElementById('score-num').textContent = String(score);
    document.getElementById('score-label').textContent = res.label || 'Draft';

    var fill = document.getElementById('score-bar-fill');
    fill.className = 'score-bar-fill ' + tier;
    fill.style.width = score + '%';
    document.getElementById('score-bar-role').setAttribute('aria-valuenow', String(score));

    document.getElementById('score-stats').textContent =
      (res.skills ? res.skills.length : 0) + ' skills \u2022 ' +
      (res.metrics_count || 0) + ' metrics \u2022 ' +
      (res.experience_years || 0) + ' yrs exp';

    // Tips (prioritize actionable missing items first, then up to 2 green wins)
    var tipsEl = document.getElementById('score-tips');
    tipsEl.replaceChildren();
    var allTips = res.tips || [];
    var missingTips = allTips.filter(function (t) { return !t.ok; }).slice(0, 3);
    var okTips = allTips.filter(function (t) { return t.ok; }).slice(0, 2);
    missingTips.concat(okTips).forEach(function (t) {
      var li = el('li', t.ok ? 'tip-ok' : '');
      li.append(el('span', '', t.ok ? '\u2713' : '!'), el('span', '', t.text));
      tipsEl.append(li);
    });

    // Render 6-dimension weighted ATS breakdown
    var breakdownEl = document.getElementById('ats-breakdown-list');
    if (breakdownEl && res.ats_report && Array.isArray(res.ats_report.breakdown)) {
      breakdownEl.replaceChildren();
      res.ats_report.breakdown.forEach(function (dim) {
        var pct = dim.max ? Math.round((dim.score / dim.max) * 100) : 0;
        var row = el('div', 'ats-dim-row');
        var top = el('div', 'flex flex-between items-center');
        top.append(el('strong', '', dim.label), el('span', 'font-mono', dim.score + '/' + dim.max));
        var track = el('div', 'ats-dim-track');
        var bar = el('div', 'ats-dim-fill' + (pct >= 75 ? ' is-strong' : (pct < 45 ? ' is-low' : '')));
        bar.style.width = pct + '%';
        track.append(bar);
        row.append(top, track, el('div', 'hint', dim.explanation));
        breakdownEl.append(row);
      });
    }

    // Optional JD Match
    var jdBox = document.getElementById('jd-match-box');
    if (res.jd_match && res.jd_match.total > 0) {
      jdBox.hidden = false;
      var pctEl = document.getElementById('jd-match-pct');
      pctEl.textContent = res.jd_match.percentage + '% (' + res.jd_match.matched.length + '/' + res.jd_match.total + ')';
      pctEl.className = 'badge ' + (res.jd_match.percentage >= 70 ? 'badge-green' : (res.jd_match.percentage >= 40 ? 'badge-yellow' : 'badge-pink'));

      var mWrap = document.getElementById('jd-matched-wrap');
      mWrap.replaceChildren();
      if (res.jd_match.matched.length) {
        mWrap.append(el('div', 'text-xs font-mono text-muted', 'MATCHED:'));
        var mg = el('div', 'jd-kw-group');
        res.jd_match.matched.forEach(function (kw) {
          mg.append(el('span', 'kw-chip kw-match', '\u2713 ' + kw));
        });
        mWrap.append(mg);
      }

      var missWrap = document.getElementById('jd-missing-wrap');
      missWrap.replaceChildren();
      if (res.jd_match.missing.length) {
        missWrap.append(el('div', 'text-xs font-mono text-muted', 'MISSING (click to add):'));
        var missGroup = el('div', 'jd-kw-group');
        res.jd_match.missing.forEach(function (kw) {
          var btn = el('button', 'kw-chip kw-miss', '+ ' + kw);
          btn.type = 'button';
          btn.addEventListener('click', function () {
            addSkillsFromString(kw);
            if (window.showToast) window.showToast('Added "' + kw + '" to your skills', 'success');
          });
          missGroup.append(btn);
        });
        missWrap.append(missGroup);
      }
    } else {
      jdBox.hidden = true;
    }
  }

  /* --- Draft Persistence & Summary Word Counter --- */
  function saveDraft(state) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      var ds = document.getElementById('draft-status');
      if (ds) ds.textContent = 'Draft Saved';
    } catch (e) { }
  }

  function applyState(data) {
    var tmplRadio = form.querySelector('input[name="template"][value="' + (data.template || 'neubrutalist') + '"]');
    if (tmplRadio) tmplRadio.checked = true;
    var accRadio = form.querySelector('input[name="accent"][value="' + (data.accent || 'yellow') + '"]');
    if (accRadio) accRadio.checked = true;

    ['name', 'title', 'email', 'phone', 'location', 'linkedin', 'portfolio', 'summary', 'certifications', 'languages', 'job_description'].forEach(function (id) {
      var input = document.getElementById(id);
      if (input && typeof data[id] === 'string') input.value = data[id];
    });

    var ffEl = document.getElementById('font_family');
    var fsEl = document.getElementById('font_size');
    var lhEl = document.getElementById('line_height');
    var bhCb = document.getElementById('bold_headings_cb');
    var brCb = document.getElementById('bold_roles_cb');
    var bbCb = document.getElementById('bold_body_cb');
    var uhCb = document.getElementById('uppercase_headings_cb');
    if (ffEl) ffEl.value = data.font_family || 'default';
    if (fsEl) fsEl.value = String(data.font_size || '10.5');
    if (lhEl) lhEl.value = String(data.line_height || '1.42');
    if (bhCb) bhCb.checked = (data.bold_headings === undefined) ? true : Boolean(data.bold_headings);
    if (brCb) brCb.checked = (data.bold_roles === undefined) ? true : Boolean(data.bold_roles);
    if (bbCb) bbCb.checked = Boolean(data.bold_body);
    if (uhCb) uhCb.checked = (data.uppercase_headings === undefined) ? true : Boolean(data.uppercase_headings);

    skills = Array.isArray(data.skills) ? data.skills.slice() : [];
    syncSkillsField();

    expList.replaceChildren();
    (Array.isArray(data.experience) && data.experience.length ? data.experience : [{}]).forEach(function (e) { addExperience(e); });
    eduList.replaceChildren();
    (Array.isArray(data.education) && data.education.length ? data.education : [{}]).forEach(function (e) { addEducation(e); });
    projList.replaceChildren();
    (Array.isArray(data.projects) && data.projects.length ? data.projects : [{}]).forEach(function (p) { addProject(p); });
  }

  function updateAll(skipSave) {
    var state = collectState();
    var wc = state.summary ? state.summary.split(/\s+/).filter(Boolean).length : 0;
    document.getElementById('summary-word-count').textContent = wc + (wc === 1 ? ' word' : ' words');
    syncHiddenInputs(state);
    renderPreview(state);
    if (!skipSave) {
      saveDraft(state);
    }

    clearTimeout(analyzeTimer);
    analyzeTimer = setTimeout(function () {
      runAnalysis(state);
    }, 320);
  }

  var updateFrame = null;
  function scheduleUpdate() {
    if (updateFrame) return;
    updateFrame = window.requestAnimationFrame(function () {
      updateFrame = null;
      updateAll();
    });
  }

  var resetTypoBtn = document.getElementById('btn-reset-typo');
  if (resetTypoBtn) {
    resetTypoBtn.addEventListener('click', function () {
      var ffEl = document.getElementById('font_family');
      var fsEl = document.getElementById('font_size');
      var lhEl = document.getElementById('line_height');
      var bhCb = document.getElementById('bold_headings_cb');
      var brCb = document.getElementById('bold_roles_cb');
      var bbCb = document.getElementById('bold_body_cb');
      var uhCb = document.getElementById('uppercase_headings_cb');
      if (ffEl) ffEl.value = 'default';
      if (fsEl) fsEl.value = '10.5';
      if (lhEl) lhEl.value = '1.42';
      if (bhCb) bhCb.checked = true;
      if (brCb) brCb.checked = true;
      if (bbCb) bbCb.checked = false;
      if (uhCb) uhCb.checked = true;
      updateAll();
      if (window.showToast) window.showToast('Typography reset to template defaults.', 'info');
    });
  }

  form.addEventListener('input', scheduleUpdate);
  form.addEventListener('change', scheduleUpdate);

  /* --- Sync Hidden Fields & Validate Before Submit --- */
  var announcer = el('div', 'visually-hidden');
  announcer.setAttribute('aria-live', 'polite');
  document.body.append(announcer);

  function linkError(control, errorId, shown) {
    if (!errorId) return;
    var ids = (control.getAttribute('aria-describedby') || '')
      .split(/\s+/)
      .filter(function (id) { return id && id !== errorId; });
    if (shown) ids.push(errorId);
    if (ids.length) control.setAttribute('aria-describedby', ids.join(' '));
    else control.removeAttribute('aria-describedby');
  }

  var flagged = new WeakSet();
  function syncAria(control) {
    if (!control || !control.matches || !control.matches('input, select, textarea')) return;
    var isInvalid = !control.validity.valid && (flagged.has(control) || control.matches(':user-invalid'));
    var errId = control.dataset.error;
    if (isInvalid) {
      control.setAttribute('aria-invalid', 'true');
      linkError(control, errId, true);
      control.classList.add('user-invalid-fallback');
    } else {
      control.setAttribute('aria-invalid', 'false');
      control.classList.remove('user-invalid-fallback');
      linkError(control, errId, false);
    }
  }

  form.querySelectorAll('input, select, textarea').forEach(function (ctrl) {
    ctrl.setAttribute('aria-invalid', 'false');
  });

  form.addEventListener('blur', function (e) {
    flagged.add(e.target);
    syncAria(e.target);
  }, true);

  form.addEventListener('input', function (e) {
    syncAria(e.target);
  });

  form.addEventListener('submit', function (e) {
    syncHiddenInputs(collectState());
    if (!form.checkValidity()) {
      e.preventDefault();
      var firstInvalid = form.querySelector(':invalid');
      form.querySelectorAll(':invalid').forEach(function (ctrl) {
        flagged.add(ctrl);
        syncAria(ctrl);
      });
      if (firstInvalid) {
        firstInvalid.focus();
        announcer.textContent = 'Please complete the required fields: name, email, and phone.';
      }
      if (window.showToast) window.showToast('Please fill required fields (Name, Email, Phone).', 'error');
    }
  });

  /* --- Toolbar Buttons --- */
  function loadSample() {
    applyState(SAMPLE_DATA);
    // Display sample on demand without persisting it as the user's auto-loaded draft
    updateAll(true);
    var ds = document.getElementById('draft-status');
    if (ds) ds.textContent = 'Sample Loaded';
    if (window.showToast) window.showToast('Sample resume loaded! Edit any field to save your own draft.', 'success');
  }

  document.getElementById('btn-load-sample').addEventListener('click', loadSample);
  var heroSample = document.getElementById('btn-load-sample-hero');
  if (heroSample) {
    heroSample.addEventListener('click', function () {
      loadSample();
      document.getElementById('builder').scrollIntoView({ behavior: 'smooth' });
    });
  }

  document.getElementById('btn-clear-draft').addEventListener('click', function () {
    try {
      localStorage.removeItem(STORAGE_KEY);
      localStorage.removeItem('resumebrut_draft_v2');
    } catch (e) { }
    masterSnapshot = null;
    if (restoreMasterBtn) restoreMasterBtn.hidden = true;
    if (intelReportEl) {
      intelReportEl.hidden = true;
      intelReportEl.replaceChildren();
    }
    var verInput = document.getElementById('version-name-input');
    if (verInput) verInput.value = '';
    var skInput = document.getElementById('skill-input');
    if (skInput) skInput.value = '';

    // Completely wipe every input field so the user gets a spotless blank form
    applyState({
      template: 'executive',
      accent: 'yellow',
      name: '',
      title: '',
      email: '',
      phone: '',
      location: '',
      linkedin: '',
      portfolio: '',
      summary: '',
      certifications: '',
      languages: '',
      job_description: '',
      skills: [],
      experience: [{}],
      education: [{}],
      projects: [{}]
    });

    // Reset validation states so no premature errors flash after clearing
    form.querySelectorAll('input, select, textarea').forEach(function (ctrl) {
      flagged.delete(ctrl);
      ctrl.setAttribute('aria-invalid', 'false');
      ctrl.classList.remove('user-invalid-fallback');
      ctrl.classList.remove('user-valid-fallback');
      linkError(ctrl, ctrl.dataset.error, false);
    });

    updateAll(true);
    var ds = document.getElementById('draft-status');
    if (ds) ds.textContent = 'Draft Cleared';
    if (window.showToast) window.showToast('Everything cleared — ready for your details!', 'info');
  });

  document.getElementById('btn-print-preview').addEventListener('click', function () {
    window.print();
  });

  /* --- Intelligence Engine: JD Analyzer, 5-Bucket Match, Optimization & Versions --- */
  var masterSnapshot = null;
  var intelReportEl = document.getElementById('jd-intelligence-report');
  var restoreMasterBtn = document.getElementById('btn-restore-master');
  var versionListEl = document.getElementById('version-list');

  function makeChipGroup(title, items, cls, emptyMsg) {
    var box = el('div', 'intel-box');
    box.append(el('div', 'intel-box-title', title + ' (' + items.length + ')'));
    if (!items.length) {
      box.append(el('span', 'hint', emptyMsg || 'None'));
      return box;
    }
    var grp = el('div', 'jd-kw-group');
    items.forEach(function (text) {
      grp.append(el('span', 'kw-chip ' + cls, text));
    });
    box.append(grp);
    return box;
  }

  function renderIntelligenceReport(data, atsDeltaText) {
    if (!intelReportEl) return;
    intelReportEl.hidden = false;
    intelReportEl.replaceChildren();

    var jd = data.parsed_jd || {};
    var match = data.skill_match || {};
    var gap = data.skill_gap || {};

    var head = el('div', 'flex flex-wrap flex-between items-center mb-xs');
    var titleText = [jd.job_title || 'Analyzed Job Description', jd.company ? '@ ' + jd.company : ''].filter(Boolean).join(' ');
    head.append(el('strong', '', titleText));
    var badges = el('div', 'flex flex-wrap');
    if (typeof match.match_percentage === 'number') {
      badges.append(el('span', 'badge ' + (match.match_percentage >= 70 ? 'badge-green' : 'badge-yellow'), 'Skill Match: ' + match.match_percentage + '%'));
    }
    if (atsDeltaText) {
      badges.append(el('span', 'badge badge-blue', atsDeltaText));
    }
    head.append(badges);
    intelReportEl.append(head);

    if (data.optimization_notes && data.optimization_notes.length) {
      var noteBox = el('div', 'intel-box mb-xs');
      noteBox.style.background = 'var(--green-light)';
      noteBox.append(el('div', 'intel-box-title', 'Optimization Summary (' + (data.optimization_mode || 'deterministic') + ')'));
      var ul = el('ul', 'rp-bullets');
      data.optimization_notes.forEach(function (n) { ul.append(el('li', '', n)); });
      noteBox.append(ul);
      intelReportEl.append(noteBox);
    }

    var grid = el('div', 'intel-grid');
    grid.append(makeChipGroup('Exact Matches', match.exact_matches || [], 'kw-match', 'No exact matches yet'));
    var semLabels = (match.semantic_matches || []).map(function (m) { return m.candidate_skill + ' \u2192 ' + m.jd_skill; });
    grid.append(makeChipGroup('Related (Not Equivalent)', semLabels, 'kw-sem', 'None'));
    grid.append(makeChipGroup('Missing JD Skills', match.missing_skills || [], 'kw-miss', 'None'));
    grid.append(makeChipGroup('Verified in Experience', match.verified_experience || [], 'kw-match', 'Add project/role proof'));
    intelReportEl.append(grid);

    if (match.preferred_skills && match.preferred_skills.length) {
      var prefLabels = match.preferred_skills.map(function (p) { return (p.status === 'exact' ? '\u2713 ' : '') + p.skill; });
      var prefBox = makeChipGroup('Preferred Skills', prefLabels, 'kw-sem', 'None');
      prefBox.style.marginTop = '0.6rem';
      intelReportEl.append(prefBox);
    }

    if (gap.recommendations && gap.recommendations.length) {
      var recBox = el('div', 'intel-box mt-xs');
      recBox.append(el('div', 'intel-box-title', 'Gap Analysis & Recommendations'));
      var rul = el('ul', 'rp-bullets');
      gap.recommendations.forEach(function (r) { rul.append(el('li', '', r)); });
      recBox.append(rul);
      intelReportEl.append(recBox);
    }

    if (match.note) {
      intelReportEl.append(el('p', 'hint mt-xs', match.note));
    }
  }

  function refreshVersions() {
    if (!versionListEl) return;
    fetch('/api/versions')
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) return;
        var list = data.versions || [];
        versionListEl.replaceChildren();
        if (!list.length) {
          versionListEl.append(el('span', 'hint', 'No saved versions yet.'));
          return;
        }
        list.forEach(function (ver) {
          var row = el('div', 'version-item');
          var info = el('div');
          info.append(el('strong', '', ver.version_name));
          var metaText = [
            ver.target_job_title || 'General',
            ver.company || '',
            'ATS: ' + (ver.ats_score || 0) + '/100',
            ver.optimization_mode || ''
          ].filter(Boolean).join(' \u2022 ');
          info.append(el('div', 'version-meta', metaText));

          var actions = el('div', 'flex');
          var loadBtn = el('button', 'btn btn-xs btn-blue', 'Load');
          loadBtn.type = 'button';
          loadBtn.addEventListener('click', function () {
            fetch('/api/versions/' + ver.id)
              .then(function (r) { return r.ok ? r.json() : null; })
              .then(function (res) {
                if (res && res.version && res.version.content) {
                  var c = Object.assign({}, res.version.content, { job_description: res.version.jd_text || '' });
                  applyState(c);
                  updateAll();
                  if (window.showToast) window.showToast('Loaded version: ' + ver.version_name, 'success');
                }
              });
          });
          var delBtn = el('button', 'btn btn-xs btn-pink', 'Delete');
          delBtn.type = 'button';
          delBtn.addEventListener('click', function () {
            fetch('/api/versions/' + ver.id, { method: 'DELETE' })
              .then(function () {
                refreshVersions();
                if (window.showToast) window.showToast('Deleted version.', 'info');
              });
          });
          actions.append(loadBtn, delBtn);
          row.append(info, actions);
          versionListEl.append(row);
        });
      })
      .catch(function () { });
  }

  var btnAnalyzeJd = document.getElementById('btn-analyze-jd');
  if (btnAnalyzeJd) {
    btnAnalyzeJd.addEventListener('click', function () {
      var state = collectState();
      if (!state.job_description || state.job_description.length < 20) {
        if (window.showToast) window.showToast('Paste a full job description first.', 'error');
        document.getElementById('job_description').focus();
        return;
      }
      btnAnalyzeJd.disabled = true;
      btnAnalyzeJd.textContent = 'Analyzing...';
      fetch('/api/jd/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_description: state.job_description, profile: state })
      })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
        .then(function (res) {
          if (!res.ok) {
            if (window.showToast) window.showToast(res.body.error || 'Could not analyze JD.', 'error');
            return;
          }
          renderIntelligenceReport(res.body);
          if (window.showToast) window.showToast('JD analyzed & matched!', 'success');
        })
        .catch(function () {
          if (window.showToast) window.showToast('JD analysis request failed.', 'error');
        })
        .finally(function () {
          btnAnalyzeJd.disabled = false;
          btnAnalyzeJd.textContent = 'Analyze JD & Match';
        });
    });
  }

  var btnOptimizeJd = document.getElementById('btn-optimize-jd');
  if (btnOptimizeJd) {
    btnOptimizeJd.addEventListener('click', function () {
      var state = collectState();
      if (!state.job_description || state.job_description.length < 20) {
        if (window.showToast) window.showToast('Paste a target job description first.', 'error');
        document.getElementById('job_description').focus();
        return;
      }
      masterSnapshot = JSON.parse(JSON.stringify(state));
      btnOptimizeJd.disabled = true;
      btnOptimizeJd.textContent = 'Optimizing...';
      var verName = (document.getElementById('version-name-input').value || '').trim();
      fetch('/api/optimize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_description: state.job_description,
          profile: state,
          save_version: true,
          version_name: verName
        })
      })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
        .then(function (res) {
          if (!res.ok) {
            if (window.showToast) window.showToast(res.body.error || 'Optimization failed.', 'error');
            return;
          }
          var opt = res.body.optimized_profile;
          if (opt) {
            applyState(Object.assign({}, opt, { job_description: state.job_description }));
            updateAll();
          }
          if (restoreMasterBtn) restoreMasterBtn.hidden = false;
          var before = res.body.ats_before ? res.body.ats_before.total_score : 0;
          var after = res.body.ats_after ? res.body.ats_after.total_score : 0;
          renderIntelligenceReport(res.body, 'ATS: ' + before + ' \u2192 ' + after + '/100');
          refreshVersions();
          if (window.showToast) window.showToast('Optimized resume saved as new version! Master untouched.', 'success');
        })
        .catch(function () {
          if (window.showToast) window.showToast('Optimization request failed.', 'error');
        })
        .finally(function () {
          btnOptimizeJd.disabled = false;
          btnOptimizeJd.textContent = 'Optimize Resume for JD';
        });
    });
  }

  if (restoreMasterBtn) {
    restoreMasterBtn.addEventListener('click', function () {
      if (masterSnapshot) {
        applyState(masterSnapshot);
        updateAll();
        restoreMasterBtn.hidden = true;
        if (window.showToast) window.showToast('Restored your master profile.', 'info');
      }
    });
  }

  var btnSaveMaster = document.getElementById('btn-save-master');
  if (btnSaveMaster) {
    btnSaveMaster.addEventListener('click', function () {
      var state = collectState();
      fetch('/api/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(state)
      })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (res) {
          if (res && res.saved && window.showToast) {
            masterSnapshot = JSON.parse(JSON.stringify(state));
            window.showToast('Master profile saved to database.', 'success');
          }
        });
    });
  }

  var btnLoadMaster = document.getElementById('btn-load-master');
  if (btnLoadMaster) {
    btnLoadMaster.addEventListener('click', function () {
      fetch('/api/profile')
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (res) {
          if (res && res.exists && res.profile) {
            applyState(Object.assign({}, res.profile, { job_description: document.getElementById('job_description').value }));
            updateAll();
            if (window.showToast) window.showToast('Loaded master profile from DB.', 'success');
          } else if (window.showToast) {
            window.showToast('No master profile saved in DB yet.', 'info');
          }
        });
    });
  }

  var btnSaveVersion = document.getElementById('btn-save-version');
  if (btnSaveVersion) {
    btnSaveVersion.addEventListener('click', function () {
      var state = collectState();
      var nameInput = document.getElementById('version-name-input');
      var versionName = (nameInput.value || state.title || 'Saved Resume').trim();
      fetch('/api/versions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          version_name: versionName,
          content: state,
          jd_text: state.job_description
        })
      })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (res) {
          if (res && res.version) {
            nameInput.value = '';
            refreshVersions();
            if (window.showToast) window.showToast('Saved version: ' + res.version.version_name, 'success');
          }
        });
    });
  }

  // Live Gemini AI Suggestions inside Resume Effectiveness Panel
  var effTipsBtn = document.getElementById('btn-ai-effectiveness-tips');
  var effTipsOut = document.getElementById('ai-effectiveness-output');
  if (effTipsBtn && effTipsOut) {
    effTipsBtn.addEventListener('click', function () {
      var state = collectState();
      syncHiddenInputs(state);
      var origLabel = effTipsBtn.textContent;
      effTipsBtn.disabled = true;
      effTipsBtn.setAttribute('aria-busy', 'true');
      effTipsBtn.textContent = 'Analyzing...';
      effTipsOut.hidden = false;
      effTipsOut.replaceChildren(el('div', 'hint', 'Asking Gemini AI for tailored suggestions based on your current draft...'));

      fetch('/api/ai/effectiveness-tips', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.assign({}, state, {
          experience_json: JSON.stringify(state.experience || []),
          education_json: JSON.stringify(state.education || []),
          projects_json: JSON.stringify(state.projects || []),
          skills: (state.skills || []).join(', ')
        }))
      })
        .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, body: j }; }); })
        .then(function (res) {
          effTipsOut.replaceChildren();
          if (!res.ok || !res.body || !res.body.tips) {
            effTipsOut.append(el('div', 'hint', (res.body && res.body.error) || 'Could not fetch AI suggestions right now.'));
            return;
          }
          var d = res.body;
          var headRow = el('div', 'eff-ai-head');
          var isLive = d.mode && d.mode.indexOf('ai:') === 0;
          headRow.append(el('span', 'badge ' + (isLive ? 'badge-green' : 'badge-black'), isLive ? 'Live ' + d.mode.replace('ai:', '').toUpperCase() : 'Local Smart Tips'));
          if (d.model && isLive) headRow.append(el('span', 'hint', d.model));
          effTipsOut.append(headRow);

          if (d.headline) {
            effTipsOut.append(el('div', 'eff-ai-headline', d.headline));
          }
          if (d.quick_win) {
            var qw = el('div', 'eff-ai-quickwin');
            qw.append(el('strong', '', 'Fastest win: '));
            qw.append(document.createTextNode(d.quick_win));
            effTipsOut.append(qw);
          }

          var list = el('div', 'eff-ai-list');
          d.tips.forEach(function (t) {
            var card = el('div', 'eff-ai-item');
            var meta = el('div', 'eff-ai-item-meta');
            var imp = String(t.impact || 'Medium');
            var badgeCls = imp.toLowerCase().indexOf('high') >= 0 ? 'badge-pink' : (imp.toLowerCase().indexOf('quick') >= 0 ? 'badge-yellow' : 'badge-blue');
            meta.append(el('span', 'badge ' + badgeCls, imp));
            meta.append(el('span', 'eff-ai-sec', t.section || 'General'));
            card.append(meta);
            card.append(el('div', 'eff-ai-text', t.tip || ''));
            list.append(card);
          });
          effTipsOut.append(list);
          if (window.showToast) window.showToast(isLive ? 'Gemini AI suggestions ready!' : 'Smart resume tips ready!', 'success');
        })
        .catch(function () {
          effTipsOut.replaceChildren(el('div', 'hint', 'Network error while requesting AI suggestions. Please try again.'));
        })
        .finally(function () {
          effTipsBtn.disabled = false;
          effTipsBtn.setAttribute('aria-busy', 'false');
          effTipsBtn.textContent = origLabel;
        });
    });
  }

  /* --- Boot: Restore Saved User Draft or Start Clean Blank (Sample only on button click) --- */
  var restored = null;
  try {
    // Clear legacy draft key that previously auto-saved sample data
    localStorage.removeItem('resumebrut_draft_v2');
    var raw = localStorage.getItem(STORAGE_KEY);
    if (raw) restored = JSON.parse(raw);
  } catch (e) { }

  if (restored && typeof restored === 'object') {
    applyState(restored);
    updateAll(true);
  } else {
    addExperience();
    addEducation();
    addProject();
    updateAll(true);
    var dsBoot = document.getElementById('draft-status');
    if (dsBoot) dsBoot.textContent = 'Draft: Auto-save On';
  }
  refreshVersions();

  // Allow opening any saved account resume directly via /?version=<id>
  try {
    var verParam = new URLSearchParams(window.location.search).get('version');
    if (verParam && /^\d+$/.test(verParam)) {
      fetch('/api/versions/' + verParam)
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (res) {
          if (res && res.version && res.version.content) {
            applyState(Object.assign({}, res.version.content, { job_description: res.version.jd_text || '' }));
            updateAll(false);
            if (window.showToast) window.showToast('Opened saved resume: ' + res.version.version_name, 'success');
          }
        });
    }
  } catch (e) { }
})();
