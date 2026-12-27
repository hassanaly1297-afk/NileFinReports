"""Local-only report intake; preserve the original and never approve identity on import."""
import hashlib
import re
import sqlite3
from email import policy
from email.parser import BytesParser
from pathlib import Path
from . import collection, core

MAX_UPLOAD = 50_000_000

def managed_root(db):
    path = Path(db).absolute().parent / 'imported-reports'
    path.mkdir(exist_ok=True)
    return collection.checked_root(path)

def authorized_roots(con, roots):
    con.execute('CREATE TABLE IF NOT EXISTS report_folders (root TEXT PRIMARY KEY, added_at TEXT NOT NULL)')
    result = [r for r in roots if r]
    for row in con.execute('SELECT root FROM report_folders'):
        try:
            root = collection.checked_root(row[0])
            if root not in result:result.append(root)
        except (OSError, ValueError):
            continue
    return result

def root_for(con, digest, roots):
    collection.schema(con)
    for root in authorized_roots(con,roots):
        if root and con.execute('SELECT 1 FROM local_locations WHERE sha256=? AND root=?',
                                (digest, str(root))).fetchone():
            try:
                collection.fetch_local(con, digest, root)
                return root
            except (OSError, ValueError):
                continue
    raise ValueError('No unchanged PDF in the authorized report folders')

def multipart(content_type, data):
    if len(data) > MAX_UPLOAD or '\r' in content_type or '\n' in content_type:
        raise ValueError('Invalid upload size or type')
    msg = BytesParser(policy=policy.default).parsebytes(
        b'Content-Type: ' + content_type.encode('ascii') + b'\r\nMIME-Version: 1.0\r\n\r\n' + data)
    if not msg.is_multipart() or msg.defects:
        raise ValueError('Invalid multipart upload')
    fields, files = {}, []
    for part in msg.iter_parts():
        if part.is_multipart() or part.defects or part.get_content_disposition() != 'form-data':
            raise ValueError('Invalid upload field')
        name = part.get_param('name', header='content-disposition')
        filename = part.get_filename()
        value = part.get_payload(decode=True)
        if filename is not None:
            if name != 'files' or len(files) >= 30:
                raise ValueError('Select at most 30 files per upload')
            files.append((filename, value))
        else:
            if not name or name in fields or len(value) > 8192 or len(fields) >= 12:
                raise ValueError('Invalid or repeated field')
            fields[name] = [value.decode('utf-8')]
    return fields, files

def upload_name(name):
    """Validate a browser-relative path without accessing it on the host."""
    name = name.replace('\\', '/')
    parts = name.split('/')
    if (len(name) > 1024 or any(not p or p in ('.', '..') or len(p)>180
        or any(ord(c)<32 or c in '<>:"|?*' for c in p) for p in parts)):
        raise ValueError('Invalid relative filename')
    if not parts[-1].lower().endswith('.pdf'):
        raise ValueError('Select a PDF filename')
    return name

def import_pdf(con, root, name, data, source=''):
    if not 10 <= len(data) <= 25_000_000 or b'%PDF-' not in data[:1024] or b'%%EOF' not in data[-4096:]:
        raise ValueError('Expected a PDF with header and end marker, at most 25 MB')
    root = collection.checked_root(root)
    original_name = upload_name(name)
    name = original_name.split('/')[-1]
    if source:
        core.report_url(source)
    digest = hashlib.sha256(data).hexdigest()
    collection.schema(con)
    con.execute('''CREATE TABLE IF NOT EXISTS report_intake
                (sha256 TEXT NOT NULL, original_name TEXT NOT NULL, source TEXT NOT NULL,
                 added_at TEXT NOT NULL, PRIMARY KEY(sha256,original_name,source))''')
    path = None
    for row in con.execute('SELECT relative_path FROM local_locations WHERE root=? AND sha256=?',
                           (str(root), digest)):
        try:
            candidate = collection.checked_path(root, row[0])
            actual, size, mtime, _ = collection.open_bytes(candidate)
            if actual == digest:
                path = candidate
                break
        except (OSError, ValueError):
            continue
    if path is None:
        folder = root / digest
        folder.mkdir(exist_ok=True)
        if collection.linklike(folder):
            raise ValueError('Linked destination is not allowed')
        destination = folder / name
        if not destination.exists():
            with destination.open('xb') as out:
                out.write(data)
        path = collection.checked_path(root, destination.relative_to(root))
        actual, size, mtime, _ = collection.open_bytes(path)
        if actual != digest:
            raise ValueError('Existing file differs; refusing to overwrite')
    suggestion = collection.classify(original_name, list(con.execute('SELECT * FROM companies')))
    con.execute('''INSERT OR IGNORE INTO local_documents
        (sha256,bytes,ticker,year,statement_type,frequency,evidence,recorded_at)
        VALUES (?,?,?,?,?,?,?,?)''', (digest,size,suggestion['ticker'],suggestion['year'],
        suggestion['statement_type'],suggestion['frequency'],suggestion['evidence'],collection.now()))
    con.execute('INSERT OR IGNORE INTO local_locations VALUES (?,?,?,?,?)',
                (str(root), path.relative_to(root).as_posix(), digest, size, mtime))
    con.execute('INSERT OR IGNORE INTO report_intake VALUES (?,?,?,?)',
                (digest,original_name,source,collection.now()))
    return digest

