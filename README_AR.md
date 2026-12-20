# NileFinReports — دليل التشغيل العربي

الإصدار `2.0.0rc15` مرشح إصدار بحثي، وليس Stable. النواة المحلية لا تتطلب قاعدة البيانات البحثية الخاصة ولا اشتراك ذكاء اصطناعي.

**الاستشهاد الأكاديمي:** [الأرشيف الرسمي للإصدار على Zenodo (DOI: 10.5281/zenodo.25454174)](https://doi.org/10.5281/zenodo.25454174). استشهد أيضًا بمصادر التقارير المالية الأصلية بصورة منفصلة.

## التشغيل لأول مرة

ثبّت Python 3.11 أو أحدث. فك الحزمة العامة وافتح الطرفية داخل المجلد. نفّذ:

```sh
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
python -m pip install .
nilefin workspace my-demo --demo
```

افتح http://127.0.0.1:8765 في المتصفح. تضم التجربة شركتين اصطناعيتين في السجل و176 قيمة من عينة إفصاحات SEC لأربع شركات. لا تستخدم السجل الاصطناعي كدليل بحثي. أوقف الخدمة بـ Ctrl+C. عند إعادة التشغيل استخدم `nilefin workspace my-demo` دون `--demo`. لإنشاء مساحة شخصية فارغة استخدم `nilefin workspace my-research`. لا تنقل ملفات البيانات الخاصة إلى GitHub.

## استيراد وتحليل ونسخ احتياطي

```sh
nilefin --db my-research/global.sqlite global-import my-facts.csv --format csv
nilefin --db my-research/global.sqlite global-summary
nilefin --db my-research/global.sqlite global-export export.csv
nilefin copy-db my-research/global.sqlite backup.sqlite --kind global
nilefin copy-db backup.sqlite restored.sqlite --kind global
```

استخدم أعمدة نموذج CSV في examples/global_seed_dated.csv. يمكن استيراد XLSX موثوق ذي ورقة واحدة وأعمدة مطابقة، بعد تثبيت `python -m pip install ".[research]"`، مع `--format xlsx --trusted-document`؛ لا تقبل الصيغ والملفات المضمنة. احفظ القيم كنص للحفاظ على دقة الكسور. تحقّق من المستند الأصلي قبل اعتماد أي رقم. النسخ والاستعادة إلى ملف جديد فقط، ولا تخلط بين السجل والقيم المالية وسجل مراجعة الخلايا.

Windows: شغّل INSTALL_WINDOWS.bat ثم RUN_WINDOWS.bat. Linux: شغّل `sh INSTALL_LINUX.sh` ثم `sh RUN_LINUX.sh`. يمكن تحديد مسار مساحة العمل كوسيط. اجتازت اختبارات Python على Windows وmacOS وLinux عبر GitHub Actions، ولكن لم تُختبر ملفات التثبيت والتشغيل الخاصة بـWindows بصورة مستقلة. للاستخدام دون اتصال ثبّت Wheel المرفق باستخدام `python -m pip install --no-index --no-deps nilefinreports-2.0.0rc15-py3-none-any.whl`.

النسب المالية في الواجهة، والبحث والفرز والتصدير، وإدارة السجل متاحة محلياً؛ النماذج المالية المتقدمة وأدوات الاستيراد عبر CLI. استخراج PDF وOCR ومراجعة الخلايا تتطلب تبعيات إضافية ومراجعة بشرية. عزل المستندات غير الموثوقة مدعوم بشروط محددة على Linux فقط. OCR بدقة 99% والذكاء الاصطناعي التوليدي والمحركات البديلة والتحقق العلمي الشامل والبناء التنفيذي غير معتمدة. راجع README.md وdocs/USAGE.md وSECURITY.md. لا تعرّض الخادم المحلي للإنترنت.

### تصدير تحليلي اختياري

ثبّت الإضافة `nilefinreports[analytics]`، ثم استخدم `nilefin --db global.sqlite global-analytics-export facts.parquet --format parquet` أو تنسيق `duckdb`. تبقى SQLite المصدر الأساسي؛ لا تُعتمد القيم المرشحة تلقائيًا. راجع [دليل التصدير](docs/ANALYTICS.md).

## دليل التقارير المصرية والبحث (RC9)

استخدم نسخة عمل من قاعدة البحث الخاصة ولا ترفعها إلى GitHub. بعد استخراج التقارير في مجلد محدد على جهازك:

```powershell
nilefin --db data/EGX100_RESEARCH.sqlite scan-folder "D:\FinancialReports"
nilefin --db data/EGX100_RESEARCH.sqlite dashboard --port 8765 --local-root "D:\FinancialReports"
```

افتح http://127.0.0.1:8765/catalog?lang=ar للبحث بالاسم أو الرمز والسنة والنوع، وفتح الملف المحلي أو رابط المصدر وتصدير السجل. وجود ملف أو مطابقته لبصمة قديمة ليس دليلًا مستقلًا على أنه التقرير الصحيح. التصدير البحثي يتطلب مراجعة بشرية للصفحة والقيمة والوحدة والعملة.

لمراجعة آلية حماية لوحة التحكم المحلية وإدارة مفاتيح API، راجع [دليل المصادقة والاعتماد](docs/AUTHENTICATION.md).

يعرض وضع OCR للملفات الموثوقة حدود الموارد التي طبّقها النظام فعلياً؛ قد لا يدعم macOS بعضها، ولا تتوفر حدود POSIX على Windows. لا تستخدم هذا الوضع للملفات غير الموثوقة. يبقى وضع Linux المقيّد منفصلاً.

## حدود القراءة الآلية

في [تجربة على أربعة تقارير مصرية](docs/BENCHMARK.md)، نجح اقتراح نوع القوائم في ثلاث حالات وامتنع البرنامج عن التصنيف في الرابعة. لم يستخرج أيًا من خلايا إجمالي الأصول الثماني المحددة بدقة كاملة. في تجربة تطوير منفصلة بخلايا محددة يدويًا، استخرج الإصدار RC15 خلية صحيحة من ست، وامتنع عن تخمين الخمس الأخرى. راجع الأرقام والوحدة والفترة من المستند الأصلي قبل الحساب.

[الإصدارات](https://github.com/hassanaly1297-afk/NileFinReports/releases) · [موقع التوثيق ودليل الاستخدام](https://hassanaly1297-afk.github.io/NileFinReports/)

