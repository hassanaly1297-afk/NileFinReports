# Authentication and credential handling

NileFinReports is local, single-user research software. It does not implement
user accounts, passwords, OAuth, JWTs, refresh tokens, or role-based access
control. The dashboard is not suitable for internet exposure or shared hosting.

## Local HTTP request flow

1. The CLI starts the workspace/dashboard. In
   [dashboard.py](https://github.com/hassanaly1297-afk/NileFinReports/blob/main/src/nilefinreports/dashboard.py), `serve()` binds the
   HTTP server to 127.0.0.1 and creates a random 32-byte CSRF token with
   `secrets.token_hex(32)`. The token lives in the server process.
2. The request handler validates Host for both GET and POST requests; only
   localhost or 127.0.0.1 with the configured port is accepted.
3. GET requests render HTML, exports or local read-only global facts.
   Forms contain the escaped token in a hidden field. This is anti-CSRF,
   not proof of user identity.
4. POST checks Origin if present, form content type, length and bounded
   field count. `secrets.compare_digest` verifies the supplied CSRF token.
   Invalid host, origin or token receives HTTP 403. Accepted operations
   update the selected local database and generally redirect with HTTP 303.
5. A restart creates a new token. The dashboard has no login session cookies
   or persistent token database. A local process that can access the server
   must be trusted; HTTP loopback is not authentication or TLS.

## Optional AI credentials

[ai.py](https://github.com/hassanaly1297-afk/NileFinReports/blob/main/src/nilefinreports/ai.py) requires explicit `--allow-cloud` consent
and reads OPENAI_API_KEY from the environment. It validates and minimizes
candidate data, then sends an HTTPS POST to api.openai.com/v1/responses using
an Authorization: Bearer header. It does not store the key in the workspace
or print it in the handled HTTP error. No OAuth exchange or refresh is
implemented. Outputs are candidate priorities, not approved financial facts;
store=false does not guarantee zero provider retention.

[local_ai.py](https://github.com/hassanaly1297-afk/NileFinReports/blob/main/src/nilefinreports/local_ai.py) optionally calls an Ollama
service on 127.0.0.1:11434; no provider credential is implemented for that
loopback integration. [process_guard.py](https://github.com/hassanaly1297-afk/NileFinReports/blob/main/src/nilefinreports/process_guard.py)
restricts environment variables inherited by OCR subprocesses.

Set credentials in a private environment before invoking an explicitly
authorized cloud action. Never place keys in GitHub, issue descriptions,
shared databases, logs or .env files committed to Git. Rotate any exposed
key with its provider. The core, offline demo and rules-based triage do not
require an API key. Keep the local service inaccessible to untrusted users.

## Repository and automated releases

The GitHub Actions configuration uses minimal permissions, pinned action
commits, and disables checkout credential persistence. The manual PyPI
workflow uses a dedicated environment and OIDC permission for Trusted
Publishing; registration and approval must be established separately.
Do not embed personal access tokens in the repository or its artifacts.

## العربية

لا يحتوي التطبيق على نظام تسجيل دخول متعدد المستخدمين أو كلمات مرور أو
JWT. تعمل لوحة التحكم محليًا فقط؛ تُنشئ رمز CSRF عشوائيًا مؤقتًا عند التشغيل،
وتتحقق من Host وOrigin عند وجوده ومن الرمز قبل تنفيذ الطلبات التي تعدل البيانات.
لا يعتبر هذا الرمز إثباتًا لهوية المستخدم؛ يجب عدم نشر لوحة التحكم على الإنترنت.

خيار OpenAI يتطلب موافقة صريحة، ويقرأ المفتاح من متغير البيئة OPENAI_API_KEY
ثم يرسله عبر HTTPS في ترويسة Authorization. لا يحتاج تشغيل النواة أو العرض
التجريبي المفتاح. لا تحفظ الأسرار في المستودع أو قواعد البيانات؛ راجع SECURITY.md.
