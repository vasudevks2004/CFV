# Third-party software and assets

Exact downloaded JavaScript/font/icon versions are in `local_foundry/assets/vendor/versions.json` and `package-lock.json`. Python versions are in the lockfiles. License texts are preserved in `local_foundry/assets/vendor/licenses/` and the KaTeX/Mermaid distributions.

| Component | Upstream | License |
| --- | --- | --- |
| Inter | https://github.com/rsms/inter | SIL Open Font License 1.1 |
| JetBrains Mono | https://github.com/JetBrains/JetBrainsMono | SIL Open Font License 1.1 |
| Source Serif 4 (4.005R) | https://github.com/adobe-fonts/source-serif/tree/4.005R | SIL Open Font License 1.1 |
| Lucide | https://github.com/lucide-icons/lucide | ISC |
| Mermaid | https://github.com/mermaid-js/mermaid | MIT |
| Chart.js | https://github.com/chartjs/Chart.js | MIT |
| KaTeX | https://github.com/KaTeX/KaTeX | MIT |
| PySide6 / Qt | https://www.qt.io/qt-for-python | LGPLv3/GPLv3/commercial, per installed components |

Fonts are redistributed unmodified. The naadan.ai circuit-N icon is original project vector geometry, with bitmap exports produced by `scripts/build_brand_assets.py`. Model weights are separately downloaded from their publishers; their model cards and licenses govern use. SD-Turbo has usage terms that should be reviewed before commercial use. No model weights are redistributed in this repository. This source checkout and virtual environment are not a packaged Qt binary distribution.
