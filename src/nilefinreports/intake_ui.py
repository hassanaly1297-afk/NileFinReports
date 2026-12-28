"""Same-origin progressive enhancement for large local PDF selections."""
SCRIPT = r"""
"use strict";
for (const form of document.querySelectorAll('form[action="/research/upload"]')) {
  const input = form.querySelector('input[type=file]');
  if (!input) continue;
  const ar = document.documentElement.lang === 'ar';
  const tr = (en, a) => ar ? a : en;
  const progress = document.createElement('progress');
  progress.hidden = true;
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const errors = document.createElement('ul');
  const stop = document.createElement('button');
  stop.type = 'button'; stop.hidden = true;
  stop.textContent = tr('Pause after current file', 'إيقاف مؤقت بعد الملف الحالي');
  const resume = document.createElement('button');
  resume.type = 'button'; resume.hidden = true;
  resume.textContent = tr('Resume remaining files', 'استئناف الملفات المتبقية');
  form.append(progress, status, stop, resume, errors);
  let queue = [], next = 0, paused = false, busy = false, counts = {};
  let fields = [];
  const submit = form.querySelector('button[type=submit], button:not([type])');
  function show() {
    progress.value = next;
    status.textContent = tr('Processed', 'تمت معالجة') + ' ' + next + '/' + queue.length +
      ' · ' + tr('Imported', 'مستورد') + ': ' + (counts.imported || 0) +
      ' · ' + tr('Duplicates', 'مكرر') + ': ' + (counts.duplicate || 0) +
      ' · ' + tr('Skipped', 'متجاوز') + ': ' + (counts.skipped || 0) +
      ' · ' + tr('Failed', 'فشل') + ': ' + (counts.failed || 0);
  }
  async function run() {
    if (busy) return;
    paused = false; busy = true; stop.hidden = false; resume.hidden = true;
    submit.disabled = true; input.disabled = true;
    while (next < queue.length && !paused) {
      const file = queue[next];
      const name = file.webkitRelativePath || file.name;
      let outcome;
      try {
        if (file.size > 25000000) throw Error(tr('File exceeds 25 MB; use folder indexing', 'يتجاوز الملف ٢٥ ميجابايت؛ استخدم فهرسة المجلد'));
        const data = new FormData();
        for (const [k,v] of fields) data.append(k,v);
        data.append('response','json');
        data.append('files',file,name);
        const response = await fetch(form.action,{method:'POST',body:data,credentials:'same-origin'});
        if (!response.ok) throw Error(tr('HTTP response: ', 'رمز استجابة HTTP: ') + response.status);
        [outcome] = await response.json();
        if (!outcome) throw Error(tr('Invalid response', 'استجابة غير صالحة'));
      } catch(e) { outcome = [name,'failed','',e.message && e.name === 'Error' ? e.message : tr('Import request failed; check the connection.', 'فشل طلب الاستيراد؛ تحقق من الاتصال.')]; }
      const [,kind,,reason] = outcome;
      const key = ['imported','duplicate','skipped'].includes(kind) ? kind : 'failed';
      counts[key] = (counts[key] || 0) + 1;
      if (reason && key === 'failed') {
        const li = document.createElement('li'); li.textContent = name + ': ' + reason; errors.append(li);
      }
      next++; show();
    }
    busy = false; stop.hidden = true; resume.hidden = next === queue.length;
    submit.disabled = next !== queue.length; input.disabled = next !== queue.length;
    if (next === queue.length) {
      const link = document.createElement('a'); link.href = '/catalog?lang=' + (ar?'ar':'en');
      link.textContent = tr('Open report library', 'فتح مكتبة التقارير');
      status.append(' · ', link);
    }
  }
  stop.addEventListener('click', () => { paused = true; stop.disabled = true; });
  resume.addEventListener('click', () => { stop.disabled = false; run(); });
  form.addEventListener('submit', event => {
    if (busy || (next < queue.length && queue.length)) { event.preventDefault(); return; }
    const selection = Array.from(input.files);
    const total = selection.reduce((sum,file) => sum+file.size,0);
    // Preserve the normal single-report and small-batch navigation flow.
    if (selection.length <= 30 && total < 49000000) return;
    event.preventDefault();
    fields = Array.from(new FormData(form)).filter(([k]) => k !== 'files');
    queue = selection; next = 0; counts = {}; errors.replaceChildren();
    progress.hidden = false; progress.max = queue.length; stop.disabled = false; show(); run();
  });
}
"""
