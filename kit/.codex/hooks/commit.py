"""DAI launcher. Run DAI/install.py for each new clone."""
import runpy
import subprocess
import sys
from pathlib import Path

common = subprocess.check_output(
    ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"]
).decode().strip()
runtime = Path(common) / "dai"
if not (runtime / "run.py").is_file():
    sys.exit("DAI is missing. Run python -I <DAI>/install.py <project-root>.")
script = "doctor.py" if sys.argv[1:] == ["doctor"] else "run.py"
runpy.run_path(str(runtime / script), run_name="__main__")
