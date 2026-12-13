import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
sys.path.insert(0,str(Path(__file__).parent/".deps"))
import os
os.environ["STREAMLIT_GLOBAL_DEVELOPMENT_MODE"]="false"
from streamlit.testing.v1 import AppTest
from engine import *
def check(t):
    t.run(timeout=45)
    assert not t.exception,[x.message for x in t.exception]
def test_pages():
    t=AppTest.from_file(str(HERE/"app.py"))
    check(t)
    assert t.button(key="alt0").type=="button"
    assert len(t.get("iframe"))==1
    edit=AppTest.from_file(str(HERE/"app.py"))
    check(edit)
    next(b for b in edit.button if b.label=="Перепланировать").click()
    check(edit)
    assert any("замену" in m.label for m in edit.multiselect)
    t.button(key="alt1").click()
    check(t)
    t.selectbox[1].select("HEL5")
    check(t)
    t.selectbox[3].select("no_verifier")
    check(t)
    t.button(key="inspect").click()
    check(t)
    t.button(key="research").click()
    check(t)
    for mode in ("HEL5 · повторы","HEL5 · абляции"):
        t.segmented_control[0].set_value(mode)
        check(t)
    t.button(key="plan").click()
    check(t)
    t.selectbox[0].select("Новый запуск · платно")
    check(t)
    t.radio[0].set_value("Свой запрос")
    check(t)
    print("pages OK",flush=True)
if __name__=="__main__":test_pages()
