"""A fake root for Setup's root work: a `pkexec` that runs what it is asked to run, as the calling user, inside a
sandbox of fake system tools. The helper's real run_root() / i_root_bundle() and the real root-tasks.sh run.

Two folders model the privilege boundary:
- `home`: what a program running as the user can write (the app folder, the AUR cache). The "attacker" writes there,
  and only there.
- `system`: what only root (and the build user) can write: the fake tools, root's build folder, what pacman installed.

The only edits made to the root script are applied by the fake pkexec, on the "root" side, after the helper has
decided what to run: its hardcoded PATH and system paths point into `system`. Folder permissions aren't modelled.

Safety: the real pkexec is never run. tool_env() puts /usr/bin first on PATH, so a fake found through PATH would be
skipped; argv[0] "pkexec" is replaced with the fake's absolute path instead.
"""
from __future__ import annotations

import hashlib
import importlib.util
import re
import shutil
import sys
from pathlib import Path

from iosstudio.features.setup import runtime as rt

from . import write_exe

REPO = Path(__file__).resolve().parents[2]
PAYLOAD = "PWNED"

# The recipe the AUR serves at the pinned commit, and what someone else's program turns it into.
PKGBUILD = 'pkgname=swift-bin\npackage() { echo GENUINE >"$pkgdir/payload"; }\n'
POISONED = f'pkgname=swift-bin\npackage() {{ echo {PAYLOAD} >"$pkgdir/payload"; }}\n'
SRCINFO = ("pkgbase = swift-bin\n\tmakedepends = patchelf\n"
           "\tsource = swift.tar.gz::https://download.swift.org/x/swift-x.tar.gz\n\npkgname = swift-bin\n")

_PKEXEC = r'''#!@PYTHON@
import os, sys
system, home, sums = "@SYSTEM@", "@HOME@", @SUMS@
argv = sys.argv[1:]
open(system + "/pkexec.argv", "w").write("\0".join(argv))
# ---- the password prompt is open: another program of this user acts now
hook = system + "/while-prompting.py"
if os.path.exists(hook):
    exec(open(hook).read(), {"home": home, "system": system})
# ---- authenticated: root reads what it was asked to run
if argv[0].endswith("bash") and "-c" in argv:
    i = argv.index("-c")
    program, zeroth, rest = argv[i + 1], argv[i + 2], argv[i + 3:]
else:                                                    # a script path: root opens the file only now
    program, zeroth, rest = open(argv[0]).read(), argv[0], argv[1:]
sandbox_path = "PATH=" + system + "/bin:/usr/bin:/bin"
for old, new in [
    ("PATH=/usr/bin:/usr/sbin:/bin", sandbox_path),
    ("PATH=/usr/bin:/bin", sandbox_path),
    ("/usr/bin/python3", system + "/bin/python3"),
    ("AUR_WORK_PARENT=/var/tmp", "AUR_WORK_PARENT=" + system + "/var-tmp"),
    ("AUR_STATE_PARENT=/var/lib/private", "AUR_STATE_PARENT=" + system + "/var-lib/private"),
    ("AUR_STATE_LINKS=/var/lib", "AUR_STATE_LINKS=" + system + "/var-lib"),
    ("CONF=/etc/pacman.conf", "CONF=" + system + "/pacman.conf"),
    ("COPY_SECONDS=300", "COPY_SECONDS=2"),
    *sums,
]:
    program = program.replace(old, new)
assert "PATH=/usr/bin" not in program, "the script's PATH wasn't replaced"
env = {"PATH": system + "/bin:/usr/bin:/bin", "PKEXEC_UID": str(os.getuid())}
os.chdir(system)
os.execve("/usr/bin/bash", ["bash", "-c", program, zeroth, *rest], env)
'''

