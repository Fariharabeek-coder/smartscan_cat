"""One-time setup: writes .env, creates the MySQL database, tables and the first admin."""
import getpass
import os
import secrets
import sys
from pathlib import Path

import pymysql

ENV = Path(__file__).resolve().parent / ".env"


def ask(prompt, default=""):
    return input(f"{prompt}{f' [{default}]' if default else ''}: ").strip() or default


def write_env():
    values = {"SECRET_KEY": secrets.token_hex(32), "DB_HOST": ask("MySQL host", "127.0.0.1"),
              "DB_PORT": ask("MySQL port", "3306"), "DB_USER": ask("MySQL user", "root"),
              "DB_PASSWORD": getpass.getpass("MySQL password: "),
              "DB_NAME": "smartscan_cat", "AI_MODE": "local"}
    # single quotes stop $ in passwords being expanded
    ENV.write_text("".join(f"{k}='{v.replace(chr(92), chr(92) * 2).replace(chr(39), chr(92) + chr(39))}'\n"
                           for k, v in values.items()), encoding="utf-8")


def main():
    if not ENV.exists():
        write_env()
    from dotenv import load_dotenv
    load_dotenv(ENV)
    if not os.getenv("DATABASE_URL"):
        name = os.getenv("DB_NAME", "smartscan_cat")
        if not name.replace("_", "").isalnum():
            sys.exit("DB_NAME may only contain letters, numbers and underscores.")
        connection = pymysql.connect(host=os.getenv("DB_HOST"), port=int(os.getenv("DB_PORT", "3306")),
                                     user=os.getenv("DB_USER"), password=os.getenv("DB_PASSWORD"))
        with connection, connection.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4")

    from app import create_app
    from database import db
    from models import AdminUser, Department
    with create_app().app_context():
        db.create_all()
        if not Department.query.first():
            db.session.add_all([Department(code=c, name=n) for c, n in (
                ("CSE", "Computer Science and Engineering"), ("M.E CSE", "M.E. Computer Science and Engineering"),
                ("IT", "Information Technology"), ("ECE", "Electronics and Communication Engineering"),
                ("EEE", "Electrical and Electronics Engineering"), ("MECH", "Mechanical Engineering"),
                ("CIVIL", "Civil Engineering"))])
        if not AdminUser.query.first():
            username = ask("New admin username", "admin")
            while True:
                password = getpass.getpass("New admin password (8+ characters): ")
                if len(password) >= 8 and password == getpass.getpass("Repeat password: "):
                    break
                print("Too short or not matching. Try again.")
            admin = AdminUser(username=username, full_name=ask("Your name", "Administrator"))
            admin.set_password(password)
            db.session.add(admin)
        db.session.commit()
    print("Setup complete. Start the app with: python app.py")


if __name__ == "__main__":
    main()
