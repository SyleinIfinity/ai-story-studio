#!/usr/bin/env bash
set -euo pipefail
root="${STORY_STUDIO_VIENEU_RUNTIME:-$HOME/.local/share/AIStoryStudio/providers/vieneu-tts}"
models="${STORY_STUDIO_VIENEU_MODELS:-$HOME/.local/share/AIStoryStudio/models/vieneu-tts}"
revision=e5013a1cadc2c754e292edc89bc7da0abfb42c96
if [[ ! -d "$root/.git" ]]; then
    git clone --no-checkout https://github.com/pnnbao97/VieNeu-TTS "$root"
    git -C "$root" checkout --detach "$revision"
fi
[[ "$(git -C "$root" rev-parse HEAD)" == "$revision" ]]
uv sync --project "$root" --locked --python 3.12
HF_HOME="$models" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 "$root/.venv/bin/python" - <<'PY'
import json, os
from pathlib import Path
from huggingface_hub import snapshot_download
from importlib.metadata import version
root = Path(os.environ["HF_HOME"])
repos = {
    "backbone": ("pnnbao-ump/VieNeu-TTS-v3-Turbo", "b5daee790bf7f94da74232259b4d8388dd2b80a7", ["onnx_update/*", "LICENSE", "NOTICE", "README.md"]),
    "codec": ("OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX", "ceff0d0749bfb3fa2d61149794ec6feef0d1e1ae", ["*.onnx", "*.data", "*.json", "README.md"]),
}
config = {"version":version("vieneu")}
for key, (repo, revision, patterns) in repos.items():
    path = Path(snapshot_download(repo, revision=revision, allow_patterns=patterns, token=False, max_workers=3))
    # The pinned SDK resolves the codec by its default revision. Only this private cache is used.
    refs = path.parent.parent / "refs"
    refs.mkdir(exist_ok=True)
    (refs/"main").write_text(revision)
    config[key] = str(path.relative_to(root))
from vieneu.v3turbo import sorted_voices, voice_label
import vieneu
presets = json.loads((Path(vieneu.__file__).parent/"assets/voices_v3_turbo.json").read_text())
config["voices"] = {k: voice_label(k,v) for k,v in sorted_voices(presets["presets"])}
(root/"installation.tmp").write_text(json.dumps(config,ensure_ascii=False,indent=2))
(root/"installation.tmp").replace(root/"installation.json")
PY
