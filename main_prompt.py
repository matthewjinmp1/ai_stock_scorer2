"""The main scoring prompt: the one every new run starts with. Each save adds a version and nothing
is ever overwritten, so the newest version is the main prompt and older ones stay readable.

Runs keep their own copy of the prompt they were made with; a version lists the runs whose copy
matches it word for word."""
import time

MAX_NOTE_LENGTH = 200


def create_schema(connection):
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS main_prompts (
            version INTEGER PRIMARY KEY AUTOINCREMENT, prompt TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL)
        """
    )


def _newest(connection):
    return connection.execute("SELECT * FROM main_prompts ORDER BY version DESC LIMIT 1").fetchone()


def _runs(connection):
    return connection.execute(
        """
        SELECT id, name, prompt, completed_count, created_at FROM scoring_runs
        WHERE run_type = 'scoring' AND deleted_at IS NULL ORDER BY id DESC
        """
    )


def current(connection):
    """The main prompt, or None. The first time, the newest run's prompt becomes version 1."""
    create_schema(connection)
    newest = _newest(connection)
    if newest is None:
        run = next(_runs(connection), None)
        if run:
            connection.execute("INSERT INTO main_prompts (prompt, note, created_at) VALUES (?, ?, ?)",
                               (run["prompt"].strip(), f"From run #{run['id']}", run["created_at"]))
            connection.commit()
            newest = _newest(connection)
    return dict(newest) if newest else None


def save(connection, prompt, note=""):
    """Make `prompt` the main one. Saving it unchanged is refused, so versions always differ."""
    newest = current(connection)
    if newest and newest["prompt"] == prompt:
        raise ValueError("That is already the main prompt.")
    connection.execute(
        "INSERT INTO main_prompts (prompt, note, created_at) VALUES (?, ?, ?)",
        (prompt, " ".join(str(note or "").split())[:MAX_NOTE_LENGTH], int(time.time())),
    )
    connection.commit()


def history(connection):
    """Every version, newest first, each with the runs that used it."""
    current(connection)
    runs = {}
    for run in _runs(connection):
        runs.setdefault(run["prompt"].strip(), []).append({"id": run["id"], "name": run["name"], "scored": run["completed_count"]})
    return [
        {**dict(row), "runs": runs.get(row["prompt"], [])}
        for row in connection.execute("SELECT * FROM main_prompts ORDER BY version DESC")
    ]
