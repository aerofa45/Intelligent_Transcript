#!/usr/bin/env sh
set -eu
alembic revision --autogenerate -m "initial schema"
