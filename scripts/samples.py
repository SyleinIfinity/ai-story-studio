"""Create portable demonstration workspaces outside the application source."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import media, story, timeline
from backend.storage import StudioError, Workspace
from backend.tasks import Job


def make(root, kind, render=False):
    root.mkdir(parents=True, exist_ok=True)
    w = Workspace(root)
    sample = story.fixture(kind)
    w.create(sample["title"], kind)
    story.seed(w, kind)
    p, c, _ = w.load()
    ids = [x.id for x in p.chapters]
    for mode, provider in [("tts", "local"), ("image", "mock")]:
        req = dict(media=mode, provider=provider, chapter_id=ids[0], chapter_ids=ids)
        j = Job(w, "media", req)
        j.execute(lambda j: media.generate(j, req))
        if j.data["status"] != "completed":
            raise StudioError(j.data["message"])
    for cid in ids:
        w.mutate(lambda p, c: timeline.build(p, c, cid))
    if render:
        req = dict(chapter_id=ids[0], chapter_ids=ids, preview=True)
        j = Job(w, "render", req)
        j.execute(lambda j: timeline.render(j, req))
        if j.data["status"] != "completed":
            raise StudioError(j.data["message"])
        print(j.data["result"])
    return w


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--render", action="store_true")
    opts = parser.parse_args()
    for kind in ("OneShot", "Series"):
        make(opts.destination / kind, kind, opts.render)
