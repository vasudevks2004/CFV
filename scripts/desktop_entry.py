"""Frozen desktop entry point; worker mode never accidentally launches a GUI."""
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys


def main() -> int:
    multiprocessing.freeze_support()
    if len(sys.argv) > 2 and sys.argv[1] == '-m':
        worker = sys.argv[2]
        allowed = {'local_foundry.browser_worker', 'local_foundry.image_worker'}
        runtime = os.environ.get('NAADAN_TOOL_PYTHON', '')
        if worker not in allowed or not runtime or not Path(runtime).is_file() or Path(runtime).resolve() == Path(sys.executable).resolve():
            result = {'passed': False, 'errors': ['This optional tool requires a separately configured Python/browser or image runtime. Chat and Work drafting remain available.']}
            if sys.stdout:
                print(json.dumps(result))
            return 1
        environment = os.environ.copy()
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent.parent))
        environment['PYTHONPATH'] = str(root / 'tool-runtime')
        process = subprocess.run([runtime, '-m', worker, *sys.argv[3:]], env=environment,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        return process.returncode
    if '--self-check' in sys.argv:
        import PySide6.QtCore
        import PySide6.QtGui
        import PySide6.QtWidgets
        import PySide6.QtSvg
        import PySide6.QtWebEngineWidgets
        from local_foundry.config import ROOT
        from local_foundry.release_update import trusted_public_key
        required = [ROOT / 'local_foundry/assets/brand/naadan.ico', ROOT / 'scripts/phone-network.ps1',
                    ROOT / 'templates/portfolio/index.html']
        missing = [str(path) for path in required if not path.is_file()]
        application = PySide6.QtWidgets.QApplication.instance() or PySide6.QtWidgets.QApplication([])
        icon_ok = not PySide6.QtGui.QIcon(str(required[0])).isNull()
        from local_foundry.chat_widgets import ChatMessage
        from local_foundry.lesson_visuals import django_request_visual, visual_fence
        from local_foundry.lesson_visual_widgets import LessonVisual
        message = ChatMessage('assistant', visual_fence(django_request_visual()))
        visual_ok = len(message.findChildren(LessonVisual)) == 1
        message.deleteLater()
        result = {'ok': not missing and icon_ok and visual_ok, 'frozen': bool(getattr(sys, 'frozen', False)),
                  'qt_version': PySide6.QtCore.qVersion(), 'missing': missing,
                  'qt_platform': application.platformName(), 'brand_icon_loaded': icon_ok,
                  'inline_visual_rendered': visual_ok,
                  'trusted_release_key_bytes': len(trusted_public_key()),
                  'optional_image_browser_runtime_bundled': False}
        if '--result' in sys.argv:
            Path(sys.argv[sys.argv.index('--result') + 1]).write_text(json.dumps(result), encoding='utf-8')
        if sys.stdout:
            print(json.dumps(result))
        return 0 if result['ok'] else 1
    if '--wait-for-exit' in sys.argv:
        import psutil
        try:
            target = int(sys.argv[sys.argv.index('--wait-for-exit') + 1])
            if target <= 0 or target == os.getpid():
                raise ValueError('Invalid previous app process.')
            try:
                psutil.Process(target).wait(timeout=60)
            except psutil.NoSuchProcess:
                pass
        except (ValueError, IndexError, psutil.TimeoutExpired):
            from local_foundry.desktop import _show_error
            _show_error('The previous naadan.ai is still closing. Open the new version again after it has finished. No process was terminated.')
            return 2
    from local_foundry.desktop import main as run
    return run()


if __name__ == '__main__':
    raise SystemExit(main())
