from alembic import context

from clientops.dbconfig import engine

db = engine("owner")
with db.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
db.dispose()
