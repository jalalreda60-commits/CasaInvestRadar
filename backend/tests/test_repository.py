"""APK01 (partie dépôt) — arborescence, workflow unique, validation de l'URL, absence de secrets."""
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_exactly_one_workflow_and_required_tree():
    wf = [p for p in (ROOT / ".github" / "workflows").iterdir() if p.suffix in (".yml", ".yaml")]
    assert [p.name for p in wf] == ["android-apk.yml"]
    text = wf[0].read_text(encoding="utf-8")
    assert text.startswith("name: Android APK") and "workflow_dispatch" in text and "name: CasaInvestRadar-APK" in text
    for rel in ["android/gradlew", "android/gradlew.bat", "android/gradle/wrapper/gradle-wrapper.jar",
                "android/gradle/wrapper/gradle-wrapper.properties", "android/app/src/main/AndroidManifest.xml",
                "android/app/build.gradle.kts", "backend/migrations/001_init.sql",
                "backend/app/worker/run.py", "README.md", ".gitignore"]:
        assert (ROOT / rel).exists(), rel
    # Modèle de configuration : `.env.example` ou sa copie sans point `env.example` (certains envois web ignorent les fichiers cachés)
    assert (ROOT / "backend/.env.example").exists() or (ROOT / "backend/env.example").exists(), "backend/.env.example (ou env.example)"
    assert "gradle-8.11.1-bin.zip" in (ROOT / "android/gradle/wrapper/gradle-wrapper.properties").read_text()


def test_no_secrets_committed():
    for p in ROOT.rglob("*"):
        if p.is_file() and (p.name in (".env", "google-services.json") or p.suffix in (".jks", ".keystore")):
            pytest.fail(f"Fichier sensible présent : {p}")
    tpl = [p for p in (ROOT / "backend/.env.example", ROOT / "backend/env.example") if p.exists()]
    assert tpl, "modèle de configuration absent"
    for p in tpl:
        assert "TOKEN_ENCRYPTION_KEY=\n" in p.read_text()


@pytest.mark.parametrize("url,ok", [
    ("", True), ("https://casa-radar-api.onrender.com", True), ("https://api.mondomaine.ma/", True),
    ("http://api.mondomaine.ma", False), ("https://localhost:8000", False), ("https://127.0.0.1", False),
    ("https://10.0.2.2:8000", False), ("https://[::1]", False), ("https://api.example.com", False),
    ("https://your-api.onrender.com", False), ("https://<votre-api>", False), ("ftp://x.ma", False),
])
def test_api_url_validation_script(url, ok, tmp_path):
    env_file = tmp_path / "env"
    r = subprocess.run(["bash", str(ROOT / "scripts/validate_api_url.sh"), url], capture_output=True, text=True,
                       env={"GITHUB_ENV": str(env_file), "PATH": "/usr/bin:/bin"})
    assert (r.returncode == 0) == ok, r.stdout + r.stderr
    if ok:
        assert env_file.read_text().startswith("API_BASE_URL=")
