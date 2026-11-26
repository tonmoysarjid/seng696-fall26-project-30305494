# University Timetabling

```sh
cp .env.example .env
uv run --env-file .env python main.py
```

The app uses SQLite. Set `TIMETABLING_DB_PATH` in `.env` to choose the database
file. Relative paths resolve from the project root. The default is
`databases/data/timetabling.sqlite3`.

SPADE starts an embedded XMPP server at `localhost:5222`. The four agents
register their `@localhost` JIDs using `TIMETABLING_XMPP_PASSWORD` when set.
Otherwise, each agent gets a random password at startup. SQLite ignores
`TIMETABLING_DB_PASSWORD`. SPADE delivers messages
directly between agents in the same process and uses XMPP for recipients outside
that process.
