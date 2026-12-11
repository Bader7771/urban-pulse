```sh
cd /Users/abc/Desktop/urbanPlase_ai
test -x .venv/bin/python || python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm start -- --restart
```
