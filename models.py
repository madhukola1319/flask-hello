# The database part of the app: how to connect, and what a "Member" is.

from flask_sqlalchemy import SQLAlchemy

# "db" is our connection to the database. hello.py links it to the Flask app
# with db.init_app(app).
db = SQLAlchemy()


class Member(db.Model):
    """One row in the "members" table.

    Each class attribute below becomes a column in the table:

        id | name
        ---+-------
         1 | Alice
         2 | Ben
    """

    __tablename__ = "members"

    # A number that identifies each member. The database picks it
    # automatically (1, 2, 3, ...) when a member is added.
    id = db.Column(db.Integer, primary_key=True)

    # The member's name: up to 50 characters, must be filled in
    # (nullable=False), and no two members can have the same name (unique=True).
    name = db.Column(db.String(50), nullable=False, unique=True)

    def __repr__(self):
        # How a Member looks when printed, e.g. <Member Alice>.
        return f"<Member {self.name}>"


# The members the table starts with, the first time the app runs.
STARTING_MEMBERS = ["Alice", "Ben", "Chloe", "Dev", "Ella"]


def create_tables_and_starting_members():
    """Create the members table if it doesn't exist yet, and fill an empty
    table with the starting members."""
    # create_all() runs "CREATE TABLE members (...)" for any table that is
    # missing. Tables that already exist are left alone.
    db.create_all()

    # If the table is empty, add the starting members.
    if Member.query.count() == 0:
        for name in STARTING_MEMBERS:
            db.session.add(Member(name=name))
        # Nothing is saved until commit().
        db.session.commit()
