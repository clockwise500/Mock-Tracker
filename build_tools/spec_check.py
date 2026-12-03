import sys, pathlib
sys.path.insert(0, "/home/user/webapp")
from mocktest_tracker.database import Database
db = Database("/tmp/shots/demo.db")
tree = db.category_tree()
for r in tree:
    print(r.name, "->", [c.name for c in r.children])
