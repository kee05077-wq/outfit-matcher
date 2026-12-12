import argparse

from .app import create_app

p = argparse.ArgumentParser(prog="outfit_matcher.web")
p.add_argument("--host", default="127.0.0.1")
p.add_argument("--port", type=int, default=5000)
p.add_argument("--debug", action="store_true")
a = p.parse_args()
create_app().run(host=a.host, port=a.port, debug=a.debug)