def import_batch(con, root, files, source='', recursive=True):
    """Isolate invalid individual files, retaining successful imports."""
    collection.schema(con)
    outcomes = []
    for name, data in files:
        con.execute('SAVEPOINT intake_file')
        try:
            relative = upload_name(name)
            if not recursive and len(relative.split('/')) > 2:
                outcomes.append((name, 'skipped', '', 'Nested folder excluded'))
            else:
                digest = hashlib.sha256(data).hexdigest()
                known = con.execute('SELECT 1 FROM local_documents WHERE sha256=?', (digest,)).fetchone()
                digest = import_pdf(con, root, relative, data, source)
                outcomes.append((name, 'duplicate' if known else 'imported', digest, ''))
        except (OSError, ValueError, sqlite3.Error) as exc:
            con.execute('ROLLBACK TO intake_file')
            outcomes.append((name, 'failed', '', str(exc)))
        finally:
            con.execute('RELEASE intake_file')
    return outcomes

def render_outcomes(outcomes, lang):
    from .dashboard import ESC
    from .research_ui import shell
    ar = lang == 'ar'
    labels = {'imported': ('Imported', 'تم الاستيراد'), 'duplicate': ('Already indexed', 'مفهرس سابقاً'),
              'failed': ('Failed', 'فشل'), 'skipped': ('Skipped', 'تم التخطي')}
    counts = ' · '.join(f"{labels[key][ar]}: {sum(row[1] == key for row in outcomes)}" for key in labels)
    rows = []
    for name, status, digest, reason in outcomes:
        link = f'<a href="/research/report?id={digest}&amp;lang={lang}">{"فتح ومراجعة" if ar else "Open and review"}</a>' if digest else ''
        rows.append(f'<tr><td>{ESC(name)}</td><td>{labels[status][ar]}</td><td>{ESC(reason)}</td><td>{link}</td></tr>')
    headings = ('الملف','الحالة','السبب','المراجعة') if ar else ('File','Status','Reason','Review')
    return shell('نتائج الاستيراد' if ar else 'Import results', lang,
        '<section><p>'+counts+'</p><div class="scroll"><table><thead><tr>'+
        ''.join(f'<th>{h}</th>' for h in headings)+'</tr></thead><tbody>'+''.join(rows)+
        '</tbody></table></div><p><a href="/home?lang='+lang+'">'+('إضافة المزيد' if ar else 'Add more reports')+
        '</a></p></section>', back='/catalog?lang='+lang)

def suggested_symbol(name):
    matches = set(re.findall(r'\(([A-Z][A-Z0-9.\-]{1,14})\)', Path(name).stem))
    return next(iter(matches)) if len(matches) == 1 else ''

def registered_sources(con, query='', year='', kind=''):
    """Search existing registry links, not the public web or verified PDFs."""
    if len(query)>200 or kind not in ('', *core.TYPES):
        raise ValueError('Invalid report search filters')
    year = core.year_value(year) if year else None
    query = collection.normalize(query)
    result = []
    for row in con.execute('''SELECT r.*,c.name_ar,c.name_en FROM reports r
        JOIN companies c ON c.ticker=r.ticker WHERE r.status!='rejected'
        ORDER BY r.year DESC,r.ticker,r.url'''):
        if year is not None and row['year']!=year or kind and row['statement_type']!=kind:
            continue
        if query and query not in collection.normalize(' '.join(row[k] for k in ('ticker','name_ar','name_en'))):
            continue
        result.append(dict(row))
        if len(result)>=500:
            break
    return result

