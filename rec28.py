from src import okx_tda25_replay as v
from pathlib import Path
import json
h=json.load(open('history26.json'))
r=v.old.rec
r.CONTROL=Path('control.json')
r.base.download=lambda tf,*args:h[tf]
r.main()
