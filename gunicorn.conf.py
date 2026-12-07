# Settings for gunicorn, the web server Render uses to run the app.
# gunicorn reads this file automatically when it starts.

# How many seconds one page may take before gunicorn gives up on it.
# The default is 30. Render's free plan has a small processor, so the
# first visit to /books (which downloads 50 topic pages) can take about
# 30 seconds there. 120 leaves plenty of room.
timeout = 120


# on_starting runs once, before gunicorn starts handling visitors.
# It brings the database tables up to date (runs any new migrations),
# the same as typing "flask db upgrade" yourself.
def on_starting(server):
    from hello import prepare_database
    prepare_database()
