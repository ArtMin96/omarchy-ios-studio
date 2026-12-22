"""Demo mode for `location pick-gpx`: "choosing a file" gives a small walk that the demo iPhone really plays."""
from __future__ import annotations

from iosstudio.core import fileio, output
from iosstudio.demo import demo_art

NAME = "Morning walk"
# (latitude, longitude) through Golden Gate Park, one point every STEP_S seconds
WALK = [(37.76904, -122.48352), (37.76921, -122.48170), (37.76968, -122.48005), (37.77031, -122.47846),
        (37.77070, -122.47671), (37.77039, -122.47489), (37.77090, -122.47312), (37.77153, -122.47150),
        (37.77165, -122.46965), (37.77142, -122.46786), (37.77180, -122.46611), (37.77207, -122.46430)]
STEP_S = 60


def gpx() -> str:
    points = "\n".join(f'      <trkpt lat="{lat}" lon="{lon}"><time>2026-06-01T08:{i * STEP_S // 60:02d}:00Z</time></trkpt>'
                       for i, (lat, lon) in enumerate(WALK))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="iOS Studio" '
            'xmlns="http://www.topografix.com/GPX/1/1">\n'
            f'  <trk>\n    <name>{NAME}</name>\n    <trkseg>\n{points}\n    </trkseg>\n  </trk>\n</gpx>\n')


def run(action: str, flags: dict) -> int:
    if action != "pick-gpx":
        return output.fail("usage", f"Unknown command 'location {action}'.")
    path = demo_art.demo_dir() / "pick" / f"{NAME}.gpx"
    path.parent.mkdir(parents=True, exist_ok=True)
    fileio.atomic_write(path, gpx())
    return output.ok({"path": str(path)})
