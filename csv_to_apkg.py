#!/usr/bin/env python3
"""Convert a simple CSV (front,back) into an Anki .apkg deck file.

Usage:
    python csv_to_apkg.py input.csv output.apkg [--no-header] [--delimiter ;]
"""

import argparse
import csv
import hashlib
import json
import os
import random
import sqlite3
import sys
import time
import zipfile

BASIC_MODEL_ID = 1607392319
DECK_ID = 1
FIELD_SEPARATOR = "\x1f"

BAS91_ALPHABET = (
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    "!#$%&()*+,./:;<=>?@[]^_`{|}~\""
)


def base91_encode(data: bytes) -> str:
    bits = 0
    value = 0
    out = []
    for byte in data:
        value |= byte << bits
        bits += 8
        while bits > 13:
            idx = value & 8191
            if idx > 88:
                value >>= 13
                bits -= 13
            else:
                idx = value & 16383
                value >>= 14
                bits -= 14
            out.append(BAS91_ALPHABET[idx // 91])
            out.append(BAS91_ALPHABET[idx % 91])
    if bits:
        out.append(BAS91_ALPHABET[value % 91])
        if bits > 7 or value > 90:
            out.append(BAS91_ALPHABET[value // 91])
    return "".join(out)


def new_id() -> int:
    return int(time.time() * 1000)


def checksum(text: str) -> int:
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:8], 16)


CARD_CSS = (
    ".card {\n"
    " font-family: arial;\n"
    " font-size: 20px;\n"
    " text-align: center;\n"
    " color: black;\n"
    " background-color: white;\n"
    "}\n"
)


def basic_model(now: int) -> dict:
    return {
        BASIC_MODEL_ID: {
            "id": BASIC_MODEL_ID,
            "name": "Basic",
            "type": 0,
            "css": CARD_CSS,
            "tags": [],
            "did": DECK_ID,
            "usn": -1,
            "req": [[0, "all", [0]]],
            "flds": [
                {
                    "name": "Front",
                    "ord": 0,
                    "sticky": False,
                    "rtl": False,
                    "font": "Arial",
                    "size": 20,
                    "media": [],
                    "description": "",
                },
                {
                    "name": "Back",
                    "ord": 1,
                    "sticky": False,
                    "rtl": False,
                    "font": "Arial",
                    "size": 20,
                    "media": [],
                    "description": "",
                },
            ],
            "sortf": 0,
            "tmpls": [
                {
                    "name": "Card 1",
                    "ord": 0,
                    "qfmt": "{{Front}}",
                    "afmt": "{{FrontSide}}<hr id=answer>{{Back}}",
                    "bqfmt": "",
                    "bafmt": "",
                    "did": None,
                }
            ],
            "latexPre": (
                "\\documentclass[12pt]{article}\n"
                "\\special{papersize=3in,5in}\n"
                "\\usepackage[utf8]{inputenc}\n"
                "\\usepackage{amssymb,amsmath}\n"
                "\\pagestyle{empty}\n"
                "\\setlength{\\parindent}{0in}\n"
                "\\begin{document}\n"
            ),
            "latexPost": "\\end{document}",
            "mod": now,
            "vers": [],
        }
    }


COL_CONF = {
    "activeDecks": [DECK_ID],
    "curDeck": DECK_ID,
    "newSpread": 0,
    "collapseTime": 1200,
    "timeLim": 0,
    "estTimes": True,
    "dueCounts": True,
    "curModel": "Basic",
    "nextPos": 1,
    "sortType": "noteFld",
    "sortBackwards": False,
    "addToCur": True,
    "newBury": True,
    "newOrder": 0,
    "dayStartCutoff": 4,
    "schedVer": 2,
}

DECK_CONF = {
    "1": {
        "id": 1,
        "mod": 0,
        "usn": 0,
        "name": "Default",
        "maxTaken": 60,
        "autoplay": True,
        "timer": 0,
        "replayq": True,
        "new": {
            "bury": True,
            "delays": [1, 10],
            "initialFactor": 2500,
            "ints": [1, 4, 7],
            "order": 1,
            "perDay": 20,
            "separate": True,
        },
        "rev": {
            "bury": True,
            "ease4": 1.3,
            "fuzz": 0.05,
            "ivlFct": 1.0,
            "maxIvl": 36500,
            "minSpace": 1,
            "perDay": 200,
        },
        "lapse": {
            "delays": [10],
            "leechAction": 0,
            "leechFails": 8,
            "minInt": 1,
            "mult": 0.0,
        },
    }
}

DECKS = {
    "1": {
        "id": DECK_ID,
        "mod": 0,
        "usn": 0,
        "name": "Default",
        "dyn": 0,
        "collapsed": False,
        "desc": "",
        "lrnToday": [0, 0],
        "revToday": [0, 0],
        "newToday": [0, 0],
        "timeToday": [0, 0],
        "conf": 1,
    }
}


def create_collection(db_path: str, rows: list) -> None:
    if os.path.exists(db_path):
        os.remove(db_path)
    now = int(time.time())
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE col (
            id              integer primary key,
            crt             integer not null,
            mod             integer not null,
            scm             integer not null,
            ver             integer not null,
            dty             integer not null,
            usn             integer not null,
            ls              integer not null,
            conf            text not null,
            models          text not null,
            decks           text not null,
            dconf           text not null,
            tags            text not null
        );
        CREATE TABLE notes (
            id              integer primary key,
            guid            text not null,
            mid             integer not null,
            mod             integer not null,
            usn             integer not null,
            tags            text not null,
            flds            text not null,
            sfld            integer not null,
            csum            integer not null,
            flags           integer not null,
            data            text not null
        );
        CREATE TABLE cards (
            id              integer primary key,
            nid             integer not null,
            did             integer not null,
            ord             integer not null,
            mod             integer not null,
            usn             integer not null,
            type            integer not null,
            queue           integer not null,
            due             integer not null,
            ivl             integer not null,
            factor          integer not null,
            reps            integer not null,
            lapses          integer not null,
            left            integer not null,
            odue            integer not null,
            odid            integer not null,
            flags           integer not null,
            data            text not null
        );
        CREATE TABLE revlog (
            id              integer primary key,
            cid             integer not null,
            usn             integer not null,
            ease            integer not null,
            ivl             integer not null,
            lastIvl         integer not null,
            factor          integer not null,
            time            integer not null,
            type            integer not null
        );
        CREATE TABLE graves (
            usn             integer not null,
            oid             integer not null,
            type            integer not null
        );
        CREATE INDEX ix_notes_usn on notes (usn);
        CREATE INDEX ix_cards_usn on cards (usn);
        CREATE INDEX ix_revlog_usn on revlog (usn);
        CREATE INDEX ix_cards_nid on cards (nid);
        CREATE INDEX ix_cards_sched on cards (did, queue, due);
        CREATE INDEX ix_revlog_cid on revlog (cid);
        CREATE INDEX ix_notes_csum on notes (csum);
        """
    )
    cur.execute(
        "INSERT INTO col VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            now - 86400 * 365,
            now,
            1411124400,
            11,
            0,
            -1,
            0,
            json.dumps(COL_CONF),
            json.dumps(basic_model(now)),
            json.dumps(DECKS),
            json.dumps(DECK_CONF),
            "{}",
        ),
    )
    for pos, (front, back) in enumerate(rows, start=1):
        nid = new_id() + pos
        guid = base91_encode(random.randbytes(10))
        flds = FIELD_SEPARATOR.join([front, back])
        cur.execute(
            "INSERT INTO notes VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (nid, guid, BASIC_MODEL_ID, now, -1, "", flds, front, checksum(front), 0, ""),
        )
        cur.execute(
            "INSERT INTO cards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (nid + 1000000, nid, DECK_ID, 0, now, -1, 0, 0, pos, 0, 0, 0, 0, 0, 0, 0, 0, ""),
        )
    conn.commit()
    conn.close()


def read_csv(path: str, delimiter: str, no_header: bool) -> list:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh, delimiter=delimiter)
        for i, row in enumerate(reader):
            if not row or all(not cell.strip() for cell in row):
                continue
            if i == 0 and not no_header:
                continue
            if len(row) < 2:
                raise SystemExit(f"Zeile {i + 1} hat weniger als 2 Spalten: {row!r}")
            rows.append((row[0].strip(), row[1].strip()))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="CSV -> Anki .apkg")
    parser.add_argument("csv_file")
    parser.add_argument("apkg_file")
    parser.add_argument("--no-header", action="store_true",
                        help="CSV hat keine Kopfzeile")
    parser.add_argument("--delimiter", default=",",
                        help="Spaltentrennzeichen (Standard: ',')")
    args = parser.parse_args()

    rows = read_csv(args.csv_file, args.delimiter, args.no_header)
    if not rows:
        raise SystemExit("Keine Karten in der CSV gefunden.")

    tmp_db = args.apkg_file + ".collection.anki2"
    create_collection(tmp_db, rows)
    with zipfile.ZipFile(args.apkg_file, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(tmp_db, "collection.anki2")
        zf.writestr("media", "{}")
    os.remove(tmp_db)
    print(f"{len(rows)} Karten -> {args.apkg_file}")


if __name__ == "__main__":
    sys.exit(main())
