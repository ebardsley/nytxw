#!/usr/bin/env uv-shebang
import contextlib
import datetime
import pprint
import sqlite3
import sys
import urllib

import click
import requests

import env
import param

BASE_URL = "https://www.nytimes.com"
DB = env.getenv("NYTXW_COOKIE_SQLITE3", env.DIR / "data/cookie.sqlite3")


def login_get_cookie(username, password):
    login_resp = requests.post(
        "https://myaccount.nytimes.com/svc/ios/v2/login",
        data={
            "login": username,
            "password": password,
        },
        headers={
            "User-Agent": "Crosswords/20191213190708 CFNetwork/1128.0.1 Darwin/19.6.0",
            "client_id": "ios.crosswords",
        },
    )
    login_resp.raise_for_status()
    for cookie in login_resp.json()["data"]["cookies"]:
        if cookie["name"] == "NYT-S":
            return cookie["cipheredValue"]
    raise ValueError("NYT-S cookie not found")


def get_cookie(login=True, filename=DB):
    with contextlib.closing(sqlite3.connect(filename)) as db:
        res = db.execute(
            "SELECT cookie FROM cookies WHERE valid=? ORDER BY date DESC", (True,)
        )
        ret = res.fetchone()
        if ret:
            return ret[0], True

        username = env.getenv("NYTXW_USERNAME")
        password = env.getenv("NYTXW_PASSWORD")
        if login and username and password:
            cookie = login_get_cookie(username, password)
            db.execute(
                "INSERT INTO cookies (cookie, valid, date) VALUES(?, ?, ?)",
                (cookie, True, datetime.datetime.now()),
            )
            return cookie, False

    raise ValueError("no cookie")


@click.group(invoke_without_command=True)
@click.pass_context
def main(ctx):
    if ctx.invoked_subcommand:
        return
    cookie, from_db = get_cookie()
    print(f"cookie: {cookie} (from_db {from_db})")


@main.command()
@click.argument("db", type=param.DB(exists=False), default=DB)
def initialize(db):
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS cookies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TIMESTAMP,
            cookie TEXT,
            valid INTEGER
        );
    """
    )


def invalidate(cookie, filename=DB):
    with contextlib.closing(sqlite3.connect(filename)) as db:
        db.execute("UPDATE cookies SET VALID=? WHERE cookie=?", (False, cookie))


def fetch(url, debug=False, headers=None):
    parsed = urllib.parse.urlparse(url)
    if not parsed.netloc:
        url = urllib.parse.urljoin(BASE_URL, parsed.geturl())

    if debug:
        print(f"Fetching {url}", file=sys.stderr)

    response = get_with_cookie(url, headers=headers)
    response.raise_for_status()
    contents = response.json()
    if debug:
        pprint.pprint(contents)

    return contents


def get_with_cookie(url, headers=None):
    if headers is None:
        headers = {
            "User-Agent": "Crosswords/20191213190708 CFNetwork/1128.0.1 Darwin/19.6.0",
            "client_id": "ios.crosswords",
        }

    cookie, from_db = env.getenv("NYTXW_COOKIE"), False
    if not cookie:
        cookie, from_db = get_cookie()

    # Get a new cookie and refresh if necessary.
    response = requests.get(url, cookies={"NYT-S": cookie}, headers=headers)
    if from_db and 500 > response.status_code >= 400:
        invalidate(cookie)
        cookie, from_db = get_cookie()
        response = requests.get(url, cookies={"NYT-S": cookie}, headers=headers)

    return response


if __name__ == "__main__":
    main()