def render_home(con, token, lang, root):
    from .dashboard import ESC, form, field
    from .research_ui import shell, schema
    ar = lang == 'ar'
    tr = lambda e,a: a if ar else e
    schema(con)
    n = con.execute('SELECT count(*) FROM local_documents').fetchone()[0]
    locations = con.execute('SELECT count(*) FROM local_locations').fetchone()[0]
    reviewed = con.execute("SELECT count(*) FROM local_documents WHERE status='reviewed'").fetchone()[0]
    companies = con.execute('SELECT count(*) FROM companies').fetchone()[0]
    years = con.execute('SELECT count(DISTINCT year) FROM local_documents').fetchone()[0]
    extracted = con.execute('SELECT count(*) FROM report_extractions').fetchone()[0]
    standalone = con.execute("SELECT count(*) FROM local_documents WHERE statement_type='standalone'").fetchone()[0]
    consolidated = con.execute("SELECT count(*) FROM local_documents WHERE statement_type='consolidated'").fetchone()[0]
    cards = [(tr('Unique reports','تقارير فريدة'), n),(tr('Reviewed identities','هويات مراجعة'),reviewed),
             (tr('Duplicate locations','مسارات مكررة'),max(0,locations-n)),(tr('Registered companies','شركات مسجلة'),companies),
             (tr('Detected years','سنوات مكتشفة'),years),(tr('Extraction attempts','تقارير خضعت للاستخراج'),extracted),
             (tr('Standalone candidates','مستقلة (مرشحة ومراجعة)'),standalone),
             (tr('Consolidated candidates','مجمعة (مرشحة ومراجعة)'),consolidated)]
    metrics = ''.join(f'<div class="metric"><strong>{v}</strong>{ESC(k)}</div>' for k,v in cards)
    upload = f'''<form action="/research/upload" method="post" enctype="multipart/form-data">
    <input type="hidden" name="csrf" value="{ESC(token)}"><input type="hidden" name="lang" value="{lang}">
    <label>{tr('Select PDF files (25 MB per file)','اختر ملفات PDF (٢٥ ميجابايت لكل ملف)')}<input type="file" name="files" accept=".pdf,application/pdf" multiple required></label>
    <button>{tr('Import reports','استيراد التقارير')}</button></form>'''
    folder_upload = f'''<form action="/research/upload" method="post" enctype="multipart/form-data">
    <input type="hidden" name="csrf" value="{ESC(token)}"><input type="hidden" name="lang" value="{lang}">
    <input type="hidden" name="folder_picker" value="yes">
    <label>{tr('Choose folder (large selections imported sequentially)','اختر مجلدًا (تُستورد الملفات الكثيرة بالتتابع)')}<input type="file" name="files" webkitdirectory multiple required></label>
    <label><input type="checkbox" name="recursive" value="yes" checked> {tr('Include nested folders','تضمين المجلدات الفرعية')}</label>
    <button>{tr('Import selected folder','استيراد المجلد المحدد')}</button></form>'''
    scan = form('catalog/scan',token,'',tr('Rescan selected launcher folder','إعادة فحص مجلد التشغيل'),lang) if root else ''
    folder_form=form('research/folder',token,field('folder',tr('Full local folder path','المسار الكامل للمجلد'))+
        '<label><input type="checkbox" name="confirmed" value="yes" required> '+tr('Allow reading PDFs in this folder and subfolders','أسمح بقراءة ملفات PDF داخل المجلد ومجلداته الفرعية')+'</label>',
        tr('Index folder without moving files','فهرسة المجلد دون نقل الملفات'),lang)
    actions = [('catalog', 'Open report library','فتح مكتبة التقارير'),('research/search','Find or download reports','البحث عن التقارير وتنزيلها'),
               ('research/batch','Calculate ratios from Excel','حساب النسب من Excel'),('research/panel','Reviewed research data and export','البيانات البحثية المراجعة والتصدير'),
               ('','Company registry and manual ratios','سجل الشركات والنسب اليدوية'),('research/ocr','OCR setup','إعداد OCR')]
    links = ''.join(f'<a href="/{path}?lang={lang}">{tr(e,a)}</a>' for path,e,a in actions)
    return shell('NileFinReports — '+tr('Workspace','مساحة العمل'),lang,
        f'<section><div class="metrics">{metrics}</div><p>{tr("Indexed files are not verified financial records. Review a report before analysis.","الملفات المفهرسة ليست سجلات مالية معتمدة. راجع التقرير قبل التحليل.")}</p></section>'
        f'<section><h2>{tr("Add financial reports","إضافة تقارير مالية")}</h2><div class="upload-grid">{upload}{folder_upload}</div>{scan}<details open><summary>{tr("Index a large folder without copying","فهرسة مجلد كبير دون نسخ")}</summary>{folder_form}</details><p>{tr("Original files are unchanged. Imported copies stay on this computer.","لا تتغير الملفات الأصلية. تبقى النسخ المستوردة على هذا الجهاز.")}</p></section>'
        f'<section><h2>{tr("Work with your reports","العمل على التقارير")}</h2><div class="action-grid">{links}</div></section>'
        f'<script src="/research/intake.js" defer></script><p><a href="/home?lang={"en" if ar else "ar"}">{"English" if ar else "العربية"}</a></p>')
