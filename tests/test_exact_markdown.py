"""Prove formatted assistant output stays inert in the sealed boards."""

import json

import pytest

from local_foundry.ui.exact_markdown import MARKDOWN_RENDER_SCRIPT, markdown_blocks

_MARKDOWN = """# Results

**Bold** *emphasis* ~~cut~~ and [reference](https://example.org) with `inline`.

3. One
4. Two

> Quoted

| A | B |
| --- | --- |
| one | two |

```html
<img src=https://example.org/pixel>
```

![alt](https://example.org/pixel)

<script>alert(1)</script>
"""


def test_markdown_tree_preserves_format_without_destinations():
    blocks = markdown_blocks(_MARKDOWN)
    raw = json.dumps(blocks)
    assert {block[0] for block in blocks} >= {"h1", "p", "ol", "blockquote", "table", "pre"}
    assert next(block for block in blocks if block[0] == "ol")[2] == 3
    assert "reference" in raw and "alt" in raw
    assert raw.count("example.org") == 1  # inside literal example code only
    assert "alert(1)" in raw


def test_markdown_caps_input_and_high_token_documents():
    assert len(markdown_blocks("x" * 100_000)[0][1][0][1]) == 24_000
    text = "\n\n".join("- **item**" for _ in range(2000))
    result = markdown_blocks(text)
    assert "shortened" in json.dumps(result)


def test_qt_markdown_renders_without_live_links_or_images():
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication

    web = pytest.importorskip("PySide6.QtWebEngineCore")
    app = QApplication.instance() or QApplication([])
    assert app
    page = web.QWebEnginePage()
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    page.loadFinished.connect(loop.quit)
    timer.start(5000)
    page.setHtml("<main></main>")
    loop.exec()
    result = []
    timer.start(5000)
    page.runJavaScript(
        f"""({MARKDOWN_RENDER_SCRIPT})(document.querySelector('main'),
            {json.dumps(markdown_blocks(_MARKDOWN))});
            JSON.stringify({{
              bold:document.querySelector('main strong')?.textContent,
              heading:document.querySelector('main h1')?.textContent,
              start:document.querySelector('main ol')?.start,
              code:document.querySelector('main pre code')?.textContent,
              cells:document.querySelectorAll('main td').length,
              unsafe:document.querySelectorAll('main a, main img, main script').length,
              script:document.querySelector('main').textContent.includes('<script>alert(1)</script>')
            }});""",
        lambda value: (result.append(value), loop.quit()),
    )
    loop.exec()
    assert json.loads(result[0]) == {
        "bold": "Bold",
        "heading": "Results",
        "start": 3,
        "code": "<img src=https://example.org/pixel>\n",
        "cells": 2,
        "unsafe": 0,
        "script": True,
    }
