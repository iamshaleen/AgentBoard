Model (actually ran): claude-sonnet-5-5

# verifier-t log
- Gated T-195 at 03e6ead: pytest 3070/0/17, node 234, ruff/format/mypy clean, bundle budget ok; live 8781 checks (default, then EMAIL_FEATURES_ENABLED=true smoke); playwright-core console run; screenshots in docs/reviews/gate-t/.
- T-194: ff-merged main checkout to 03e6ead, db-reset-dev --force (backup agentboard.db.bak-20261006T121401Z), booted on 8000, healthz ok, stopped.
- graphify: not queried (verification task, known files); no write to graphify-out/. Graph stale (no code changed by me).
- Servers used: 8781 (PIDs 45762/45758, 46137/46133, 46211/46207), 8000 (46348/46344); all killed.
