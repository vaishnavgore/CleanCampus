import os
from cleancampus import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("CLEANCAMPUS_HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", os.environ.get("CLEANCAMPUS_PORT", "5000")))
    debug = os.environ.get("CLEANCAMPUS_DEBUG", "0") == "1"
    app.run(host=host, port=port, debug=debug)
