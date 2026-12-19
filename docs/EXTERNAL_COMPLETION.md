# External completion / الإكمال الخارجي

Use an extracted public source tree, not the private research archive. In a clean Python 3.11+ venv, invoke `python tools/external_completion.py --help`. `doctor` reports available capabilities. `source sec` opens the SEC bulk archive in your default browser after confirmation; `source snapshot` opens Zenodo (availability/license must be rechecked). `install` installs dev dependencies only after consent. No automatic publication or credential collection. The `--output` path must be fresh and outside the source directory, one per operation.

```sh
python tools/external_completion.py doctor
python tools/external_completion.py --output ../install-evidence install
python tools/external_completion.py --output ../batch-01 import --format sec --file /path/to/companyfacts.zip --db ../global.sqlite --batch 100
python tools/external_completion.py --output ../batch-02 import --format sec --file /path/to/companyfacts.zip --db ../global.sqlite --batch 100
python tools/external_completion.py --output ../test-evidence test
```

Omit `--file` to select a local file in a Tk file chooser (if installed). Each SEC issuer checkpoint is atomic. A malformed later member stops the run and preserves prior checkpoints. Inspect the JSON logs; `companies_examined` is not verified company count. Use `global-quality` to assess dated verified samples; new SEC structured candidates are NOT automatically verified. Descriptive snapshot import is separate and cannot be used for backtesting. If the source archive is changed the job digest changes. Do not modify it while running. `advanced-deps` installs optional evaluation dependencies but no support claim; `security`, `windows`, and `docker` run only on suitable environments. The Windows script builds unsigned portable folder, not installer. For Ollama install from official site, choose an approved local model and run `nilefin` triage with local provider (see USAGE); model quality needs genuine evaluation. For full XBRL validation use Arelle in a separate restricted/trusted environment; Docling/PaddleOCR evaluation requires installed models and independent scan references. Do not pass private PDFs to cloud models. No actual CI or publication is performed.

العربية: فك ضغط حزمة GitHub، وافتح PowerShell في مجلد المصدر، وثبّت Python إن لم يكن موجودًا. شغّل أمر `doctor` ثم `install`. اختر المصدر عبر `source sec` أو نزّل الملفات من الموقع مباشرة. نفّذ `import` مع قاعدة جديدة (لا تستخدم قاعدة البحث المصرية)، وكرر العملية بمجلد أدلة جديد حتى يكتمل فحص الأرشيف. لا ترسل مفاتيح أو أسرارًا. انقل فقط الأدلة المصرح بها للمراجعة. نجاح الإعداد لا يعني تحقق Stable.

Recovery kit: run RUN_RECOVERY.bat (or `python prepare_kit.py`) after extracting the kit. The launcher verifies its source archive and wheel against the supplied local manifest, prepares a new isolated virtual environment, and installs the core wheel offline. Follow the printed commands; imports run against the exact selected source, and install/advanced-deps require a virtual environment. All network-dependent actions still require explicit consent.
