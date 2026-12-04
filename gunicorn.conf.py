# Settings for gunicorn, the web server Render uses to run the app.
# gunicorn reads this file automatically when it starts.

# How many seconds one page may take before gunicorn gives up on it.
# The default is 30. Render's free plan has a small processor, so the
# first visit to /books (which downloads 50 topic pages) can take about
# 30 seconds there. 120 leaves plenty of room.
timeout = 120
