import os

from flask import Blueprint, abort, jsonify, request, send_file

bp = Blueprint("files", __name__)
UPLOAD_DIR = "/srv/uploads"


@bp.get("/files")
def list_files():
    return jsonify(sorted(os.listdir(UPLOAD_DIR)))


@bp.get("/files/download")
def download():
    name = request.args.get("name", "")
    path = os.path.join(UPLOAD_DIR, name)
    if not os.path.isfile(path):
        abort(404)
    return send_file(path, as_attachment=True)
