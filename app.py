import os
import traceback
from flask import Flask, render_template, send_from_directory, redirect, request, url_for
import pipeline
import pagerank_pipeline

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
    return redirect(url_for("index"))


@app.route("/pagerank", methods=["GET", "POST"])
def pagerank():
    result = None
    error = None
    form_data = {"url": "", "max_pages": 200, "max_depth": 2}

    if request.method == "POST":
        form_data["url"] = request.form.get("url", "").strip()
        try:
            form_data["max_pages"] = int(request.form.get("max_pages", 200))
            form_data["max_depth"] = int(request.form.get("max_depth", 2))
            result = pagerank_pipeline.run_pagerank(
                start_url=form_data["url"],
                max_pages=form_data["max_pages"],
                max_depth=form_data["max_depth"],
            )
        except Exception:
            error = traceback.format_exc()

    return render_template(
        "pagerank.html",
        result=result,
        error=error,
        form_data=form_data,
    )


@app.route("/output/<path:f>")
def out(f):
    resp = send_from_directory("output", f)
    resp.headers["Cache-Control"] = "no-store"
    return resp


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))