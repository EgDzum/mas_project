"""Run from the project venv. Keep optional UI wheels out of the core worker."""
import os,sys
from pathlib import Path
here=Path(__file__).resolve().parent
os.chdir(here.parent)
sys.path.insert(0,str(here/".deps"))
os.environ["STREAMLIT_BROWSER_GATHER_USAGE_STATS"]="false"
from streamlit.web import cli
sys.argv=["streamlit","run",str(here/"app.py"),"--server.address=127.0.0.1",
          "--server.headless=true","--server.fileWatcherType=none","--theme.base=light",
          "--theme.primaryColor=#204fde","--theme.backgroundColor=#ffffff",
          "--theme.secondaryBackgroundColor=#f5f7fb","--theme.textColor=#1b202b",
          "--global.developmentMode=false","--server.port=8501"]
raise SystemExit(cli.main())
