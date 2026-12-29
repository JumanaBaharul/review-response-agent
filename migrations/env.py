from alembic import context

from backend.db import database

with database(True).begin() as c:
    context.configure(connection=c)
    with context.begin_transaction():
        context.run_migrations()
