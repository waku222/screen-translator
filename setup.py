from setuptools import setup

APP = ['src/main.py']

# Contents/Resources/ に置かれる。
# ScreenTranslatorHelper は翻訳と文字認識を担う Swift 製の補助実行ファイル
# （build_app.sh が helper/translate-helper を複製して作る）、
# config.yaml は初回起動時にユーザー領域へ複製される設定のひな形。
DATA_FILES = [
    'helper/ScreenTranslatorHelper',
    'config.yaml',
]

OPTIONS = {
    'argv_emulation': False,
    # objc / AppKit は utils/appkit_patch.py（Qt のクラッシュ回避）で使う
    'packages': ['PyQt6', 'mss', 'PIL', 'yaml', 'pynput', 'pyperclip', 'objc', 'AppKit', 'Foundation', 'Quartz'],
    'includes': ['sip', 'PyQt6.QtCore', 'PyQt6.QtGui', 'PyQt6.QtWidgets'],
    'plist': {
        'CFBundleName': 'ScreenTranslator',
        'CFBundleDisplayName': 'Screen Translator',
        'CFBundleIdentifier': 'com.user.screentranslator',
        'CFBundleVersion': '1.1.0',
        'CFBundleShortVersionString': '1.1.0',
        'LSUIElement': True,
        'LSMinimumSystemVersion': '26.0',  # Translation.framework の installedSource 初期化子が必要
    }
}

setup(
    app=APP,
    data_files=DATA_FILES,
    options={'py2app': OPTIONS},
    setup_requires=['py2app'],
)
