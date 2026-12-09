import os
import colorsys
import uuid
from datetime import datetime

from flask import Flask, render_template, request, redirect, url_for, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash


# Створення Flask-додатку
app = Flask(__name__)

# Секретний ключ використовується для роботи сесій
app.secret_key = "hf83d8347b34hb864"


# БАЗА ДАНИХ ТА МОДЕЛІ

# Визначаємо абсолютний шлях до папки, де знаходиться цей файл
basedir = os.path.abspath(os.path.dirname(__file__))

# Налаштування SQLite бази даних
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(basedir, "database.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Створення об'єкта для роботи з базою даних
db = SQLAlchemy(app)


# Модель користувача
class User(db.Model):
    id = db.Column(db.Integer, primary_key = True)

    # Основні дані користувача
    fullname = db.Column(db.String(100), nullable = False)
    email = db.Column(db.String(100), unique = True, nullable = False)
    password = db.Column(db.String(255), nullable = False)

    # Зв'язок користувача з його проєктами
    projects = db.relationship(
        "Project",
        backref = "owner",
        lazy = True,
        cascade = "all, delete-orphan",
    )


# Модель збереженого проєкту
class Project(db.Model):
    id = db.Column(db.String(100), primary_key = True)

    # Назва та дата створення проєкту
    name = db.Column(db.String(100), nullable = False)
    date = db.Column(db.String(50), nullable = False)

    # Початковий колір і результат моделювання
    color = db.Column(db.String(20), nullable = False)
    result = db.Column(db.String(20), nullable = False)

    # Параметри освітлення та умов кімнати
    direction = db.Column(db.String(20))
    time = db.Column(db.String(20))
    weather = db.Column(db.String(20))
    light = db.Column(db.String(20), default = "none")

    # Зв'язок проєкту з конкретним користувачем
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable = False)


# Створення таблиць у базі даних, якщо вони ще не існують
with app.app_context():
    db.create_all()


# МАТЕМАТИКА КОЛЬОРУ

# Обмежує значення в межах від 0 до 1
def clamp01(value):
    return max(0.0, min(1.0, value))


