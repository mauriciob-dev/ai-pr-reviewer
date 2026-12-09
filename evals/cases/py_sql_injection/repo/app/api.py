from flask import Flask, jsonify, request

from app.users import find_users_by_email, get_connection, get_user

app = Flask(__name__)


@app.get("/users/<int:user_id>")
def show_user(user_id: int):
    return jsonify(get_user(get_connection(), user_id))


@app.get("/users/search")
def search_users():
    return jsonify(find_users_by_email(get_connection(), request.args.get("q", "")))
