"""One-time local installation. No account, no login, no PyTorch, and no audio is ever uploaded."""
from pathlib import Path
import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import venv
import zipfile

if sys.version_info[:2] not in ((3, 10), (3, 11), (3, 12)):
    raise SystemExit("Install Python 3.10, 3.11 or 3.12 (64-bit), then run this setup with that version.")

root = Path(__file__).resolve().parent
folder = root / ".venv"
models = root / "models"

VOICE_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/nemo_en_titanet_small.onnx"
VOICE_SHA256 = "ad4a1802485d8b34c722d2a9d04249662f2ece5d28a7a039063ca22f515a789e"
VAD_PACKAGE = "silero-vad==6.3"
VAD_MEMBER = "silero_vad/data/silero_vad.onnx"
VAD_SHA256 = "f6f4407b41e05e277e7f5cfd9b9ae957b1dfe763c6076a934734c0b448e09b31"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check(path, expected, name):
    if sha256(path) != expected:
        path.unlink(missing_ok=True)
        raise SystemExit(f"{name} did not match its expected fingerprint, so it was discarded. Run setup again.")


if not (folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")).exists():
    venv.EnvBuilder(with_pip=True).create(folder)
python = folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def run(*args):
    subprocess.run([str(python), *args], check=True)


print("Installing the voice engine packages (small download, no PyTorch)...")
run("-m", "pip", "install", "--upgrade", "pip")
run("-m", "pip", "install", "-r", str(root / "requirements.txt"))

models.mkdir(exist_ok=True)
voice = models / "titanet_small.onnx"
if not voice.exists() or sha256(voice) != VOICE_SHA256:
    print("Downloading the voice model (about 40 MB)...")
    part = voice.with_suffix(".part")
    urllib.request.urlretrieve(VOICE_URL, part)
    check(part, VOICE_SHA256, "Voice model")
    part.replace(voice)

vad = models / "silero_vad.onnx"
if not vad.exists() or sha256(vad) != VAD_SHA256:
    print("Fetching the speech detector (about 2 MB)...")
    with tempfile.TemporaryDirectory() as tmp:
        run("-m", "pip", "download", VAD_PACKAGE, "--no-deps", "-d", tmp)
        wheel = next(Path(tmp).glob("silero_vad-*.whl"))
        with zipfile.ZipFile(wheel) as archive, archive.open(VAD_MEMBER) as src, open(vad, "wb") as dst:
            shutil.copyfileobj(src, dst)
    check(vad, VAD_SHA256, "Speech detector")

run("-c", "import sherpa_onnx, soundfile, scipy; print('Audio Sync voice engine is ready.')")
print("Setup complete. Return to the BBS audio editor and click A. You can close this window.")
