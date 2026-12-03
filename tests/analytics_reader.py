"""Run inside the Jupyter image to prove direct SQL reading and denied writes."""
import psycopg
from psycopg import errors


with psycopg.connect() as conn:
    with conn.cursor() as cursor:
        cursor.execute("SELECT current_user, count(*) FROM event_current")
        user, rows = cursor.fetchone()
        assert user == "observatorio_reader"
        cursor.execute("SELECT has_table_privilege(current_user, 'event_current', 'INSERT')")
        assert cursor.fetchone()[0] is False
        cursor.execute("SELECT has_database_privilege(current_user, current_database(), 'TEMP')")
        assert cursor.fetchone()[0] is False

    for sql in (
        "CREATE TABLE public.reader_probe (x integer)",
        "INSERT INTO event_current (event_id) VALUES ('reader-probe')",
    ):
        try:
            with conn.cursor() as cursor:
                cursor.execute(sql)
        except (errors.ReadOnlySqlTransaction, errors.InsufficientPrivilege):
            conn.rollback()
        else:
            raise AssertionError(f"reader could write: {sql}")

print(f"reader_sql=ok user={user} event_current_rows={rows} writes=denied")
