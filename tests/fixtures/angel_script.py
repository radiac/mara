"""
Script for the angel tests to supervise: a text server which can be told what to do

Usage: angel_script.py PORT
"""

import os
import sys

from mara import Mara, events
from mara.servers.socket import TextServer


app = Mara()
app.add_server(TextServer(port=int(sys.argv[1])))


@app.on(events.Receive)
async def handle(event: events.Receive):
    connection = event.connection
    command, _, argument = event.data.partition(" ")
    if command == "pid":
        connection.write(str(os.getpid()))
    elif command == "name":
        connection.session.name = argument
    elif command == "whoami":
        connection.write(connection.session.get("name", "nobody"))
    elif command == "count":
        app.state.count = app.state.get("count", 0) + 1
        connection.write(str(app.state.count))
    elif command == "restart":
        app.restart()
    elif command == "crash":
        os._exit(1)
    elif command == "exit":
        app.stop()


@app.on(events.ThawApp)
async def fail_to_thaw(event: events.ThawApp):
    if os.environ.get("MARA_TEST_FAIL_THAW"):
        os._exit(3)


if __name__ == "__main__":
    app.angel()
