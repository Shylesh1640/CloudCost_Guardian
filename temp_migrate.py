import os
from alembic import command
from alembic.config import Config

basedir = r"C:\Users\shyle\OneDrive\Documents\Github\CloudCost_Guardian"
config = Config(os.path.join(basedir, "alembic.ini"))
# script_location is already set to backend/migrations in the ini file
command.upgrade(config, "heads")
print("Migration upgrade complete")