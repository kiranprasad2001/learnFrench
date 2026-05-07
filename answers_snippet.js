/* ============================================================
 * Answer extractor
 * ============================================================
 * Paste into DevTools Console while logged in on a course landing page.
 * Run this once for each course you want answers for: Reading, Grammar,
 * Listening, Vocabulary.
 *
 * What it does:
 *   1. Expands every level band (A1/A2/B1/B2/Intensif/...).
 *   2. For each section: opens it, picks option A on every question,
 *      clicks "Complete Section", reads the green-highlighted label
 *      to record the correct answer index per question.
 *   3. Downloads a JSON file `<Course>_answers.json` to your computer.
 *
 * Caveat: this *submits* every section to the server, so progress
 * will be 100% afterwards. Use "Reset Level" on the site to clear.
 *
 * Run on a fresh course-page load. Don't navigate away while it runs.
 * ============================================================ */
(async () => {
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  // ---- detect course name from URL ----
  const urlMatch = location.pathname.match(/\/courses\/\d+\/(\w+)/i);
  const slug = urlMatch ? urlMatch[1].toLowerCase() : 'unknown';
  const COURSE_NAME = ({
    reading: 'Reading', listening: 'Listening',
    grammar: 'Grammar', vocabulary: 'Vocabulary',
  })[slug] || slug;
  console.log(`[FFF] course: ${COURSE_NAME}`);

  // ---- expand all level bands ----
  const LEVEL_RE = /^(A1|A2|B1|B2|C1|C2|Intensif|A1&A2|A2&B1|B1&B2)\s+\d+\s+Sections?/;
  let opened = 0;
  for (const btn of document.querySelectorAll('button')) {
    const t = (btn.innerText || '').trim().replace(/\s+/g, ' ');
    if (!LEVEL_RE.test(t)) continue;
    const wrap = btn.parentElement;
    if (!wrap) continue;
    const body = Array.from(wrap.children).find(c => c !== btn && c.tagName === 'DIV');
    if (!body) continue;
    if (getComputedStyle(body).display === 'none') {
      btn.click();
      opened++;
      await sleep(150);
    }
  }
  console.log(`[FFF] expanded ${opened} level band(s)`);
  await sleep(800);

  // ---- iterate sections ----
  const sectionBtns = Array.from(document.querySelectorAll('button[id^="section-"]'));
  console.log(`[FFF] ${sectionBtns.length} sections to process`);

  function isLabelGreen(el) {
    const all = [el, ...el.querySelectorAll('*')];
    for (const n of all) {
      const cls = (n.className && n.className.baseVal !== undefined ? n.className.baseVal : n.className) || '';
      if (/green|correct|success/i.test(cls)) return true;
      const cs = getComputedStyle(n);
      for (const v of [cs.backgroundColor, cs.borderColor, cs.color]) {
        const m = (v || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/);
        if (m) {
          const [r, g, b] = [+m[1], +m[2], +m[3]];
          if (g >= 100 && g > r + 30 && g > b + 30) return true;
        }
      }
    }
    return false;
  }

  function isAlreadyCompleted(panel) {
    // Heuristic: any label already painted green = section was previously submitted.
    return Array.from(panel.querySelectorAll('label')).some(isLabelGreen);
  }

  const out = { course: COURSE_NAME, capturedAt: new Date().toISOString(), sections: [] };

  for (let i = 0; i < sectionBtns.length; i++) {
    const btn = sectionBtns[i];
    const title = (btn.querySelector('h3')?.innerText || `section-${i}`).trim();
    const panel = btn.nextElementSibling;
    if (!panel) {
      console.warn(`[FFF] [${i}] no panel for "${title}"`);
      continue;
    }

    // Make sure section is open.
    if (getComputedStyle(panel).display === 'none') {
      btn.click();
      await sleep(250);
    }
    btn.scrollIntoView({block: 'center'});
    await sleep(80);

    // Vocabulary: paginated quiz, harder to automate. We only handle the
    // currently-visible question for now and skip gracefully for the rest.
    const qBlocks = panel.querySelectorAll('div.bg-white.rounded-xl.border-gray-100');
    if (!qBlocks.length) {
      console.log(`[FFF] [${i}] "${title}" — no MCQ blocks (Vocabulary?), skipping`);
      out.sections.push({index: i, title, correct_indices: []});
      continue;
    }

    const completeBtn = Array.from(panel.querySelectorAll('button'))
      .find(b => /complete section/i.test(b.innerText));

    if (!isAlreadyCompleted(panel)) {
      // Pick option A on every question.
      qBlocks.forEach(qb => {
        const radio = qb.querySelector('input[type="radio"]');
        if (radio) radio.click();
      });
      await sleep(120);
      if (!completeBtn) {
        console.warn(`[FFF] [${i}] "${title}" — no Complete Section button`);
        out.sections.push({index: i, title, correct_indices: []});
        continue;
      }
      // Wait for it to enable (up to 4s)
      for (let w = 0; w < 40 && completeBtn.disabled; w++) await sleep(100);
      if (completeBtn.disabled) {
        console.warn(`[FFF] [${i}] "${title}" — Complete Section never enabled`);
        out.sections.push({index: i, title, correct_indices: []});
        continue;
      }
      completeBtn.click();
      await sleep(550);
    }

    // Read answers
    const answers = [];
    qBlocks.forEach(qb => {
      const labels = Array.from(qb.querySelectorAll('label'));
      const idx = labels.findIndex(isLabelGreen);
      answers.push(idx >= 0 ? idx : null);
    });
    out.sections.push({index: i, title, correct_indices: answers});
    console.log(`[FFF] [${i}] "${title}" -> ${JSON.stringify(answers)}`);

    // Collapse to keep DOM light (optional)
    if (getComputedStyle(panel).display !== 'none') btn.click();
    await sleep(40);
  }

  // ---- download JSON ----
  const blob = new Blob([JSON.stringify(out, null, 2)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `${COURSE_NAME}_answers.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  console.log(`[FFF] DONE — downloaded ${COURSE_NAME}_answers.json`);
  console.log(`[FFF] processed ${out.sections.length} sections`);
})();
