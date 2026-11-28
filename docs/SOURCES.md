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

Online documentation verification is part of initial development. The resulting application does not load documentation, fonts, scripts or models from the internet automatically.