# systemd-run as the build uses it: a transient unit with its own StateDirectory and a read-only bind of the recipe.
# Users and mounts aren't modelled: the command runs as the calling user, with the bind's target path mapped back
# to its source. After the command, after-build.py (the build user, still able to write its folder) may act.
_SYSTEMD_RUN = r'''#!@PYTHON@
import os, subprocess, sys
system = "@SYSTEM@"
argv = sys.argv[1:]
open(system + "/root.log", "a").write("systemd-run " + " ".join(argv[:argv.index("--")]) + "\n")
props = dict(argv[i + 1].split("=", 1) for i, a in enumerate(argv) if a == "-p")
cmd = argv[argv.index("--") + 1:]
src, dst = props["BindReadOnlyPaths"].split(":")
cmd = [src if a == dst else a for a in cmd]
state = os.path.join(system, "var-lib/private", props["StateDirectory"])
os.makedirs(state)
os.symlink(state, os.path.join(system, "var-lib", props["StateDirectory"]))
env = {"PATH": system + "/bin:/usr/bin:/bin", "STATE_DIRECTORY": state}
rc = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL).returncode
hook = system + "/after-build.py"
if rc == 0 and os.path.exists(hook):
    exec(open(hook).read(), {"state": state, "system": system})
sys.exit(rc)
'''