# Перетворює HEX-колір у RGB-формат зі значеннями від 0 до 1
def hex_to_rgb(hex_color):
    hex_color = (hex_color or "#000000").strip().lstrip("#")

    # Підтримка короткого HEX-формату, наприклад #fff
    if len(hex_color) == 3:
        hex_color = "".join(ch * 2 for ch in hex_color)

    # Якщо формат неправильний, використовується чорний колір
    if len(hex_color) != 6:
        hex_color = "000000"

    try:
        return tuple(int(hex_color[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return 0.0, 0.0, 0.0


# Перетворює RGB-значення назад у HEX-колір
def rgb_to_hex(r, g, b):
    r = round(clamp01(r) * 255)
    g = round(clamp01(g) * 255)
    b = round(clamp01(b) * 255)

    return "#{:02x}{:02x}{:02x}".format(r, g, b)


# Змінює світлоту кольору залежно від заданого коефіцієнта
def shift_lightness(lightness, amount):
    amount = max(-0.95, min(0.95, amount))

    if amount >= 0:
        return lightness + (1.0 - lightness) * amount

    return lightness * (1.0 + amount)


# Імітує вплив теплого або холодного світла на RGB-колір
def apply_temperature(r, g, b, temperature):
    temperature = max(-1.0, min(1.0, temperature))

    if temperature >= 0:
        r *= 1.0 + 0.20 * temperature
        g *= 1.0 + 0.04 * temperature
        b *= 1.0 - 0.22 * temperature
    else:
        cool = abs(temperature)
        r *= 1.0 - 0.12 * cool
        g *= 1.0 + 0.02 * cool
        b *= 1.0 + 0.22 * cool

    return clamp01(r), clamp01(g), clamp01(b)


# Основна функція моделювання кольору залежно від часу, погоди, сторони світу та лампи
def simulate_color(hex_color, time, weather, direction, light="none"):
    r, g, b = hex_to_rgb(hex_color)

    # Переводимо RGB у HLS, бо так зручніше змінювати світлоту та насиченість
    h, l, s = colorsys.rgb_to_hls(r, g, b)

    # Початкові коефіцієнти впливу
    brightness = 0.0
    temperature = 0.0
    saturation = 0.0
    haze = 0.0

    # Вплив напрямку вікон на світло
    direction_profiles = {
        "south": (0.08, 0.12, 0.03, 0.00),
        "north": (-0.08, -0.14, -0.04, 0.00),
        "east": (0.04, 0.06, 0.02, 0.00),
        "west": (0.02, 0.18, 0.02, 0.00),
    }

    # Вплив часу доби на освітлення
    time_profiles = {
        "day": (0.00, 0.00, 0.00, 0.00),
        "morning": (0.02, -0.05, 0.02, 0.00),
        "evening": (-0.08, 0.32, 0.04, 0.00),
        "night": (-0.72, -0.18, -0.15, 0.00),
    }

    # Вплив погоди на колір
    weather_profiles = {
        "sunny": (0.12, 0.04, 0.05, 0.00),
        "cloudy": (-0.18, -0.05, -0.08, 0.00),
        "rain": (-0.28, -0.12, -0.16, 0.00),
        "foggy": (-0.20, -0.06, -0.32, 0.30),
    }

    # Складаємо вплив напрямку, часу та погоди
    for profile in (
        direction_profiles.get(direction, direction_profiles["south"]),
        time_profiles.get(time, time_profiles["day"]),
        weather_profiles.get(weather, weather_profiles["sunny"]),
    ):
        brightness += profile[0]
        temperature += profile[1]
        saturation += profile[2]
        haze += profile[3]

    # Параметри штучного освітлення
    lamp_profiles = {
        "warm": (0.18, 0.45, 0.02),
        "cold": (0.16, -0.35, 0.01),
        "neutral": (0.18, 0.00, 0.00),
    }

    # Якщо вибрано лампу, додаємо її вплив
    if light in lamp_profiles:
        lamp_brightness, lamp_temperature, lamp_saturation = lamp_profiles[light]

        if time == "night":
            lamp_power = 0.85
            brightness += 0.62
        elif weather in ["rain", "foggy"]:
            lamp_power = 0.60
        elif weather == "cloudy":
            lamp_power = 0.50
        else:
            lamp_power = 0.35

        brightness += lamp_brightness * lamp_power
        temperature += lamp_temperature * lamp_power
        saturation += lamp_saturation

    # Змінюємо світлоту та насиченість кольору
    l = shift_lightness(l, brightness)
    s = clamp01(s * (1.0 + saturation))

    # Повертаємо колір назад у RGB
    r, g, b = colorsys.hls_to_rgb(h, l, s)

    # Застосовуємо температурний вплив
    r, g, b = apply_temperature(r, g, b, temperature)

    # Якщо є туман, додаємо сірий приглушений шар
    if haze > 0:
        fog_gray = 0.72
        haze = clamp01(haze)

        r = r * (1.0 - haze) + fog_gray * haze
        g = g * (1.0 - haze) + fog_gray * haze
        b = b * (1.0 - haze) + fog_gray * haze

    return rgb_to_hex(r, g, b)


# Формує текстовий аналіз кольору та рекомендації для користувача
def get_color_analysis(hex_color, direction, time, weather, light = "none"):
    h, l, s = colorsys.rgb_to_hls(*hex_to_rgb(hex_color))
    h_deg = h * 360

    # Аналіз кольору за його відтінком і насиченістю
    if s < 0.15:
        color_feature = (
            "Ви обрали нейтральний (сірий/білий) відтінок. "
            "Такі кольори працюють як хамелеони: вони сильно переймають температуру освітлення."
        )
    elif h_deg < 50 or h_deg > 330:
        color_feature = (
            "Ви обрали теплий відтінок. Він візуально зігріває кімнату, "
            "але при теплому штучному освітленні може стати занадто насиченим."
        )
    elif 50 <= h_deg <= 150:
        color_feature = (
            "Ви обрали зелений або жовто-зелений відтінок. "
            "Це освіжаючий колір, але в похмуру погоду він може здаватися бляклим."
        )
    elif 150 < h_deg <= 250:
        color_feature = (
            "Ви обрали холодний синій або блакитний відтінок. "
            "Він візуально розширює простір, але на північній стороні може виглядати надто холодним."
        )
    else:
        color_feature = (
            "Ви обрали фіолетовий або пурпуровий відтінок. "
            "Це складний колір: він може сильно змінюватися залежно від ламп і природного світла."
        )

    # Формування поради залежно від умов освітлення
    if time == "night" and light == "none":
        advice = (
            "Вночі без штучного освітлення колір стін майже неможливо розрізнити. "
            "Увімкніть світло в налаштуваннях."
        )
    elif direction == "north" and weather in ["cloudy", "rain", "foggy"]:
        advice = (
            "Північні вікна плюс похмура погода дають тьмяне, холодне світло. "
            "Колір стане темнішим і холоднішим. Рекомендується тепле штучне світло."
        )
    elif direction == "south" and weather == "sunny":
        advice = (
            "Південне сонце зробить колір яскравішим і насиченішим. "
            "На такій стіні фарба може виглядати світліше, ніж на палітрі."
        )
    elif weather == "foggy":
        advice = (
            "Туман приглушує насиченість і додає сірий шар. "
            "Колір виглядатиме м'якшим, світлішим і менш контрастним."
        )
    elif weather == "rain":
        advice = (
            "Дощова погода робить світло холоднішим і темнішим. "
            "Теплі кольори стануть спокійнішими, а холодні можуть виглядати сірішими."
        )
    else:
        advice = "Умови освітлення збалансовані. Колір розкривається природно."

    # Додаємо пояснення про штучне світло
    if light == "warm":
        advice += " Тепле світло додасть жовтих нот і зробить колір затишнішим."
    elif light == "cold":
        advice += " Холодне LED-світло підкреслить сині та зелені пігменти."
    elif light == "neutral":
        advice += " Нейтральне світло збереже колір найближчим до оригіналу."

    return color_feature, advice


# МАРШРУТИ АВТОРИЗАЦІЇ

# Головна сторінка сайту
@app.route("/")
def index():
    return render_template("index.html")


# Сторінка входу користувача
@app.route("/login", methods = ["GET", "POST"])
def login():
    if request.method == "POST":
        # Отримання email і пароля з форми
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # Пошук користувача за email
        user = User.query.filter_by(email=email).first()

        # Перевірка пароля
        if user and check_password_hash(user.password, password):
            session["user_id"] = user.id
            return redirect(url_for("simulator"))

        flash("Невірна пошта або пароль!", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


# Сторінка реєстрації нового користувача
@app.route("/register", methods = ["GET", "POST"])
def register():
    if request.method == "POST":
        # Отримання даних з форми реєстрації
        fullname = request.form.get("fullname", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # Перевірка мінімальної довжини пароля
        if len(password) < 8:
            flash("Пароль має бути не менше 8 символів!", "error")
            return redirect(url_for("register"))

        # Перевірка, чи email вже зареєстрований
        if User.query.filter_by(email = email).first():
            flash("Ця пошта вже зареєстрована! Спробуйте увійти.", "error")
            return redirect(url_for("register"))

        # Хешування пароля перед збереженням
        hashed_password = generate_password_hash(password)
        new_user = User(fullname = fullname, email = email, password = hashed_password)

        # Додавання нового користувача до бази даних
        db.session.add(new_user)
        db.session.commit()

        # Автоматичний вхід після реєстрації
        session["user_id"] = new_user.id

        return redirect(url_for("simulator"))

    return render_template("register.html")


# Сторінка відновлення пароля
@app.route("/forgot-password", methods = ["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        # Отримання даних для перевірки користувача
        email = request.form.get("email", "").strip().lower()
        fullname = request.form.get("fullname", "").strip()
        new_password = request.form.get("new_password", "")

        # Перевірка нового пароля
        if len(new_password) < 8:
            flash("Новий пароль має бути не менше 8 символів!", "error")
            return redirect(url_for("forgot_password"))

        # Пошук користувача за email та повним ім'ям
        user = User.query.filter_by(email = email, fullname = fullname).first()

        if user:
            # Оновлення пароля користувача
            user.password = generate_password_hash(new_password)
            db.session.commit()

            flash("Ваш пароль успішно змінено! Тепер ви можете увійти.", "success")
            return redirect(url_for("login"))

        flash("Користувача з такими даними не знайдено.", "error")
        return redirect(url_for("forgot_password"))

    return render_template("forgot_password.html")


# Зміна пароля з профілю користувача
@app.route("/change-password", methods = ["POST"])
def change_password():
    if "user_id" not in session:
        return redirect(url_for("login"))

    # Отримання поточного користувача із бази даних
    user = db.session.get(User, session["user_id"])

    old_password = request.form.get("old_password", "")
    new_password = request.form.get("new_password", "")

    # Перевірка старого пароля та валідація нового
    if not check_password_hash(user.password, old_password):
        flash("Старий пароль введено неправильно!", "error")
    elif len(new_password) < 8:
        flash("Новий пароль має бути не менше 8 символів!", "error")
    else:
        user.password = generate_password_hash(new_password)
        db.session.commit()
        flash("Ваш пароль успішно оновлено!", "success")

    return redirect(url_for("profile"))


# ОСНОВНІ МАРШРУТИ ДОДАТКУ

# Основна сторінка симулятора кольору
@app.route("/simulator", methods = ["GET", "POST"])
def simulator():
    if "user_id" not in session:
        return redirect(url_for("login"))

    # Отримання авторизованого користувача
    user = db.session.get(User, session["user_id"])

    # Значення за замовчуванням
    color = "#ffabab"
    project_name = ""

    # Початкові параметри форми
    form_data = {
        "direction": "south",
        "time": "day",
        "weather": "sunny",
        "light": "none",
    }

    # Текст за замовчуванням до запуску симуляції
    color_feature = (
        "Оберіть параметри та натисніть 'Змоделювати колір', "
        "щоб побачити детальний аналіз вашого кольору."
    )
    advice = "Очікування налаштувань..."

    # ID проєкту, який потрібно завантажити
    load_id = request.args.get("load_id")

    # Завантаження збереженого проєкту
    if load_id:
        proj = Project.query.filter_by(id = load_id, user_id = user.id).first()

        if proj:
            color = proj.color
            project_name = proj.name

            form_data.update({
                "direction": proj.direction or "south",
                "time": proj.time or "day",
                "weather": proj.weather or "sunny",
                "light": proj.light or "none",
            })

            color_feature, advice = get_color_analysis(
                color,
                form_data["direction"],
                form_data["time"],
                form_data["weather"],
                form_data["light"],
            )

    # Обробка форми симулятора
    if request.method == "POST":
        action = request.form.get("action")

        color = request.form.get("color", "#ffabab")
        project_name = request.form.get("project_name", "").strip()

        # Оновлення параметрів з форми
        form_data.update({
            "time": request.form.get("time", "day"),
            "weather": request.form.get("weather", "sunny"),
            "direction": request.form.get("direction", "south"),
            "light": request.form.get("light", "none"),
        })

        # Розрахунок змодельованого кольору
        result = simulate_color(color, **form_data)

        # Отримання текстового аналізу кольору
        color_feature, advice = get_color_analysis(
            color,
            form_data["direction"],
            form_data["time"],
            form_data["weather"],
            form_data["light"],
        )

        # Збереження проєкту, якщо користувач натиснув відповідну кнопку
        if action == "save":
            new_proj = Project(
                id = str(uuid.uuid4()),
                name = project_name or f"Проєкт {len(user.projects) + 1}",
                date = datetime.now().strftime("%d.%m.%Y %H:%M"),
                color = color,
                result = result,
                user_id = user.id,
                **form_data,
            )

            db.session.add(new_proj)
            db.session.commit()

            project_name = ""

    # Фінальний розрахунок кольору для відображення на сторінці
    result = simulate_color(color, **form_data)

    # Сортування проєктів користувача за датою
    user_projects = sorted(user.projects, key = lambda x: x.date, reverse = True)

    return render_template(
        "simulator.html",
        result = result,
        color = color,
        project_name = project_name,
        projects = user_projects,
        user_name = user.fullname,
        color_feature = color_feature,
        advice = advice,
        **form_data,
    )


# Видалення збереженого проєкту
@app.route("/delete/<project_id>")
def delete_project(project_id):
    if "user_id" in session:
        # Шукаємо тільки той проєкт, який належить поточному користувачу
        proj = Project.query.filter_by(
            id = project_id,
            user_id = session["user_id"],
        ).first()

        if proj:
            db.session.delete(proj)
            db.session.commit()

    return redirect(url_for("simulator"))


# Сторінка профілю користувача
@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect(url_for("login"))

    # Отримання даних користувача
    user = db.session.get(User, session["user_id"])

    return render_template(
        "profile.html",
        user_name = user.fullname,
        project_count = len(user.projects),
    ) 


# Вихід із профілю
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# Запуск Flask-додатку
if __name__ == "__main__":
    app.run(debug=True)
