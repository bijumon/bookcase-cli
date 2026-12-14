"""Lending and borrowing records."""

from __future__ import annotations

import sqlite3

from bookcase_cli.database import database


def lend_copy(
    db_path: str, copy_id: int, counterparty: str, started_on: str,
    *, due_on: str | None = None, notes: str | None = None,
) -> int:
    """Record an owned copy lent to another person."""
    counterparty = counterparty.strip()
    if not counterparty:
        raise ValueError("A borrower name is required.")
    with database(db_path) as con:
        active = con.execute(
            "SELECT id FROM loans WHERE direction='lent' AND copy_id=? AND returned_on IS NULL",
            (copy_id,),
        ).fetchone()
        if active:
            raise ValueError(f"Copy #{copy_id} is already on loan (loan #{active['id']}).")
        row = con.execute(
            """SELECT w.title, GROUP_CONCAT(a.name, ', ') AS author
               FROM copies c JOIN works w ON w.id=c.work_id
               LEFT JOIN work_authors wa ON wa.work_id=w.id
               LEFT JOIN authors a ON a.id=wa.author_id
               WHERE c.id=? GROUP BY c.id""", (copy_id,)
        ).fetchone()
        if row is None:
            raise ValueError(f"Copy #{copy_id} was not found.")
        cursor = con.execute(
            """INSERT INTO loans
               (direction,copy_id,title,author,counterparty,started_on,due_on,notes)
               VALUES ('lent',?,?,?,?,?,?,?)""",
            (copy_id,row["title"],row["author"],counterparty,started_on,due_on,notes),
        )
        return int(cursor.lastrowid)


def borrow_book(
    db_path: str, title: str, counterparty: str, started_on: str,
    *, author: str | None = None, due_on: str | None = None, notes: str | None = None,
) -> int:
    """Record a book borrowed from another person."""
    title, counterparty = title.strip(), counterparty.strip()
    if not title or not counterparty:
        raise ValueError("A book title and lender name are required.")
    with database(db_path) as con:
        cursor = con.execute(
            """INSERT INTO loans
               (direction,title,author,counterparty,started_on,due_on,notes)
               VALUES ('borrowed',?,?,?,?,?,?)""",
            (title,author,counterparty,started_on,due_on,notes),
        )
        return int(cursor.lastrowid)


def return_book(db_path: str, loan_id: int, returned_on: str) -> bool:
    """Mark an active lending/borrowing record as returned."""
    with database(db_path) as con:
        row = con.execute(
            "SELECT started_on FROM loans WHERE id=? AND returned_on IS NULL", (loan_id,)
        ).fetchone()
        if row is None:
            return False
        if returned_on < row["started_on"]:
            raise ValueError("Return date cannot be earlier than the loan date.")
        cur = con.execute(
            "UPDATE loans SET returned_on=? WHERE id=? AND returned_on IS NULL",
            (returned_on,loan_id),
        )
        return cur.rowcount > 0


def list_loans(
    db_path: str, *, direction: str | None = None, active_only: bool = False,
) -> list[sqlite3.Row]:
    clauses, values = [], []
    if direction:
        if direction not in {"lent","borrowed"}:
            raise ValueError("Direction must be 'lent' or 'borrowed'.")
        clauses.append("direction=?")
        values.append(direction)
    if active_only:
        clauses.append("returned_on IS NULL")
    sql = "SELECT * FROM loans"
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY started_on DESC,id DESC"
    with database(db_path) as con:
        return list(con.execute(sql,values))