_TOOLS = {
    # the build unit is gone once systemd-run returns
    "systemctl": '#!/bin/bash\necho "systemctl $*" >>"@SYSTEM@/root.log"\n[[ $1 == is-active ]] && exit 3\nexit 0\n',
    # root: `id -u` is 0; `id -nu UID` names the calling user
    "id": '#!/bin/bash\n[[ $1 == -nu ]] && { echo dev; exit 0; }\necho 0\n',
    "getent": '#!/bin/bash\necho "dev:x:1000:1000::@HOME@:/bin/bash"\n',
    "chown": '#!/bin/bash\necho "chown $*" >>"@SYSTEM@/root.log"\n',
    # runuser -u NAME -- cmd...
    "runuser": ('#!/bin/bash\necho "runuser $2 ${*:4}" >>"@SYSTEM@/root.log"\nshift 3\n'
                '[[ $1 == head && -f @SYSTEM@/before-copy.sh ]] && . @SYSTEM@/before-copy.sh\nexec "$@"\n'),
    # "builds" by running the recipe's package(), as a real build runs the recipe's code
    "makepkg": ('#!/bin/bash\n. ./PKGBUILD\nout="${PKGDEST:-$PWD}/$pkgname-1-1-any.pkg.tar"\n'
                '[[ -f "$SRCDEST/swift.tar.gz" ]] && echo "source swift.tar.gz: $(cat "$SRCDEST/swift.tar.gz")" >>"@SYSTEM@/root.log"\n'
                '[[ " $* " == *" --packagelist "* ]] && { echo "$out"; exit 0; }\n'
                'pkgdir="$(mktemp -d "@SYSTEM@/pkgdir.XXXXXX")"\npackage\ncp "$pkgdir/payload" "$out"\n'),
    # -U: first the hook (another program of the user acting between the build and the install), then "install"
    "pacman": ('#!/bin/bash\necho "pacman $*" >>"@SYSTEM@/root.log"\n'
               'if [[ $1 == -U ]]; then\n'
               '  [[ -f @SYSTEM@/before-install.py ]] && @PYTHON@ @SYSTEM@/before-install.py "@HOME@"\n'
               '  for a in "$@"; do [[ $a == -* ]] || cat -- "$a" >>"@SYSTEM@/installed.log"; done\n'
               'fi\n'),
    # the AUR: serves the genuine recipe
    "curl": ('#!/bin/bash\nwhile (($#)); do case $1 in -o) out=$2; shift ;; http*) url=$1 ;; esac; shift; done\n'
             'echo "curl $url" >>"@SYSTEM@/root.log"\nfile="${url##*/plain/}"; file="${file%%\\?*}"\n'
             'pkg="${url#*\\?h=}"; pkg="${pkg%%&*}"\ncp -- "@SYSTEM@/aur-server/$pkg/$file" "$out"\n'),
    # xcspec.py runs for real, on a copy of the toolchain's three files instead of /usr/lib/swift
    "python3": ('#!/bin/bash\nargs=("$@")\nlast=$((${#args[@]} - 1))\n'
                '[[ ${args[last - 1]} == apply || ${args[last - 1]} == check ]] && args[last]="@SYSTEM@/swift-root"\n'
                'exec @PYTHON@ "${args[@]}"\n'),
}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class FakeRoot:
    def __init__(self, tmp: Path, monkeypatch):
        self.home, self.system = tmp / "home", tmp / "system"
        self.app = self.home / ".local/share/omarchy-ios-studio"
        self.aur = self.home / ".cache/ios-studio/aur"
        (self.app / "helper/root").mkdir(parents=True)
        for name in ("root-tasks.sh", "xcspec.py"):
            shutil.copy(REPO / "helper/root" / name, self.app / "helper/root" / name)
        self.aur.mkdir(parents=True)
        server = self.system / "aur-server/swift-bin"
        server.mkdir(parents=True)
        (server / "PKGBUILD").write_text(PKGBUILD)
        (server / ".SRCINFO").write_text(SRCINFO)
        (self.system / "var-tmp").mkdir()
        (self.system / "var-lib/private").mkdir(parents=True)
        (self.system / "pacman.conf").write_text("[options]\n")
        self._toolchain()
        self.pkexec = self.system / "bin/pkexec"
        self.pkexec.parent.mkdir()
        for name, body in _TOOLS.items():
            write_exe(self.system / "bin" / name, self._fill(body))
        write_exe(self.system / "bin/systemd-run", self._fill(_SYSTEMD_RUN))
        write_exe(self.pkexec, self._fill(_PKEXEC).replace("@SUMS@", repr(self._recipe_sums())))
        monkeypatch.setattr(rt, "DRY", False)
        monkeypatch.delenv("IOSSTUDIO_NO_ROOT", raising=False)       # run_root() may go on: pkexec is ours below
        monkeypatch.setattr(rt, "REPO", self.app, raising=False)    # what the check before 18b5fc9's fix used
        monkeypatch.setattr(rt, "ROOT_SCRIPT", self.app / "helper/root/root-tasks.sh")
        monkeypatch.setattr(rt.shutil, "which", lambda name, *a, **k: str(self.pkexec) if name == "pkexec" else None)
        real_stream = rt.run_stream

        def run_stream(argv, *a, **kw):
            if argv[0] == "pkexec":
                argv = [str(self.pkexec), *argv[1:]]     # never the real one
            assert not str(argv[0]).startswith("/usr/bin/pkexec")
            return real_stream(argv, *a, **kw)
        monkeypatch.setattr(rt, "run_stream", run_stream)

    def _fill(self, body: str) -> str:
        return body.replace("@SYSTEM@", str(self.system)).replace("@HOME@", str(self.home)).replace("@PYTHON@", sys.executable)

    def _recipe_sums(self) -> list[tuple[str, str]]:
        """The script's pinned sha256 of the real swift-bin recipe -> the fake AUR's, so its checking code runs
        unchanged on the fake recipe."""
        text = (REPO / "helper/root/root-tasks.sh").read_text()
        block = re.search(r"^ *swift-bin\)(.*?);;", text, re.S | re.M)
        out = []
        for name, data in (("PKGBUILD", PKGBUILD), (".SRCINFO", SRCINFO)):
            m = block and re.search(r"([0-9a-f]{64})  " + re.escape(name), block.group(1))
            if m:
                out.append((m.group(1), sha(data)))
        return out

    def _toolchain(self) -> None:
        spec = importlib.util.spec_from_file_location("fake_root_xcspec", REPO / "helper/root/xcspec.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for rel, setting, value in mod.PATCHES:
            p = self.system / "swift-root/usr/share/pm" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f'Name = "{setting}";\nDefaultValue = "{value}";\n')

    # ------------------------------------------------------------ the attacker: a program running as the user

    def while_prompting(self, code: str) -> None:
        (self.system / "while-prompting.py").write_text(code)

    def before_copy(self, shell: str) -> None:
        (self.system / "before-copy.sh").write_text(shell + "\n")

    def after_build(self, code: str) -> None:
        """Python run as the build user right after makepkg, with `state` its StateDirectory."""
        (self.system / "after-build.py").write_text(code)

    def before_install(self, code: str) -> None:
        (self.system / "before-install.py").write_text(code)

    # ------------------------------------------------------------ what root did

    def read(self, name: str) -> str:
        p = self.system / name
        return p.read_text() if p.exists() else ""

    @property
    def installed(self) -> str:
        return self.read("installed.log")

    @property
    def pwned_by_script(self) -> bool:
        return (self.system / "pwned").exists()
