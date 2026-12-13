"""Guard the shipped jar: right mixins, right backend files, and no models or PyTorch inside it."""
import json
from pathlib import Path
import unittest
import zipfile


class PackagedJarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        jars = [p for p in (root / "build/libs").glob("audio-sync-*.jar") if not p.name.endswith("-sources.jar")]
        assert len(jars) == 1, "Build the addon before running package checks"
        cls.jar = zipfile.ZipFile(jars[0])
        cls.names = cls.jar.namelist()

    def test_only_the_two_audio_editor_mixins(self):
        config = json.loads(self.jar.read("audio_sync.mixins.json"))
        self.assertEqual(set(config["client"]), {"AudioPanelMixin", "AudioEditorMixin"})

    def test_backend_files_are_bundled(self):
        for name in ("analyze.py", "diarization.py", "setup_backend.py", "requirements.txt", "Setup-Windows.cmd", "setup-unix.sh"):
            self.assertIn(f"backend/{name}", self.names)

    def test_no_models_or_environments_inside_the_jar(self):
        self.assertFalse([n for n in self.names if n.endswith(".onnx") or "/.venv/" in n or "/models/" in n])

    def test_the_voice_engine_does_not_need_pytorch(self):
        requirements = self.jar.read("backend/requirements.txt").decode().lower()
        for heavy in ("torch", "resemblyzer", "librosa", "webrtcvad"):
            self.assertNotIn(heavy, requirements)

    def test_supported_bbs_versions_are_declared(self):
        meta = json.loads(self.jar.read("fabric.mod.json"))
        self.assertEqual(len(meta["depends"]["bbs"]), 2)
        self.assertNotIn("${", json.dumps(meta))


if __name__ == "__main__":
    unittest.main()
