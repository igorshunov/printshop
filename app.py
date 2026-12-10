import argparse
import hmac
import re
import secrets

from flask import (
    Flask,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from store import (
    DEFAULT_DB,
    OrderError,
    add_line,
    change_price,
    checkout,
    initialize,
    receipt,
    remove_line,
    workspace,
)


def money(kopecks):
    rubles, cents = divmod(kopecks, 100)
    return f"{rubles:,}".replace(",", " ") + f",{cents:02d} ₽"


def form_int(name):
    try:
        value = int(request.form[name])
    except (KeyError, ValueError):
        raise OrderError("Проверьте числовые поля формы.") from None
    if not 0 <= value <= 2**31 - 1:
        raise OrderError("Число выходит за допустимые пределы.")
    return value


def form_price(name):
    value = request.form.get(name, "").strip()
    if not re.fullmatch(r"[0-9]{1,6}([.,][0-9]{1,2})?", value):
        raise OrderError("Введите цену в рублях, например 8,50.")
    rubles, _, cents = value.replace(",", ".").partition(".")
    return int(rubles) * 100 + int(cents.ljust(2, "0"))


def database():
    return current_app.config["DATABASE"]


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(24)
    return session["csrf"]


def verify_form():
    if request.method == "POST":
        expected = session.get("csrf")
        supplied = request.form.get("csrf_token", "")
        if (
            not expected
            or not supplied.isascii()
            or not hmac.compare_digest(supplied, expected)
        ):
            abort(400, description="Обновите страницу перед отправкой формы.")


def rejected(error):
    flash(str(error), "error")
    target = "tariffs_page" if request.endpoint == "update_tariff" else "index"
    return redirect(url_for(target), code=303)


def index():
    return render_template("index.html", **workspace(database()))


def tariffs_page():
    return render_template("tariffs.html", tariffs=workspace(database())["tariffs"])


def update_tariff(tariff_id):
    change_price(
        database(),
        tariff_id,
        form_price("unit"),
        form_price("setup"),
        revision=form_int("revision"),
    )
    flash("Тариф сохранён. У принятых заказов прежняя цена.", "success")
    return redirect(url_for("tariffs_page"), code=303)


def add():
    add_line(
        database(), form_int("tariff_id"), form_int("quantity"), form_int("revision")
    )
    return redirect(url_for("index"), code=303)


def remove(tariff_id):
    remove_line(database(), tariff_id)
    return redirect(url_for("index"), code=303)


def accept():
    order_id = checkout(database(), request.form.get("checkout_key", ""))
    return redirect(url_for("order_page", order_id=order_id), code=303)


def order_page(order_id):
    if order_id > 2**63 - 1:
        abort(404)
    order, lines = receipt(database(), order_id)
    if order is None:
        abort(404)
    return render_template("order.html", order=order, lines=lines)


TARIFF_ID = "<int(min=1,max=2147483647):tariff_id>"
ROUTES = (
    ("GET", "/", index),
    ("GET", "/tariffs", tariffs_page),
    ("POST", f"/tariffs/{TARIFF_ID}", update_tariff),
    ("POST", "/cart/add", add),
    ("POST", f"/cart/remove/{TARIFF_ID}", remove),
    ("POST", "/orders", accept),
    ("GET", "/orders/<int:order_id>", order_page),
)


def create_app(database_path=DEFAULT_DB):
    initialize(database_path)
    app = Flask(__name__)
    app.config.update(
        DATABASE=database_path,
        SECRET_KEY=secrets.token_bytes(32),
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=16_384,
        TRUSTED_HOSTS=["localhost", "127.0.0.1"],
    )
    app.add_template_filter(money, "money")
    app.add_template_global(csrf_token)
    app.before_request(verify_form)
    app.register_error_handler(OrderError, rejected)
    for method, rule, view in ROUTES:
        app.add_url_rule(rule, view_func=view, methods=[method])
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Рабочее место оператора типографии")
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--port", type=int, default=8764)
    args = parser.parse_args()
    create_app(args.db).run(host="127.0.0.1", port=args.port)
