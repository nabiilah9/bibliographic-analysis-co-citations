import os
import traceback
from flask import Flask, render_template, send_from_directory, redirect
import pipeline

app = Flask(__name__)
RESULT = {}


@app.route("/")
def index():
    try:
        if not RESULT:
            RESULT.update(pipeline.run())
    except Exception:
        return f"<pre>Pipeline gagal:\n{traceback.format_exc()}</pre>", 500
    return render_template("index.html", r=RESULT)


@app.route("/run")
def rerun():
    RESULT.clear()
    return redirect("/")


@app.route("/output/<path:f>")
def out(f):
    resp = send_from_directory("output", f)
    resp.headers["Cache-Control"] = "no-store"
    return resp


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
