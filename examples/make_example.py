"""Build an invented paper folder with session records, then run balkhim on it.

python examples/make_example.py NEW_FOLDER
"""

import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "tests"))
from helpers import START, Session, put  # noqa: E402

from balkhim.cli import main  # noqa: E402

base = Path(sys.argv[1] if len(sys.argv) > 1 else "balkhim-example").absolute()
if base.exists():
    raise SystemExit(f"{base} exists already. Give a new folder name.")
paper, records = base / "paper", base / "records"
paper.mkdir(parents=True)
put(paper / "methods.md", "# Methods\n\nForty adults slept at home for two weeks.\nNoise was recorded near the bed.\nAll of them gave written consent.\n")
one = Session(records, paper, "session-1")
one.says("Draft an introduction from my notes.")
one.call("mcp__p__search_articles", {"query": "night noise"}, server="PubMed")
one.write("introduction.md", "# Introduction\n\nNight noise is common in cities.\nPeople rarely remember waking up.\nFew studies measured both together.\nWe did so for two weeks.\n")
one.edit("methods.md", "Noise was recorded near the bed.", "Noise was recorded near the bed with one microphone.")
two = Session(records, paper, "session-2", model="claude-haiku-5-5", start=START + timedelta(days=6))
two.write("figure1.py", "import pandas as pd\nimport matplotlib.pyplot as plt\n\nnights = pd.read_csv('nights.csv')\nplt.scatter(nights.noise, nights.awakenings)\nplt.savefig('figure1.png')\n")
two.shell("python3 figure1.py")
text = (paper / "introduction.md").read_text(encoding="utf-8")
put(paper / "introduction.md", text.replace("common in cities", "common in large cities") + "Our own pilot study in 2024 suggested a link.\n")
raise SystemExit(main([str(paper), "--transcripts", str(records)]))
