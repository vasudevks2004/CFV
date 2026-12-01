# Verified primary references

Checked during implementation; exact installed dependencies are recorded in lockfiles, not guessed from examples.

- Qt for Python setup and virtual environments: https://doc.qt.io/qtforpython-6/gettingstarted.html
- Ollama model catalogue: https://ollama.com/library/qwen3.5 (4B / 9B), https://ollama.com/library/qwen2.5-coder:7b, https://ollama.com/library/gemma4:e4b
- Ollama chat protocol and metrics: https://docs.ollama.com/api/chat
- Ollama residency: https://docs.ollama.com/api/ps
- Ollama server environment and GPU placement: https://docs.ollama.com/faq
- SD-Turbo model card: https://huggingface.co/stabilityai/sd-turbo
- FLUX.2 klein 4B model card: https://huggingface.co/black-forest-labs/FLUX.2-klein-4B
- Z-Image-Turbo model card: https://huggingface.co/Tongyi-MAI/Z-Image-Turbo
- Diffusers quantization: https://huggingface.co/docs/diffusers/quantization/bitsandbytes
- Official CUDA Torch wheel index used for this laptop: https://download.pytorch.org/whl/cu128
- Supabase changelog checked for relevant breaking changes: https://supabase.com/changelog.md
- Supabase Data API security: https://supabase.com/docs/guides/api/securing-your-api.md
- Font licenses: https://github.com/rsms/inter/blob/master/LICENSE.txt and https://github.com/JetBrains/JetBrainsMono/blob/master/OFL.txt
- Windows Job Objects: https://learn.microsoft.com/windows/win32/procthread/job-objects
- GitHub account and repository reads: https://docs.github.com/en/rest/users/users and https://docs.github.com/en/rest/repos/repos
- Notion connection identity and search: https://developers.notion.com/reference/get-self and https://developers.notion.com/reference/post-search
- Slack token verification and public channel lists: https://docs.slack.dev/reference/methods/auth.test and https://docs.slack.dev/reference/methods/conversations.list/
- Linear GraphQL authentication and read queries: https://linear.app/developers/graphql
- Todoist API v1 account and task endpoints: https://developer.todoist.com/api/v1/
- Supabase publishable and secret API keys: https://supabase.com/docs/guides/getting-started/api-keys
- Android native app widgets: https://developer.android.com/develop/ui/views/appwidgets and https://developer.android.com/develop/ui/views/appwidgets/overview
- Android Gradle plugin 9.1 compatibility: https://developer.android.com/build/releases/agp-9-1-0-release-notes
- Local X.509 certificate generation: https://cryptography.io/en/latest/x509/tutorial/
- Java signing keystore tooling: https://docs.oracle.com/en/java/javase/24/docs/specs/man/keytool.html
- Windows firewall rule priority and explicit blocks: https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-windows-firewall-with-advanced-security-guidance
- Scoped firewall rule changes: https://learn.microsoft.com/en-us/powershell/module/netsecurity/set-netfirewallrule
- Current-user Windows DPAPI protection: https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata
- Qt tray integration: https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QSystemTrayIcon.html
- SQLite consistent online backups: https://sqlite.org/backup.html
- Android offline queues and recovery: https://developer.android.com/topic/architecture/data-layer/offline-first
- PyInstaller self-contained distribution: https://www.pyinstaller.org/en/stable/operating-mode.html
- Django shortcut functions, checked for the reviewed default-GET render/redirect example: https://docs.djangoproject.com/en/6.0/topics/http/shortcuts/ (`render()` defaults to status 200; `redirect()` defaults to 302, with other statuses available through its options). The illustrated redirect response supplies a `Location` header, followed by a second browser request; it does not render that destination template itself. Redirect response details: https://docs.djangoproject.com/en/6.0/ref/request-response/#httpresponseredirect

User-selected teaching and visual references:

- Original Django review explanation format: https://chatgpt.com/share/6b0d1540-e8bc-83ee-b57e-49e84eb79778
- Render/redirect flow-card visual reference: https://chatgpt.com/share/6b0ef2b2-8aec-83ee-be8c-e694d6c21e01

Online documentation verification is part of initial development. The resulting application does not load documentation, fonts, scripts or models from the internet automatically.
